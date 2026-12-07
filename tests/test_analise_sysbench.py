import csv
import json
import statistics
import tempfile
import unittest
from pathlib import Path

from scripts import analise_sysbench as analise

NS = 1_000_000_000


def criar_rodada(pasta, n, eps_workers, *, valida=True, cpu_janela=50.0, cpu_fora=99.0,
                 ram_janela_kib=6_000_000, cpu_base=2.0, skew_ms=1.5):
    """Rodada sintética. eps_workers[i](segundo) dá o EPS do worker i."""
    pasta.mkdir(parents=True)
    for i in range(n):
        linhas = ["T_START 1.0", "Threads started!"]
        linhas += [f"[ {s}s ] thds: 1 eps: {eps_workers[i](s):.2f}" for s in range(1, 73)]
        (pasta / f"container_{i + 1:03d}.log").write_text("\n".join(linhas) + "\n",
                                                          encoding="utf-8")
    agregados = [sum(round(eps_workers[i](s), 2) for i in range(n)) for s in range(11, 71)]
    (pasta / "resultado_rodada.json").write_text(json.dumps(
        {"containers": n, "status": "ok_tecnico" if valida else "incompleto",
         "valida": valida}), encoding="utf-8")
    (pasta / "sincronizacao.json").write_text(json.dumps(
        {"status": "ok_tecnico", "janela": [11, 70],
         "eps_agregado_medio_diagnostico": round(statistics.fmean(agregados), 3),
         "diferenca_primeiro_ultimo_inicio_ms": skew_ms}), encoding="utf-8")
    t0 = 1000 * NS
    with (pasta / "eventos_host.csv").open("w", newline="", encoding="utf-8") as arq:
        w = csv.writer(arq)
        w.writerow(["rodada", "evento", "epoch_ns", "monotonic_ns", "worker", "detalhe"])
        w.writerow([pasta.name, "janela_carga_inicio", 0, t0, "", ""])
    campos = ["rodada", "monotonic_ns", "tipo_amostra", "cpu_total_pct",
              *analise.CPUS_LOGICAS, "ram_disponivel_kib", "pswpin_delta_paginas",
              "pswpout_delta_paginas"]
    with (pasta / "host.csv").open("w", newline="", encoding="utf-8") as arq:
        w = csv.DictWriter(arq, fieldnames=campos)
        w.writeheader()
        for s in range(-25, 105):          # amostras de 1 s antes, durante e depois
            dentro = 10 < s <= 70
            linha = {"rodada": pasta.name, "monotonic_ns": t0 + s * NS,
                     "tipo_amostra": "periodica",
                     "cpu_total_pct": cpu_janela if dentro else cpu_fora,
                     "ram_disponivel_kib": ram_janela_kib - (1024 if s == 40 else 0)
                     if dentro else 1,
                     "pswpin_delta_paginas": 2 if dentro else 1000,
                     "pswpout_delta_paginas": 0}
            linha.update({c: (10.0 if c == "cpu3_pct" else 1.0) if dentro else 99.0
                          for c in analise.CPUS_LOGICAS})
            w.writerow(linha)
    (pasta / "baseline_host.json").write_text(json.dumps({"baseline_rodada": {"resumo": {
        "cpu_pct": {"cpu_total_pct": {"media": cpu_base}},
        "ram_disponivel_kib": {"media": 7_000_000, "minimo": 6_990_000},
        "pswpin_delta_paginas": 0, "pswpout_delta_paginas": 0}}}), encoding="utf-8")


def criar_sessao(raiz, nome, sessao_id, backend, base_eps, niveis=(1, 4), blocos=3,
                 invalida=None):
    pasta = raiz / nome
    pasta.mkdir(parents=True)
    (pasta / "configuracao_usada.json").write_text(json.dumps(
        {"categoria": "oficial", "backend_declarado": backend, "semente": 1,
         "sessao": {"sessao_id": sessao_id}}), encoding="utf-8")
    for b in range(1, blocos + 1):
        for pos, n in enumerate(niveis, 1):
            nome_rodada = f"bloco{b:02d}_pos{pos:02d}_N{n}"
            workers = [lambda s, i=i, b=b: base_eps / n + i + b + (s % 7) / 10
                       for i in range(n)]
            criar_rodada(pasta / nome_rodada, n, workers,
                         valida=nome_rodada != invalida, skew_ms=float(n * b))
    return pasta


class TestesUnidade(unittest.TestCase):
    def test_media_dos_agregados_igual_soma_das_medias_por_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / "bloco01_pos01_N4"
            workers = [lambda s, i=i: 1000 + 37 * i + (s * (i + 1)) % 11 for i in range(4)]
            criar_rodada(pasta, 4, workers)
            eps, soma = analise.eps_da_rodada(pasta, 4)
            esperado = statistics.fmean(
                sum(round(workers[i](s), 2) for i in range(4)) for s in range(11, 71))
            self.assertAlmostEqual(eps, esperado, places=9)
            self.assertAlmostEqual(eps, soma, places=9)
            soma_medias = sum(statistics.fmean(round(workers[i](s), 2) for s in range(11, 71))
                              for i in range(4))
            self.assertAlmostEqual(eps, soma_medias, places=9)

    def test_eps_ignora_indices_fora_de_11_a_70(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / "bloco01_pos01_N1"
            criar_rodada(pasta, 1, [lambda s: 500.0 if 11 <= s <= 70 else 1e6])
            self.assertAlmostEqual(analise.eps_da_rodada(pasta, 1)[0], 500.0)

    def test_janela_do_host_tem_60_amostras_de_mais_10_a_mais_70(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / "bloco01_pos01_N1"
            criar_rodada(pasta, 1, [lambda s: 1.0], cpu_janela=50.0, cpu_fora=99.0,
                         cpu_base=2.0)
            m = analise.metricas_host(pasta)
            self.assertEqual(m["amostras_host"], 60)
            self.assertAlmostEqual(m["cpu_total_media_pct"], 50.0)
            self.assertAlmostEqual(m["cpu_total_delta_pp"], 48.0)
            self.assertAlmostEqual(m["cpu_logica_max_media_pct"], 10.0)
            self.assertEqual(m["swapin_paginas"], 120)
            self.assertAlmostEqual(m["ram_disp_min_mib"], (6_000_000 - 1024) / 1024)
            self.assertAlmostEqual(m["ram_disp_min_delta_mib"],
                                   (6_000_000 - 1024 - 6_990_000) / 1024)

    def test_holm(self):
        ajustados = analise.holm([0.01, 0.04, 0.03, 0.005])
        esperados = [0.03, 0.06, 0.06, 0.02]
        for a, e in zip(ajustados, esperados):
            self.assertAlmostEqual(a, e)
        self.assertEqual(analise.holm([None, 0.5]), [None, 0.5])
        self.assertEqual(analise.holm([0.9, 0.8]), [1.0, 1.0])   # 0,8 × 2 limitado a 1
        self.assertEqual(analise.holm([0.2, 0.3]), [0.4, 0.4])   # monotonicidade

    def test_bootstrap_reprodutivel_e_contem_a_media(self):
        valores = [10.0, 12.0, 11.0, 13.0, 9.0, 10.5]
        a = analise.ic_bootstrap_media(valores, "x")
        self.assertEqual(a, analise.ic_bootstrap_media(valores, "x"))
        self.assertLess(a[0], statistics.fmean(valores))
        self.assertGreater(a[1], statistics.fmean(valores))

    def test_comparar(self):
        c = analise.comparar([110.0, 112.0, 108.0, 111.0], [100.0, 101.0, 99.0, 100.0], "t")
        self.assertAlmostEqual(c["diferenca"], 10.25)
        self.assertAlmostEqual(c["dif_rel_pct"], 10.25)
        self.assertLess(c["dif_ic_inf"], 10.25)
        self.assertGreater(c["dif_ic_sup"], 10.25)
        self.assertLess(c["welch_p"], 0.01)
        constante = analise.comparar([0.0, 0.0], [0.0, 0.0], "z")
        self.assertIsNone(constante["welch_p"])
        self.assertIsNone(constante["dif_rel_pct"])


class TesteFimAFim(unittest.TestCase):
    def test_analise_completa_sem_exclusao_por_resultado(self):
        with tempfile.TemporaryDirectory() as tmp:
            dados = Path(tmp) / "dados"
            criar_sessao(dados, "s1", "sessao-1", "L-DVMM", 2000.0)
            criar_sessao(dados, "s2", "sessao-2", "L-QEMU", 1800.0,
                         invalida="bloco02_pos02_N4")
            criar_sessao(dados, "s3", "sessao-3", "L-QEMU", 1810.0)
            criar_sessao(dados, "s4", "sessao-4", "L-DVMM", 2010.0)
            piloto = dados / "piloto"
            piloto.mkdir()
            (piloto / "configuracao_usada.json").write_text(
                json.dumps({"categoria": "piloto"}), encoding="utf-8")
            saida = Path(tmp) / "saida"
            meta, linhas = analise.analisar(dados, saida, gerar_figuras=True)

            self.assertEqual(meta["rodadas"], 24)
            self.assertEqual(meta["rodadas_validas"], 23)
            with (saida / "rodadas.csv").open(encoding="utf-8") as arq:
                rodadas = list(csv.DictReader(arq))
            self.assertEqual(len(rodadas), 24)          # a inválida é listada
            with (saida / "contagem.csv").open(encoding="utf-8") as arq:
                cont = {(c["backend"], c["N"]): c for c in csv.DictReader(arq)}
            self.assertEqual(cont[("L-QEMU", "4")]["validas"], "5")
            self.assertEqual(cont[("L-QEMU", "4")]["invalidas"], "1")
            with (saida / "comparacoes_backend.csv").open(encoding="utf-8") as arq:
                comp = [c for c in csv.DictReader(arq) if c["metrica"] == "eps_agregado"]
            self.assertEqual(len(comp), 2)
            self.assertTrue(all(c["k_holm"] == "2" for c in comp))
            self.assertTrue(all(float(c["diferenca"]) > 0 for c in comp))
            with (saida / "rq4_tendencia_N.csv").open(encoding="utf-8") as arq:
                rq4 = list(csv.DictReader(arq))
            n1 = [r for r in rq4 if r["N"] == "1"]
            self.assertTrue(all(float(r["eficiencia_worker_vs_N1"]) == 1.0 for r in n1))
            for nome in ("tabelas.md", "metadados.json", "skew.csv", "sessoes.csv",
                         "sessoes_diferencas.csv", "cpu_logica.csv",
                         "fig_eps_agregado.png", "fig_eps_agregado.svg",
                         "fig_eficiencia_worker.png", "fig_cpu_host.svg", "fig_ram_host.png",
                         "fig_diferenca_eps.png", "fig_diferenca_eps.svg"):
                self.assertTrue((saida / nome).exists(), nome)
            self.assertEqual(json.loads((saida / "metadados.json").read_text())
                             ["semente_bootstrap"], analise.SEMENTE_BOOTSTRAP)

    def test_rodada_valida_com_log_faltando_aborta(self):
        with tempfile.TemporaryDirectory() as tmp:
            dados = Path(tmp) / "dados"
            pasta = criar_sessao(dados, "s1", "sessao-1", "L-DVMM", 2000.0, blocos=1)
            (pasta / "bloco01_pos02_N4" / "container_002.log").unlink()
            with self.assertRaises(analise.FalhaAnalise):
                analise.analisar(dados, Path(tmp) / "saida", gerar_figuras=False)


if __name__ == "__main__":
    unittest.main()
