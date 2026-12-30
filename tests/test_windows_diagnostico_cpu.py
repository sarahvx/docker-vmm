"""diagnostico_cpu_win e ocupacao_cpu_win com leitores simulados."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.windows import diagnostico_cpu_win as dg
from scripts.windows import ocupacao_cpu_win as oc


class Relogio:
    def __init__(self):
        self.ns = 10**12

    def __call__(self):
        return self.ns

    def dormir(self, s):
        self.ns += int(s * 1e9)


def leitores_falsos(relogio, n=4, recuo_cpu0=None, kernel_junto=False):
    """Cada CPU: 25 % ocupada. Em tiques pares, o idle da CPU 0 recua `recuo_cpu0` s."""
    estado = {"k": 0}

    def nt():
        estado["k"] += 1
        k = estado["k"]
        relogio.ns += 1000  # cada leitura leva 1 µs
        saida = []
        for c in range(n):
            idle, user, kbusy = 0.75 * k, 0.15 * k, 0.10 * k
            erro = recuo_cpu0 + 0.75 if (recuo_cpu0 and c == 0 and k % 2 == 0) else 0.0
            kernel = kbusy + idle - (erro if kernel_junto else 0.0)
            saida.append({"idle": idle - erro, "kernel": kernel, "user": user,
                          "dpc": 0.0, "interrupt": 0.0})
        return saida

    def gst():
        k = estado["k"]
        return {"idle": 0.75 * k * n, "kernel": 0.85 * k * n, "user": 0.15 * k * n}

    def ps():
        cpus = [{"user": x["user"], "system": x["kernel"] - x["idle"], "idle": x["idle"],
                 "interrupt": 0.0, "dpc": 0.0} for x in ultimo_nt()]
        return {"percpu": cpus, "total": {c: sum(x[c] for x in cpus) for c in cpus[0]}}

    def ultimo_nt():
        estado["k"] -= 1
        return nt()

    def pdh():
        return {dg.CONTADORES_PDH[0]: {"0": 25.0, "1": 25.0, "2": 25.0, "3": 25.0, "_Total": 25.0},
                dg.CONTADORES_PDH[4]: {"Hv LP 0": 30.0, "Hv LP 1": 30.0, "Hv LP 2": 30.0,
                                       "Hv LP 3": 30.0, "_Total": 30.0}}

    return {"ntquery": nt, "getsystemtimes": gst, "psutil": ps, "pdh": pdh}


class TestDiagnostico(unittest.TestCase):
    def rodar(self, **kw):
        r = Relogio()
        amostras = dg.amostrar(leitores_falsos(r, **kw), 10, 1.0, relogio=r, dormir=r.dormir)
        return amostras, dg.resumir(amostras)

    def test_sem_recuo(self):
        amostras, s = self.rodar()
        self.assertEqual(len(amostras), 11)
        self.assertEqual(s["recuos"]["ntquery"]["idle"]["amostras_com_recuo"], 0)
        o = s["cpu_ocupada_media_cpus_logicas"]
        for chave in ("nt_atual", "nt_proposto", "psutil_atual", "getsystemtimes"):
            self.assertAlmostEqual(o[chave], 1.0, places=2, msg=chave)
        self.assertEqual(o["pdh_processor_time"], 1.0)
        self.assertEqual(o["pdh_hv_total_run_time"], 1.2)
        self.assertAlmostEqual(s["cobertura_user_mais_kernel_sobre_relogio"], 1.0, places=2)

    def test_recuo_so_idle(self):
        _, s = self.rodar(recuo_cpu0=3.375)
        r = s["recuos"]["ntquery"]
        self.assertEqual(r["idle"]["amostras_com_recuo"], 5)
        self.assertAlmostEqual(r["idle"]["maior_s"], 3.375, places=6)
        self.assertEqual(r["kernel"]["amostras_com_recuo"], 0)
        o = s["cpu_ocupada_media_cpus_logicas"]
        self.assertGreater(o["nt_atual"], 1.2)        # corte em zero infla
        # Recuo que volta na leitura seguinte: o proposto se compensa na janela.
        self.assertAlmostEqual(o["nt_proposto"], 1.0, places=6)
        self.assertAlmostEqual(s["janela_inteira"]["nt_proposto_cpus"], 1.0, places=6)

    def test_recuo_idle_e_kernel(self):
        _, s = self.rodar(recuo_cpu0=3.375, kernel_junto=True)
        self.assertGreater(s["recuos"]["ntquery"]["kernel"]["amostras_com_recuo"], 0)
        o = s["cpu_ocupada_media_cpus_logicas"]
        self.assertAlmostEqual(o["nt_proposto"], 1.0, places=6)   # não afetado
        self.assertNotAlmostEqual(o["nt_atual"], 1.0, places=1)

    def test_fonte_com_erro_nao_para(self):
        r = Relogio()
        leitores = leitores_falsos(r)

        def quebrado():
            raise OSError("PDH indisponível")
        leitores["pdh"] = quebrado
        amostras = dg.amostrar(leitores, 3, 1.0, relogio=r, dormir=r.dormir)
        s = dg.resumir(amostras)
        self.assertEqual(s["erros_por_fonte"]["pdh"], 4)
        self.assertIsNone(s["cpu_ocupada_media_cpus_logicas"]["pdh_processor_time"])

    def test_destino_dentro_do_repo_recusado(self):
        with self.assertRaises(ValueError):
            dg.validar_destino(dg.RAIZ / "x")
        with self.assertRaises(ValueError):
            dg.principal(["--rotulo", "t", "--destino", str(dg.RAIZ / "resultados")],
                         leitores={})

    def test_principal_grava_fora_do_repo(self):
        r = Relogio()
        leitores = leitores_falsos(r)
        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(dg.time, "monotonic_ns", r), \
                unittest.mock.patch.object(dg.time, "sleep", r.dormir):
            fotos = iter([
                {"monotonic_ns": 0, "processos": [
                    {"pid": 0, "nome": "System Idle Process", "criado": 0.0, "cpu_s": 0.0},
                    {"pid": 7, "nome": "msedgewebview2.exe", "criado": 1.0, "cpu_s": 1.0}]},
                {"monotonic_ns": 3 * 10**9, "processos": [
                    {"pid": 0, "nome": "System Idle Process", "criado": 0.0, "cpu_s": 33.0},
                    {"pid": 7, "nome": "msedgewebview2.exe", "criado": 1.0, "cpu_s": 1.6}]}])
            self.assertEqual(dg.principal(["--rotulo", "W-WSL2_repouso", "--duracao-s", "3",
                                           "--destino", tmp], leitores=leitores,
                                          fotografar=lambda: next(fotos)), 0)
            pasta = next(Path(tmp).glob("DIAG_W-WSL2_repouso_*"))
            self.assertEqual(len((pasta / "amostras.jsonl").read_text().splitlines()), 4)
            resumo = json.loads((pasta / "resumo.json").read_text(encoding="utf-8"))
            self.assertEqual(resumo["rotulo"], "W-WSL2_repouso")
            self.assertEqual(resumo["cpu_processos"]["cpu_externa_cpus_logicas"], 0.2)
            self.assertIn("resumo.json", (pasta / "SHA256SUMS").read_text())


class TestViesCorteEmZero(unittest.TestCase):
    def test_metodos_em_caso_limpo(self):
        d = [{"user": 0.6, "system": 0.4, "idle": 0.0}, {"user": 0.0, "system": 0.0, "idle": 1.0}]
        self.assertEqual(oc.ocupacao_atual(d), 1.0)
        self.assertEqual(oc.ocupacao_proposta(d, 1.0), 1.0)
        self.assertEqual(oc.recuos(d)["idle"]["cpus"], 0)

    def test_corte_reduz_denominador(self):
        # CPU a 10 %, idle recua 3,375 s: corte → 100 %; proposto (kernel junto) → 10 %.
        d = [{"user": 0.06, "system": 0.04, "idle": -3.375}]
        self.assertEqual(oc.ocupacao_atual(d), 1.0)
        self.assertAlmostEqual(oc.ocupacao_proposta(d, 1.0), 0.1)

    def test_tabela(self):
        t = oc.tabela_vies()
        for caso in t.values():
            for chave, r in caso.items():
                self.assertTrue(40 < r["amostras_com_recuo_pct"] < 55, chave)
                if chave == "deriva/so_idle":
                    self.assertGreater(r["proposto"]["vies_cpus"], 1.0)   # nenhum serve
                else:
                    self.assertLess(abs(r["proposto"]["vies_cpus"]), 0.01, chave)
        self.assertGreater(t["repouso (12 x 3 %)"]["oscilacao/so_idle"]["atual"]["vies_cpus"], 1)
        self.assertLess(t["carga (4 a 100 %, 8 a 30 %)"]["oscilacao/idle_e_kernel"]["atual"]
                        ["vies_cpus"], -0.3)
        self.assertEqual(t, oc.tabela_vies())   # determinística


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
