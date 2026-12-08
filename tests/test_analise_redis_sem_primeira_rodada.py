import csv
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts import analise_redis as primaria
from scripts import analise_redis_sem_primeira_rodada as sem_primeira
from tests import redis_dados_sinteticos as sinteticos


def ler_csv(caminho):
    with caminho.open(encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


class TestSemPrimeiraRodada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        base = Path(cls.tmp.name)
        cls.raiz = sinteticos.criar_campanha(base / "dados", blocos=3)
        cls.primaria = base / "primaria"
        primaria.analisar(cls.raiz, cls.primaria)
        cls.saida = base / "saida"
        sem_primeira.analisar(cls.raiz, cls.saida)
        cls.tabela = ler_csv(cls.saida / sem_primeira.ARQUIVO)
        cls.excluidas = ler_csv(cls.saida / sem_primeira.ARQUIVO_EXCLUIDAS)

    def test_saidas_deterministicas_byte_a_byte(self):
        outra = Path(self.tmp.name) / "saida-b"
        sem_primeira.analisar(self.raiz, outra)
        for nome in (sem_primeira.ARQUIVO, sem_primeira.ARQUIVO_EXCLUIDAS):
            self.assertEqual((self.saida / nome).read_bytes(), (outra / nome).read_bytes(), nome)

    def test_retira_uma_rodada_por_sessao(self):
        self.assertEqual(Counter(r["sessao_id"] for r in self.excluidas),
                         Counter({s: 1 for s in ("redis-sessao-1", "redis-sessao-2",
                                                 "redis-sessao-3", "redis-sessao-4")}))
        retiradas = Counter((r["backend"], r["N"]) for r in self.excluidas)
        por_chave = {(r["metrica"], r["recorte"], r["N"]): r for r in self.tabela}
        for metrica, _, _ in sem_primeira.METRICAS:
            for n in primaria.NIVEIS_OFICIAIS:
                todas = por_chave[(metrica, "todas_validas", str(n))]
                sem = por_chave[(metrica, "sem_1a_rodada_da_sessao", str(n))]
                for backend in primaria.BACKENDS:
                    self.assertEqual(int(todas[f"n_{backend}"]) - int(sem[f"n_{backend}"]),
                                     retiradas[(backend, str(n))])

    def test_todas_validas_reproduz_a_comparacao_primaria(self):
        primarias = {r["N"]: r for r in ler_csv(self.primaria / "comparacoes_primarias.csv")}
        linhas = [r for r in self.tabela
                  if r["metrica"] == "get_s_redis_agregado" and r["recorte"] == "todas_validas"]
        self.assertEqual(len(linhas), len(primaria.NIVEIS_OFICIAIS))
        for r in linhas:
            p = primarias[r["N"]]
            self.assertEqual(r["dif_ic95_inf"], p["diferenca_ic95_inf"])
            self.assertEqual(r["dif_ic95_sup"], p["diferenca_ic95_sup"])
            self.assertEqual(r["welch_p_holm"], p["welch_p_holm"])

    def test_ram_em_mib_e_mediana_presente(self):
        r = next(l for l in self.tabela if l["metrica"] == "queda_ram_mib")
        self.assertEqual(r["unidade"], "MiB")
        self.assertNotIn("dif_rel_pct", {k for k, v in r.items() if v})
        self.assertTrue(r["mediana_L-DVMM"] and r["mediana_L-QEMU"])


if __name__ == "__main__":
    unittest.main()
