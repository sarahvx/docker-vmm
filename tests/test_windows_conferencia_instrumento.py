"""CP2c: análise do relógio da VM e da RAM do host, com dados simulados."""
import io
import json
import random
import tempfile
import unittest
from pathlib import Path

from scripts.windows import conferencia_instrumento_win as ci

GIB = 1024 ** 3


def linhas_sinteticas(n=301, ppm=50.0, jitter_ms=3.0, salto_em=None, salto_s=0.0, semente=1):
    """Host lê uma linha por segundo; relógio da VM com desvio `ppm` e atraso do pipe."""
    rng = random.Random(semente)
    for i in range(n):
        t = float(i) + rng.uniform(0, 0.002)           # host monotônico (s)
        atraso = rng.uniform(0, jitter_ms) / 1000      # pipe do docker
        vm = 1767100000.0 + (t - atraso) * (1 + ppm / 1e6)
        if salto_em is not None and i >= salto_em:
            vm += salto_s
        uptime = round(5000.0 + (t - atraso) * (1 + ppm / 1e6), 2)   # 10 ms de resolução
        yield int(t * 1e9) + 10**12, int(t * 1e9) + 1767100000 * 10**9, f"T {vm:.9f} {uptime:.2f}"


def fontes(dif_gms_mib=0.0, dif_pdh_mib=0.0, erro_pdh=False):
    disp = 6 * GIB

    def pdh():
        if erro_pdh:
            raise OSError("PDH indisponível")
        return {"disponivel_bytes": disp + dif_pdh_mib * ci.MIB}
    return {"psutil": lambda: {"disponivel_bytes": disp, "total_bytes": 16 * GIB},
            "globalmemorystatusex": lambda: {"disponivel_bytes": disp - dif_gms_mib * ci.MIB,
                                             "total_bytes": 16 * GIB},
            "pdh_available_bytes": pdh,
            "getperformanceinfo": lambda: {"disponivel_bytes": disp, "total_bytes": 16 * GIB}}


class TestAnalise(unittest.TestCase):
    def medir(self, **kw):
        f = kw.pop("fontes", fontes())
        amostras = ci.coletar(linhas_sinteticas(**kw), f, 300)
        return ci.resumir(amostras)

    def test_desvio_em_ppm(self):
        r = self.medir(ppm=50.0)
        rel = r["relogio"]["vm_realtime_x_host_monotonico"]
        self.assertEqual(r["amostras"], 301)
        self.assertAlmostEqual(rel["desvio_ppm"], 50.0, delta=5.0)
        self.assertLess(rel["erro_padrao_ppm"], 5.0)
        self.assertAlmostEqual(r["relogio"]["vm_uptime_x_host_monotonico"]["desvio_ppm"],
                               50.0, delta=15.0)
        a = ci.avaliar(r)
        self.assertTrue(a["metodo_ok"] and a["relogio_ok"] and a["ram_ok"], a["motivos"])

    def test_desvio_acima_do_limite(self):
        a = ci.avaliar(self.medir(ppm=250.0))
        self.assertFalse(a["relogio_ok"])
        self.assertIn("ppm", a["motivos"][0])

    def test_salto_do_relogio_de_parede(self):
        r = self.medir(salto_em=150, salto_s=0.2)
        self.assertTrue(r["relogio"]["vm_realtime_x_host_monotonico"]["saltos_ms"])
        self.assertFalse(r["relogio"]["vm_uptime_x_host_monotonico"]["saltos_ms"])
        self.assertFalse(ci.avaliar(r)["relogio_ok"])

    def test_jitter_alto_torna_inconclusivo(self):
        a = ci.avaliar(self.medir(jitter_ms=80.0))
        self.assertFalse(a["metodo_ok"])
        self.assertIsNone(a["relogio_ok"])

    def test_poucas_amostras(self):
        amostras = ci.coletar(linhas_sinteticas(n=100), fontes(), 300)
        self.assertFalse(ci.avaliar(ci.resumir(amostras))["metodo_ok"])

    def test_ram_divergente(self):
        a = ci.avaliar(self.medir(fontes=fontes(dif_pdh_mib=100.0)))
        self.assertFalse(a["ram_ok"])
        self.assertTrue(any("pdh" in m for m in a["motivos"]))
        a = ci.avaliar(self.medir(fontes=fontes(dif_gms_mib=8.0)))
        self.assertTrue(a["ram_ok"], a["motivos"])

    def test_fonte_de_memoria_com_erro(self):
        r = self.medir(fontes=fontes(erro_pdh=True))
        self.assertEqual(r["erros_memoria"]["pdh_available_bytes"], 301)
        self.assertFalse(ci.avaliar(r)["ram_ok"])

    def test_carga_x_repouso(self):
        rep, carga = self.medir(ppm=20.0), self.medir(ppm=90.0, semente=2)
        self.assertFalse(ci.avaliar_par(rep, carga)["ok"])
        self.assertTrue(ci.avaliar_par(rep, self.medir(ppm=30.0, semente=3))["ok"])

    def test_linhas_estranhas_ignoradas(self):
        self.assertIsNone(ci.parsear_linha("Unable to find image"))
        self.assertEqual(ci.parsear_linha("T 1.5 2.25"), (1.5, 2.25))


class TestPrincipal(unittest.TestCase):
    def test_grava_fora_do_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            codigo = ci.principal(["--rotulo", "W-WSL2_repouso", "--destino", tmp],
                                  linhas=linhas_sinteticas(), fontes=fontes())
            self.assertEqual(codigo, 0)
            pasta = next(Path(tmp).glob("CP2c_W-WSL2_repouso_*"))
            resumo = json.loads((pasta / "resumo.json").read_text(encoding="utf-8"))
            self.assertTrue(resumo["avaliacao"]["relogio_ok"])
            self.assertEqual(len((pasta / "amostras.jsonl").read_text().splitlines()), 301)
            self.assertIn("resumo.json", (pasta / "SHA256SUMS").read_text())

    def test_destino_no_repo_recusado(self):
        with self.assertRaises(ValueError):
            ci.principal(["--rotulo", "x", "--destino", str(ci.RAIZ / "dados")],
                         linhas=iter(()), fontes={})

    def test_comando_do_container(self):
        chamadas = []

        class Proc:
            stdout = io.StringIO("T 1.0 2.00\n")
            stderr = None

            def wait(self, timeout):
                return 0

        def executar(cmd, **kw):
            chamadas.append(cmd)
            return Proc()
        with unittest.mock.patch.object(ci.subprocess, "run") as run:
            list(ci.linhas_do_container("cp2c-x", executar=executar))
        cmd = chamadas[0]
        self.assertIn("--pull", cmd)
        self.assertEqual(cmd[cmd.index("--pull") + 1], "never")
        self.assertIn("none", cmd)
        self.assertEqual(run.call_args[0][0], ["docker", "kill", "cp2c-x"])


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
