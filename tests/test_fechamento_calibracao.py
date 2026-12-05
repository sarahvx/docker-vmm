"""Testes de carregamento e fechamento da calibração sem executar calibração."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from scripts import baseline, calibrar_baseline


def proposta(backend="L-DVMM"):
    return {
        "tipo": "proposta_nao_oficial",
        "regra": "v1",
        "backend": backend,
        "k": 8,
        "limiares_propostos": {
            "cpu_total_media_pct_max": 15,
            "cpu_total_desvio_pct_max": 3,
            "cpu_logica_mais_ocupada_media_pct_max": 40,
            "ram_disponivel_min_kib": 1_000_000,
            "pswpin_max_paginas": 100,
            "pswpout_max_paginas": 100,
            "cpu_logicas": ["cpu0_pct"],
            "resource_saver_esperado": "inativo",
        },
        "leave_one_out": {
            "total": 8,
            "resultados": [{"baseline": indice} for indice in range(1, 9)],
        },
    }


class TesteCarregamentoCalibracao(unittest.TestCase):
    def test_caminho_especifico_por_backend_e_ausencia_nao_calibrada(self):
        with tempfile.TemporaryDirectory() as temporario:
            caminho = baseline.caminho_calibracao_baseline("L-DVMM", temporario)
            self.assertEqual(
                caminho, Path(temporario) / "config" / "limiares_L-DVMM.json"
            )
            with patch.object(
                baseline, "caminho_calibracao_baseline", return_value=caminho
            ):
                ausente = baseline.carregar_calibracao_baseline("L-DVMM")

        self.assertEqual(ausente["estado"], "nao_calibrado")
        self.assertIsNone(ausente["sha256"])
        self.assertIn("arquivo de calibração ausente", ausente["motivos"])

    def test_proposta_v1_carregada_somente_no_backend_declarado(self):
        with tempfile.TemporaryDirectory() as temporario:
            caminho = Path(temporario) / "limiares_L-DVMM.json"
            caminho.write_text(json.dumps(proposta()), encoding="utf-8")

            calibracao = baseline.carregar_calibracao_baseline("L-DVMM", caminho)
            outro_backend = baseline.carregar_calibracao_baseline(
                "L-QEMU", caminho
            )
            sha256 = hashlib.sha256(caminho.read_bytes()).hexdigest()

        self.assertEqual(calibracao["estado"], "calibrado")
        self.assertEqual(
            calibracao["limiares"]["cpu_total_media_pct_max"], 15
        )
        self.assertEqual(
            calibracao["sha256"], sha256
        )
        self.assertEqual(outro_backend["estado"], "nao_calibrado")
        self.assertIn("diverge", outro_backend["motivos"][0])

    def test_identidade_registra_caminho_e_hash_do_json_de_calibracao(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            arquivo = raiz / "config" / "limiares_L-DVMM.json"
            arquivo.parent.mkdir()
            arquivo.write_text("{}", encoding="utf-8")
            with patch.object(
                baseline.subprocess, "run",
                side_effect=(
                    CompletedProcess([], 0, "abc123\n", ""),
                    CompletedProcess([], 0, "", ""),
                ),
            ):
                codigo = baseline.identidade_codigo(
                    raiz, (), "config/limiares_L-DVMM.json"
                )
            sha256 = hashlib.sha256(arquivo.read_bytes()).hexdigest()

        self.assertEqual(
            codigo["calibracao_baseline"]["arquivo"],
            "config/limiares_L-DVMM.json",
        )
        self.assertEqual(
            codigo["calibracao_baseline"]["sha256"],
            sha256,
        )

    def test_calibrador_cria_pasta_de_saida_sem_coletar_baselines(self):
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "config" / "limiares_L-DVMM.json"
            with patch.object(
                calibrar_baseline, "carregar_baselines", return_value=proposta()
            ):
                codigo = calibrar_baseline.principal([
                    "--backend", "L-DVMM",
                    "--diretorio", str(Path(temporario) / "baselines"),
                    "--saida", str(destino),
                ])
            resultado = json.loads(destino.read_text(encoding="utf-8"))

        self.assertEqual(codigo, 0)
        self.assertEqual(resultado["tipo"], "proposta_nao_oficial")

    def test_script_fecha_somente_json_exato_com_git_mockado(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            scripts = raiz / "scripts"
            config = raiz / "config"
            binarios = raiz / "bin"
            scripts.mkdir()
            config.mkdir()
            binarios.mkdir()
            script = scripts / "fechar_calibracao.sh"
            shutil.copy2(
                Path(__file__).resolve().parents[1]
                / "scripts" / "fechar_calibracao.sh",
                script,
            )
            (config / "limiares_L-DVMM.json").write_text("{}", encoding="utf-8")
            captura = raiz / "git_args.txt"
            git = binarios / "git"
            git.write_text(
                "#!/usr/bin/env bash\nprintf '<%s>\\n' \"$@\" >> \"$GIT_CAPTURE\"\n",
                encoding="utf-8",
            )
            git.chmod(0o755)
            ambiente = os.environ.copy()
            ambiente["PATH"] = f"{binarios}:{ambiente['PATH']}"
            ambiente["GIT_CAPTURE"] = str(captura)

            resultado = subprocess.run(
                [str(script), "L-DVMM"], env=ambiente,
                capture_output=True, text=True, timeout=10,
            )
            comandos = captura.read_text(encoding="utf-8").splitlines()

        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(comandos, [
            "<add>", "<-->", "<config/limiares_L-DVMM.json>",
            "<commit>", "<-m>",
            "<calibracao-baseline(L-DVMM): registrar limiares v1>",
            "<-->", "<config/limiares_L-DVMM.json>",
        ])
