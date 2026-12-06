"""save/load/conferência das imagens Redis com Docker simulado."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import redis_imagens as img


class DockerImagens:
    def __init__(self):
        self.imagens = {
            "redis:8.2.11-bookworm": {"Id": "sha256:" + "1" * 64, "RootFS": {"Layers": ["l1"]}},
            "docker-vmm-memtier:2.5.1": {"Id": "sha256:" + "2" * 64, "RootFS": {"Layers": ["l2"]}},
        }
        self.salvas = {}
        self.chamadas = []

    def __call__(self, comando, **_kwargs):
        self.chamadas.append(comando)
        args = comando[3:]
        saida, codigo, erro = "", 0, ""
        if args[:2] == ("image", "inspect") or list(args[:2]) == ["image", "inspect"]:
            ref = args[-1]
            if ref in self.imagens:
                saida = json.dumps([{**self.imagens[ref], "Os": "linux", "Architecture": "amd64"}])
            else:
                codigo, erro = 1, f"No such image: {ref}"
        elif list(args[:2]) == ["image", "save"]:
            Path(args[3]).write_bytes(b"tar-conteudo")
            self.salvas = {ref: dict(self.imagens[ref]) for ref in args[4:]}
        elif list(args[:2]) == ["image", "load"]:
            self.imagens.update(self.salvas)
        elif args[0] == "version":
            saida = "29.9.3\n"
        else:
            raise AssertionError(comando)
        return subprocess.CompletedProcess(comando, codigo, saida, erro)


class TestImagensRedis(unittest.TestCase):
    def test_salvar_carregar_e_conferir(self):
        fake = DockerImagens()
        with tempfile.TemporaryDirectory() as raiz, patch.object(img.subprocess, "run", fake), \
                patch("sys.stdout"), patch("sys.stderr"):
            pasta = Path(raiz) / "imagens"
            self.assertEqual(img.principal(["salvar", "--pasta", str(pasta)]), 0)
            manifesto = pasta / img.NOME_MANIFESTO
            dados = json.loads(manifesto.read_text())
            self.assertEqual(dados["imagens"]["memtier"]["id"], "sha256:" + "2" * 64)
            self.assertEqual(dados["tar_sha256"], img.sha256_arquivo(pasta / img.NOME_TAR))
            self.assertEqual(img.principal(["conferir", "--manifesto", str(manifesto)]), 0)
            # Não sobrescreve um manifesto existente.
            self.assertEqual(img.principal(["salvar", "--pasta", str(pasta)]), 1)

            # Outro backend: imagens ausentes até o load.
            fake.imagens.clear()
            self.assertEqual(img.principal(["conferir", "--manifesto", str(manifesto)]), 1)
            self.assertEqual(img.principal(["carregar", "--manifesto", str(manifesto)]), 0)

            # ID diferente com as mesmas camadas é reportado, não aceito.
            fake.imagens["redis:8.2.11-bookworm"]["Id"] = "sha256:" + "9" * 64
            ok, linhas = img.conferir(manifesto)
            self.assertFalse(ok)
            self.assertIn("mesmo conteúdo, ID diferente", linhas[0])

    def test_tar_ou_manifesto_alterado_nao_e_carregado(self):
        fake = DockerImagens()
        with tempfile.TemporaryDirectory() as raiz, patch.object(img.subprocess, "run", fake), \
                patch("sys.stdout"), patch("sys.stderr"):
            pasta = Path(raiz)
            img.salvar(pasta)
            (pasta / img.NOME_TAR).write_bytes(b"outro")
            manifesto = pasta / img.NOME_MANIFESTO
            self.assertEqual(img.principal(["carregar", "--manifesto", str(manifesto)]), 1)
            self.assertFalse(any(list(c[3:5]) == ["image", "load"] for c in fake.chamadas))
            manifesto.write_text(manifesto.read_text().replace("29.9.3", "0"))
            with self.assertRaisesRegex(RuntimeError, "manifesto"):
                img.ler_manifesto(manifesto)


if __name__ == "__main__":
    unittest.main()
