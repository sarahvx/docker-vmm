import unittest

from scripts import baseline, calibrar_baseline


def identidade_teste():
    return {
        "commit": "abc123",
        "worktree_limpo": True,
        "arquivos_sha256": {
            arquivo: "a" * 64
            for arquivo in baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
        },
        "versao_python": "Python 3.12.0",
    }


class TestCalibracaoBaseline(unittest.TestCase):
    @staticmethod
    def baselines():
        baselines = []
        ram_minima = [1000, 900, 1100, 950, 1050, 1025, 975, 1200]
        for indice in range(8):
            baselines.append({
                "backend": "L-DVMM",
                "identidade_codigo": identidade_teste(),
                "resource_saver": "inativo",
                "codigo_coletor": 0,
                "suficiencia": {"estado": True},
                "resumo": {
                    "cpu_pct": {
                        "cpu_total_pct": {
                            "media": 10 + indice,
                            "desvio_padrao": 1 + indice,
                        },
                        "cpu0_pct": {"media": 20 + indice},
                        "cpu1_pct": {"media": 30 + indice},
                    },
                    "ram_disponivel_kib": {"minimo": ram_minima[indice]},
                    "pswpin_delta_paginas": 1 + indice,
                    "pswpout_delta_paginas": 2 + indice,
                },
                "processos_top15": {
                    "top15_ram": [{"pid": indice, "rss_kib": 100 + indice}]
                },
            })
        return baselines

    def test_proposta_v1_tem_seis_metricas_e_margens_aprovadas(self):
        proposta = calibrar_baseline.gerar_proposta(self.baselines(), "L-DVMM")
        limiares = proposta["limiares_propostos"]

        self.assertEqual(proposta["tipo"], "proposta_nao_oficial")
        self.assertEqual(proposta["regra"], "v1")
        self.assertEqual(proposta["k"], 8)
        self.assertEqual(limiares["cpu_total_media_pct_max"], 22.25)
        self.assertEqual(limiares["cpu_total_desvio_pct_max"], 11.0)
        self.assertEqual(limiares["cpu_logica_mais_ocupada_media_pct_max"], 47.25)
        self.assertEqual(limiares["ram_disponivel_min_kib"], 810)
        self.assertEqual(limiares["pswpin_max_paginas"], 110.0)
        self.assertEqual(limiares["pswpout_max_paginas"], 111.25)
        self.assertEqual(len(limiares) - 2, 6)
        self.assertEqual(proposta["k"], 8)
        self.assertEqual(proposta["quantidade_baselines_exigida"], 8)
        self.assertEqual(proposta["identidade_codigo_coleta"], identidade_teste())
        self.assertEqual(proposta["leave_one_out"]["total"], 8)
        self.assertEqual(proposta["leave_one_out"]["reprovadas"], 0)
        self.assertEqual(proposta["leave_one_out"]["taxa_falsa_reprovacao"], 0)
        self.assertIn("não entram", proposta["processos_top15"]["uso"])

    def test_processo_nao_participa_dos_limites_ou_leave_one_out(self):
        baselines = self.baselines()
        primeira = calibrar_baseline.gerar_proposta(baselines, "L-DVMM")
        baselines[0]["processos_top15"] = {
            "top15_ram": [{"pid": -99, "rss_kib": 99_999_999}]
        }
        segunda = calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

        self.assertEqual(primeira["limiares_propostos"], segunda["limiares_propostos"])
        self.assertEqual(
            primeira["leave_one_out"]["resultados"],
            segunda["leave_one_out"]["resultados"],
        )

    def test_leave_one_out_identifica_baseline_extremo(self):
        baselines = self.baselines()
        baselines[-1]["resumo"]["cpu_pct"]["cpu_total_pct"]["media"] = 100

        proposta = calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

        self.assertEqual(proposta["leave_one_out"]["reprovadas"], 1)
        self.assertEqual(proposta["leave_one_out"]["taxa_falsa_reprovacao"], 0.125)
        self.assertEqual(
            proposta["leave_one_out"]["resultados"][-1]["motivos"],
            ["cpu_total_media_pct"],
        )

    def test_regra_v1_exige_exatamente_oito_baselines(self):
        baselines = self.baselines()
        with self.assertRaisesRegex(ValueError, "exatamente 8"):
            calibrar_baseline.gerar_proposta(baselines[:7], "L-DVMM")
        with self.assertRaisesRegex(ValueError, "exatamente 8"):
            calibrar_baseline.gerar_proposta(baselines + baselines[:1], "L-DVMM")

    def test_rejeita_baseline_insuficiente_ou_de_outro_backend(self):
        baselines = self.baselines()
        baselines[0]["suficiencia"]["estado"] = False
        with self.assertRaisesRegex(ValueError, "sem amostragem suficiente"):
            calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

        baselines = self.baselines()
        baselines[0]["backend"] = "L-QEMU"
        with self.assertRaisesRegex(ValueError, "backend ausente ou diferente"):
            calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

    def test_identidade_deve_ser_limpa_e_coincidir_nos_oito_baselines(self):
        baselines = self.baselines()
        baselines[-1]["identidade_codigo"]["commit"] = "outro-commit"
        with self.assertRaisesRegex(ValueError, "identidade de código diverge"):
            calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

        baselines = self.baselines()
        baselines[0]["identidade_codigo"]["worktree_limpo"] = False
        baselines[0]["identidade_codigo"]["worktree_status_porcelain"] = [
            " M scripts/orchestrator.py"
        ]
        with self.assertRaisesRegex(ValueError, "worktree suja"):
            calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

    def test_topologia_e_resource_saver_devem_coincidir(self):
        baselines = self.baselines()
        baselines[0]["resumo"]["cpu_pct"]["cpu2_pct"] = {"media": 15}
        with self.assertRaisesRegex(ValueError, "topologia lógica diverge"):
            calibrar_baseline.gerar_proposta(baselines, "L-DVMM")

        baselines = self.baselines()
        baselines[0]["resource_saver"] = "ativo"
        with self.assertRaisesRegex(ValueError, "Resource Saver diverge"):
            calibrar_baseline.gerar_proposta(baselines, "L-DVMM")


if __name__ == "__main__":
    unittest.main()
