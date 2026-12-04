"""Testes sintéticos do JSON do memtier, sem Redis nem Docker."""

import json
import unittest

from scripts.redis_metricas import ler_memtier


def relatorio():
    return {
        "run information": {"Format version": 2, "Seconds": 60},
        "ALL STATS": {
            "Runtime": {
                "Start time": 1_799_000_000_000,
                "Finish time": 1_799_000_060_002,
                "Total duration": 60_002,
                "Time unit": "MILLISECONDS",
                "Interrupted": "false",
            },
            "Gets": {
                "Count": 6000,
                "Ops/sec": 100.00,
                "Hits/sec": 99.75,
                "Misses/sec": 0.25,
                "Percentile Latencies": {
                    "p50.000": 0.1,
                    "p95.000": 0.2,
                    "p99.000": 0.5,
                },
            },
            "Totals": {"Count": 6000, "Connection Errors": 2},
        },
    }


class TesteMetricasRedis(unittest.TestCase):
    def test_le_contadores_taxas_percentis_e_marcos(self):
        self.assertEqual(ler_memtier(json.dumps(relatorio()), 60), {
            "inicio_epoch_ms": 1_799_000_000_000,
            "fim_epoch_ms": 1_799_000_060_002,
            "duracao_real_ms": 60_002,
            "ops_get": 6000,
            "ops_s": 100.00,
            "hits_s": 99.75,
            "misses_s": 0.25,
            "erros_conexao": 2,
            "p50_ms": 0.1,
            "p95_ms": 0.2,
            "p99_ms": 0.5,
        })

    def test_aceita_grafia_real_de_duas_casas_decimais(self):
        dados = relatorio()
        latencias = dados["ALL STATS"]["Gets"]["Percentile Latencies"]
        for percentil in (50, 95, 99):
            latencias[f"p{percentil}.00"] = latencias.pop(f"p{percentil}.000")

        metricas = ler_memtier(json.dumps(dados), 60)

        self.assertEqual(
            (metricas["p50_ms"], metricas["p95_ms"], metricas["p99_ms"]),
            (0.1, 0.2, 0.5),
        )

    def test_rejeita_percentil_com_duas_grafias(self):
        dados = relatorio()
        latencias = dados["ALL STATS"]["Gets"]["Percentile Latencies"]
        latencias["p50.00"] = latencias["p50.000"]
        with self.assertRaisesRegex(ValueError, "p50 ambíguo"):
            ler_memtier(json.dumps(dados), 60)

    def test_rejeita_duas_grafias_com_valores_diferentes(self):
        dados = relatorio()
        latencias = dados["ALL STATS"]["Gets"]["Percentile Latencies"]
        latencias["p50.00"] = 0.11
        latencias["p50.000"] = 0.10

        with self.assertRaisesRegex(ValueError, "p50 ambíguo"):
            ler_memtier(json.dumps(dados), 60)

    def test_rejeita_documento_incompleto_ou_ambiguo(self):
        original = json.dumps(relatorio())
        casos = (
            (original[:-1], "JSON do memtier inválido"),
            ("[]", "objeto JSON"),
            ('{"ALL STATS": {}, "ALL STATS": {}}', "Chave duplicada"),
            (original.replace('"Count": 6000', '"Count": NaN'), "Constante inválida"),
            ("{}", "run information"),
        )
        for texto, erro in casos:
            with self.subTest(erro=erro), self.assertRaisesRegex(ValueError, erro):
                ler_memtier(texto, 60)

    def test_rejeita_formato_ou_duracao_nominal_invalida(self):
        for campo, valor in (("Format version", 1), ("Seconds", 62), ("Seconds", "60")):
            with self.subTest(campo=campo, valor=valor), self.assertRaises(ValueError):
                dados = relatorio()
                dados["run information"][campo] = valor
                ler_memtier(json.dumps(dados), 60)

    def test_rejeita_runtime_interrompido_ou_incoerente(self):
        casos = (
            ("Interrupted", "true"),
            ("Interrupted", False),
            ("Time unit", "SECONDS"),
            ("Start time", 0),
            ("Finish time", 1_798_000_000_000),
            ("Total duration", 60_001),
        )
        for campo, valor in casos:
            with self.subTest(campo=campo, valor=valor), self.assertRaises(ValueError):
                dados = relatorio()
                dados["ALL STATS"]["Runtime"][campo] = valor
                ler_memtier(json.dumps(dados), 60)

    def test_rejeita_contagens_e_taxas_invalidas(self):
        casos = (
            ("Gets", "Count", True),
            ("Gets", "Count", 0),
            ("Gets", "Ops/sec", 0),
            ("Gets", "Hits/sec", "100.0"),
            ("Gets", "Misses/sec", -1),
            ("Totals", "Count", 6001),
            ("Totals", "Connection Errors", None),
        )
        for secao, campo, valor in casos:
            with self.subTest(campo=campo, valor=valor), self.assertRaises(ValueError):
                dados = relatorio()
                dados["ALL STATS"][secao][campo] = valor
                ler_memtier(json.dumps(dados), 60)

    def test_rejeita_percentil_ausente_fora_de_ordem_ou_infinito(self):
        dados = relatorio()
        latencias = dados["ALL STATS"]["Gets"]["Percentile Latencies"]
        latencias["p95.000"] = 0.05
        with self.assertRaisesRegex(ValueError, "ordem inválida"):
            ler_memtier(json.dumps(dados), 60)
        del latencias["p95.000"]
        with self.assertRaisesRegex(ValueError, "p95 ausente"):
            ler_memtier(json.dumps(dados), 60)
        texto = json.dumps(relatorio()).replace('"p99.000": 0.5', '"p99.000": 1e999')
        with self.assertRaisesRegex(ValueError, "p99.000"):
            ler_memtier(texto, 60)
