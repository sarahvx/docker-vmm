import csv
import json
import statistics
import tempfile
import unittest
from pathlib import Path

from scripts import analise_sysbench as primaria
from scripts import analise_sysbench_exploratoria as expl
from test_analise_sysbench import NS, criar_rodada, criar_sessao


def reescrever_eventos(pasta, epoch_s, recuperacao=(78, 108)):
    """Eventos com horário de relógio e recuperação (a rodada sintética só tem o início da carga)."""
    t0 = 1000 * NS
    with (pasta / "eventos_host.csv").open("w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["rodada", "evento", "epoch_ns", "monotonic_ns", "worker", "detalhe"])
        w.writerow([pasta.name, "janela_carga_inicio", epoch_s * NS, t0, "", ""])
        for nome, s in zip(("recuperacao_inicio", "recuperacao_fim"), recuperacao):
            w.writerow([pasta.name, nome, (epoch_s + s) * NS, t0 + s * NS, "", ""])


class TestesUnidade(unittest.TestCase):
    def test_abba_cancela_deriva_linear(self):
        a, b, d = 100.0, 90.0, 4.0
        est = expl.estimativas_abba({"sessao-1": a, "sessao-2": b + d,
                                     "sessao-3": b + 2 * d, "sessao-4": a + 3 * d})
        self.assertAlmostEqual(est["abba"], a - b)
        self.assertAlmostEqual(est["par_S1_S2"], a - b - d)
        self.assertAlmostEqual(est["par_S4_S3"], a - b + d)
        self.assertAlmostEqual(est["deriva_linear_por_posicao"], d)

    def test_bonferroni_usa_as_mesmas_reamostragens_do_primario(self):
        a = [110.0, 112.0, 108.0, 111.0, 109.5, 113.0]
        b = [100.0, 101.0, 99.0, 100.0, 102.0, 98.5]
        prim = primaria.comparar(a, b, "comparacao|eps_agregado|4")
        bonf = expl.bonferroni_diferenca(a, b, "eps_agregado", 4)
        self.assertEqual(bonf["rel_ic95_inf"], prim["rel_ic_inf"])
        self.assertEqual(bonf["rel_ic95_sup"], prim["rel_ic_sup"])
        self.assertEqual(bonf["dif_ic95_inf"], prim["dif_ic_inf"])
        self.assertLessEqual(bonf["rel_ic_bonf_inf"], bonf["rel_ic95_inf"])
        self.assertGreaterEqual(bonf["rel_ic_bonf_sup"], bonf["rel_ic95_sup"])
        self.assertAlmostEqual(expl.NIVEL_BONFERRONI, 0.9875)

    def test_sessao_como_unidade_tem_gl_2(self):
        m = {"sessao-1": 10.0, "sessao-4": 12.0, "sessao-2": 9.0, "sessao-3": 9.0}
        r = expl.sessao_como_unidade(m)
        self.assertAlmostEqual(r["diferenca"], 2.0)
        self.assertEqual(r["gl"], 2)
        self.assertAlmostEqual(r["ep"], 1.0)          # var = (2 + 0) / 2; ep = sqrt(var)
        self.assertAlmostEqual(r["ic_inf"], 2.0 - r["t_critico"])
        self.assertAlmostEqual(r["t_critico"], 4.302653, places=5)

    def test_inclinacao_recupera_reta(self):
        x = list(range(10))
        y = [5 + 2 * v + (0.01 if v % 2 else -0.01) for v in x]
        inc, inf, sup = expl.inclinacao(x, y)
        self.assertAlmostEqual(inc, 2.0, places=2)
        self.assertLess(inf, inc)
        self.assertGreater(sup, inc)

    def test_recuperacao_ram_usa_os_ultimos_5_s(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / "bloco01_pos01_N1"
            criar_rodada(pasta, 1, [lambda s: 1.0])
            reescrever_eventos(pasta, 0, recuperacao=(78, 100))
            rec = expl.recuperacao_ram(pasta)
            esperado = (1 - 7_000_000) / 1024         # RAM sintética fora da carga = 1 KiB
            self.assertAlmostEqual(rec["rec_delta_final_mib"], esperado)
            self.assertAlmostEqual(rec["rec_delta_media_mib"], esperado)
            curva, base = expl.curva_ram(pasta)
            self.assertAlmostEqual(base, 7_000_000 / 1024)
            self.assertEqual(sum(10 < c["t_s"] <= 70 for c in curva), 60)


class TesteFimAFim(unittest.TestCase):
    def test_saidas_exploratorias(self):
        with tempfile.TemporaryDirectory() as tmp:
            dados = Path(tmp) / "dados"
            bases = {"sessao-1": ("L-DVMM", 2000.0), "sessao-2": ("L-QEMU", 1800.0),
                     "sessao-3": ("L-QEMU", 1810.0), "sessao-4": ("L-DVMM", 2010.0)}
            for k, (sessao, (backend, base)) in enumerate(bases.items()):
                pasta = criar_sessao(dados, f"s{k + 1}", sessao, backend, base, niveis=(4, 64))
                for ordem, rodada in enumerate(sorted(p for p in pasta.iterdir() if p.is_dir())):
                    reescrever_eventos(rodada, 10_000 * k + 130 * ordem)
            saida = Path(tmp) / "saida"
            meta, linhas = expl.analisar(dados, saida, gerar_figuras=True)
            self.assertEqual(meta["rodadas_validas"], 24)
            self.assertEqual(sorted(l["ordem_na_sessao"] for l in linhas
                                    if l["sessao_id"] == "sessao-1"), list(range(1, 7)))
            with (saida / "abba_backend.csv").open(encoding="utf-8") as arq:
                abba = {(r["metrica"], r["N"]): r for r in csv.DictReader(arq)}
            m = {s: statistics.fmean(l["eps_agregado"] for l in linhas
                                     if l["sessao_id"] == s and l["N"] == 4) for s in bases}
            self.assertAlmostEqual(float(abba[("eps_agregado", "4")]["abba"]),
                                   expl.estimativas_abba(m)["abba"], places=3)
            self.assertEqual(abba[("ram_disp_media_delta_mib", "4")]["abba_rel_pct"], "")
            for nome in ("tabelas_exploratorias.md", "bonferroni_diferencas.csv",
                         "sessoes_resumo.csv", "sessoes_mesmo_backend.csv",
                         "tendencia_inclinacoes.csv", "ram_recuperacao.csv",
                         "ram_curva_N64.csv", "rodadas_tempo.csv", "metadados.json",
                         "fig_tendencia_ordem.png", "fig_tendencia_horario.svg",
                         "fig_ram_rodada_N64.png"):
                self.assertTrue((saida / nome).exists(), nome)
            texto = (saida / "tabelas_exploratorias.md").read_text(encoding="utf-8")
            self.assertEqual(texto.count("## "), texto.count(expl.ROTULO) - 1)
            self.assertIn("statsmodels", json.loads((saida / "metadados.json").read_text()))


if __name__ == "__main__":
    unittest.main()
