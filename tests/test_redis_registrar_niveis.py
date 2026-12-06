"""Registro dos níveis Redis (sem Docker)."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts import redis_registrar_niveis as reg


class TestRegistrarNiveis(unittest.TestCase):
    def test_registra_com_sidecar_e_nao_sobrescreve(self):
        with tempfile.TemporaryDirectory() as raiz:
            destino = Path(raiz) / "niveis_redis.json"
            dados, sha256 = reg.registrar([16, 1, 4], "piloto", destino)
            self.assertEqual(dados["niveis"], [1, 4, 16])
            self.assertEqual(json.loads(destino.read_text())["niveis"], [1, 4, 16])
            self.assertEqual(hashlib.sha256(destino.read_bytes()).hexdigest(), sha256)
            self.assertIn(sha256, (Path(raiz) / "niveis_redis.json.sha256").read_text())
            with self.assertRaisesRegex(ValueError, "já existe"):
                reg.registrar([1], "outra", destino)

    def test_rejeita_niveis_invalidos_ou_sem_origem(self):
        with tempfile.TemporaryDirectory() as raiz:
            destino = Path(raiz) / "n.json"
            for niveis, origem in (([3], "x"), ([1, 1], "x"), ([], "x"), ([1], " ")):
                with self.subTest(niveis=niveis), self.assertRaises(ValueError):
                    reg.registrar(niveis, origem, destino)
            self.assertFalse(destino.exists())


if __name__ == "__main__":
    unittest.main()
