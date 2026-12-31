"""Kit de pilotos Windows, só com dados simulados (sem Docker, sem psutil)."""
import csv
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import patch

from scripts import baseline, host_monitor, orchestrator as o
from scripts.windows import backend_win, coletor_win, piloto_sysbench_win as p

MEMINFO = "MemTotal:        4000000 kB\nMemFree:  100 kB\nMemAvailable:    3000000 kB\n"


def log_sysbench(t_start=1700000000.0):
    linhas = [f"T_START {t_start:.6f}"]
    for s in range(1, 73):
        linhas.append(f"[ {s}s ] thds: 1 eps: 1000.00 lat (ms,95%): 1.10")
    linhas += ["    events per second:  1000.00", "    total number of events: 72000",
               "    total time:                          72.0010s"]
    return "\n".join(linhas) + "\n"


class DockerFalso:
    """Responde aos comandos docker que o piloto e o limpar_rodada usam."""

    def __init__(self, meminfo=MEMINFO, ao_soltar=None):
        self.meminfo = meminfo
        self.ao_soltar = ao_soltar
        self.chamadas = []
        self.containers = 0
        self.n_prontos = 0
        self.mortos = False

    def __call__(self, *args, limite=60, verificar=True):
        self.chamadas.append(args)
        ok = lambda saida="": CompletedProcess(["docker", *args], 0, saida, "")
        if args[0] == "version":
            return ok("29.0")
        if args[:2] == ("volume", "inspect"):
            return CompletedProcess(args, 1, "",
                                    f"Error response from daemon: get {args[2]}: no such volume")
        if args[0] == "run" and "--entrypoint" in args and args[args.index("--entrypoint") + 1] == "sh":
            if "-d" in args:
                self.containers += 1
                self.n_prontos += 1
                return ok(f"cid{self.containers:03d}")
            return ok("")  # conferência de ferramentas: nada falta
        if args[0] == "run":
            self.n_prontos = 0
            return ok("guarda")
        if args[0] == "exec" and "/proc/meminfo" in args:
            return ok(self.meminfo)
        if args[0] == "exec" and "sh" in args:
            return ok(str(self.n_prontos))
        if args[0] == "kill" and len(args) == 2 and args[1].startswith("dvmm_piloto_guarda"):
            if self.ao_soltar:
                self.ao_soltar()
            return ok()
        if args[0] == "kill":
            self.mortos = True
            return ok()
        if args[0] == "wait":
            return ok("0")
        if args[0] == "logs":
            return ok(log_sysbench())
        if args[:2] == ("image", "inspect"):
            return ok(p.IMAGEM_ID_LINUX + "\n")
        return ok("")


class ColetorFalso:
    def __init__(self, pasta, rodada):
        self.pasta, self.rodada = Path(pasta), rodada

    def iniciar(self):
        with (self.pasta / "eventos_host.csv").open("x", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(host_monitor.CAMPOS_EVENTO)

    def registrar(self, evento, worker="", detalhe="", timestamp=None):
        host_monitor.registrar_evento(self.pasta, self.rodada, evento, worker, detalhe, timestamp)

    def parar(self):
        return 0


def evidencias(kernel, dd_estado, versao="4.103.0", ubuntu="Stopped", ncpu=4):
    return {
        "docker_info": {"OperatingSystem": "Docker Desktop", "OSType": "linux", "NCPU": ncpu,
                        "KernelVersion": kernel, "MemTotal": 4 * 2**30},
        "docker_desktop_plataforma": f"Docker Desktop {versao} (123456)",
        "engine_versao": "29.9.3",
        "wsl": [{"nome": "Ubuntu", "estado": ubuntu, "versao": 2, "padrao": True},
                {"nome": "docker-desktop", "estado": dd_estado, "versao": 2, "padrao": False}],
    }


ENERGIA_OK = {"ok": True, "motivos": []}


class FOTOS_FALSAS:
    """Duas leituras de processos: vmmemWSL (backend) com 4 CPUs lógicas na janela."""

    def __init__(self):
        self.chamadas = 0

    def __call__(self):
        self.chamadas += 1
        k = self.chamadas
        return {"monotonic_ns": k * 60 * 10**9, "epoch_ns": 0, "duracao_leitura_ms": 1.0,
                "acesso_negado": 0,
                "processos": [{"pid": 1, "nome": "vmmemWSL", "criado": 1.0, "cpu_s": 240.0 * k}]}


def SEM_ESPERA(inicio, fim):
    return {"estado": "sem_espera", "valida": True, "motivo": "", "eventos": [],
            "intervalos_na_rodada": []}


WSL2 = evidencias("6.6.87.2-microsoft-standard-WSL2", "Running")
DVMM = evidencias("6.12.54-linuxkit", "Stopped")


class TestBackend(unittest.TestCase):
    def test_wsl_utf16_e_parse(self):
        bruto = ("  NAME              STATE           VERSION\r\n"
                 "* Ubuntu            Stopped         2\r\n"
                 "  docker-desktop    Running         2\r\n").encode("utf-16-le")
        lista = backend_win.parsear_wsl_lista(backend_win.decodificar(bruto))
        self.assertEqual(lista, [
            {"nome": "Ubuntu", "estado": "Stopped", "versao": 2, "padrao": True},
            {"nome": "docker-desktop", "estado": "Running", "versao": 2, "padrao": False}])

    def test_versao(self):
        self.assertEqual(backend_win.versao_docker_desktop("Docker Desktop 4.103.0 (210443)"),
                         (4, 103, 0))
        self.assertIsNone(backend_win.versao_docker_desktop("Docker Engine - Community"))

    def test_inferencia(self):
        self.assertEqual(backend_win.inferir_backend(WSL2), "W-WSL2")
        self.assertEqual(backend_win.inferir_backend(DVMM), "W-DVMM")
        self.assertIsNone(backend_win.inferir_backend(evidencias("6.6-microsoft", "Stopped")))

    def test_conferencia(self):
        self.assertTrue(backend_win.conferir_backend("W-WSL2", WSL2)["ok"])
        self.assertTrue(backend_win.conferir_backend("W-DVMM", DVMM)["ok"])
        errado = backend_win.conferir_backend("W-DVMM", WSL2)
        self.assertFalse(errado["ok"])
        self.assertIn("indicam W-WSL2", errado["motivos"][0])
        velho = backend_win.conferir_backend("W-WSL2", evidencias(
            "6.6-microsoft", "Running", versao="4.99.0", ubuntu="Running", ncpu=8))
        self.assertEqual(len(velho["motivos"]), 3)
        dubio = evidencias("6.6-microsoft", "Stopped")
        self.assertFalse(backend_win.conferir_backend("W-WSL2", dubio)["ok"])
        aceito = backend_win.conferir_backend("W-WSL2", dubio, aceitar_inconclusivo=True)
        self.assertTrue(aceito["ok"])
        self.assertTrue(aceito["avisos"])

    def test_coletar_evidencias_com_executor_falso(self):
        respostas = {
            "context": (0, "desktop-linux\n", ""),
            "info": (0, json.dumps(WSL2["docker_info"]), ""),
            "version": (0, json.dumps({"Server": {"Version": "29.9.3", "Platform": {
                "Name": "Docker Desktop 4.103.0 (1)"}}}), ""),
            "desktop": (0, "Docker Desktop 4.103.0\n", ""),
            "-l": (0, "NAME STATE VERSION\ndocker-desktop Running 2\n", ""),
        }

        def executor(comando, limite):
            return respostas[comando[1]]

        evid = backend_win.coletar_evidencias(executor, processos=lambda: [{"nome": "vmmemWSL"}])
        self.assertEqual(evid["docker_desktop_versao"], "4.103.0")
        self.assertEqual(backend_win.inferir_backend(evid), "W-WSL2")


LIMPO = lambda fotos: {"ok": True, "motivos": [], "duracao_s": 60, "limite_cpus_logicas": 0.5,
                       "cpu_externa_cpus_logicas": 0.1, "top": []}


SUFICIENTE = {"estado": True, "motivos": []}


def setUpModule():
    # ColetorFalso não grava host.csv: a suficiência real tem testes próprios.
    global _patch_suficiencia
    _patch_suficiencia = patch.object(p, "avaliar_suficiencia", lambda *a, **k: SUFICIENTE)
    _patch_suficiencia.start()


def tearDownModule():
    _patch_suficiencia.stop()


class TestMetricasColetor(unittest.TestCase):
    def leitura(self, tempos, disp=2 * 2**30):
        return {"cpus": [dict(zip(coletor_win.CAMPOS_TEMPO, t)) for t in tempos],
                "ram_total_bytes": 8 * 2**30, "ram_disponivel_bytes": disp,
                "pagefile_total_bytes": 2**30, "pagefile_usado_bytes": 2**28}

    def test_porcentagens(self):
        # Método aprovado: Δ(user+system)/Δt, não depende do idle.
        a = self.leitura([(10, 5, 85, 0, 0), (0, 0, 100, 0, 0)])
        b = self.leitura([(12, 6, 87, 1, 0), (0, 0, 104, 0, 0)])
        m = coletor_win.calcular_metricas_win(a, b, 4.0)
        self.assertAlmostEqual(m["cpu0_pct"], 75.0)
        self.assertAlmostEqual(m["cpu1_pct"], 0.0)
        self.assertAlmostEqual(m["cpu_total_pct"], 100 * 3 / (4 * 2))
        self.assertAlmostEqual(m["cpu_logicas_equivalentes"], 0.75)
        self.assertEqual(m["pswpin_delta_paginas"], "")  # W4: vazio, não zero
        self.assertEqual(m["ram_disponivel_kib"], 2 * 2**20)
        self.assertEqual(m["swap_usada_kib"], 2**18)
        self.assertEqual(m["deltas_invalidos"], "")
        self.assertIsNone(m["hv_cpu_logicas"])

    def test_recuo_nao_e_cortado_em_zero(self):
        # Corte em zero (967905c) inflava a CPU; agora o recuo entra com sinal.
        a = self.leitura([(10, 5, 85, 0, 0), (1, 1, 10, 0, 0)])
        b = self.leitura([(9.99, 5.5, 85.5, 0, 0), (2, 1, 11, 0, 0)])
        m = coletor_win.calcular_metricas_win(a, b, 1.0)
        self.assertEqual(m["deltas_invalidos"], "")
        self.assertEqual(m["cpus_delta_negativo"], "cpu0")      # só auditoria
        self.assertAlmostEqual(m["maior_regressao_cpu_s"], 0.01)
        self.assertAlmostEqual(m["cpu0_pct"], 49.0)
        self.assertAlmostEqual(m["cpu_total_pct"], 100 * 1.49 / 2)

    def test_recuo_se_compensa_na_janela(self):
        # O idle recua e o system sobe numa leitura; na seguinte se corrige.
        l0 = self.leitura([(0, 0, 0, 0, 0)])
        l1 = self.leitura([(0.2, 1.3, -0.5, 0, 0)])
        l2 = self.leitura([(0.4, 0.6, 1.0, 0, 0)])
        m1 = coletor_win.calcular_metricas_win(l0, l1, 1.0)
        m2 = coletor_win.calcular_metricas_win(l1, l2, 1.0)
        self.assertGreater(m1["cpu0_pct"], 100)
        self.assertLess(m2["cpu0_pct"], 0)
        self.assertAlmostEqual((m1["cpu0_pct"] + m2["cpu0_pct"]) / 2, 50.0)

    def test_suficiencia_nao_depende_do_idle(self):
        a = self.leitura([(10, 5, 85, 0, 0)])
        b = self.leitura([(10, 5, 80, 0, 0)])          # nenhum avanço, idle recua
        m = coletor_win.calcular_metricas_win(a, b, 1.0)
        self.assertEqual(m["deltas_invalidos"], "")
        self.assertAlmostEqual(m["cpu_total_pct"], 0.0)
        diag = coletor_win.diagnosticar_amostra(
            {**m, "intervalo_s": 1.0, "prazos_periodicos_pulados": 0}, 1.0)
        self.assertFalse(diag["amostra_com_valores_invalidos"])

    def test_intervalo_invalido(self):
        a = self.leitura([(10, 5, 85, 0, 0)])
        b = self.leitura([(11, 5, 85, 0, 0)])
        for dt in (None, 0.0):
            m = coletor_win.calcular_metricas_win(a, b, dt)
            self.assertIsNone(m["cpu_total_pct"])
            self.assertEqual(m["deltas_invalidos"], "intervalo")

    def test_hipervisor_em_paralelo(self):
        a = {**self.leitura([(1, 1, 1, 0, 0)]), "hv_total_run_time_pct_soma": 30.0}
        b = {**self.leitura([(2, 1, 1, 0, 0)]), "hv_total_run_time_pct_soma": 412.5}
        m = coletor_win.calcular_metricas_win(a, b, 1.0)
        self.assertAlmostEqual(m["hv_cpu_logicas"], 4.125)

    def test_primeira_amostra(self):
        m = coletor_win.calcular_metricas_win(None, self.leitura([(1, 1, 1, 0, 0)]))
        self.assertIsNone(m["cpu0_pct"])
        self.assertEqual(m["deltas_invalidos"], "")


class TestSuficienciaComContadoresWindows(unittest.TestCase):
    """O defeito de 30/12: CPU que volta o contador reprovava a suficiência."""

    def test_regressao_por_cpu_mantem_suficiencia(self):
        import threading
        from scripts.baseline import avaliar_suficiencia

        class LeitorQueVolta(coletor_win.LeitorSimulado):
            def __call__(self):
                leitura = super().__call__()
                if self.passo % 2 == 0:
                    leitura["cpus"][0]["user"] -= 0.03   # volta 5 ms em relação à anterior
                return leitura

        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            with (pasta / "eventos_host.csv").open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(coletor_win.CAMPOS_EVENTO)
            acordar, estado = threading.Event(), {}
            fio = threading.Thread(target=coletor_win.coletar, args=(
                pasta, "r", 0.1, LeitorQueVolta(cpus=4), acordar, estado))
            fio.start()
            time.sleep(0.25)
            coletor_win.registrar_evento(pasta, "r", "j_inicio")
            time.sleep(1.0)
            coletor_win.registrar_evento(pasta, "r", "j_fim")
            estado["motivo"] = "fim"
            acordar.set()
            fio.join(5)
            suf = avaliar_suficiencia(pasta, "j_inicio", "j_fim", duracao_s=1)
            self.assertIs(suf["estado"], True, suf)
            with (pasta / "host.csv").open(encoding="utf-8") as f:
                linhas = list(csv.DictReader(f))
            self.assertTrue(any(l["cpus_delta_negativo"] == "cpu0" for l in linhas))


class TestColetorProcessoReal(unittest.TestCase):
    def test_coletor_simulado_passa_pelo_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = coletor_win.ColetorWinSimulado(tmp, "teste")
            c.iniciar()
            try:
                time.sleep(0.2)
                c.registrar("janela_inicio")
                time.sleep(3.1)
                c.registrar("janela_fim")
            finally:
                codigo = c.parar()
            self.assertEqual(codigo, 0)
            estado = json.loads((Path(tmp) / "estado_coletor.json").read_text(encoding="utf-8"))
            self.assertTrue(estado["qualidade_dados"]["amostra_final_gravada"])
            suf = baseline.avaliar_suficiencia(tmp, "janela_inicio", "janela_fim", duracao_s=3)
            self.assertIs(suf["estado"], True, suf)
            # baseline.resumir_janela exige pswp* numéricos; o Windows os deixa vazios (W4).
            self.assertEqual(baseline.resumir_janela(tmp, "janela_inicio", "janela_fim")["estado"],
                             "nao_avaliavel")
            resumo = coletor_win.resumir_janela_win(tmp, "janela_inicio", "janela_fim")
            self.assertGreaterEqual(resumo.get("amostras_periodicas", 0), 2, resumo)
            self.assertAlmostEqual(resumo["cpu_pct"]["cpu0_pct"]["media"], 5.0, places=3)
            self.assertEqual(resumo["pagefile_usado_kib"]["variacao"], 0)

    def test_laco_responsavel_perdido(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            with (pasta / "eventos_host.csv").open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(host_monitor.CAMPOS_EVENTO)
            acordar, estado = threading.Event(), {}
            threading.Timer(0.3, lambda: (estado.update(motivo="perdido"), acordar.set())).start()
            codigo = coletor_win.coletar(pasta, "r", 0.1, coletor_win.LeitorSimulado(), acordar, estado)
            self.assertEqual(codigo, 1)
            self.assertEqual(json.loads((pasta / "estado_coletor.json").read_text())["motivo"],
                             "responsavel_encerrado")


class TestRodadaPiloto(unittest.TestCase):
    def rodar(self, docker, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(o, "executar_docker", docker), \
                patch.object(p, "DURACAO_BASELINE_RODADA_S", 0), \
                patch.object(p, "DURACAO_RECUPERACAO_S", 0), \
                patch.object(p, "PRE_RODADA_S", 0):
            r = p.rodada_piloto(4, 1, Path(tmp.name), fabrica_coletor=ColetorFalso,
                                ler_ram_host=kw.get("ram", lambda: 8000.0),
                                ram_host_parada_mib=1024, ram_vm_minima_pct=10)
        return r, Path(tmp.name) / "piloto_pos01_N4"

    def test_rodada_ok(self):
        docker = DockerFalso()
        r, pasta = self.rodar(docker)
        self.assertEqual(r["status"], "ok_tecnico", r)
        self.assertTrue(r["valida"])
        self.assertEqual(r["eps_agregado_medio_diagnostico"], 4000.0)
        self.assertTrue(r["limpeza_confirmada"])
        self.assertTrue((pasta / "throughput_janela.csv").exists())
        self.assertEqual(len(list(pasta.glob("container_*.log"))), 4)
        self.assertTrue(any(a[:2] == ("rm", "-f") for a in docker.chamadas))

    def test_freio_vm_antes_da_soltura(self):
        docker = DockerFalso(meminfo="MemTotal: 4000000 kB\nMemAvailable: 100000 kB\n")
        r, _ = self.rodar(docker)
        self.assertEqual(r["status"], "freio_memoria")
        self.assertFalse(any(a[0] == "kill" and a[1].startswith("dvmm_piloto_guarda")
                             for a in docker.chamadas), "não pode soltar a barreira")
        self.assertTrue(r["limpeza_confirmada"])

    def test_freio_ram_host_durante_carga(self):
        valores = iter([5000.0, 500.0])
        docker = DockerFalso()
        original_wait = docker.__call__

        def docker_lento(*args, **kw):
            if args[0] == "wait":
                time.sleep(0.05)
            return original_wait(*args, **kw)

        with patch.object(p, "INTERVALO_VIGIA_S", 0.01):
            r, _ = self.rodar(docker_lento, ram=lambda: next(valores, 500.0))
        self.assertEqual(r["status"], "freio_memoria", r)
        self.assertTrue(docker.mortos)

    def test_ctrl_c_limpa_e_propaga(self):
        docker = DockerFalso()
        base = docker.__call__

        def interrompe(*args, **kw):
            if args[0] == "wait":
                raise KeyboardInterrupt("sinal 2")
            return base(*args, **kw)

        with self.assertRaises(KeyboardInterrupt):
            self.rodar(interrompe)
        self.assertTrue(any(a[:2] == ("rm", "-f") for a in docker.chamadas))


class TestSessaoPiloto(unittest.TestCase):
    def args(self, destino, **kw):
        base = dict(backend="W-WSL2", niveis=[1, 4], destino=destino, ram_host_minima_mib=2048,
                    ram_host_parada_mib=1024, ram_vm_minima_pct=10,
                    aceitar_backend_inconclusivo=False, aceitar_imagem_diferente=False)
        base.update(kw)
        return SimpleNamespace(**base)

    def executar(self, args, **kw):
        with patch.object(o, "executar_docker", kw.pop("docker", DockerFalso())), \
                patch.object(p, "DURACAO_BASELINE_RODADA_S", 0), \
                patch.object(p, "DURACAO_RECUPERACAO_S", 0), \
                patch.object(p, "PRE_RODADA_S", 0), \
                patch.object(p.backend_win, "copiar_settings_store", lambda *a, **k: None), \
                patch.object(p, "manter_acordado", lambda ligar: None):
            return p.executar_piloto(args, coletar=kw.pop("coletar", lambda: WSL2),
                                     ler_ram_host=kw.pop("ram", lambda: 8000.0),
                                     fabrica_coletor=ColetorFalso,
                                     energia=kw.pop("energia", lambda: ENERGIA_OK),
                                     espera=kw.pop("espera", SEM_ESPERA),
                                     fotografar_processos=kw.pop("fotos", FOTOS_FALSAS()),
                                     limpeza=kw.pop("limpeza", LIMPO))

    def test_destino_dentro_de_resultados_e_recusado(self):
        with self.assertRaises(ValueError):
            p.validar_destino(p.RAIZ / "resultados" / "x")
        with self.assertRaises(ValueError):
            p.validar_destino(p.RAIZ / "dados")

    def test_sessao_completa(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.executar(self.args(Path(tmp))), 0)
            pasta = next(Path(tmp).glob("PILOTO_sysbench_W-WSL2_*"))
            self.assertTrue((pasta / "PILOTO_NAO_OFICIAL.txt").exists())
            sessao = json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))
            self.assertEqual([r["containers"] for r in sessao["rodadas"]], [1, 4])
            self.assertTrue(sessao["mesmo_backend_e_versao"])
            self.assertIsNone(sessao["parada"])
            self.assertIn("sessao_piloto.json", (pasta / "SHA256SUMS").read_text())

    def test_backend_errado_nao_roda(self):
        with tempfile.TemporaryDirectory() as tmp:
            docker = DockerFalso()
            codigo = self.executar(self.args(Path(tmp)), coletar=lambda: DVMM, docker=docker)
            self.assertEqual(codigo, 2)
            self.assertFalse(any(a[0] == "volume" for a in docker.chamadas))

    def test_freio_ram_antes_da_rodada(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.executar(self.args(Path(tmp)), ram=lambda: 1500.0)
            pasta = next(Path(tmp).glob("PILOTO_*"))
            sessao = json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))
            self.assertEqual(sessao["parada"]["motivo"], "freio_ram_host_antes")
            self.assertEqual(sessao["rodadas"], [])

    def test_niveis(self):
        self.assertEqual(p._niveis("64,1,16,4"), [1, 4, 16, 64])
        with self.assertRaises(Exception):
            p._niveis("3")
        self.assertEqual(p.analisar_argumentos(["--backend", "W-DVMM"]).niveis, [1, 4, 16, 64])


class TestEnergiaEEsperaSysbench(TestSessaoPiloto):
    def sessao(self, tmp):
        pasta = next(Path(tmp).glob("PILOTO_sysbench_*"))
        return pasta, json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))

    def test_notebook_sujo_nao_roda(self):
        sujo = lambda f: {"ok": False, "motivos": ["notebook não está limpo: CPU externa 2.1"],
                          "duracao_s": 60, "limite_cpus_logicas": 0.5,
                          "cpu_externa_cpus_logicas": 2.1, "top": []}
        with tempfile.TemporaryDirectory() as tmp:
            docker = DockerFalso()
            self.assertEqual(self.executar(self.args(Path(tmp)), docker=docker, limpeza=sujo), 2)
            self.assertFalse(any(a[0] == "volume" for a in docker.chamadas))
            _, s = self.sessao(tmp)
            self.assertIn("notebook não está limpo: CPU externa 2.1", s["parada"]["detalhes"])

    def test_energia_recusada_nao_roda(self):
        with tempfile.TemporaryDirectory() as tmp:
            docker = DockerFalso()
            energia = lambda: {"ok": False, "motivos": ["'desligar a tela' na tomada = 300 s"]}
            self.assertEqual(self.executar(self.args(Path(tmp)), docker=docker, energia=energia), 2)
            self.assertFalse(any(a[0] == "volume" for a in docker.chamadas))
            _, s = self.sessao(tmp)
            self.assertIn("'desligar a tela' na tomada = 300 s", s["parada"]["detalhes"])

    def test_espera_invalida_rodada_valida(self):
        eventos = [{"id": 506, "quando_utc": "2026-12-30T14:43:23+00:00"},
                   {"id": 507, "quando_utc": "2026-12-30T15:05:24+00:00"}]

        def espera(inicio, fim):
            return {"estado": "espera_durante_rodada", "valida": False,
                    "motivo": "Windows em espera durante a rodada", "eventos": eventos,
                    "intervalos_na_rodada": [{"tipo": "espera_moderna"}]}

        with tempfile.TemporaryDirectory() as tmp:
            self.executar(self.args(Path(tmp)), espera=espera)
            pasta, s = self.sessao(tmp)
            self.assertEqual(len(s["rodadas"]), 1)
            r = s["rodadas"][0]
            self.assertFalse(r["valida"])
            self.assertEqual(r["status"], "invalida_espera_windows")
            self.assertEqual(r["espera_windows"]["eventos"], eventos)
            salvo = json.loads((pasta / "piloto_pos01_N1" / "resultado_rodada.json").read_text())
            self.assertFalse(salvo["valida"])
            self.assertTrue((pasta / "piloto_pos01_N1" / "espera_windows.json").exists())

    def test_erro_na_consulta_nao_valida(self):
        def espera(inicio, fim):
            raise OSError("wevtutil não encontrado")

        with tempfile.TemporaryDirectory() as tmp:
            self.executar(self.args(Path(tmp)), espera=espera)
            _, s = self.sessao(tmp)
            self.assertEqual(s["rodadas"][0]["status"], "nao_validada_consulta_espera")
            self.assertFalse(s["rodadas"][0]["valida"])

    def test_cpu_por_processo_duas_leituras(self):
        fotos = FOTOS_FALSAS()
        with tempfile.TemporaryDirectory() as tmp:
            self.executar(self.args(Path(tmp)), fotos=fotos)
            pasta, s = self.sessao(tmp)
            self.assertEqual(fotos.chamadas, 2 * len(s["rodadas"]))  # só duas por rodada
            cpu = s["rodadas"][0]["cpu_processos"]
            self.assertEqual(cpu["top_por_nome"][0], {"nome": "vmmemWSL", "cpu_s": 240.0,
                                                      "cpus_logicas": 4.0})
            self.assertTrue((pasta / "piloto_pos01_N1" / "cpu_processos.json").exists())

    def test_motivo_falha_workload_detalhado(self):
        class DockerSemJanela(DockerFalso):
            def __call__(self, *args, **kw):
                if args[0] == "logs":
                    return CompletedProcess(args, 0, "\n".join(
                        log_sysbench().splitlines()[:40]), "")
                return super().__call__(*args, **kw)

        with tempfile.TemporaryDirectory() as tmp:
            self.executar(self.args(Path(tmp)), docker=DockerSemJanela())
            _, s = self.sessao(tmp)
            m = s["rodadas"][0]["motivo_falha_workload"]
            self.assertEqual(s["rodadas"][0]["status"], "falha_workload")
            self.assertIn("1 de 1 container", m["resumo"])
            self.assertEqual(m["containers"][0]["relatorios_janela"], 29)
            self.assertTrue(m["containers"][0]["intervalos_ausentes"].startswith("40"))


    def test_cpu_externa_acima_de_L_invalida(self):
        class FotosSujas(FOTOS_FALSAS):
            def __call__(self):
                f = super().__call__()
                f["processos"].append({"pid": 9, "nome": "msedgewebview2.exe", "criado": 1.0,
                                       "cpu_s": 60.0 * self.chamadas})   # 1 CPU lógica
                return f
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.executar(self.args(Path(tmp)), fotos=FotosSujas()), 3)
            _, s = self.sessao(tmp)
            r = s["rodadas"][0]
            self.assertEqual(r["status"], "invalida_interferencia_externa")
            self.assertIn("CPU externa 1.000 > 0.5", r["motivo_invalidade"])
            self.assertEqual(len(s["rodadas"]), 1)

    def test_amostragem_insuficiente_invalida(self):
        insuf = {"estado": False, "motivos": ["menos de 58 amostras periódicas"]}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(p, "avaliar_suficiencia", lambda *a, **k: insuf):
            self.assertEqual(self.executar(self.args(Path(tmp))), 3)
            _, s = self.sessao(tmp)
            r = s["rodadas"][0]
            self.assertEqual(r["status"], "invalida_amostragem_host")
            self.assertIn("menos de 58", r["motivo_invalidade"])


class TestCodigosSaidaSysbench(TestSessaoPiloto):
    def codigo(self, tmp, **kw):
        c = self.executar(self.args(Path(tmp)), **kw)
        s = json.loads(next(Path(tmp).glob("PILOTO_sysbench_*/sessao_piloto.json")).read_text())
        self.assertEqual(s["codigo_saida"], c)
        return c

    def test_completo_sai_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.codigo(tmp), 0)

    def test_rodada_invalida_sai_3(self):
        def espera(i, f):
            return {"estado": "espera_durante_rodada", "valida": False, "motivo": "x",
                    "eventos": [], "intervalos_na_rodada": []}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.codigo(tmp, espera=espera), 3)

    def test_freio_host_antes_do_n_sai_4(self):
        # 1500 MiB: abaixo do mínimo antes do N (2048), acima da parada do vigia (1024).
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.codigo(tmp, ram=lambda: 1500.0), 4)

    def test_versao_mudou_sai_5(self):
        estados = iter([WSL2])
        fim = {**WSL2, "docker_desktop_plataforma": "Docker Desktop 4.104.0 (999)"}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.codigo(tmp, coletar=lambda: next(estados, fim)), 5)


class TestCodigosSaidaUnidade(unittest.TestCase):
    def test_ordem(self):
        from scripts.windows import codigos_saida_win as cs
        base = {"niveis": [1, 4], "rodadas": [{"valida": True}, {"valida": True}],
                "parada": None, "mesmo_backend_e_versao": True}
        self.assertEqual(cs.codigo_saida(base), 0)
        self.assertEqual(cs.codigo_saida({**base, "rodadas": [{"valida": True}]}), 4)
        self.assertEqual(cs.codigo_saida({**base, "parada": {"motivo": "freio"}}), 4)
        self.assertEqual(cs.codigo_saida({**base, "mesmo_backend_e_versao": False,
                                          "parada": {"m": 1}}), 5)
        self.assertEqual(cs.codigo_saida({**base, "rodadas": [{"valida": False}],
                                          "mesmo_backend_e_versao": False}), 3)
        self.assertEqual(cs.codigo_saida({**base, "rodadas": [{"valida": False}]},
                                         interrompido=True), 130)
        self.assertEqual(set(cs.SIGNIFICADO), {0, 2, 3, 4, 5, 130})


if __name__ == "__main__":
    unittest.main()
