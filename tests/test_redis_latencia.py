"""Latência agregada por soma de histogramas (sem Docker)."""

import tempfile
import unittest
from pathlib import Path

from scripts import redis_latencia as lat


def hgrm(linhas):
    """linhas: [(valor_ms, percentil, acumulada)]; a última sem 1/(1-p)."""
    texto = ["       Value     Percentile TotalCount 1/(1-Percentile)", ""]
    for i, (valor, percentil, acumulada) in enumerate(linhas):
        sufixo = "" if i == len(linhas) - 1 else f" {1 / (1 - percentil):14.2f}"
        texto.append(f"{valor:12.3f} {percentil:14.12f} {acumulada:10d}{sufixo}")
    total = linhas[-1][2]
    texto += [f"#[Mean    =        0.200, StdDeviation   =        0.050]",
              f"#[Max     = {linhas[-1][0]:12.3f}, Total count    = {total:12d}]",
              "#[Buckets =           27, SubBuckets     =         2048]"]
    return "\n".join(texto) + "\n"


class TestLatencia(unittest.TestCase):
    def test_le_hgrm_com_cabecalho_rodape_e_ultima_linha_curta(self):
        texto = hgrm([(0.05, 0.0, 1), (0.1, 0.5, 500), (0.4, 0.99, 990), (0.5, 1.0, 1000)])
        self.assertEqual(lat.ler_hgrm(texto), [(0.05, 1), (0.1, 500), (0.4, 990), (0.5, 1000)])
        self.assertEqual(lat.contagens(lat.ler_hgrm(texto)),
                         [(0.05, 1), (0.1, 499), (0.4, 490), (0.5, 10)])

    def test_rejeita_hgrm_vazio_fora_de_ordem_ou_estranho(self):
        for texto in ("", hgrm([(0.2, 0.5, 5), (0.1, 1.0, 10)]), "abc def\n"):
            with self.subTest(texto=texto[:20]), self.assertRaises(ValueError):
                lat.ler_hgrm(texto)

    def test_percentil_agregado_nao_e_media_dos_percentis(self):
        par_a = [(1.0, 900), (10.0, 100)]   # p99 = 10
        par_b = [(2.0, 100)]                # p99 = 2
        soma = lat.somar([par_a, par_b])
        self.assertEqual(lat.percentil(par_a, 0.99), 10.0)
        self.assertEqual(lat.percentil(par_b, 0.99), 2.0)
        self.assertEqual(lat.percentil(soma, 0.99), 10.0)  # média dos p99 daria 6
        self.assertEqual(lat.percentil(soma, 0.50), 1.0)
        with self.assertRaises(ValueError):
            lat.percentil(soma, 0)

    def test_conferencia_detecta_unidade_errada(self):
        histograma = lat.contagens(lat.ler_hgrm(
            hgrm([(100.0, 0.0, 1), (100.0, 0.5, 500), (400.0, 0.99, 990), (500.0, 1.0, 1000)])))
        conferencia = lat.conferir_par(histograma, 0.1, 0.4)  # JSON em ms, .hgrm em µs
        self.assertFalse(conferencia["p50"]["ok"])
        self.assertFalse(conferencia["p99"]["ok"])

    def test_fixture_n1_soma_bate_com_json_dentro_da_resolucao(self):
        """N=1: a 'soma' de um só histograma precisa reproduzir o p50/p99 do JSON.

        Fixture sintética no formato do memtier 2.5.1: valores em ms com 3 casas;
        o JSON traz o valor do HDR na posição round(q·total) (hdr_value_at_percentile).
        """
        amostras = sorted([0.081] * 300 + [0.095] * 400 + [0.112] * 250 + [0.250] * 45
                          + [0.731] * 5)
        total = len(amostras)
        grade, vistos = [], 0
        for valor in sorted(set(amostras)):
            vistos += amostras.count(valor)
            grade.append((valor, vistos / total, vistos))
        json_p50 = amostras[int(0.50 * total + 0.5) - 1]
        json_p99 = amostras[int(0.99 * total + 0.5) - 1]
        historico = lat.contagens(lat.ler_hgrm(hgrm(grade)))
        somado = lat.somar([historico])
        conferencia = lat.conferir_par(somado, json_p50, json_p99)
        self.assertTrue(conferencia["p50"]["ok"] and conferencia["p99"]["ok"], conferencia)
        self.assertEqual(lat.percentil(somado, 0.50), json_p50)
        self.assertEqual(lat.percentil(somado, 0.99), json_p99)

    def test_conferencia_aceita_valor_entre_linhas_da_grade(self):
        # Grade grossa: entre 0.100 e 0.400 não há linhas impressas.
        histograma = [(0.1, 500), (0.4, 490), (0.5, 10)]
        conferencia = lat.conferir_par(histograma, 0.1, 0.37)
        self.assertEqual(conferencia["p99"]["faixa_hgrm_ms"], [0.1, 0.4])
        self.assertTrue(conferencia["p99"]["ok"])
        self.assertFalse(lat.conferir_par(histograma, 0.1, 0.402)["p99"]["ok"])
        self.assertFalse(lat.conferir_par(histograma, 0.1, 0.098)["p99"]["ok"])

    def test_posicoes_em_aritmetica_inteira(self):
        # Em float, 0.07 * 100 = 7.000000000000001 e ceil daria 8.
        self.assertEqual(lat.posicao_teto(0.07, 100), 7)
        self.assertEqual(lat.posicao_teto(0.99, 1001), 991)      # 990,99 -> 991
        self.assertEqual(lat.posicao_arredondada(0.99, 1001), 991)
        self.assertEqual(lat.posicao_arredondada(0.5, 3), 2)      # 1,5 -> 2 (meio para cima)
        self.assertEqual(lat.percentil([(v, 1) for v in range(1, 101)], 0.07), 7)

    def test_p50_p99_ausentes_ou_nan_nao_levantam_excecao(self):
        histograma = [(0.1, 500), (0.4, 490), (0.5, 10)]
        for p50, p99 in ((None, 0.4), (0.1, float("nan")), ("0.1", 0.4)):
            with self.subTest(p50=p50, p99=p99):
                conferencia = lat.conferir_par(histograma, p50, p99)
                self.assertFalse(conferencia["p50"]["ok"] and conferencia["p99"]["ok"])
        with tempfile.TemporaryDirectory() as raiz:
            pasta = Path(raiz) / "par-1"
            pasta.mkdir()
            (pasta / "medicao-latencia_GET_command_run_1.hgrm").write_text(hgrm([
                (0.05, 0.0, 1), (0.1, 0.5, 500), (0.4, 0.99, 990), (0.5, 1.0, 1000)]))
            resultado = lat.latencia_rodada([{"par": 1, "pasta": pasta, "p50_ms": 0.1,
                                              "p99_ms": None, "ops_get": 1000}])
            self.assertFalse(resultado["confiavel"])

    def test_operacoes_do_hgrm_diferentes_do_memtier_tornam_latencia_nao_confiavel(self):
        with tempfile.TemporaryDirectory() as raiz:
            pasta = Path(raiz) / "par-1"
            pasta.mkdir()
            (pasta / "medicao-latencia_GET_command_run_1.hgrm").write_text(hgrm([
                (0.05, 0.0, 1), (0.1, 0.5, 500), (0.4, 0.99, 990), (0.5, 1.0, 1000)]))
            par = {"par": 1, "pasta": pasta, "p50_ms": 0.1, "p99_ms": 0.4, "ops_get": 1000}
            self.assertTrue(lat.latencia_rodada([par])["confiavel"])
            resultado = lat.latencia_rodada([dict(par, ops_get=1016)])
            self.assertFalse(resultado["confiavel"])
            self.assertIn("1000 operações, memtier com 1016", resultado["erros"][0])

    def test_latencia_rodada_com_arquivos_e_sem_arquivo(self):
        with tempfile.TemporaryDirectory() as raiz:
            pares = []
            for numero, (p50, p99, ops) in enumerate(((0.1, 0.4, 1000), (0.2, 0.8, 3000)), 1):
                pasta = Path(raiz) / f"par-{numero}"
                pasta.mkdir()
                (pasta / "medicao-latencia_GET_command_run_1.hgrm").write_text(hgrm([
                    (p50 / 2, 0.0, 1), (p50, 0.5, ops // 2), (p99, 0.99, ops * 99 // 100),
                    (p99 * 1.2, 1.0, ops)]))
                (pasta / "medicao-latencia_FULL_RUN_1.hgrm").write_text("ignorado")
                pares.append({"par": numero, "pasta": pasta, "p50_ms": p50, "p99_ms": p99,
                              "ops_get": ops})
            resultado = lat.latencia_rodada(pares)
            self.assertTrue(resultado["confiavel"], resultado["erros"])
            self.assertEqual(resultado["operacoes_agregadas"], 4000)
            self.assertEqual(resultado["p50_ms_agregado"], 0.2)   # par 2 pesa 3x
            self.assertEqual(resultado["p99_ms_agregado"], 0.8)
            self.assertEqual(resultado["p99_ms_pior_par"], 0.8)
            self.assertAlmostEqual(resultado["p99_ms_mediana_pares"], 0.6)

            for arquivo in (Path(raiz) / "par-2").glob("*.hgrm"):
                arquivo.unlink()
            resultado = lat.latencia_rodada(pares)
            self.assertFalse(resultado["confiavel"])
            self.assertIsNone(resultado["p99_ms_agregado"])
            self.assertIn("par 2", resultado["erros"][0])

    def test_escolha_de_arquivo_ambigua_e_recusada(self):
        with tempfile.TemporaryDirectory() as raiz:
            for nome in ("medicao-latencia_GET_a.hgrm", "medicao-latencia_GET_b.hgrm"):
                (Path(raiz) / nome).write_text("")
            with self.assertRaisesRegex(ValueError, "Mais de um"):
                lat.escolher_arquivo(raiz)


if __name__ == "__main__":
    unittest.main()
