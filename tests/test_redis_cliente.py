import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import redis_cliente as cliente


class RedisClienteTest(unittest.TestCase):
    def setUp(self):
        self.temporario = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporario.cleanup)
        raiz = Path(self.temporario.name)
        self.dados = raiz / "dados"
        self.dados.mkdir()
        self.resultados = raiz / "resultados"
        self.sinais = self.dados / "par-1"
        self.alvo = time.monotonic_ns()

    def liberar_fases(self):
        for fase, _ in cliente.FASES:
            cliente.gravar_json(
                self.dados / f"liberar-{fase}.json", {"inicio_monotonic_ns": self.alvo}
            )

    def sondagens(self, versao="memtier_benchmark v=2.5.1 sha=4cd88467:0 bits=64"):
        return [
            subprocess.CompletedProcess(["redis-cli"], 0, "PONG\n"),
            subprocess.CompletedProcess(["memtier_benchmark", "--version"], 0, versao),
            subprocess.CompletedProcess(["memtier_benchmark", "--help"], 1, "--hdr-file-prefix=FILE"),
        ]

    def ler(self, nome, pasta=None):
        return json.loads(((pasta or self.resultados) / nome).read_text(encoding="utf-8"))

    def test_artefatos_separados_e_parametros_das_duas_fases(self):
        self.liberar_fases()
        comandos = []

        def memtier(comando, stdout, stderr):
            comandos.append(comando)
            self.assertEqual(stderr, subprocess.STDOUT)
            stdout.write(b"log bruto\n")
            saida = Path(comando[comando.index("--json-out-file") + 1])
            saida.write_bytes(b'{"saida_bruta": true}\n')
            Path(comando[comando.index("--failed-keys-file") + 1]).write_bytes(
                b"timestamp,command,key,status,retries\n"
            )
            processo = Mock()
            processo.wait.return_value = 0
            processo.poll.return_value = 0
            return processo

        with (
            patch.object(cliente.subprocess, "run", side_effect=self.sondagens()) as consultar,
            patch.object(cliente.subprocess, "Popen", side_effect=memtier),
        ):
            self.assertEqual(cliente.executar_cliente(1, "redis-1", self.dados, self.resultados), 0)

        self.assertEqual(consultar.call_args_list[0].args[0], ["redis-cli", "-h", "redis-1", "PING"])
        pronto = self.ler("pronto.json")
        self.assertEqual(pronto, self.ler("pronto.json", self.sinais))
        self.assertEqual(pronto["versao_memtier"], "2.5.1")
        self.assertTrue(pronto["hdr_suportado"])
        self.assertEqual(len(comandos), 2)
        for comando, (fase, duracao) in zip(comandos, cliente.FASES):
            self.assertEqual(dict(zip(comando[1::2], comando[2::2])), {
                "--server": "redis-1", "--port": "6379", "--protocol": "redis",
                "--ratio": "0:1", "--key-pattern": "R:R", "--key-prefix": "piloto:",
                "--key-minimum": "1", "--key-maximum": "10000",
                "--threads": "1", "--clients": "16", "--pipeline": "1",
                "--print-percentiles": "50,95,99", "--test-time": str(duracao),
                "--json-out-file": str(self.resultados / f"{fase}.json"),
                "--failed-keys-file": str(self.resultados / f"{fase}-falhas.csv"),
                "--hdr-file-prefix": str(self.resultados / f"{fase}-latencia"),
            })
            estado = self.ler(f"{fase}-estado.json")
            self.assertEqual(estado, self.ler(f"{fase}-estado.json", self.sinais))
            self.assertEqual(estado["codigo"], 0)
            self.assertEqual(estado["alvo_monotonic_ns"], self.alvo)
            self.assertGreaterEqual(estado["inicio_monotonic_ns"], self.alvo)
            self.assertGreaterEqual(estado["fim_monotonic_ns"], estado["inicio_monotonic_ns"])
            self.assertGreater(estado["inicio_epoch_ns"], 0)
            self.assertGreater(estado["fim_epoch_ns"], 0)
            self.assertEqual((self.resultados / f"{fase}.json").read_bytes(), b'{"saida_bruta": true}\n')
            self.assertEqual((self.resultados / f"{fase}.log").read_bytes(), b"log bruto\n")
        self.assertEqual(
            {p.name for p in self.sinais.iterdir()},
            {"pronto.json", "aquecimento-iniciado.json", "aquecimento-estado.json",
             "medicao-iniciado.json", "medicao-estado.json"},
        )
        # O driver lê a VM no meio do aquecimento só depois deste sinal de cada cliente.
        iniciado = self.ler("aquecimento-iniciado.json", self.sinais)
        self.assertEqual((iniciado["codigo"], iniciado["alvo_monotonic_ns"]), (0, self.alvo))

    def test_sinaliza_ping_sem_pong_mesmo_quando_redis_cli_retorna_zero(self):
        sondagem = subprocess.CompletedProcess(["redis-cli"], 0, "NOAUTH Authentication required.")
        with (
            patch.object(cliente.subprocess, "run", return_value=sondagem),
            patch.object(cliente.subprocess, "Popen") as memtier,
            patch.object(cliente.sys, "stderr"),
        ):
            self.assertEqual(cliente.executar_cliente(1, "redis-1", self.dados, self.resultados), 1)
            memtier.assert_not_called()
        self.assertFalse((self.sinais / "pronto.json").exists())
        self.assertIn("PING", self.ler("falha.json")["erro"])

    def test_recusa_versao_diferente_com_prefixo_semelhante(self):
        with (
            patch.object(cliente.subprocess, "run", side_effect=self.sondagens("memtier_benchmark v=2.5.10")),
            patch.object(cliente.sys, "stderr"),
        ):
            self.assertEqual(cliente.executar_cliente(1, "redis-1", self.dados, self.resultados), 1)
        self.assertFalse((self.sinais / "pronto.json").exists())
        self.assertIn("2.5.10", self.ler("falha.json")["erro"])

    def test_sem_hdr_quando_opcao_ausente(self):
        sondagens = self.sondagens()
        sondagens[-1].stdout = "--opcao-diferente"
        with patch.object(cliente.subprocess, "run", side_effect=sondagens):
            self.assertFalse(cliente.conferir_cliente("redis-1")["hdr_suportado"])
        comando = cliente.comando_memtier("redis-1", 10, "saida.json", "falhas.csv", None)
        self.assertNotIn("--hdr-file-prefix", comando)

    def test_espera_o_alvo_do_relogio_da_vm(self):
        caminho = self.dados / "liberar-aquecimento.json"
        cliente.gravar_json(caminho, {"inicio_monotonic_ns": 2_000_000_000})
        with (
            patch.object(cliente.time, "monotonic_ns", side_effect=[
                1_000_000_000, 1_000_000_000, 1_000_000_000, 2_000_000_000,
            ]),
            patch.object(cliente.time, "sleep") as dormir,
        ):
            self.assertEqual(cliente.aguardar_liberacao(caminho), 2_000_000_000)
            dormir.assert_called_once_with(1.0)

    def test_liberacao_ausente_atinge_prazo_sem_processos(self):
        with (
            patch.object(cliente, "ESPERA_LIBERACAO_S", 1),
            patch.object(cliente.time, "monotonic_ns", side_effect=[10, 10, 1_000_000_010]),
            patch.object(cliente.time, "sleep") as dormir,
        ):
            with self.assertRaises(cliente.FalhaCliente) as erro:
                cliente.aguardar_liberacao(self.dados / "liberar-aquecimento.json")
            self.assertEqual(erro.exception.codigo, 124)
            dormir.assert_called_once_with(0.05)

    def test_rejeita_liberacao_invalida(self):
        caminho = self.dados / "liberar-aquecimento.json"
        for conteudo in ('{"inicio_monotonic_ns": true}', '[]', '{"inicio_monotonic_ns":'):
            with self.subTest(conteudo=conteudo):
                caminho.write_text(conteudo, encoding="utf-8")
                with self.assertRaises(cliente.FalhaCliente):
                    cliente.aguardar_liberacao(caminho)

    def test_timeout_recolhe_memtier_e_preserva_saida_parcial(self):
        self.liberar_fases()
        processo = Mock()
        processo.poll.return_value = None
        processo.wait.side_effect = [subprocess.TimeoutExpired("memtier", 40), -9]

        def memtier(comando, stdout, stderr):
            stdout.write(b"parcial\n")
            Path(comando[comando.index("--json-out-file") + 1]).write_bytes(b'{"parcial":')
            return processo

        with (
            patch.object(cliente.subprocess, "run", side_effect=self.sondagens()),
            patch.object(cliente.subprocess, "Popen", side_effect=memtier) as iniciar,
            patch.object(cliente.sys, "stderr"),
        ):
            self.assertEqual(cliente.executar_cliente(1, "redis-1", self.dados, self.resultados), 124)
            iniciar.assert_called_once()
        processo.kill.assert_called_once()
        processo.wait.assert_called_with(timeout=5)
        estado = self.ler("aquecimento-estado.json")
        self.assertEqual(estado["codigo"], 124)
        self.assertEqual(estado, self.ler("aquecimento-estado.json", self.sinais))
        self.assertEqual(self.ler("falha.json")["etapa"], "aquecimento")
        self.assertEqual((self.resultados / "aquecimento.log").read_bytes(), b"parcial\n")
        self.assertEqual((self.resultados / "aquecimento.json").read_bytes(), b'{"parcial":')
        self.assertFalse((self.resultados / "medicao-estado.json").exists())

    def test_interrupcao_recolhe_memtier_e_registra_codigo(self):
        self.liberar_fases()
        processo = Mock()
        processo.poll.return_value = None
        processo.wait.side_effect = [cliente.FalhaCliente("SIGTERM", 143), -9]
        with (
            patch.object(cliente.subprocess, "run", side_effect=self.sondagens()),
            patch.object(cliente.subprocess, "Popen", return_value=processo),
            patch.object(cliente.sys, "stderr"),
        ):
            self.assertEqual(cliente.executar_cliente(1, "redis-1", self.dados, self.resultados), 143)
        processo.kill.assert_called_once()
        estado = self.ler("aquecimento-estado.json", self.sinais)
        self.assertEqual(estado["codigo"], 143)
        self.assertEqual(estado["erro"], "SIGTERM")


if __name__ == "__main__":
    unittest.main()
