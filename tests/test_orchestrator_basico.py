"""Testes sem Docker real: python3 -B -m unittest discover -s tests -v."""
import csv
import io
import json
import signal
import tempfile
import unittest
from contextlib import redirect_stdout
from itertools import count
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch
from uuid import UUID

from scripts import orchestrator as o


def saida_sysbench(worker=1, *, ausente=None, duplicado=None, threads_erradas=None):
    """Gera EPS distintos por segundo e por worker para conferir a soma."""
    linhas = [
        f"T_START 1000.{worker:03d}",
        "CPU speed:",
        "    events per second: 999.00",
        "    total time: 72.0000s",
        "    total number of events: 71928",
    ]
    for segundo in range(1, 73):
        if segundo == ausente:
            continue
        threads = 2 if segundo == threads_erradas else 1
        linha = f"[ {segundo}s ] thds: {threads} eps: {100 * worker + segundo}.00 lat (ms,95%): 0.56"
        linhas.append(linha)
        if segundo == duplicado:
            linhas.append(linha)
    return "\n".join(linhas) + "\n"


def ler_csv(caminho):
    with caminho.open(newline="", encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


def capturar_janela_simulada(coletor, _pasta, nome, duracao):
    coletor.registrar(f"{nome}_inicio")
    coletor.registrar(f"{nome}_fim")
    return {
        "duracao_nominal_s": duracao,
        "resumo": {},
        "suficiencia": {"estado": True, "amostras": 60},
    }


class TesteLeitor(unittest.TestCase):
    def test_janela_fixa_e_resumo_global(self):
        dados = o.extrair_resultados(saida_sysbench())
        self.assertTrue(dados["janela_valida"])
        self.assertEqual(dados["relatorios_janela"], 60)
        self.assertEqual(dados["quantidade_relatorios"], 72)
        self.assertEqual(dados["eps_por_segundo"], {t: 100 + t for t in range(11, 71)})
        self.assertEqual(dados["eps_medio_janela"], 140.5)
        self.assertEqual(dados["eventos_por_segundo_diagnostico"], 999.0)
        self.assertEqual(dados["total_eventos"], 71928)
        self.assertEqual(dados["tempo_sysbench_s"], 72.0)
        self.assertEqual(dados["t_inicio_vm_epoch"], 1000.001)

    def test_indice_ausente(self):
        dados = o.extrair_resultados(saida_sysbench(ausente=11))
        self.assertEqual(dados["intervalos_ausentes"], "11")
        self.assertEqual(dados["relatorios_janela"], 59)
        self.verificar_janela_invalida(dados)

    def test_indice_duplicado(self):
        dados = o.extrair_resultados(saida_sysbench(duplicado=70))
        self.assertEqual(dados["intervalos_duplicados"], "70")
        self.assertEqual(dados["relatorios_janela"], 60)
        self.verificar_janela_invalida(dados)

    def test_threads_incorretas(self):
        dados = o.extrair_resultados(saida_sysbench(threads_erradas=35))
        self.assertEqual(dados["threads_incorretas"], [35])
        self.verificar_janela_invalida(dados)

    def test_saida_sem_relatorios(self):
        dados = o.extrair_resultados("erro do sysbench")
        self.assertIsNone(dados["eventos_por_segundo_diagnostico"])
        self.assertEqual(dados["quantidade_relatorios"], 0)
        self.verificar_janela_invalida(dados)

    def verificar_janela_invalida(self, dados):
        self.assertFalse(dados["janela_valida"])
        self.assertEqual(dados["eps_por_segundo"], {})
        self.assertIsNone(dados["eps_medio_janela"])

    def test_cronograma_repete_semente_e_cada_bloco_contem_todos_os_niveis(self):
        primeiro = o.gerar_cronograma([1, 2, 4], 5, 8675309)
        segundo = o.gerar_cronograma([1, 2, 4], 5, 8675309)

        self.assertEqual(primeiro, segundo)
        self.assertEqual(primeiro["semente"], 8675309)
        for bloco in primeiro["blocos"]:
            self.assertCountEqual(bloco["ordem_niveis"], [1, 2, 4])

    def test_validacao_campanha_rejeita_niveis_e_repeticoes_invalidos(self):
        casos = (
            ([], 1, 1, "piloto"),
            ([3], 1, 1, "piloto"),
            ([1, 1], 1, 1, "piloto"),
            ([1], 0, 1, "piloto"),
            ([1], 31, 1, "piloto"),
            ([1], 1, -1, "piloto"),
        )
        for args in casos:
            with self.subTest(args=args), self.assertRaises(ValueError):
                o.validar_parametros_campanha(*args)

    def test_validacao_preserva_duracao_e_aquecimento_sysbench(self):
        for campo, valor in (
            ("DURACAO", 71),
            ("AQUECIMENTO", 9),
            ("FIM_JANELA", 69),
        ):
            with self.subTest(campo=campo), patch.object(o, campo, valor):
                with self.assertRaisesRegex(ValueError, "duração 72 s"):
                    o.validar_parametros_campanha([1], 1, 1, "piloto")


class TesteComandoDocker(unittest.TestCase):
    @patch.object(o.subprocess, "run")
    def test_executa_com_argumentos_e_captura_saida(self, simulado):
        simulado.return_value = CompletedProcess(["docker", "ps"], 0, "ok\n", "")
        self.assertEqual(o.executar_docker("ps", limite=20).stdout, "ok\n")
        simulado.assert_called_once_with(
            ["docker", "ps"], capture_output=True, text=True, timeout=20
        )

    @patch.object(o.subprocess, "run")
    def test_falha_com_e_sem_verificacao(self, simulado):
        simulado.return_value = CompletedProcess(["docker", "info"], 1, "", "daemon indisponivel")
        with self.assertRaisesRegex(RuntimeError, "daemon indisponivel"):
            o.executar_docker("info")
        self.assertEqual(o.executar_docker("info", verificar=False).returncode, 1)


class TesteSessao(unittest.TestCase):
    ROTULO = "dvmm.rodada=12345678"
    FILTRO = f"label={ROTULO}"
    GUARDA = "dvmm_basico_guarda_12345678"
    VOLUME = "dvmm_basico_sync_12345678"
    CRIAR_VOLUME = ("volume", "create", "--label", ROTULO, VOLUME)
    INSPECIONAR_VOLUME = ("volume", "inspect", VOLUME)
    PRONTIDAO = ("exec", GUARDA, "sh", "-c", "ls /sync/ready 2>/dev/null | wc -l")
    LISTAR_PARA_LIMPEZA = ("ps", "-a", "--format", "{{.ID}} {{.Names}}", "--filter", FILTRO)

    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.raiz = Path(pasta)
        self.n = 1
        self.comandos = []
        self.respostas = {}
        self.logs = {}
        self.sondagens = 0

        # Substitui o subprocesso. O tratamento de returncode em executar_docker continua real.
        self.enterContext(patch.object(o.subprocess, "run", side_effect=self.docker_simulado))
        self.preflight = self.enterContext(patch.object(o, "conferir_ambiente", return_value={}))
        self.enterContext(patch.object(o, "configuracao_host", return_value={}))
        self.enterContext(patch.object(
            o, "capturar_janela", side_effect=capturar_janela_simulada,
        ))
        self.enterContext(patch.object(
            o, "avaliar_suficiencia",
            return_value={"estado": True, "motivos": [], "amostras": 60},
        ))
        self.enterContext(patch.object(
            o, "avaliar_gate_sessao",
            return_value={"estado": "nao_calibrado", "motivos": ["limiares não calibrados"]},
        ))
        self.enterContext(patch.object(o, "capturar_processos", return_value={}))
        self.enterContext(patch.object(
            o, "identidade_codigo",
            return_value={
                "commit": "abc", "worktree_limpo": True,
                "arquivos_sha256": {"scripts/orchestrator.py": "hash"},
            },
        ))
        self.coletor_sessao = Mock()
        self.coletor = Mock()
        self.enterContext(patch.object(
            o, "ColetorHost", side_effect=[self.coletor_sessao, self.coletor]
        ))
        self.coletor_sessao.parar.return_value = 0
        self.coletor.parar.return_value = 0
        self.enterContext(patch.object(o, "RAIZ", self.raiz))
        ids = (UUID(int=i << 80) for i in count(0x123456780000))
        self.enterContext(patch.object(o, "uuid4", side_effect=ids))
        self.enterContext(patch.object(o.time, "sleep"))
        self.terminal = self.enterContext(redirect_stdout(io.StringIO()))

    def docker_simulado(self, comando, **kwargs):
        self.assertEqual(comando[0], "docker")
        args = tuple(comando[1:])
        self.comandos.append(args)
        if args in self.respostas:
            resposta = self.respostas[args]
            if isinstance(resposta, BaseException):
                raise resposta
            codigo, stdout, stderr = resposta
            return CompletedProcess(comando, codigo, stdout, stderr)

        stdout = ""
        if args == self.CRIAR_VOLUME:
            stdout = self.VOLUME + "\n"
        elif args[:2] == ("run", "-d"):
            if "--entrypoint" in args and args[args.index("--entrypoint") + 1] == "flock":
                stdout = "guarda\n"
            else:
                cid = args[args.index("-e") + 1]
                stdout = cid.removeprefix("CID=") + "\n"
        elif args == self.PRONTIDAO:
            self.sondagens += 1
            # A primeira leitura ainda encontra um worker por chegar.
            stdout = f"{self.n - 1 if self.sondagens == 1 else self.n}\n"
        elif args[:1] == ("wait",):
            stdout = "0\n"
        elif args[:1] == ("logs",):
            worker = int(args[1][1:])
            stdout = self.logs.get(worker, saida_sysbench(worker))
        elif args == self.INSPECIONAR_VOLUME:
            return CompletedProcess(
                comando, 1, "[]\n", f"Error response from daemon: get {self.VOLUME}: no such volume\n"
            )
        elif args not in (
            ("exec", self.GUARDA, "test", "-e", "/sync/locked"),
            ("ps", "-a", "-q", "--filter", self.FILTRO, "--filter", "status=exited"),
            ("kill", self.GUARDA),
            self.LISTAR_PARA_LIMPEZA,
            ("ps", "-aq", "--filter", self.FILTRO),
            ("volume", "rm", self.VOLUME),
        ) and args[:2] != ("rm", "-f"):
            self.fail(f"Comando Docker sem resposta simulada: {args!r}")
        return CompletedProcess(comando, 0, stdout, "")

    def executar_sessao(self, n=1):
        self.n = n
        with patch.multiple(o, DURACAO=72, THREADS=1,
                            AQUECIMENTO=10, FIM_JANELA=70):
            codigo = o.principal([
                "--niveis", str(n), "--repeticoes", "1", "--semente", "123",
            ])
        sessoes = list((self.raiz / "dados" / "piloto" / "testes_basicos").iterdir())
        self.assertEqual(len(sessoes), 1)
        self.sessao = sessoes[0]
        self.rodada = self.sessao / f"bloco01_pos01_N{n}"
        return codigo

    def verificar_limpeza(self, workers=(), recuperado=None):
        remocoes = []
        if workers:
            remocoes.append(("rm", "-f", *workers))
        if recuperado:
            remocoes.append(("rm", "-f", recuperado))
        remocoes.extend([("rm", "-f", self.GUARDA), ("volume", "rm", self.VOLUME)])
        self.assertEqual(
            [cmd for cmd in self.comandos if cmd[0] == "rm" or cmd[:2] == ("volume", "rm")],
            remocoes,
        )
        self.assertEqual(self.comandos[-2:], [
            ("ps", "-aq", "--filter", self.FILTRO), self.INSPECIONAR_VOLUME,
        ])
        self.assertIn(self.LISTAR_PARA_LIMPEZA, self.comandos)

    def verificar_agregado(self, n, base, media):
        self.assertEqual(self.executar_sessao(n), 0)
        configuracao = json.loads((self.sessao / "configuracao_usada.json").read_text())
        self.assertEqual(configuracao["categoria"], "piloto")
        self.assertEqual(configuracao["codigo"]["commit"], "abc")
        self.assertEqual(configuracao["semente"], 123)
        self.assertEqual(
            configuracao["calibracao_baseline"]["estado"], "nao_calibrado"
        )
        self.assertTrue(
            len(configuracao["calibracao_baseline"]["sha256"]) == 64
        )
        self.assertIn("scripts/orchestrator.py", configuracao["codigo"]["arquivos_sha256"])
        cronograma = json.loads((self.sessao / "cronograma.json").read_text())
        self.assertEqual(cronograma["semente"], 123)
        self.assertEqual(cronograma["blocos"][0]["ordem_niveis"], [n])
        baseline_sessao = json.loads((self.sessao / "baseline_sessao.json").read_text())
        self.assertEqual(baseline_sessao["duracao_nominal_s"], 60)
        self.assertEqual(baseline_sessao["gate"]["estado"], "nao_calibrado")
        self.assertEqual(
            baseline_sessao["resource_saver"]["origem"], "declaracao_operador"
        )
        baseline_rodada = json.loads((self.rodada / "baseline_host.json").read_text())
        self.assertIsNotNone(baseline_rodada["baseline_rodada"])
        self.assertIsNotNone(baseline_rodada["recuperacao"])
        self.assertIs(baseline_rodada["suficiencia_amostral_host"]["estado"], True)
        resultados = ler_csv(self.sessao / "resultados.csv")
        self.assertEqual(len(resultados), n)
        for indice, registro in enumerate(resultados, 1):
            self.assertEqual(registro["status"], "ok_tecnico")
            self.assertEqual(registro["codigo_saida"], "0")
            self.assertEqual(registro["relatorios_janela"], "60")
            self.assertEqual(
                (self.rodada / f"container_{indice:03d}.log").read_text(), saida_sysbench(indice)
            )
        linhas = ler_csv(self.rodada / "throughput_janela.csv")
        self.assertEqual([int(linha["segundo"]) for linha in linhas], list(range(11, 71)))
        self.assertEqual([float(linha["eps_agregado"]) for linha in linhas],
                         [base + n * t for t in range(11, 71)])
        self.assertEqual({linha["containers_validos"] for linha in linhas}, {str(n)})
        resumo = json.loads((self.rodada / "sincronizacao.json").read_text())
        self.assertEqual(resumo["status"], "ok_tecnico")
        self.assertEqual(resumo["janela"], [11, 70])
        self.assertEqual(resumo["eps_agregado_medio_diagnostico"], media)
        self.assertEqual(resumo["diferenca_primeiro_ultimo_inicio_ms"], n - 1)
        self.verificar_limpeza(tuple(f"c{i:03d}" for i in range(1, n + 1)))

    def test_categoria_oficial_bloqueia_antes_do_preflight_sem_calibracao(self):
        codigo = o.principal([
            "--categoria", "oficial", "--sessao-id", "sessao-1",
            "--sequencia", "AB", "--posicao-sessao", "1",
            "--origem-sorteio", "sequência sorteada e registrada antes da coleta",
            "--semente", "123",
        ])

        self.assertEqual(codigo, 1)
        self.preflight.assert_not_called()
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        configuracao = json.loads((sessao / "configuracao_usada.json").read_text())
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(configuracao["categoria"], "oficial")
        self.assertEqual(configuracao["sessao"]["sessao_id"], "sessao-1")
        self.assertEqual(configuracao["sessao"]["sequencia"], "AB")
        self.assertEqual(configuracao["sessao"]["posicao_sessao"], 1)
        self.assertEqual(configuracao["gate_baseline_sessao"]["estado"], "nao_calibrado")
        self.assertEqual(resultado["status"], "bloqueado_por_gate_baseline")

    def test_oficial_exige_semente_antes_de_criar_dados(self):
        codigo = o.principal([
            "--categoria", "oficial", "--sessao-id", "sessao-1",
            "--sequencia", "AB", "--posicao-sessao", "1",
            "--origem-sorteio", "sequência registrada",
        ])

        self.assertEqual(codigo, 1)
        self.assertFalse((self.raiz / "dados").exists())

    def test_oficial_recusa_arvore_suja_antes_do_coletor_e_preflight(self):
        codigo_sujo = {
            "commit": "abc", "worktree_limpo": False,
            "worktree_status_porcelain": [" M scripts/orchestrator.py"],
            "arquivos_sha256": {},
        }
        with patch.object(o, "identidade_codigo", return_value=codigo_sujo):
            codigo = o.principal([
                "--categoria", "oficial", "--sessao-id", "sessao-1",
                "--sequencia", "AB", "--posicao-sessao", "1",
                "--origem-sorteio", "sorteio documentado",
                "--semente", "123",
            ])

        self.assertEqual(codigo, 1)
        self.preflight.assert_not_called()
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        configuracao = json.loads((sessao / "configuracao_usada.json").read_text())
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertFalse(configuracao["codigo"]["worktree_limpo"])
        self.assertEqual(configuracao["sessao"]["sessao_id"], "sessao-1")
        self.assertEqual(resultado["status"], "bloqueado_worktree_sujo")

    def test_ctrl_c_no_baseline_de_sessao_registra_e_para_coletor(self):
        with patch.object(o, "capturar_janela", side_effect=KeyboardInterrupt):
            self.assertEqual(o.principal(), 130)

        sessao, = (self.raiz / "dados" / "piloto" / "testes_basicos").iterdir()
        self.assertIn("Ctrl+C", (sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "interrompida")
        self.coletor_sessao.parar.assert_called_once_with()
        self.preflight.assert_not_called()

    def test_falha_na_recuperacao_sysbench_oficial_fica_gravada_e_invalida(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        janela_valida = {
            "duracao_nominal_s": 20,
            "resumo": {},
            "suficiencia": {"estado": True, "motivos": [], "amostras": 20},
        }
        with patch.object(
            o, "capturar_janela",
            side_effect=[janela_valida, RuntimeError("recuperação simulada falhou")],
        ):
            resultado = o.testar_rodada(1, 1, pasta_sessao, Mock(), "oficial")

        rodada = pasta_sessao / "bloco01_pos01_N1"
        baseline = json.loads((rodada / "baseline_host.json").read_text())
        estado = json.loads((rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertEqual(resultado["falhas_instrumentacao"], 1)
        self.assertEqual(baseline["recuperacao"]["estado"], "falha_instrumentacao")
        self.assertIn("recuperação simulada falhou", baseline["recuperacao"]["erro"])
        self.assertFalse(estado["valida"])
        self.assertEqual(estado["status"], "falha_instrumentacao")

    def test_ctrl_c_na_recuperacao_sysbench_grava_resultado_antes_de_propagar(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        janela_valida = {
            "duracao_nominal_s": 20,
            "resumo": {},
            "suficiencia": {"estado": True, "motivos": [], "amostras": 20},
        }
        with patch.object(
            o, "capturar_janela", side_effect=[janela_valida, KeyboardInterrupt()],
        ):
            with self.assertRaises(KeyboardInterrupt):
                o.testar_rodada(1, 1, pasta_sessao, Mock(), "piloto")

        rodada = pasta_sessao / "bloco01_pos01_N1"
        resultado = json.loads((rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["interrupcao"], "Ctrl+C")
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertTrue(any(
            falha["etapa"] == "recuperacao" and falha["estado"] == "interrompida"
            for falha in resultado["falhas_instrumentacao"]
        ))
        self.coletor_sessao.parar.assert_called_once_with()

    def test_baseline_insuficiente_bloqueia_rodada_oficial_sem_criar_docker(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        insuficiente = {
            "duracao_nominal_s": 20,
            "resumo": {},
            "suficiencia": {"estado": False, "motivos": ["cadência insuficiente"], "amostras": 10},
        }
        with patch.object(o, "capturar_janela", return_value=insuficiente):
            resultado = o.testar_rodada(1, 1, pasta_sessao, Mock(), "oficial")

        rodada = pasta_sessao / "bloco01_pos01_N1"
        dados = json.loads((rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertFalse(dados["valida"])
        self.assertTrue(any(
            falha["etapa"] == "baseline_rodada"
            for falha in dados["falhas_instrumentacao"]
        ))
        self.assertFalse(any(
            comando[:2] == ("volume", "create")
            or comando[:2] == ("run", "-d")
            for comando in self.comandos
        ))

    def test_agregado_n1(self):
        self.verificar_agregado(1, 100, 140.5)

    def test_agregado_n2(self):
        self.verificar_agregado(2, 300, 381.0)

    def test_agregado_n4_e_ordem_da_barreira(self):
        self.verificar_agregado(4, 1000, 1162.0)
        comandos = self.comandos
        self.assertEqual(comandos[0], self.CRIAR_VOLUME)
        guarda = comandos[1]
        self.assertIn(self.GUARDA, guarda)
        self.assertIn(self.ROTULO, guarda)
        self.assertIn(f"{self.VOLUME}:/sync", guarda)
        self.assertEqual(guarda[-8:], (
            "flock", o.IMAGEM, "-F", "-x", "/sync/lock", "sh", "-c",
            "touch /sync/locked; exec sleep 86400",
        ))
        self.assertEqual(comandos[2], ("exec", self.GUARDA, "test", "-e", "/sync/locked"))
        for i, worker in enumerate(comandos[3:7], 1):
            self.assertEqual(worker[:2], ("run", "-d"))
            self.assertIn(f"CID=c{i:03d}", worker)
            self.assertIn(self.ROTULO, worker)
            self.assertIn(f"{self.VOLUME}:/sync", worker)
            script = worker[-1]
            etapas = ["/sync/ready/$CID", "flock -s /sync/lock", "echo T_START", "exec sysbench"]
            posicoes = [script.index(etapa) for etapa in etapas]
            self.assertEqual(posicoes, sorted(posicoes))
            self.assertIn("--time=72 --events=0 --report-interval=1", script)
        encerrados = ("ps", "-a", "-q", "--filter", self.FILTRO, "--filter", "status=exited")
        self.assertEqual(comandos[7:13], [
            encerrados, self.PRONTIDAO, encerrados, self.PRONTIDAO,
            ("kill", self.GUARDA), ("wait", "c001"),
        ])
        self.assertEqual([chamada.args[0] for chamada in self.coletor.registrar.call_args_list], [
            "baseline_rodada_inicio", "baseline_rodada_fim", "inicio_criacao_recursos",
            "janela_carga_inicio", "inicio_liberacao_barreira",
            "fim_comando_liberacao_barreira", *["worker_encerramento_observado"] * 4,
            "janela_carga_fim", "recuperacao_inicio", "recuperacao_fim",
        ])
        self.coletor.iniciar.assert_called_once_with()
        self.coletor.parar.assert_called_once_with()

    def verificar_rodada_incompleta(self, codigo_worker, diagnostico):
        self.assertEqual(self.executar_sessao(2), 1)
        primeiro, segundo = ler_csv(self.sessao / "resultados.csv")
        self.assertEqual(primeiro["status"], "ok_tecnico")
        self.assertEqual(segundo["status"], "incompleto")
        self.assertEqual(segundo["codigo_saida"], codigo_worker)
        self.assertIn(diagnostico, (self.rodada / "erro_002.txt").read_text())
        resumo = json.loads((self.rodada / "sincronizacao.json").read_text())
        self.assertEqual(resumo["status"], "incompleto")
        self.assertIsNone(resumo["eps_agregado_medio_diagnostico"])
        janela = ler_csv(self.rodada / "throughput_janela.csv")
        self.assertEqual(len(janela), 60)
        self.assertEqual({linha["eps_agregado"] for linha in janela}, {""})
        self.assertEqual({linha["containers_validos"] for linha in janela}, {"1"})
        self.verificar_limpeza(("c001", "c002"))

    def test_worker_com_codigo_nao_zero(self):
        self.respostas["wait", "c002"] = (0, "2\n", "")
        self.verificar_rodada_incompleta("2", "codigo=2")
        self.assertEqual((self.rodada / "container_002.log").read_text(), saida_sysbench(2))

    def test_falha_na_coleta_de_log(self):
        self.respostas["logs", "c002"] = (1, "", "log indisponivel")
        self.verificar_rodada_incompleta("0", "docker logs: log indisponivel")
        self.assertEqual((self.rodada / "container_002.log").read_text(), "log indisponivel")

    def test_janela_incompleta_impede_soma(self):
        self.logs[2] = saida_sysbench(2, ausente=11)
        self.verificar_rodada_incompleta("0", "ausentes=11")

    def test_interrupcao_registra_sessao_e_limpa_rodada(self):
        self.respostas["wait", "c001"] = KeyboardInterrupt()
        self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("Ctrl+C", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("Ctrl+C", (self.rodada / "estado_rodada.txt").read_text())
        self.assertEqual((self.rodada / "parcial_001.log").read_text(), saida_sysbench())
        self.assertLess(self.comandos.index(("logs", "c001")),
                        self.comandos.index(("rm", "-f", "c001")))
        self.verificar_limpeza(("c001",))
        self.coletor.parar.assert_called_once_with()

    def test_ctrl_c_preservado_quando_coletor_e_consulta_docker_falham(self):
        self.respostas["wait", "c001"] = KeyboardInterrupt()
        self.coletor.parar.side_effect = OSError("falha no pipe do coletor")
        self.respostas[self.INSPECIONAR_VOLUME] = (1, "", "daemon indisponível")
        self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("Ctrl+C", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("daemon indisponível", (self.rodada / "limpeza_pendente.txt").read_text())
        self.assertIn("falha no pipe do coletor", self.terminal.getvalue())
        self.verificar_limpeza(("c001",))

    def test_ctrl_c_durante_parada_do_coletor_preservado_quando_limpeza_lanca_erro(self):
        self.coletor.parar.side_effect = KeyboardInterrupt()
        with patch.object(o, "limpar_rodada", side_effect=OSError("falha ao gravar limpeza")) as limpar:
            self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("Ctrl+C", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("falha ao gravar limpeza", self.terminal.getvalue())
        limpar.assert_called_once()

    def test_ctrl_c_preservado_se_registros_da_limpeza_e_sessao_falham(self):
        self.respostas["wait", "c001"] = KeyboardInterrupt()
        self.respostas[self.INSPECIONAR_VOLUME] = (1, "", "daemon indisponível")
        escrever = Path.write_text

        def simular_falha_ao_gravar(caminho, *args, **kwargs):
            if caminho.name in {"limpeza_pendente.txt", "SESSAO_INTERROMPIDA.txt"}:
                raise OSError(f"falha ao gravar {caminho.name}")
            return escrever(caminho, *args, **kwargs)

        with patch.object(Path, "write_text", simular_falha_ao_gravar):
            self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("falha ao gravar limpeza_pendente.txt", self.terminal.getvalue())
        self.assertIn("falha ao gravar SESSAO_INTERROMPIDA.txt", self.terminal.getvalue())
        self.verificar_limpeza(("c001",))

    def test_sigterm_registra_interrupcao_e_limpa_rodada(self):
        simular = self.docker_simulado

        def sinal_durante_espera(comando, **kwargs):
            if comando == ["docker", "wait", "c001"]:
                signal.raise_signal(signal.SIGTERM)
            return simular(comando, **kwargs)

        with patch.object(o.subprocess, "run", side_effect=sinal_durante_espera):
            self.assertEqual(self.executar_sessao(), 143)
        self.assertIn("SIGTERM", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("SIGTERM", (self.rodada / "estado_rodada.txt").read_text())
        self.coletor.parar.assert_called_once_with()
        self.verificar_limpeza(("c001",))

    def test_falha_do_coletor_preserva_saida_sysbench(self):
        self.coletor.parar.return_value = 1
        self.assertEqual(self.executar_sessao(), 1)
        self.assertTrue((self.rodada / "falha_coletor.txt").is_file())
        self.assertEqual(ler_csv(self.sessao / "resultados.csv")[0]["status"], "ok_tecnico")
        self.assertEqual((self.rodada / "container_001.log").read_text(), saida_sysbench())
        self.verificar_limpeza(("c001",))

    def test_falha_ao_criar_volume(self):
        self.respostas[self.CRIAR_VOLUME] = (1, "", "falha ao criar volume")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertIn("falha ao criar volume", (self.rodada / "estado_rodada.txt").read_text())
        self.assertFalse(any(cmd[0] == "run" for cmd in self.comandos))
        self.verificar_limpeza()

    def test_worker_encerra_antes_da_liberacao(self):
        consulta = ("ps", "-a", "-q", "--filter", self.FILTRO, "--filter", "status=exited")
        self.respostas[consulta] = (0, "c001\n", "")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertNotIn(self.PRONTIDAO, self.comandos)
        self.assertNotIn(("kill", self.GUARDA), self.comandos)
        self.assertIn("encerrou antes da liberacao", (self.rodada / "estado_rodada.txt").read_text())
        self.assertEqual((self.rodada / "parcial_001.log").read_text(), saida_sysbench())
        self.verificar_limpeza(("c001",))

    def test_falha_ao_criar_worker_recupera_id_pelo_rotulo(self):
        # Simula um worker criado pelo daemon sem ID devolvido ao orquestrador.
        simular = self.docker_simulado

        def falhar_segundo_worker(comando, **kwargs):
            if comando[1:3] == ["run", "-d"] and "CID=c002" in comando:
                self.respostas[tuple(comando[1:])] = (1, "", "falha ao criar worker")
            return simular(comando, **kwargs)

        self.respostas[self.LISTAR_PARA_LIMPEZA] = (0, f"c002 worker-2\ng00 {self.GUARDA}\n", "")
        with patch.object(o.subprocess, "run", side_effect=falhar_segundo_worker):
            self.assertEqual(self.executar_sessao(2), 1)
        self.assertIn("falha ao criar worker", (self.rodada / "estado_rodada.txt").read_text())
        self.assertEqual((self.rodada / "parcial_001.log").read_text(), saida_sysbench())
        self.assertNotIn(("kill", self.GUARDA), self.comandos)
        self.verificar_limpeza(("c001",), recuperado="c002")

    def test_volume_remanescente_gera_diagnostico(self):
        self.respostas["volume", "rm", self.VOLUME] = (1, "", "volume em uso")
        self.respostas[self.INSPECIONAR_VOLUME] = (0, '[{"Name": "%s"}]' % self.VOLUME, "")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertIn(self.VOLUME, (self.rodada / "limpeza_pendente.txt").read_text())
        self.verificar_limpeza(("c001",))

    def test_volume_ausente_confirmado_pelo_daemon(self):
        self.respostas["volume", "rm", self.VOLUME] = (1, "", "volume já removido")
        self.assertEqual(self.executar_sessao(), 0)
        self.assertFalse((self.rodada / "limpeza_pendente.txt").exists())
        self.verificar_limpeza(("c001",))

    def test_falha_do_inspect_nao_confirma_ausencia_do_volume(self):
        self.respostas[self.INSPECIONAR_VOLUME] = (1, "[]\n", "daemon indisponível")
        self.assertEqual(self.executar_sessao(), 1)
        diagnostico = (self.rodada / "limpeza_pendente.txt").read_text()
        self.assertIn(f"confirmar a ausência do volume {self.VOLUME}", diagnostico)
        self.assertIn("daemon indisponível", diagnostico)
        self.assertNotIn("ainda existe", diagnostico)
        self.verificar_limpeza(("c001",))

    def test_falha_de_preflight_registra_erro_sem_criar_recursos(self):
        self.preflight.side_effect = RuntimeError("backend divergente")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertEqual((self.sessao / "erro_preflight.txt").read_text(), "backend divergente")
        self.assertEqual(self.comandos, [])


if __name__ == "__main__":
    unittest.main()
