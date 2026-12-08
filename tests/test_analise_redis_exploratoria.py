import csv
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from scripts import analise_redis as primaria
from scripts import analise_redis_exploratoria as exploratoria
from scripts import figuras_redis
from scripts import verificar_redis_independente as verificador
from tests import redis_dados_sinteticos as sinteticos


def ler_csv(caminho):
    with Path(caminho).open(newline="", encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


class TestVerificadorRedis(unittest.TestCase):
    def test_recalcula_e_confere_contadores(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = sinteticos.criar_campanha(Path(tmp) / "dados", blocos=2)
            saida = Path(tmp) / "verificacao.csv"
            with redirect_stdout(io.StringIO()) as texto:
                codigo = verificador.main(["--dados", str(raiz), "--saida", str(saida)])
            self.assertEqual(codigo, 0, texto.getvalue())
            registros = ler_csv(saida)
            self.assertEqual(len(registros), 32)
            validas = [r for r in registros if r["valida_driver"] == "True"]
            self.assertEqual(len(validas), 31)
            self.assertTrue(all(r["passou"] == "True" for r in validas))
            self.assertTrue(all(float(r["dif_relativa"]) == 0 for r in validas))

    def test_falha_quando_hits_divergem_ou_ha_operacoes_demais_em_voo(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = sinteticos.criar_campanha(Path(tmp) / "dados", blocos=1, invalida=None)
            rodadas = sorted(raiz.glob("*/rodada_*_N4"))
            info = rodadas[0] / "par-2" / "redis-depois-medicao.txt"
            texto = info.read_text(encoding="utf-8")
            hits = int(texto.split("keyspace_hits:")[1].split()[0])
            info.write_text(texto.replace(f"keyspace_hits:{hits}", f"keyspace_hits:{hits + 50}"),
                            encoding="utf-8")
            r = verificador.verificar_rodada(rodadas[0])
            self.assertFalse(r["passou"])
            self.assertIn("calls", r["problemas"])
            self.assertIn("hits − ops = 50", r["problemas"])
            self.assertGreater(r["dif_relativa"], 0)
            with redirect_stdout(io.StringIO()):
                codigo = verificador.main(["--dados", str(raiz),
                                           "--saida", str(Path(tmp) / "v.csv")])
            self.assertEqual(codigo, 2)


class TestAnaliseRedisExploratoria(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        base = Path(cls.tmp.name)
        cls.raiz = sinteticos.criar_campanha(base / "dados", blocos=3)
        cls.primaria = base / "primaria"
        primaria.analisar(cls.raiz, cls.primaria)
        cls.saida = base / "exploratoria"
        cls.meta = exploratoria.analisar(cls.raiz, cls.saida)

    def test_saidas_deterministicas_byte_a_byte(self):
        outra = Path(self.tmp.name) / "exploratoria-b"
        exploratoria.analisar(self.raiz, outra)
        nomes = sorted(p.name for p in self.saida.iterdir())
        self.assertEqual(nomes, sorted(p.name for p in outra.iterdir()))
        self.assertIn("fig_latencia_p99.png", nomes)
        for nome in nomes:
            self.assertEqual((self.saida / nome).read_bytes(), (outra / nome).read_bytes(),
                             nome)

    def test_bonferroni_reproduz_o_ic_da_comparacao_primaria(self):
        primarias = {r["N"]: r for r in ler_csv(self.primaria / "comparacoes_primarias.csv")}
        for r in ler_csv(self.saida / "bonferroni_diferencas.csv"):
            p = primarias[r["N"]]
            self.assertEqual(r["dif_ic95_inf"], p["diferenca_ic95_inf"])
            self.assertEqual(r["dif_ic95_sup"], p["diferenca_ic95_sup"])
            self.assertLessEqual(float(r["dif_ic_bonf_inf"]), float(r["dif_ic95_inf"]))
            self.assertGreaterEqual(float(r["dif_ic_bonf_sup"]), float(r["dif_ic95_sup"]))
        sens = [r for r in ler_csv(self.saida / "sensibilidade_get.csv")
                if r["cenario"] == "todas_validas"]
        for r in sens:
            self.assertEqual(r["dif_ic95_inf"], primarias[r["N"]]["diferenca_ic95_inf"])
            self.assertEqual(r["welch_p_holm"], primarias[r["N"]]["welch_p_holm"])

    def test_latencia_recalculada_das_tabelas_txt(self):
        self.assertEqual(self.meta["latencia_txt_conferida"], self.meta["rodadas_validas"])
        rodadas = [r for r in ler_csv(self.saida / "rodadas_exploratoria.csv")
                   if r["valida"] == "True"]
        self.assertTrue(all(r["p99_ms_txt"] == "0.2" and r["p50_ms_txt"] == "0.1"
                            for r in rodadas))
        comp = [r for r in ler_csv(self.saida / "latencia_comparacoes.csv")
                if r["metrica"] == "p50_ms_txt"]
        self.assertTrue(all(r["welch_p"] == "" for r in comp))     # amostras constantes

    def test_latencia_txt_detecta_divergencia_com_o_json(self):
        rodada = next(self.raiz.glob("*/rodada_b01_*_N4"))
        copia = Path(self.tmp.name) / "copia_rodada"
        shutil.copytree(rodada, copia)
        metricas = copia / "par-3" / "metricas.json"
        dados = json.loads(metricas.read_text(encoding="utf-8"))
        dados["fases"]["medicao"]["p99_ms"] = 0.29
        metricas.write_text(json.dumps(dados), encoding="utf-8")
        r = exploratoria.latencia_txt(copia, 4)
        self.assertFalse(r["latencia_txt_conferida"])
        self.assertEqual(r["latencia_txt_falhas"], "par 3 p99")
        self.assertEqual(r["p99_ms_pior_par"], 0.29)

    def test_rodada_invalida_e_oscilacao_do_relogio(self):
        invalidas = ler_csv(self.saida / "invalidas.csv")
        self.assertEqual(len(invalidas), 1)
        self.assertEqual(invalidas[0]["sessao"], "S2")
        self.assertEqual(invalidas[0]["N"], "4")
        self.assertAlmostEqual(float(invalidas[0]["oscilacao_relogio_ms"]), 80.0)
        alinhamento = ler_csv(self.saida / "alinhamento.csv")
        self.assertTrue(all(float(r["oscilacao_relogio_max_ms"]) == 0 for r in alinhamento))

    def test_abba_e_sessao_como_unidade(self):
        m = {"redis-sessao-1": 10.0, "redis-sessao-2": 8.0, "redis-sessao-3": 9.0,
             "redis-sessao-4": 11.0}
        est = exploratoria.estimativas_abba(m)
        self.assertEqual(est["abba"], 2.0)
        self.assertEqual(est["par_S1_S2"], 2.0)
        self.assertEqual(est["par_S4_S3"], 2.0)
        self.assertEqual(est["degrau_2a_metade"], 1.0)
        unidade = exploratoria.sessao_como_unidade(m)
        self.assertEqual(unidade["diferenca"], 2.0)
        self.assertEqual(unidade["gl"], 2)
        self.assertAlmostEqual(unidade["ep"], 0.5 ** 0.5)     # variância 0,5 nos dois

    def test_primeira_rodada_e_carryover(self):
        carry = ler_csv(self.saida / "ram_carryover.csv")
        primeiras = [r for r in carry if r["n_anterior"] == "1ª da sessão"]
        self.assertEqual(sum(int(r["rodadas"]) for r in primeiras), 4)
        ram = ler_csv(self.saida / "ram_variacao_N1_N32.csv")
        self.assertEqual({r["rodadas"] for r in ram}, {"todas válidas", "sem 1ª da sessão"})


class TestFigurasRedis(unittest.TestCase):
    def test_figuras_a_partir_dos_csv_congelados(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = sinteticos.criar_campanha(Path(tmp) / "dados", blocos=2)
            entrada = Path(tmp) / "primaria"
            primaria.analisar(raiz, entrada)
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            arquivos = figuras_redis.figuras(entrada, a)
            figuras_redis.figuras(entrada, b)
            self.assertEqual(len(arquivos), 12)
            for nome in arquivos:
                self.assertEqual((a / nome).read_bytes(), (b / nome).read_bytes(), nome)


if __name__ == "__main__":
    unittest.main()
