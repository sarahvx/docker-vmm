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

    def test_mensagem_de_desalinhamento_traz_os_valores(self):
        fases = []
        for atraso in (0, 400):
            inicio = 1_000_000 + atraso
            fases.append({
                "aquecimento": {"duracao_real_ms": 10_000, "inicio_epoch_ms": 980_000,
                                "fim_epoch_ms": 990_000},
                "medicao": {"duracao_real_ms": 60_000, "inicio_epoch_ms": inicio,
                            "fim_epoch_ms": inicio + 60_000},
            })
        with self.assertRaisesRegex(ValueError, "dispersão início 400 ms"):
            redis_prototipo.validar_janelas(fases)


if __name__ == "__main__":
    unittest.main()
