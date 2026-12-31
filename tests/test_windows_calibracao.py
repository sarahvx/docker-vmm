"""Calibração K=8 e gate do Windows (W5, W6), com dados simulados."""
import csv
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import host_monitor
from scripts.windows import calibracao_win as cw

SHA = "a" * 64
IDENT = {"commit": "c" * 40, "worktree_limpo": True, "versao_python": "3.13.1",
         "arquivos_sha256": {a: SHA for a in cw.ARQUIVOS_IDENTIDADE}}
WSL2 = {"docker_info": {"OperatingSystem": "Docker Desktop", "OSType": "linux", "NCPU": 4,
                        "KernelVersion": "6.6.87.2-microsoft-standard-WSL2"},
        "docker_desktop_plataforma": "Docker Desktop 4.103.0 (1)", "engine_versao": "29",
        "wsl": [{"nome": "docker-desktop", "estado": "Running", "versao": 2, "padrao": False}]}
LIMPO = lambda: {"ok": True, "motivos": [], "duracao_s": 60, "limite_cpus_logicas": 0.5,
                 "cpu_externa_cpus_logicas": 0.1, "top": []}
SEM_ESPERA = lambda i, f: {"estado": "sem_espera", "valida": True, "motivo": ""}


def resumo(cpu=1.0, desvio=0.5, logica=3.0, ram=6_000_000, pagefile=(100_000, 100_200), hv=0.2):
    cpus = {f"cpu{i}_pct": {"media": cpu, "desvio_padrao": 0.1} for i in range(12)}
    cpus["cpu3_pct"] = {"media": logica, "desvio_padrao": 0.2}
    return {"amostras_periodicas": 60,
            "cpu_pct": {"cpu_total_pct": {"media": cpu, "desvio_padrao": desvio}, **cpus},
            "ram_disponivel_kib": {"minimo": ram},
            "pagefile_usado_kib": {"inicio": pagefile[0], "maximo": pagefile[1]},
            "cpu_logicas_equivalentes": {"media": cpu * 0.12},
            "hv_cpu_logicas": {"media": hv}}


def baseline(i, **kw):
    return {"backend": "W-WSL2", "codigo_coletor": 0, "suficiencia": {"estado": True},
            "identidade_codigo": IDENT, "boot_epoch": 1_000_000 + i * 1000,
            "resumo": resumo(cpu=1.0 + 0.05 * i, desvio=0.5 + 0.02 * i, logica=3 + 0.1 * i,
                             ram=6_000_000 - 1000 * i, **kw)}


def k8():
    return [baseline(i) for i in range(8)]


class TestRegraV1(unittest.TestCase):
    def test_limiares_e_loo(self):
        p = cw.gerar_proposta(k8(), "W-WSL2")
        lim = p["limiares_propostos"]
        self.assertAlmostEqual(lim["cpu_total_media_pct_max"], 1.35 * 1.25 + 1.0)
        self.assertAlmostEqual(lim["cpu_logica_mais_ocupada_media_pct_max"], 3.7 * 1.25 + 1.0)
        self.assertAlmostEqual(lim["ram_disponivel_min_kib"], 5_993_000 * 0.9)
        self.assertAlmostEqual(lim["pagefile_crescimento_max_kib"], 200 * 1.25 + 400)
        self.assertEqual(p["leave_one_out"]["reprovadas"], 0)
        self.assertEqual(p["regra"], "v1-windows")
        self.assertEqual(p["metricas_por_baseline"][0]["registro_hv_cpu_logicas"], 0.2)

    def test_mesmo_boot_recusado(self):
        b = k8()
        b[3]["boot_epoch"] = b[2]["boot_epoch"]
        with self.assertRaisesRegex(cw.ErroCalibracao, "reboot"):
            cw.gerar_proposta(b, "W-WSL2")

    def test_identidade_diferente_recusada(self):
        b = k8()
        b[5]["identidade_codigo"] = {**IDENT, "commit": "d" * 40}
        with self.assertRaisesRegex(cw.ErroCalibracao, "identidade"):
            cw.gerar_proposta(b, "W-WSL2")

    def test_sete_baselines_recusados(self):
        with self.assertRaises(cw.ErroCalibracao):
            cw.gerar_proposta(k8()[:7], "W-WSL2")

    def test_baseline_insuficiente_recusado(self):
        b = k8()
        b[0]["suficiencia"] = {"estado": False}
        with self.assertRaisesRegex(cw.ErroCalibracao, "amostragem"):
            cw.gerar_proposta(b, "W-WSL2")

    def test_loo_reprova_baseline_fora_do_padrao(self):
        b = k8()
        b[7]["resumo"] = resumo(cpu=9.0)
        self.assertGreater(cw.gerar_proposta(b, "W-WSL2")["leave_one_out"]["reprovadas"], 0)


class TestAprovacaoEGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        agora = datetime(2026, 12, 31, tzinfo=timezone.utc)
        self.proposta, _ = cw.salvar_proposta(cw.gerar_proposta(k8(), "W-WSL2"),
                                              raiz=self.raiz, agora=agora)

    def aprovar(self, **kw):
        return cw.aprovar(self.proposta, kw.pop("aprovador", "Autora"), raiz=self.raiz,
                          worktree_limpa=kw.pop("limpa", lambda r: True),
                          commit=lambda r: "e" * 40, **kw)

    def test_proposta_so_em_propostas(self):
        self.assertEqual(self.proposta.parent, self.raiz / "config" / "windows" / "propostas")
        self.assertFalse(cw.caminho_limiares("W-WSL2", self.raiz).exists())
        cal = cw.carregar_calibracao_win("W-WSL2", raiz=self.raiz)
        self.assertEqual(cal["estado"], "nao_calibrado")
        self.assertEqual(cw.avaliar_gate_win(resumo(), {"estado": True}, cal)["estado"],
                         "nao_calibrado")

    def test_aprovacao_separada_e_gate(self):
        destino = self.aprovar()
        self.assertEqual(destino, self.raiz / "config" / "windows" / "limiares_W-WSL2.json")
        cal = cw.carregar_calibracao_win("W-WSL2", raiz=self.raiz)
        self.assertEqual(cal["estado"], "calibrado", cal["motivos"])
        self.assertEqual(cal["aprovacao"]["aprovado_por"], "Autora")
        self.assertEqual(cw.avaliar_gate_win(resumo(), {"estado": True}, cal)["estado"],
                         "aprovado")
        g = cw.avaliar_gate_win(resumo(), {"estado": False}, cal)
        self.assertEqual(g["estado"], "reprovado")
        with self.assertRaisesRegex(cw.ErroCalibracao, "substituir"):
            self.aprovar()
        self.aprovar(substituir=True)

    def test_aprovacao_exige_worktree_limpa_e_aprovador(self):
        with self.assertRaisesRegex(cw.ErroCalibracao, "worktree"):
            self.aprovar(limpa=lambda r: False)
        with self.assertRaisesRegex(cw.ErroCalibracao, "aprovador"):
            self.aprovar(aprovador=" ")

    def test_proposta_alterada_recusada(self):
        texto = self.proposta.read_text(encoding="utf-8").replace('"k": 8', '"k": 8 ')
        self.proposta.write_text(texto, encoding="utf-8")
        with self.assertRaisesRegex(cw.ErroCalibracao, "SHA-256"):
            self.aprovar()

    def test_calibracao_editada_depois_da_aprovacao(self):
        destino = self.aprovar()
        doc = json.loads(destino.read_text(encoding="utf-8"))
        doc["limiares_propostos"]["cpu_total_media_pct_max"] = 99.0
        destino.write_text(json.dumps(doc), encoding="utf-8")
        cal = cw.carregar_calibracao_win("W-WSL2", raiz=self.raiz)
        self.assertEqual(cal["estado"], "nao_calibrado")

    def test_retrospectiva_baseline_sujo_w6(self):
        """W6: um baseline com navegador aberto tem de ser reprovado."""
        sujo = {**baseline(9), "resumo": resumo(cpu=6.5, desvio=4.0, logica=38.0,
                                                pagefile=(100_000, 180_000), hv=1.4)}
        limpo = {**baseline(9), "resumo": resumo(cpu=1.1, logica=3.1)}
        for nome, dados in (("sujo.json", sujo), ("limpo.json", limpo)):
            (self.raiz / nome).write_text(json.dumps(dados), encoding="utf-8")
        r = cw.retrospectiva(self.proposta, self.raiz / "sujo.json")
        self.assertTrue(r["w6_ok"])
        self.assertIn("cpu_total_media_pct", r["gate"]["motivos"])
        self.assertIn("pagefile_crescimento_kib", r["gate"]["motivos"])
        self.assertFalse(cw.retrospectiva(self.proposta, self.raiz / "limpo.json")["w6_ok"])
        destino = self.aprovar()
        self.assertTrue(cw.retrospectiva(destino, self.raiz / "sujo.json")["w6_ok"])


class ColetorFalso:
    def __init__(self, pasta, rodada):
        self.pasta, self.rodada = Path(pasta), rodada

    def iniciar(self):
        with (self.pasta / "eventos_host.csv").open("x", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(host_monitor.CAMPOS_EVENTO)
        (self.pasta / "host.csv").write_text("tipo_amostra\n", encoding="utf-8")

    def registrar(self, *a, **k):
        pass

    def parar(self):
        return 0


class TestComandoBaseline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.destino = Path(tmp.name)
        self.boot = 1_000_000.0
        self.relogio = self.boot + 400
        self.resumo = resumo()
        self.t = datetime(2026, 12, 31, 10, tzinfo=timezone.utc)

    def agora(self):
        self.t += timedelta(seconds=61)
        return self.t

    def rodar(self, **kw):
        padrao = dict(coletar=lambda: WSL2, energia=lambda: {"ok": True, "motivos": []},
                      espera=SEM_ESPERA, limpeza=LIMPO, boot_epoch=lambda: self.boot,
                      containers=lambda: ([], None), ident=lambda: IDENT,
                      fabrica_coletor=ColetorFalso,
                      capturar=lambda c, p, n, d: {"duracao_nominal_s": d, "resumo": self.resumo,
                                                   "suficiencia": {"estado": True, "motivos": []}},
                      relogio=lambda: self.relogio, agora=self.agora)
        padrao.update(kw)
        saida = io.StringIO()
        with redirect_stdout(saida):
            codigo = cw.executar_baseline("W-WSL2", self.destino, **padrao)
        return codigo, saida.getvalue()

    def reboot(self):
        self.boot += 3600
        self.relogio = self.boot + 400

    def test_retomavel_k_de_8_e_reboot_obrigatorio(self):
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 0)
        self.assertIn("baseline 1 de 8", saida)
        codigo, saida = self.rodar()                      # sem reboot
        self.assertEqual(codigo, 2)
        self.assertIn("reiniciar o Windows", saida)
        for k in range(2, 9):
            self.reboot()
            codigo, saida = self.rodar()
            self.assertEqual(codigo, 0, saida)
            self.assertIn(f"baseline {k} de 8", saida)
        self.assertIn("K=8 completo", saida)
        self.reboot()
        codigo, saida = self.rodar()
        self.assertIn("completo (8 de 8)", saida)
        pasta = cw.pasta_k8(self.destino, "W-WSL2")
        proposta = cw.carregar_k8(pasta, "W-WSL2")
        self.assertEqual(proposta["leave_one_out"]["reprovadas"], 0)
        self.assertEqual(len(list((pasta / "falhas").glob("*.json"))), 1)

    def test_espera_de_300_s_depois_do_boot(self):
        self.relogio = self.boot + 120
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 2)
        self.assertIn("W13", saida)

    def test_baseline_invalido_nao_conta(self):
        codigo, saida = self.rodar(capturar=lambda c, p, n, d: {
            "resumo": self.resumo, "suficiencia": {"estado": False, "motivos": ["menos de 58"]}})
        self.assertEqual(codigo, 3)
        self.assertIn("continua 0 de 8", saida)
        self.reboot()
        self.assertIn("baseline 1 de 8", self.rodar()[1])

    def test_identidade_mudou_no_meio(self):
        self.rodar()
        self.reboot()
        codigo, saida = self.rodar(ident=lambda: {**IDENT, "commit": "f" * 40})
        self.assertEqual(codigo, 2)
        self.assertIn("recomeçar", saida)

    def test_notebook_sujo_e_containers_recusam(self):
        sujo = lambda: {**LIMPO(), "ok": False, "motivos": ["notebook não está limpo"]}
        self.assertEqual(self.rodar(limpeza=sujo)[0], 2)
        self.assertEqual(self.rodar(containers=lambda: (["abc"], None))[0], 2)

    def test_baseline_sujo_w6_nao_conta(self):
        codigo, saida = self.rodar(sujo=True, limpeza=lambda: self.fail("não checa"))
        self.assertEqual(codigo, 0)
        pasta = cw.pasta_k8(self.destino, "W-WSL2")
        self.assertEqual(cw.estado(pasta)["feitos"], 0)
        self.assertEqual(len(list((pasta / "sujo").glob("baseline_sujo_*.json"))), 1)

    def test_destino_no_repo_recusado(self):
        with self.assertRaises(cw.ErroCalibracao):
            cw.pasta_k8(cw.RAIZ / "dados", "W-WSL2")


if __name__ == "__main__":
    unittest.main()
