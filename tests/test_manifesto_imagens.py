import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import manifesto_imagens as manifesto


def resultado(comando, codigo=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(comando, codigo, stdout, stderr)


class ManifestoImagensTests(unittest.TestCase):
    def resposta_docker(self, comando, **kwargs):
        if comando[1] == "version":
            return resultado(comando, stdout="28.5.1\n")
        if comando[1] == "info":
            return resultado(comando, stdout="6.14.0|12|34359738368\n")
        referencia = comando[-1]
        if referencia == "redis:8.2.11-bookworm":
            return resultado(comando, 1, stderr="Error: No such image")
        inspect = {
            "Id": "sha256:sysbench",
            "RepoDigests": ["example/dvmm@sha256:repo"],
            "Created": "2026-12-01T00:00:00Z",
            "RootFS": {"Layers": ["sha256:layer1", "sha256:layer2"]},
            "Size": 12345,
        }
        return resultado(
            comando,
            stdout=(
                f"{inspect['Id']}|{json.dumps(inspect['RepoDigests'])}|"
                f"{inspect['Created']}|{json.dumps(inspect['RootFS']['Layers'])}|"
                f"{inspect['Size']}"
            ),
        )

    def test_grava_campos_solicitados_e_sha_sem_exigir_imagens_opcionais(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            (raiz / "docker").mkdir()
            (raiz / "evidencias").mkdir()
            (raiz / "docker" / "Dockerfile").write_text("FROM sysbench\n", encoding="utf-8")
            saida = raiz / "evidencias" / "manifesto.json"
            with patch.object(manifesto.subprocess, "run", side_effect=self.resposta_docker):
                sucesso, caminho, sha, dados = manifesto.gerar_manifesto(raiz, saida)

            conteudo = saida.read_bytes()
            salvo = json.loads(conteudo)

        self.assertTrue(sucesso)
        self.assertEqual(caminho, saida)
        self.assertEqual(sha, hashlib.sha256(conteudo).hexdigest())
        self.assertEqual(salvo["engine"]["docker_version"]["versao_servidor"], "28.5.1")
        self.assertEqual(salvo["engine"]["docker_info"]["kernel"], "6.14.0")
        self.assertEqual(salvo["engine"]["docker_info"]["ncpu"], 12)
        self.assertEqual(salvo["engine"]["docker_info"]["memtotal_bytes"], 34359738368)
        self.assertEqual(salvo["imagens"]["sysbench"]["numero_camadas"], 2)
        self.assertEqual(salvo["imagens"]["sysbench"]["digests_camadas"], [
            "sha256:layer1", "sha256:layer2"
        ])
        self.assertEqual(salvo["imagens"]["redis"]["estado"], "nao_encontrada")
        self.assertIn("dockerfile_sysbench", salvo)
        self.assertEqual(len(dados["imagens"]), 3)

    def test_timeout_de_consulta_obrigatoria_falha_sem_esconder_o_erro(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            (raiz / "docker").mkdir()
            (raiz / "docker" / "Dockerfile").write_text("FROM sysbench\n", encoding="utf-8")

            def timeout(comando, **kwargs):
                if comando[1] == "version":
                    raise subprocess.TimeoutExpired(comando, kwargs["timeout"])
                return self.resposta_docker(comando, **kwargs)

            with patch.object(manifesto.subprocess, "run", side_effect=timeout):
                sucesso, _, _, dados = manifesto.gerar_manifesto(
                    raiz, raiz / "manifesto.json"
                )

        self.assertFalse(sucesso)
        self.assertEqual(dados["engine"]["docker_version"]["estado"], "expirado")
        self.assertEqual(dados["engine"]["docker_version"]["timeout_s"], 15)

    def test_timeout_de_inspect_registra_expiracao_e_nao_finge_imagem_ausente(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            (raiz / "docker").mkdir()
            (raiz / "docker" / "Dockerfile").write_text("FROM sysbench\n", encoding="utf-8")

            def timeout(comando, **kwargs):
                if comando[1] == "image":
                    raise subprocess.TimeoutExpired(comando, kwargs["timeout"])
                return self.resposta_docker(comando, **kwargs)

            with patch.object(manifesto.subprocess, "run", side_effect=timeout):
                sucesso, _, _, dados = manifesto.gerar_manifesto(
                    raiz, raiz / "manifesto.json"
                )

        self.assertFalse(sucesso)
        self.assertEqual(dados["imagens"]["sysbench"]["estado"], "expirado")


if __name__ == "__main__":
    unittest.main()
