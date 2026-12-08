import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts import analise_redis as analise


def criar_sessao(raiz, sessao_id, backend, valores, *, invalida_n=None):
    pasta = raiz / f"{sessao_id}_dados"
    pasta.mkdir(parents=True)
    (pasta / "configuracao_sessao.json").write_text(json.dumps({
        "categoria": "oficial",
        "backend_declarado": backend,
        "semente": 20270101,
        "sessao": {"sessao_id": sessao_id},
    }), encoding="utf-8")
    for posicao, (n, valor) in enumerate(sorted(valores.items()), 1):
        rodadas = [(1, True)]
        if n == invalida_n:
            rodadas.append((2, False))
        for bloco, valida in rodadas:
            rodada = pasta / f"rodada_b{bloco:02d}_p{posicao:02d}_N{n}"
            rodada.mkdir()
            (rodada / "resultado_rodada.json").write_text(json.dumps({
                "rodada": rodada.name,
                "bloco": bloco,
                "posicao": posicao,
                "n": n,
                "valida": valida,
                "status": "valida" if valida else "invalida",
                "categorias_falha": [] if valida else ["falha_infraestrutura"],
                "janela_vm": {"dispersao_inicio_ms": 10, "sobreposicao_ms": 59990},
                "metricas": {
                    "throughput": {"get_s_redis_agregado": valor},
                    "latencia": {"confiavel": True, "p99_ms_agregado": 0.5},
                },
                "host": {
                    "carga": {
                        "cpu_pct": {"cpu_total_pct": {"media": 40.0}},
                        "ram_disponivel_kib": {"minimo": 6000.0},
                    },
                    "baseline_rodada": {
                        "cpu_pct": {"cpu_total_pct": {"media": 10.0}},
                    },
                },
                "ram_host": {
                    "ram_disponivel_media_kib_baseline": 10000.0,
                    "queda_ram_kib_carga": 4000.0,
                    "ram_disponivel_min_kib_por_fase": {
                        "criacao": 9000.0,
                        "aquecimento": 8000.0,
                        "recuperacao": 7000.0,
                    },
                    "ram_disponivel_fim_recuperacao_kib": 7500.0,
                    "n_anterior": None,
                },
            }), encoding="utf-8")


class TestAnaliseRedis(unittest.TestCase):
    def _dados_sinteticos(self, raiz):
        for backend, bases in (("L-DVMM", (1000.0, 1100.0)),
                               ("L-QEMU", (900.0, 950.0))):
            for indice, base in enumerate(bases, 1):
                sid = f"sessao-{backend}-{indice}"
                valores = {n: base * n for n in analise.NIVEIS_OFICIAIS}
                criar_sessao(raiz, sid, backend, valores,
                             invalida_n=1 if backend == "L-DVMM" and indice == 1 else None)

    def test_pipeline_e_saidas_deterministicas_com_dados_sinteticos(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp) / "dados"
            raiz.mkdir()
            self._dados_sinteticos(raiz)
            out_a, out_b = Path(tmp) / "saida-a", Path(tmp) / "saida-b"
            meta, linhas = analise.analisar(raiz, out_a)
            meta_b, _ = analise.analisar(raiz, out_b)

            self.assertEqual(meta, meta_b)
            self.assertEqual(meta["rodadas"], 17)
            self.assertEqual(meta["rodadas_validas"], 16)
            self.assertEqual(len(linhas), 17)
            with (out_a / "contagem.csv").open(encoding="utf-8") as arquivo:
                contagem = list(csv.DictReader(arquivo))
            c = next(row for row in contagem
                     if row["backend"] == "L-DVMM" and row["N"] == "1")
            self.assertEqual((c["tentativas"], c["validas"], c["invalidas"]),
                             ("3", "2", "1"))

            with (out_a / "comparacoes_primarias.csv").open(encoding="utf-8") as arquivo:
                comp = list(csv.DictReader(arquivo))
            self.assertEqual(len(comp), 4)
            self.assertTrue(all(float(row["diferenca_media"]) > 0 for row in comp))
            self.assertTrue(all(float(row["diferenca_ic95_inf"]) > 0 for row in comp))
            self.assertTrue(all(row["welch_p_holm"] for row in comp))

            with (out_a / "resumo_backend_N.csv").open(encoding="utf-8") as arquivo:
                resumo = list(csv.DictReader(arquivo))
            cpu = next(row for row in resumo if row["metrica"] == "cpu_total_delta_pp"
                       and row["backend"] == "L-DVMM" and row["N"] == "1")
            self.assertEqual(float(cpu["media"]), 30.0)
            with (out_a / "sessoes.csv").open(encoding="utf-8") as arquivo:
                sessoes = list(csv.DictReader(arquivo))
            self.assertEqual(len(sessoes), 16)
            self.assertTrue(all(row["n_rodadas_validas"] == "1" for row in sessoes))

            nomes = sorted(path.name for path in out_a.iterdir())
            self.assertEqual(nomes, sorted(path.name for path in out_b.iterdir()))
            for nome in nomes:
                self.assertEqual((out_a / nome).read_bytes(), (out_b / nome).read_bytes(),
                                 nome)

    def test_sessao_com_rodada_valida_sem_metrica_primaria_falha(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            pasta = raiz / "sessao"
            pasta.mkdir()
            (pasta / "configuracao_sessao.json").write_text(json.dumps({
                "categoria": "oficial", "backend_declarado": "L-DVMM",
                "sessao": {"sessao_id": "s1"},
            }), encoding="utf-8")
            rodada = pasta / "rodada_b01_p01_N1"
            rodada.mkdir()
            (rodada / "resultado_rodada.json").write_text(
                json.dumps({"n": 1, "valida": True}), encoding="utf-8")
            sessoes = analise.descobrir_sessoes(raiz)
            with self.assertRaises(analise.FalhaAnalise):
                analise.ler_rodadas(sessoes)


if __name__ == "__main__":
    unittest.main()
