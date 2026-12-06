import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from scripts import checagem_retrospectiva_gate as retrospectiva


class TesteChecagemRetrospectiva(unittest.TestCase):
    def test_compara_proposta_reconstruida_com_baseline_sem_identidade(self):
        proposta = {
            "metrics": [
                {"metrica": "cpu_total_media_pct", "limite_reconstruido": 10},
                {"metrica": "cpu_total_desvio_pct", "limite_reconstruido": 3},
                {"metrica": "cpu_logica_max_media_pct", "limite_reconstruido": 20},
                {"metrica": "ram_disponivel_min_kib", "limite_reconstruido": 1000},
                {"metrica": "pswpin_total", "limite_reconstruido": 2},
                {"metrica": "pswpout_total", "limite_reconstruido": 5},
            ]
        }
        baseline = {
            "resumo": {
                "cpu_pct": {
                    "cpu_total_pct": {"media": 8, "desvio_padrao": 2},
                    "cpu0_pct": {"media": 10},
                    "cpu1_pct": {"media": 18},
                },
                "ram_disponivel_kib": {"minimo": 1200},
                "pswpin_delta_paginas": 1,
                "pswpout_delta_paginas": 6,
            }
        }

        linhas = retrospectiva.comparar(proposta, baseline)

        self.assertEqual(
            [linha["veredito"] for linha in linhas],
            ["PASS", "PASS", "PASS", "PASS", "PASS", "FAIL"],
        )

    def test_cli_somente_imprime_e_nao_cria_config(self):
        with tempfile.TemporaryDirectory() as temporario:
            pasta = Path(temporario)
            proposta = pasta / "proposta.json"
            baseline = pasta / "baseline.json"
            proposta.write_text(json.dumps({
                "limiares_propostos": {
                    "cpu_total_media_pct_max": 10,
                    "cpu_total_desvio_pct_max": 3,
                    "cpu_logica_mais_ocupada_media_pct_max": 20,
                    "ram_disponivel_min_kib": 1000,
                    "pswpin_max_paginas": 2,
                    "pswpout_max_paginas": 5,
                }
            }), encoding="utf-8")
            baseline.write_text(json.dumps({
                "resumo": {
                    "cpu_pct": {
                        "cpu_total_pct": {"media": 8, "desvio_padrao": 2},
                        "cpu0_pct": {"media": 18},
                    },
                    "ram_disponivel_kib": {"minimo": 1200},
                    "pswpin_delta_paginas": 1,
                    "pswpout_delta_paginas": 0,
                }
            }), encoding="utf-8")
            saida = StringIO()
            with redirect_stdout(saida):
                codigo = retrospectiva.principal([
                    str(proposta), str(baseline),
                    "--rotulo", "indicativo, outro backend",
                ])

            self.assertEqual(codigo, 0)
            self.assertIn("indicativo, outro backend", saida.getvalue())
            self.assertIn("Resource Saver ausente", saida.getvalue())
            self.assertIn("Identidade de código ausente", saida.getvalue())
            self.assertFalse((pasta / "config").exists())

    def test_metricas_ausentes_sao_indeterminadas(self):
        linhas = retrospectiva.comparar({}, {})

        self.assertEqual(len(linhas), 6)
        self.assertTrue(
            all(linha["veredito"] == "INDETERMINADO" for linha in linhas)
        )


if __name__ == "__main__":
    unittest.main()
