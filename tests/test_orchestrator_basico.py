"""Testes sem Docker real: execute python3 -m unittest discover -s tests -v."""
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import orchestrator as o


class TesteLeitor(unittest.TestCase):
    AMOSTRA = """[ 1s ] thds: 1 eps: 1830.65 lat (ms,95%): 0.56
[ 2s ] thds: 1 eps: 1861.37 lat (ms,95%): 0.55
CPU speed:
    events per second:  1857.04
General statistics:
    total time:                          15.0028s
    total number of events:              27864
"""

    def test_saida_real_de_15_segundos(self):
        dados = o.extrair_resultados(self.AMOSTRA)
        self.assertEqual(dados["eventos_por_segundo_diagnostico"], 1857.04)
        self.assertEqual(dados["total_eventos"], 27864)
        self.assertEqual(dados["tempo_sysbench_s"], 15.0028)
        self.assertEqual(dados["quantidade_relatorios"], 2)

    def test_saida_incompleta(self):
        dados = o.extrair_resultados("erro do sysbench")
        self.assertIsNone(dados["eventos_por_segundo_diagnostico"])
        self.assertEqual(dados["quantidade_relatorios"], 0)

    @patch.object(o.subprocess, "run")
    def test_comando_docker(self, simulado):
        simulado.return_value = CompletedProcess(["docker", "ps"], 0, "ok\n", "")
        resposta = o.executar_docker("ps")
        self.assertEqual(resposta.stdout.strip(), "ok")
        simulado.assert_called_once()
        self.assertEqual(simulado.call_args.args[0], ["docker", "ps"])

    @patch.object(o.subprocess, "run")
    def test_comando_docker_falha(self, simulado):
        simulado.return_value = CompletedProcess(["docker", "info"], 1, "", "daemon indisponivel")
        with self.assertRaisesRegex(RuntimeError, "daemon indisponivel"):
            o.executar_docker("info")

    def test_rodada_quatro_containers_e_limpeza(self):
        comandos = []
        total_criados = 0

        def docker_simulado(*args, **kwargs):
            nonlocal total_criados
            comandos.append(args)
            if args[0] == "run":
                total_criados += 1
                return CompletedProcess(args, 0, f"container{total_criados}\n", "")
            if args[0] == "wait":
                return CompletedProcess(args, 0, "0\n", "")
            if args[0] == "logs":
                return CompletedProcess(args, 0, self.AMOSTRA, "")
            if args[:2] == ("rm", "-f"):
                return CompletedProcess(args, 0, "", "")
            raise AssertionError(args)

        with tempfile.TemporaryDirectory() as d, patch.object(o, "executar_docker", side_effect=docker_simulado):
            destino = Path(d)
            arquivo = io.StringIO()
            escritor = csv.DictWriter(arquivo, fieldnames=o.COLUNAS)
            escritor.writeheader()
            o.testar_rodada(4, 1, destino, escritor)
            linhas = list(csv.DictReader(io.StringIO(arquivo.getvalue())))
            self.assertEqual(len(linhas), 4)
            self.assertTrue(all(linha["status"] == "ok_tecnico" for linha in linhas))
            self.assertEqual(len(list((destino / "N4_rep1").glob("container_*.log"))), 4)
        self.assertEqual(sum(args[0] == "run" for args in comandos), 4)
        self.assertEqual(sum(args[0] == "rm" for args in comandos), 4)

    def test_erro_de_container_nao_vira_sucesso(self):
        def docker_simulado(*args, **kwargs):
            if args[0] == "run":
                return CompletedProcess(args, 0, "id-teste\n", "")
            if args[0] == "wait":
                return CompletedProcess(args, 0, "2\n", "")
            if args[0] == "logs":
                return CompletedProcess(args, 0, self.AMOSTRA, "")
            if args[0] == "rm":
                return CompletedProcess(args, 0, "", "")
            raise AssertionError(args)

        with tempfile.TemporaryDirectory() as d, patch.object(o, "executar_docker", side_effect=docker_simulado):
            arquivo = io.StringIO()
            escritor = csv.DictWriter(arquivo, fieldnames=o.COLUNAS)
            escritor.writeheader()
            o.testar_rodada(1, 1, Path(d), escritor)
            linha = list(csv.DictReader(io.StringIO(arquivo.getvalue())))[0]
            self.assertEqual(linha["status"], "falha")
            self.assertEqual(linha["codigo_saida"], "2")
            self.assertTrue((Path(d) / "N1_rep1" / "erro_001.txt").exists())


if __name__ == "__main__":
    unittest.main()
