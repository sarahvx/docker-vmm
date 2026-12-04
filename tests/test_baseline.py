import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import baseline


class TestBaseline(unittest.TestCase):
    def setUp(self):
        self.temporario = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporario.cleanup)
        self.pasta = Path(self.temporario.name)

    def gravar_janela(self, amostras=58, *, duracao_s=60, evento_fim=True, alterar=None):
        eventos = self.pasta / "eventos_host.csv"
        with eventos.open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.writer(arquivo)
            escritor.writerow(("rodada", "evento", "epoch_ns", "monotonic_ns", "worker", "detalhe"))
            escritor.writerow(("sessao", "baseline_inicio", 1, 0, "", ""))
            if evento_fim:
                escritor.writerow(("sessao", "baseline_fim", 2, duracao_s * 1_000_000_000, "", ""))

        campos = (
            "tipo_amostra", "monotonic_ns", "intervalo_s", "cpu_total_pct",
            "cpu0_pct", "ram_disponivel_kib", "swap_usada_kib",
            "pswpin_delta_paginas", "pswpout_delta_paginas",
            "prazos_periodicos_pulados", "amostra_com_valores_invalidos", "deltas_invalidos",
        )
        with (self.pasta / "host.csv").open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.DictWriter(arquivo, fieldnames=campos)
            escritor.writeheader()
            for indice in range(amostras):
                amplitude_ns = (duracao_s - 2) * 1_000_000_000
                timestamp = round(
                    1_000_000_000 + indice * amplitude_ns / max(amostras - 1, 1)
                )
                linha = {
                    "tipo_amostra": "periodica",
                    "monotonic_ns": timestamp,
                    "intervalo_s": "",
                    "cpu_total_pct": 12.5,
                    "cpu0_pct": 20.0,
                    "ram_disponivel_kib": 2_000_000,
                    "swap_usada_kib": 3_000_000,
                    "pswpin_delta_paginas": 0,
                    "pswpout_delta_paginas": 0,
                    "prazos_periodicos_pulados": 0,
                    "amostra_com_valores_invalidos": "False",
                    "deltas_invalidos": "",
                }
                if indice and amostras > 1:
                    anterior = round(
                        1_000_000_000 + (indice - 1) * amplitude_ns / (amostras - 1)
                    )
                    linha["intervalo_s"] = (timestamp - anterior) / 1e9
                if alterar:
                    alterar(indice, linha)
                escritor.writerow(linha)

    def test_suficiencia_por_cobertura_com_58_amostras(self):
        self.gravar_janela()

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertIs(resultado["estado"], True)
        self.assertEqual(resultado["amostras"], 58)
        self.assertEqual(resultado["tolerancia_cadencia_s"], 1.05)

    def test_suficiencia_falha_com_prazo_pulado(self):
        self.gravar_janela(alterar=lambda i, linha: linha.update(
            prazos_periodicos_pulados=1 if i == 20 else 0
        ))

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertIs(resultado["estado"], False)
        self.assertIn("há prazos periódicos pulados", resultado["motivos"])

    def test_suficiencia_de_baseline_curto_usa_piso_da_duracao(self):
        self.gravar_janela(amostras=19, duracao_s=20)

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim", duracao_s=20
        )

        self.assertIs(resultado["estado"], True)
        self.assertEqual(resultado["amostras_minimas"], 18)

    def test_suficiencia_reprova_campo_de_qualidade_invalido(self):
        self.gravar_janela(alterar=lambda i, linha: linha.update(
            prazos_periodicos_pulados="x" if i == 20 else 0
        ))

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertIs(resultado["estado"], False)
        self.assertIn("há campos de qualidade ausentes ou inválidos", resultado["motivos"])

    def test_suficiencia_nao_avaliavel_sem_marcador(self):
        self.gravar_janela(evento_fim=False)

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertEqual(resultado["estado"], "nao_avaliavel")

    def test_gate_sem_limiares_fica_nao_calibrado(self):
        resultado = baseline.avaliar_gate_sessao(
            {"cpu_pct": {}}, {"estado": True}, "inativo"
        )

        self.assertEqual(resultado["estado"], "nao_calibrado")

    def test_gate_calibrado_exige_topologia_logica_completa(self):
        resumo = {
            "cpu_pct": {
                "cpu_total_pct": {"media": 12.5, "desvio_padrao": 0.0},
                "cpu0_pct": {"media": 20.0, "desvio_padrao": 0.0},
            },
            "ram_disponivel_kib": {"minimo": 2_000_000},
            "swap_usada_kib": {"maximo": 3_000_000},
            "pswpin_delta_paginas": 0,
            "pswpout_delta_paginas": 0,
        }
        limiares = {
            "cpu_total_media_pct_max": 15,
            "cpu_total_desvio_pct_max": 2,
            "ram_disponivel_min_kib": 1_000_000,
            "swap_usada_max_kib": 4_000_000,
            "pswpin_max_paginas": 0,
            "pswpout_max_paginas": 0,
            "resource_saver_esperado": "inativo",
            "cpu_logicas": {},
        }

        resultado = baseline.avaliar_gate_sessao(
            resumo, {"estado": True}, "inativo", limiares
        )

        self.assertEqual(resultado["estado"], "nao_calibrado")
        self.assertIn("topologia lógica observada diverge dos limiares calibrados",
                      resultado["motivos"])

    def test_piloto_e_oficial_usam_diretorios_separados(self):
        piloto = baseline.pasta_categoria(self.pasta, "piloto", "testes_basicos")
        oficial = baseline.pasta_categoria(self.pasta, "oficial", "testes_basicos")

        self.assertNotEqual(piloto, oficial)
        self.assertEqual(piloto.parts[-2:], ("piloto", "testes_basicos"))
        self.assertEqual(oficial.parts[-2:], ("oficial", "testes_basicos"))
        with self.assertRaises(ValueError):
            baseline.pasta_categoria(self.pasta, "campanha", "testes_basicos")

    def test_metadados_de_sessao_oficial_exigem_sequencia_valida(self):
        metadados = baseline.validar_metadados_sessao(
            "oficial", "sessao-1", "ABBA", 3, "sorteio registrado antes da campanha"
        )
        self.assertEqual(metadados["sessao_id"], "sessao-1")
        self.assertEqual(metadados["sequencia"], "ABBA")
        self.assertEqual(metadados["posicao_sessao"], 3)
        with self.assertRaisesRegex(ValueError, "exige"):
            baseline.validar_metadados_sessao("oficial")
        with self.assertRaisesRegex(ValueError, "(?i)posição"):
            baseline.validar_metadados_sessao(
                "piloto", sequencia="AB", posicao_sessao=3
            )
        with self.assertRaisesRegex(ValueError, "somente A e B"):
            baseline.validar_metadados_sessao(
                "piloto", sequencia="ABX", posicao_sessao=1
            )

    def test_captura_de_janela_registra_marcadores_e_duracao(self):
        class ColetorFake:
            def __init__(self):
                self.eventos = []

            def registrar(self, evento):
                self.eventos.append(evento)

        coletor = ColetorFake()
        janela = {
            "resumo": {"amostras_periodicas": 58},
            "suficiencia": {"estado": True, "amostras": 58},
        }
        with (
            patch.object(baseline, "resumir_janela", return_value=janela["resumo"]),
            patch.object(baseline, "avaliar_suficiencia", return_value=janela["suficiencia"]),
            patch.object(baseline.time, "sleep") as dormir,
        ):
            resultado = baseline.capturar_janela(coletor, self.pasta, "baseline_rodada", 20)

        self.assertEqual(coletor.eventos, ["baseline_rodada_inicio", "baseline_rodada_fim"])
        dormir.assert_called_once_with(20)
        self.assertEqual(resultado["resumo"], janela["resumo"])
        self.assertEqual(resultado["suficiencia"], janela["suficiencia"])


if __name__ == "__main__":
    unittest.main()
