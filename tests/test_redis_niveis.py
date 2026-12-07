"""N alto no protótipo e no cliente Redis (sem Docker)."""

import unittest
from unittest.mock import patch

from scripts import redis_cliente, redis_prototipo


class TestNiveisRedis(unittest.TestCase):
    def test_niveis_vao_ate_64_pares_e_128_containers(self):
        self.assertEqual(redis_prototipo.NIVEIS_N, (1, 2, 4, 8, 16, 32, 64))
        self.assertEqual(2 * max(redis_prototipo.NIVEIS_N), 128)

    def test_cliente_aceita_o_maior_par_do_prototipo(self):
        self.assertEqual(redis_cliente.PAR_MAXIMO, max(redis_prototipo.NIVEIS_N))
        for par, aceito in ((1, True), (64, True), (65, False), (0, False)):
            with self.subTest(par=par), patch.object(
                redis_cliente.sys, "argv",
                ["redis_cliente.py", "--par", str(par), "--servidor", "s"],
            ), patch.object(redis_cliente, "executar_cliente", return_value=0), patch.object(
                redis_cliente.signal, "signal",
            ):
                if aceito:
                    self.assertEqual(redis_cliente.main(), 0)
                else:
                    with self.assertRaises(SystemExit), patch("sys.stderr"):
                        redis_cliente.main()

    def test_cli_do_prototipo_recusa_n_fora_da_lista(self):
        for n in ("3", "128", "0"):
            with self.subTest(n=n), self.assertRaises(SystemExit), patch("sys.stderr"):
                redis_prototipo.principal(["--ambiente", "L-DVMM", "--n", n])

    def test_prazo_dos_clientes_cresce_com_n(self):
        self.assertEqual(redis_prototipo.prazo_clientes_s(1), 25)
        self.assertEqual(redis_prototipo.prazo_clientes_s(64), 57)

    @staticmethod
    def fases_com_atraso(atrasos):
        fases = []
        for atraso in atrasos:
            inicio = 1_000_000 + atraso
            fases.append({
                "aquecimento": {"duracao_real_ms": 10_000, "inicio_epoch_ms": 980_000,
                                "fim_epoch_ms": 990_000},
                "medicao": {"duracao_real_ms": 60_000, "inicio_epoch_ms": inicio,
                            "fim_epoch_ms": inicio + 60_000},
            })
        return fases

    def test_skew_acima_de_250_ms_e_so_alerta(self):
        janela = redis_prototipo.validar_janelas(self.fases_com_atraso((0, 452)))
        self.assertTrue(janela["alerta_skew_inicio"])
        self.assertEqual(janela["dispersao_inicio_ms"], 452)
        self.assertEqual(janela["sobreposicao_ms"], 59_548)
        janela = redis_prototipo.validar_janelas(self.fases_com_atraso((0, 30)))
        self.assertFalse(janela["alerta_skew_inicio"])

    def test_sobreposicao_abaixo_de_59_s_invalida_e_traz_os_valores(self):
        with self.assertRaisesRegex(ValueError, "sobreposição 58800 ms < 59000 ms; "
                                                "dispersão início 1200 ms"):
            redis_prototipo.validar_janelas(self.fases_com_atraso((0, 1_200)))

    def test_cliente_espera_liberacao_conforme_n(self):
        from scripts import redis_cliente
        self.assertEqual(redis_cliente.espera_liberacao_s(1), 91)
        self.assertEqual(redis_cliente.espera_liberacao_s(64), 154)

    def test_criterio_4_aceita_ate_16_get_em_voo(self):
        antes = {"keyspace_hits": 0, "keyspace_misses": 0, "total_error_replies": 0,
                 "calls": 0, "rejected_calls": 0, "failed_calls": 0}
        for em_voo, valido in ((0, True), (16, True), (17, False), (-1, False)):
            depois = dict(antes, calls=1000, keyspace_hits=1000)
            with self.subTest(em_voo=em_voo):
                if valido:
                    delta = redis_prototipo.validar_get(antes, depois, {"ops_get": 1000 - em_voo})
                    self.assertEqual(delta["get_em_voo"], em_voo)
                else:
                    with self.assertRaisesRegex(ValueError, "em voo"):
                        redis_prototipo.validar_get(antes, depois, {"ops_get": 1000 - em_voo})
        with self.assertRaisesRegex(ValueError, "calls e keyspace_hits"):
            redis_prototipo.validar_get(antes, dict(antes, calls=1000, keyspace_hits=999),
                                        {"ops_get": 999})

if __name__ == "__main__":
    unittest.main()
