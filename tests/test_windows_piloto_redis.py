"""Kit de pilotos Redis no Windows, só com dados simulados (sem Docker, sem psutil)."""
import csv
import json
import tempfile
import time
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import patch

from scripts import host_monitor, redis_prototipo as prototipo, redis_sessao as rs
from scripts.windows import piloto_redis_win as pr
from scripts.windows import piloto_sysbench_win as ps

MEMINFO_OK = "MemTotal:        4000000 kB\nMemAvailable:    3200000 kB\n"
MEMINFO_BAIXO = "MemTotal:        4000000 kB\nMemAvailable:     200000 kB\n"
INFO = {"OperatingSystem": "Docker Desktop", "OSType": "linux", "NCPU": 4,
        "KernelVersion": "6.6.87.2-microsoft-standard-WSL2", "MemTotal": 4000000 * 1024,
        "ServerVersion": "29.9.3"}
WSL2 = {"docker_info": INFO, "docker_desktop_plataforma": "Docker Desktop 4.103.0 (1)",
        "engine_versao": "29.9.3", "contexto": "desktop-linux",
        "wsl": [{"nome": "Ubuntu", "estado": "Stopped", "versao": 2, "padrao": True},
                {"nome": "docker-desktop", "estado": "Running", "versao": 2, "padrao": False}]}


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


class DockerFalso:
    def __init__(self, meminfo=MEMINFO_OK, ids=None):
        self.meminfo = meminfo
        self.ids = dict(pr.IDS_LINUX) if ids is None else ids
        self.chamadas = []

    def __call__(self, *args, entrada=None, limite=20, verificar=True):
        self.chamadas.append(args)
        ok = lambda saida="": CompletedProcess(["docker", *args], 0, saida, "")
        if args[0] == "info":
            return ok(json.dumps(INFO))
        if args[:2] == ("context", "inspect"):
            return ok("[]")
        if args[:2] == ("image", "inspect"):
            nome = "redis" if args[-1] == pr.REFERENCIAS["redis"] else "memtier"
            imagem_id = self.ids.get(nome)
            if imagem_id is None:
                return CompletedProcess(args, 1, "", "No such image")
            if "--format" in args:
                return ok(imagem_id + "\n")
            return ok(json.dumps([{"Id": imagem_id, "Os": "linux", "Architecture": "amd64"}]))
        if args[:2] == ("container", "exec") and "/proc/meminfo" in args:
            return ok(self.meminfo)
        return ok("")


class RodadaStub(pr.RodadaRedisWin):
    """Troca só as etapas que falariam com containers reais."""

    comportamento = "ok"
    cpu_externa_s = 3.0          # 0,05 CPU lógica: abaixo de L = 0,5

    def preparar(self):
        for par in self.pares:
            par.servidor, par.cliente = f"srv{par.numero}", f"cli{par.numero}"
        self.iniciou_recursos = True
        self.baseline_host["baseline_rodada"] = {"resumo": None, "suficiencia": {"estado": True}}

    def executar_fases(self):
        if self.comportamento == "ctrl_c":
            raise KeyboardInterrupt("sinal 2")
        if self.comportamento == "lento":
            time.sleep(0.3)
            raise RuntimeError("Prazo de encerramento dos clientes esgotado.")
        self.ao_entre_fases()
        self.carga_iniciada = True
        self.saidas = {p.numero: 0 for p in self.pares}
        # Duas leituras de processos: um externo com cpu_externa_s na janela de 60 s.
        self.fotos_processos = {k: {"monotonic_ns": m * 10**9, "processos": [
            {"pid": 50, "ppid": 1, "nome": "msedgewebview2.exe", "criado": 1.0, "cpu_s": c}]}
            for k, m, c in (("inicio", 0, 0.0), ("fim", 60, self.cpu_externa_s))}

    def finalizar(self):
        self.finalizada = True
        self.baseline_host["suficiencia_amostral_host"] = {"estado": True}
        return []

    def auditar(self):
        return {"janela_validada_funcionalmente": True,
                "janela_vm": {"dispersao_inicio_ms": 10, "dispersao_fim_ms": 12,
                              "sobreposicao_ms": 59_980, "alerta_skew_inicio": False}}


def metricas_falsas(rodada):
    return {"throughput": {"get_s_redis_agregado": 50_000.0 * rodada.n,
                           "ops_s_memtier_agregado": 50_000.0 * rodada.n,
                           "get_em_voo_por_par": {}},
            "latencia": {"confiavel": True}}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.docker = DockerFalso()
        self.chamadas_latencia_win = 0
        for alvo, valor in ((prototipo, ("docker", self.docker)),
                            (rs, ("metricas_rodada", metricas_falsas)),
                            # Sem pares reais: a leitura do .txt tem testes próprios
                            # (test_windows_latencia); aqui só confere que é chamada.
                            (pr.latencia_win, ("metricas_rodada_win", self.metricas_win)),
                            (prototipo, ("DURACAO_BASELINE_RODADA_S", 0)),
                            (prototipo, ("PRE_RODADA_S", 0))):
            p = patch.object(alvo, *valor)
            p.start()
            self.addCleanup(p.stop)

    def metricas_win(self, rodada, metricas_linux):
        self.chamadas_latencia_win += 1
        return {**metricas_linux, "latencia": {**metricas_linux["latencia"], "arquivo": "txt"}}

    def rodada(self, comportamento="ok", ram=lambda: 8000.0, n=4):
        classe = type("R", (RodadaStub,), {"comportamento": comportamento})
        return pr.executar_rodada_win(self.tmp, "W-WSL2", 1, n, None, ler_ram_host=ram,
                                      total_host_kib=16 * 2**20, fabrica_coletor=ColetorFalso,
                                      fabrica_rodada=classe)


class TestAuxiliares(unittest.TestCase):
    def test_adaptar_prototipo_restaura(self):
        original = (prototipo.capturar_janela, prototipo.CONTEXTO)
        with pr.adaptar_prototipo("outro"):
            self.assertEqual(prototipo.CONTEXTO, "outro")
            self.assertIs(prototipo.capturar_janela, pr.capturar_janela_win)
        self.assertEqual((prototipo.capturar_janela, prototipo.CONTEXTO), original)

    def test_niveis(self):
        self.assertEqual(pr._niveis("32,1,16,4"), [1, 4, 16, 32])
        for invalido in ("3", "64", "1,1"):
            with self.assertRaises(Exception):
                pr._niveis(invalido)
        self.assertEqual(pr.analisar_argumentos(["--backend", "W-DVMM"]).niveis, [1, 4, 16, 32])

    def test_freio_host(self):
        with self.assertRaises(rs.FreioMemoria):
            pr.conferir_memoria_host_win(lambda: 1500.0)
        m = pr.conferir_memoria_host_win(lambda: 4000.0, 16 * 2**20)
        self.assertEqual(m["memavailable_kib"], 4000 * 1024)

    def test_problemas_iniciais(self):
        args = SimpleNamespace(versao_docker_desktop="4.103.0", contexto="desktop-linux",
                               aceitar_imagem_diferente=False)
        conf = {"motivos": [], "docker_desktop_versao": "4.101.0"}
        diferentes = {"ids": {"redis": "sha256:x", "memtier": None},
                      "iguais_ao_linux": {"redis": False, "memtier": False}}
        problemas = pr.problemas_iniciais(conf, diferentes, False, args)
        self.assertEqual(len(problemas), 4)  # versão, contexto, memtier ausente, redis diferente
        args.aceitar_imagem_diferente = True
        conf["docker_desktop_versao"] = "4.103.0"
        problemas = pr.problemas_iniciais(conf, diferentes, True, args)
        self.assertEqual(problemas, ["imagem docker-vmm-memtier:2.5.1 ausente neste backend (W15)"])


class TestPreCargaBinaria(Base):
    def test_resp_sem_traducao_de_fim_de_linha(self):
        enviados = []

        def run_falso(comando, input=None, capture_output=True, timeout=None):
            enviados.append((comando, input))
            return CompletedProcess(comando, 0, f"errors: 0, replies: {prototipo.CHAVES}\n".encode(), b"")

        def docker_texto(*args, **kw):
            if "PING" in args:
                return CompletedProcess(args, 0, "PONG\n", "")
            if "INFO" in args:
                return CompletedProcess(args, 0, f"# Server\nredis_version:{prototipo.VERSAO_REDIS}\n", "")
            if "DBSIZE" in args:
                return CompletedProcess(args, 0, f"{prototipo.CHAVES}\n", "")
            return CompletedProcess(args, 0, "", "")

        r = pr.RodadaRedisWin(self.tmp, "t3", "W-WSL2", 1, fabrica_coletor=ColetorFalso)
        r.pares[0].servidor = "srv1"
        comandos = prototipo.carga_inicial()
        with patch.object(prototipo, "docker", docker_texto), \
                patch.object(pr.subprocess, "run", run_falso):
            r.preparar_servidor(r.pares[0], comandos)
        (comando, dados), = enviados
        self.assertEqual(comando[:3], ["docker", "--context", prototipo.CONTEXTO])
        self.assertIsInstance(dados, bytes)
        self.assertEqual(dados, comandos.encode("ascii"))
        self.assertNotIn(b"\r\r\n", dados)


class TestRodada(Base):
    def test_pre_voo_registra_imagens_e_vm(self):
        r = pr.RodadaRedisWin(self.tmp, "t1", "W-WSL2", 1, fabrica_coletor=ColetorFalso)
        r.pre_voo()
        self.assertEqual(r.configuracao["imagens"]["redis"]["id"], pr.IDS_LINUX["redis"])
        self.assertEqual(r.configuracao["vm"]["vcpus"], 4)
        self.assertIn("scripts/windows/piloto_redis_win.py", r.configuracao["sha256_codigo_windows"])
        self.assertIsInstance(r.coletor, ColetorFalso)

    def test_finalizar_real_sem_recursos(self):
        r = pr.RodadaRedisWin(self.tmp, "t2", "W-WSL2", 1, fabrica_coletor=ColetorFalso)
        r.iniciou_coletor = True
        r.coletor.iniciar()
        self.assertEqual(r.finalizar(), [])
        self.assertEqual(r.baseline_host["recuperacao"]["estado"], "nao_avaliavel")

    def test_rodada_valida(self):
        r = self.rodada()
        self.assertTrue(r["valida"], r)
        self.assertEqual(r["status"], "valida")
        self.assertEqual(r["containers"], 8)
        self.assertEqual(r["metricas"]["throughput"]["get_s_redis_agregado"], 200_000.0)
        salvo = json.loads((self.tmp / "piloto_pos01_N4" / "resultado_rodada.json").read_text())
        self.assertEqual(salvo["status"], "valida")
        self.assertIn("rodada", rs.linha_csv(r))

    def test_freio_vm(self):
        self.docker.meminfo = MEMINFO_BAIXO
        r = self.rodada()
        self.assertFalse(r["valida"])
        self.assertTrue(r["freio_memoria"])
        self.assertIn("freio_memoria", r["categorias_falha"])

    def test_freio_host_antes(self):
        r = self.rodada(ram=lambda: 1000.0)
        self.assertTrue(r["freio_memoria"])
        self.assertFalse(r["valida"])

    def test_freio_host_durante_carga_mata_containers(self):
        valores = iter([8000.0])  # antes da rodada; depois a vigia lê 500
        with patch.object(ps, "INTERVALO_VIGIA_S", 0.01):
            r = self.rodada("lento", ram=lambda: next(valores, 500.0))
        self.assertTrue(r["freio_memoria"], r)
        self.assertIn("durante a carga", r["erro_execucao"])
        self.assertTrue(any(a[:2] == ("container", "kill") for a in self.docker.chamadas))

    def test_ctrl_c_limpa_e_propaga(self):
        with self.assertRaises(KeyboardInterrupt):
            self.rodada("ctrl_c")
        salvo = json.loads((self.tmp / "piloto_pos01_N4" / "resultado_rodada.json").read_text())
        self.assertEqual(salvo["status"], "interrompida")
        self.assertFalse(salvo["valida"])


class TestSessao(Base):
    def args(self, **kw):
        base = dict(backend="W-WSL2", niveis=[1, 4, 16, 32], destino=self.tmp,
                    contexto="desktop-linux", versao_docker_desktop="4.103.0",
                    recuperacao_s=30, ram_host_parada_mib=1024,
                    aceitar_backend_inconclusivo=False, aceitar_imagem_diferente=False)
        base.update(kw)
        return SimpleNamespace(**base)

    def executar(self, args, coletar=lambda: WSL2, classe=RodadaStub,
                 energia=lambda: {"ok": True, "motivos": []}, espera=None, limpeza=None):
        limpeza = limpeza or (lambda f: {"ok": True, "motivos": [], "duracao_s": 60,
                                         "limite_cpus_logicas": 0.5,
                                         "cpu_externa_cpus_logicas": 0.1, "top": []})
        espera = espera or (lambda i, f: {"estado": "sem_espera", "valida": True, "motivo": "",
                                          "eventos": [], "intervalos_na_rodada": []})
        with patch.object(pr.backend_win, "copiar_settings_store", lambda *a, **k: None), \
                patch.object(pr, "manter_acordado", lambda ligar: None):
            return pr.executar_piloto(args, coletar=coletar, ler_ram_host=lambda: 8000.0,
                                      total_host_kib=lambda: 16 * 2**20,
                                      fabrica_coletor=ColetorFalso, fabrica_rodada=classe,
                                      energia=energia, espera=espera, limpeza=limpeza)

    def sessao(self):
        pasta = next(self.tmp.glob("PILOTO_redis_*"))
        return pasta, json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))

    def test_energia_na_bateria_recusa(self):
        energia = lambda: {"ok": False, "motivos": ["notebook na bateria — W19"]}
        self.assertEqual(self.executar(self.args(), energia=energia), 2)
        _, s = self.sessao()
        self.assertIn("notebook na bateria — W19", s["parada"]["detalhes"])
        self.assertEqual(s["rodadas"], [])

    def test_notebook_sujo_recusa(self):
        sujo = lambda f: {"ok": False, "motivos": ["notebook não está limpo: CPU externa 0.9"],
                          "duracao_s": 60, "limite_cpus_logicas": 0.5,
                          "cpu_externa_cpus_logicas": 0.9, "top": []}
        self.assertEqual(self.executar(self.args(), limpeza=sujo), 2)
        _, s = self.sessao()
        self.assertIn("notebook não está limpo: CPU externa 0.9", s["parada"]["detalhes"])
        self.assertEqual(s["notebook_limpo"]["cpu_externa_cpus_logicas"], 0.9)
        self.assertEqual(s["rodadas"], [])

    def test_sem_checagem_de_limpeza_se_energia_ja_recusou(self):
        chamadas = []
        energia = lambda: {"ok": False, "motivos": ["bateria"]}
        self.executar(self.args(), energia=energia, limpeza=lambda f: chamadas.append(1))
        self.assertEqual(chamadas, [])

    def test_cpu_externa_acima_de_L_invalida_e_para(self):
        class Suja(RodadaStub):
            cpu_externa_s = 60.0 * 1.896          # msedgewebview2 a 1,896 CPU
        self.assertEqual(self.executar(self.args(), classe=Suja), 3)
        pasta, s = self.sessao()
        self.assertEqual([r["n"] for r in s["rodadas"]], [1])
        r = s["rodadas"][0]
        self.assertFalse(r["valida"])
        self.assertIn("interferencia_externa", r["categorias_falha"])
        self.assertIn("interferência externa: CPU externa 1.896 > 0.5", r["motivo"])
        self.assertIn("msedgewebview2.exe 1.896", r["motivo"])
        self.assertEqual(r["interferencia_externa"]["estado"], "interferencia_externa")
        self.assertIn("não avaliado", s["decisoes"][0]["mensagens"][0])
        gravado = json.loads((pasta / s["rodadas"][0]["rodada"] / "resultado_rodada.json")
                             .read_text(encoding="utf-8"))
        self.assertFalse(gravado["valida"])

    def test_cpu_externa_abaixo_de_L_nao_invalida(self):
        self.assertEqual(self.executar(self.args()), 0)
        _, s = self.sessao()
        self.assertTrue(all(r["interferencia_externa"]["valida"] for r in s["rodadas"]))

    def test_espera_invalida_e_para_sem_contar_capacidade(self):
        chamadas = []

        def espera(inicio, fim):
            chamadas.append((inicio, fim))
            if len(chamadas) == 2:
                return {"estado": "espera_durante_rodada", "valida": False,
                        "motivo": "Windows em espera durante a rodada: espera_moderna",
                        "eventos": [{"id": 506}, {"id": 507}], "intervalos_na_rodada": [{}]}
            return {"estado": "sem_espera", "valida": True, "motivo": "", "eventos": [],
                    "intervalos_na_rodada": []}

        self.assertEqual(self.executar(self.args(), espera=espera), 3)
        pasta, s = self.sessao()
        self.assertEqual([r["n"] for r in s["rodadas"]], [1, 4])
        r = s["rodadas"][1]
        self.assertFalse(r["valida"])
        self.assertIn("espera_windows", r["categorias_falha"])
        self.assertIn("espera", r["motivo"])
        self.assertEqual([e["id"] for e in r["espera_windows"]["eventos"]], [506, 507])
        self.assertIsNone(s["decisoes"][1]["codigo"])
        self.assertIn("não avaliado", s["decisoes"][1]["mensagens"][0])
        self.assertLess(chamadas[0][0], chamadas[0][1])
        with (pasta / "rodadas.csv").open(encoding="utf-8") as f:
            linhas = list(csv.DictReader(f))
        self.assertEqual(linhas[1]["valida"], "False")

    def test_consulta_com_erro_nao_valida(self):
        def espera(inicio, fim):
            return {"estado": "erro_consulta", "valida": False, "motivo": "wevtutil falhou",
                    "eventos": []}

        self.assertEqual(self.executar(self.args(niveis=[1]), espera=espera), 3)
        _, s = self.sessao()
        self.assertFalse(s["rodadas"][0]["valida"])
        self.assertIn("espera_windows_nao_verificada", s["rodadas"][0]["categorias_falha"])

    def test_sessao_completa(self):
        self.assertEqual(self.executar(self.args()), 0)
        pasta = next(self.tmp.glob("PILOTO_redis_W-WSL2_*"))
        sessao = json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))
        self.assertEqual([r["n"] for r in sessao["rodadas"]], [1, 4, 16, 32])
        self.assertTrue(all(d["sobe"] for d in sessao["decisoes"]))
        self.assertIsNone(sessao["parada"])
        self.assertEqual(sessao["codigo_saida"], 0)
        self.assertEqual(self.chamadas_latencia_win, 4)   # uma por rodada válida
        self.assertTrue(sessao["mesmo_backend_e_versao"])
        self.assertTrue((pasta / "PILOTO_NAO_OFICIAL.txt").exists())
        with (pasta / "rodadas.csv").open(encoding="utf-8") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 4)
        self.assertIn("rodadas.csv", (pasta / "SHA256SUMS").read_text())
        # o contexto e o resumo de janela do protótipo voltam ao original
        self.assertEqual(prototipo.CONTEXTO, "desktop-linux")

    def test_versao_errada_nao_roda(self):
        evid = dict(WSL2, docker_desktop_plataforma="Docker Desktop 4.102.0 (1)")
        self.assertEqual(self.executar(self.args(), coletar=lambda: evid), 2)
        self.assertFalse(any(self.tmp.glob("PILOTO_redis_*/piloto_pos*")))

    def test_imagem_diferente_exige_flag_e_fica_registrada(self):
        self.docker.ids = {"redis": "sha256:" + "a" * 64, "memtier": pr.IDS_LINUX["memtier"]}
        self.assertEqual(self.executar(self.args(niveis=[1])), 2)
        self.assertEqual(self.executar(self.args(niveis=[1], aceitar_imagem_diferente=True,
                                                destino=self.tmp / "b")), 0)
        sessoes = [json.loads(p.read_text(encoding="utf-8"))
                   for p in self.tmp.glob("**/PILOTO_redis_*/sessao_piloto.json")]
        aceita = next(s for s in sessoes if s["aceitar_imagem_diferente"])
        self.assertIn("desvio_imagens", aceita)
        self.assertEqual(aceita["imagens"]["ids"]["redis"], "sha256:" + "a" * 64)

    def test_freio_para_a_escalada(self):
        self.docker.meminfo = MEMINFO_BAIXO
        self.executar(self.args())
        pasta = next(self.tmp.glob("PILOTO_redis_*"))
        sessao = json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))
        self.assertEqual(len(sessao["rodadas"]), 1)
        self.assertEqual(sessao["decisoes"][0]["codigo"], 1)

    def test_ctrl_c_na_sessao(self):
        classe = type("R", (RodadaStub,), {"comportamento": "ctrl_c"})
        self.assertEqual(self.executar(self.args(), classe=classe), 130)
        pasta = next(self.tmp.glob("PILOTO_redis_*"))
        sessao = json.loads((pasta / "sessao_piloto.json").read_text(encoding="utf-8"))
        self.assertEqual(sessao["parada"]["motivo"], "parada segura (Ctrl+C/CTRL_BREAK)")

    def test_destino_proibido(self):
        with self.assertRaises(ValueError):
            self.executar(self.args(destino=pr.RAIZ / "resultados" / "x"))


class TestFreioHostECodigos(unittest.TestCase):
    def test_mensagem_do_freio_do_host_nao_culpa_a_vm(self):
        rodada = {"n": 4, "valida": False, "status": "invalida", "freio_memoria": True,
                  "origem_freio": "host", "categorias_falha": ["freio_memoria"],
                  "erro_execucao": "FreioMemoria: RAM disponível do Windows caiu"}
        d = pr.decidir_escalada([rodada], 4, 1, 16)
        texto = " ".join(d["mensagens"])
        self.assertFalse(d["sobe"])
        self.assertNotIn("VM abaixo do limite", texto)
        self.assertIn(pr.MSG_FREIO_HOST, texto)

    def test_freio_da_vm_continua_vm(self):
        rodada = {"n": 4, "valida": False, "status": "invalida", "freio_memoria": True,
                  "origem_freio": "vm", "categorias_falha": ["freio_memoria"]}
        texto = " ".join(pr.decidir_escalada([rodada], 4, 1, 16)["mensagens"])
        self.assertIn(pr.MSG_FREIO_VM_LINUX, texto)

    def test_freio_do_host_antes_da_rodada(self):
        with self.assertRaises(pr.FreioMemoriaHost) as c:
            pr.conferir_memoria_host_win(lambda: 512.0)
        self.assertIn("host", str(c.exception))
        self.assertNotIn("VM", str(c.exception))


if __name__ == "__main__":
    unittest.main()
