"""Latência do kit Redis Windows pela tabela .txt do memtier (formato real)."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts import redis_latencia as lat
from scripts.windows import latencia_win as lw
from scripts.windows import recalcular_latencia_win as rec

# Tabela no formato do .txt do memtier 2.5.1 (hdr_percentiles_print, CLASSIC):
# cabeçalho, linha vazia, linhas com 4 colunas, a última (100 %) sem
# 1/(1-Percentile), e o rodapé de três linhas "#[...]". 1000 operações.
TXT_REAL = """       Value   Percentile   TotalCount 1/(1-Percentile)

        0.05     0.000000            3         1.00
        0.08     0.100000          121         1.11
        0.09     0.200000          262         1.25
        0.10     0.300000          389         1.43
        0.10     0.400000          389         1.67
        0.11     0.500000          541         2.00
        0.12     0.550000          610         2.22
        0.13     0.600000          688         2.50
        0.14     0.650000          731         2.86
        0.15     0.700000          780         3.33
        0.16     0.750000          822         4.00
        0.17     0.800000          866         5.00
        0.18     0.850000          905         6.67
        0.19     0.900000          941        10.00
        0.21     0.950000          962        20.00
        0.24     0.975000          976        40.00
        0.27     0.987500          988        80.00
        0.30     0.993750          994       160.00
        0.35     0.996875          997       320.00
        0.41     0.998437          999       640.00
        0.62     1.000000         1000
#[Mean    =        0.123, StdDeviation   =        0.051]
#[Max     =        0.615, Total count    =         1000]
#[Buckets =           22, SubBuckets     =         2048]
"""
# Início do .hgrm real do memtier 2.5.1: log de intervalos com histogramas compactados.
HGRM_REAL = """#[StartTime: 1767100000.000 (seconds since epoch), Tue Dec 30 12:00:00 2026]
"StartTimestamp","Interval_Length","Interval_Max","Interval_Compressed_Histogram"
0.000,1.000,0.615,HISTFAAAACl4nJNpmSzMwMDAzQABzFCaEUzOm7GgxgVggQ...
"""


def criar_par(pasta, i, p50=0.110, p99=0.300, ops=1000, txt=TXT_REAL):
    par = Path(pasta) / f"par-{i}"
    par.mkdir(parents=True)
    (par / lw.ARQUIVO_TXT).write_text(txt, encoding="utf-8")
    (par / "medicao-latencia_GET_command_run_1.hgrm").write_text(HGRM_REAL, encoding="utf-8")
    (par / "metricas.json").write_text(json.dumps({"fases": {"medicao": {
        "p50_ms": p50, "p99_ms": p99, "ops_get": ops, "ops_s": ops / 60,
        "get_bem_sucedidos_s": ops / 60}}}), encoding="utf-8")
    return {"par": i, "pasta": par, "p50_ms": p50, "p99_ms": p99, "ops_get": ops}


class TestLeituraTxt(unittest.TestCase):
    def test_defeito_do_linux_reproduzido(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = lat.latencia_rodada([criar_par(tmp, 1)])
            self.assertFalse(r["confiavel"])
            self.assertIn("Linha inesperada", r["erros"][0])

    def test_txt_confiavel_e_conferido(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = lw.latencia_rodada_txt([criar_par(tmp, 1), criar_par(tmp, 2)])
            self.assertTrue(r["confiavel"], r["erros"])
            self.assertEqual(r["p50_ms_agregado"], 0.11)
            self.assertEqual(r["p99_ms_agregado"], 0.30)
            self.assertEqual(r["operacoes_agregadas"], 2000)
            c = r["conferencia_por_par"]["1"]
            self.assertEqual((c["arquivo"], c["operacoes_txt"], c["ops_get"]),
                             (lw.ARQUIVO_TXT, 1000, 1000))

    def test_folga_de_duas_casas(self):
        # JSON 0,304 com .txt 0,30: dentro de 0,0055 ms; com a folga do Linux (0,001), não.
        with tempfile.TemporaryDirectory() as tmp:
            par = criar_par(tmp, 1, p99=0.304)
            self.assertTrue(lw.latencia_rodada_txt([par])["confiavel"])
            hist = lat.contagens(lat.ler_hgrm(TXT_REAL))
            self.assertFalse(lat.conferir_par(hist, 0.110, 0.304)["p99"]["ok"])

    def test_divergencias_derrubam_so_a_latencia(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = lw.latencia_rodada_txt([criar_par(tmp, 1, p99=0.50)])
            self.assertFalse(r["confiavel"])
            self.assertIn("diverge do JSON", r["erros"][0])
        with tempfile.TemporaryDirectory() as tmp:
            r = lw.latencia_rodada_txt([criar_par(tmp, 1, ops=999)])
            self.assertIn("999", r["erros"][0])
        with tempfile.TemporaryDirectory() as tmp:
            par = criar_par(tmp, 1)
            (par["pasta"] / lw.ARQUIVO_TXT).unlink()
            r = lw.latencia_rodada_txt([par])
            self.assertFalse(r["confiavel"])
            self.assertIsNone(r["p99_ms_agregado"])

    def test_metricas_da_rodada_trocam_so_a_latencia(self):
        with tempfile.TemporaryDirectory() as tmp:
            criar_par(tmp, 1)
            rodada = SimpleNamespace(pares=[SimpleNamespace(numero=1)],
                                     pasta_par=lambda p: Path(tmp) / f"par-{p.numero}")
            linux = {"throughput": {"get_s_redis_agregado": 16.7}, "latencia": {"confiavel": False}}
            m = lw.metricas_rodada_win(rodada, linux)
            self.assertTrue(m["latencia"]["confiavel"])
            self.assertEqual(m["throughput"], linux["throughput"])


class TestRecalculo(unittest.TestCase):
    def piloto(self, base):
        piloto = Path(base) / "PILOTO_redis_W-DVMM_20261230_120000"
        piloto.mkdir()
        (piloto / "sessao_piloto.json").write_text("{}", encoding="utf-8")
        for ordem, n, valida in ((1, 1, True), (2, 4, True), (3, 16, False)):
            pasta = piloto / f"piloto_pos{ordem:02d}_N{n}"
            pasta.mkdir()
            for i in range(1, (n if valida else 0) + 1):
                criar_par(pasta, i)
            (pasta / "resultado_rodada.json").write_text(json.dumps({
                "rodada": pasta.name, "n": n, "valida": valida,
                "metricas": {"latencia": {"confiavel": False}}}), encoding="utf-8")
        return piloto

    def hashes(self, pasta):
        return {p: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(pasta.rglob("*")) if p.is_file()}

    def test_so_leitura_e_saida_nova(self):
        with tempfile.TemporaryDirectory() as tmp:
            piloto = self.piloto(tmp)
            antes = self.hashes(piloto)
            saida = Path(tmp) / "recalc"
            self.assertEqual(rec.principal([str(piloto), "--saida", str(saida)]), 0)
            self.assertEqual(self.hashes(piloto), antes)       # originais intactos
            dados = json.loads((saida / "latencia_recalculada.json").read_text(encoding="utf-8"))
            linhas = {r["n"]: r for r in dados["rodadas"]}
            self.assertTrue(linhas[1]["confiavel"] and linhas[4]["confiavel"])
            self.assertEqual(linhas[4]["p99_ms_agregado"], 0.30)
            self.assertFalse(linhas[16]["confiavel"])
            self.assertIn("rodada inválida", linhas[16]["erros"])
            self.assertIn("piloto_pos02_N4/par-4/" + lw.ARQUIVO_TXT,
                          (saida / "entradas_sha256.txt").read_text(encoding="utf-8"))
            for nome in ("latencia_recalculada.csv", "SHA256SUMS"):
                self.assertTrue((saida / nome).is_file())
            with self.assertRaises(ValueError):           # não sobrescreve
                rec.principal([str(piloto), "--saida", str(saida)])

    def test_saida_no_repositorio_recusada(self):
        with tempfile.TemporaryDirectory() as tmp:
            piloto = self.piloto(tmp)
            with self.assertRaises(ValueError):
                rec.principal([str(piloto), "--saida", str(rec.RAIZ / "resultados" / "x")])

    def test_pasta_que_nao_e_piloto(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(rec.principal([tmp]), 2)


if __name__ == "__main__":
    unittest.main()
