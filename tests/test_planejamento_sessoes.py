"""Testes de cronograma e sequência de sessões sem coletor nem Docker."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import orchestrator
from scripts import sortear_sessoes


class TesteCronograma(unittest.TestCase):
    def test_mostrar_cronograma_grava_15_blocos_sem_docker_ou_coletor(self):
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "cronograma.json"
            with (
                patch.object(
                    orchestrator, "verificar_saude_docker",
                    side_effect=AssertionError("não deve consultar Docker"),
                ),
                patch.object(
                    orchestrator, "ColetorHost",
                    side_effect=AssertionError("não deve iniciar coletor"),
                ),
            ):
                codigo = orchestrator.principal([
                    "--mostrar-cronograma", "--semente", "57",
                    "--arquivo-cronograma", str(destino),
                ])

            self.assertEqual(codigo, 0)
            cronograma = json.loads(destino.read_text(encoding="utf-8"))
            self.assertEqual(len(cronograma["blocos"]), 15)
            for bloco in cronograma["blocos"]:
                self.assertCountEqual(bloco["ordem_niveis"], [1, 2, 4])
            esperado = hashlib.sha256(destino.read_bytes()).hexdigest()
            self.assertEqual(
                destino.with_suffix(".json.sha256").read_text().split()[0],
                esperado,
            )
    def test_mostrar_cronograma_usa_niveis_e_repeticoes_informados(self):
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "cronograma.json"
            with patch("sys.stdout"):
                codigo = orchestrator.principal([
                    "--mostrar-cronograma", "--semente", "57",
                    "--niveis", "1", "4", "16", "64", "128",
                    "--repeticoes", "30",
                    "--arquivo-cronograma", str(destino),
                ])
            self.assertEqual(codigo, 0)
            cronograma = json.loads(destino.read_text(encoding="utf-8"))
            self.assertEqual(cronograma["repeticoes"], 30)
            self.assertEqual(len(cronograma["blocos"]), 30)
            for bloco in cronograma["blocos"]:
                self.assertCountEqual(bloco["ordem_niveis"], [1, 4, 16, 64, 128])

    def test_mostrar_cronograma_recusa_nivel_invalido(self):
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "cronograma.json"
            with patch("sys.stderr"), self.assertRaises(SystemExit) as erro:
                orchestrator.principal([
                    "--mostrar-cronograma", "--semente", "57",
                    "--niveis", "256", "--arquivo-cronograma", str(destino),
                ])
            self.assertEqual(erro.exception.code, 2)
            self.assertFalse(destino.exists())

    def test_mostrar_cronograma_exige_semente(self):
        with self.assertRaises(SystemExit) as erro:
            orchestrator.principal(["--mostrar-cronograma"])
        self.assertEqual(erro.exception.code, 2)


class TesteSorteioSessoes(unittest.TestCase):
    def test_semente_reproduz_uma_das_duas_sequencias_e_registra_hash(self):
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "sorteio.json"
            with patch("sys.stdout"):
                self.assertEqual(sortear_sessoes.principal([
                    "--semente", "20261205", "--saida", str(destino),
                ]), 0)

            sorteio = json.loads(destino.read_text(encoding="utf-8"))
            self.assertIn(sorteio["sequencia"], ("ABBA", "BAAB"))
            self.assertEqual(sorteio, sortear_sessoes.sortear(20261205))
            sha256 = hashlib.sha256(destino.read_bytes()).hexdigest()
            self.assertEqual(
                destino.with_suffix(".json.sha256").read_text().split()[0],
                sha256,
            )
