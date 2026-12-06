"""Testes de carregamento e fechamento da calibração sem executar calibração."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from scripts import aprovar_calibracao, baseline, calibrar_baseline


RAIZ_PROJETO = Path(__file__).resolve().parents[1]


def identidade_teste():
    hashes = {
        arquivo: "a" * 64
        for arquivo in baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
    }
    for arquivo in ("scripts/host_monitor.py", "scripts/baseline.py"):
        hashes[arquivo] = hashlib.sha256(
            (RAIZ_PROJETO / arquivo).read_bytes()
        ).hexdigest()
    return {
        "commit": "abc123",
        "worktree_limpo": True,
        "arquivos_sha256": hashes,
        "versao_python": "Python 3.12.0",
    }


def proposta(backend="L-DVMM"):
    return {
        "tipo": "proposta_nao_oficial",
        "regra": "v1",
        "backend": backend,
        "k": 8,
        "identidade_codigo_coleta": identidade_teste(),
        "identidade_codigo_proposta": identidade_teste(),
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
            "reprovadas": 0,
            "resultados": [
                {"baseline": indice, "reprovado": False, "motivos": []}
                for indice in range(1, 9)
            ],
        },
    }


def documento_aprovado(documento):
    proposta_original = json.dumps(
        documento, indent=2, ensure_ascii=False
    ) + "\n"
    return {
        **documento,
        "proposta_original_json": proposta_original,
        "aprovacao": {
            "status": "aprovada",
            "aprovado_por": "revisora",
            "aprovado_em": "2026-01-01T00:00:00+00:00",
            "sha256_proposta": hashlib.sha256(
                proposta_original.encode("utf-8")
            ).hexdigest(),
            "commit_codigo": "abc123",
            "worktree_limpa": True,
            "k": 8,
            "loo_reprovacoes": 0,
        },
    }


def gravar_proposta(raiz, documento):
    for arquivo in ("scripts/host_monitor.py", "scripts/baseline.py"):
        destino_codigo = raiz / arquivo
        destino_codigo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RAIZ_PROJETO / arquivo, destino_codigo)
    caminho = raiz / "config" / "propostas" / "limiares_teste.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conteudo = (json.dumps(documento, indent=2, ensure_ascii=False) + "\n").encode()
    caminho.write_bytes(conteudo)
    sha256 = hashlib.sha256(conteudo).hexdigest()
    caminho.with_suffix(caminho.suffix + ".sha256").write_text(
        f"{sha256}  {caminho.name}\n", encoding="ascii"
    )
    return caminho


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

            nao_aprovada = baseline.carregar_calibracao_baseline(
                "L-DVMM", caminho
            )
            aprovada = documento_aprovado(proposta())
            caminho.write_text(json.dumps(aprovada), encoding="utf-8")

            calibracao = baseline.carregar_calibracao_baseline("L-DVMM", caminho)
            outro_backend = baseline.carregar_calibracao_baseline(
                "L-QEMU", caminho
            )
            sha256 = hashlib.sha256(caminho.read_bytes()).hexdigest()

        self.assertEqual(nao_aprovada["estado"], "nao_calibrado")
        self.assertIn("aprovação explícita", nao_aprovada["motivos"][0])
        self.assertEqual(calibracao["estado"], "calibrado")
        self.assertEqual(
            calibracao["limiares"]["cpu_total_media_pct_max"], 15
        )
        self.assertEqual(
            calibracao["sha256"], sha256
        )
        self.assertEqual(outro_backend["estado"], "nao_calibrado")
        self.assertIn("diverge", outro_backend["motivos"][0])

    def test_carregador_recusa_sha_adulterado_e_conteudo_alterado(self):
        with tempfile.TemporaryDirectory() as temporario:
            caminho = Path(temporario) / "limiares_L-DVMM.json"
            documento = documento_aprovado(proposta())
            documento["aprovacao"]["sha256_proposta"] = "0" * 64
            caminho.write_text(json.dumps(documento), encoding="utf-8")
            sha_adulterado = baseline.carregar_calibracao_baseline(
                "L-DVMM", caminho
            )

            documento = documento_aprovado(proposta())
            documento["limiares_propostos"]["cpu_total_media_pct_max"] = 99
            caminho.write_text(json.dumps(documento), encoding="utf-8")
            conteudo_alterado = baseline.carregar_calibracao_baseline(
                "L-DVMM", caminho
            )

        self.assertEqual(sha_adulterado["estado"], "nao_calibrado")
        self.assertIn("SHA-256", sha_adulterado["motivos"][0])
        self.assertEqual(conteudo_alterado["estado"], "nao_calibrado")
        self.assertIn("diverge do JSON aprovado", conteudo_alterado["motivos"][0])

    def test_aprovador_registra_aprovacao_e_copia_ao_caminho_ativo(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            caminho_proposta = gravar_proposta(raiz, proposta())
            with (
                patch.object(aprovar_calibracao, "RAIZ", raiz),
                patch.object(
                    aprovar_calibracao, "_identidade_git", return_value="abc123"
                ),
            ):
                destino = aprovar_calibracao.aprovar_calibracao(
                    caminho_proposta, "L-DVMM", "professora",
                    raiz=raiz,
                )
            documento = json.loads(destino.read_text(encoding="utf-8"))
            resultado = baseline.carregar_calibracao_baseline(
                "L-DVMM", destino
            )

        self.assertEqual(
            destino, raiz / "config" / "limiares_L-DVMM.json"
        )
        self.assertEqual(documento["aprovacao"]["aprovado_por"], "professora")
        self.assertEqual(documento["aprovacao"]["commit_codigo"], "abc123")
        self.assertEqual(documento["aprovacao"]["k"], 8)
        self.assertEqual(documento["aprovacao"]["loo_reprovacoes"], 0)
        self.assertEqual(resultado["estado"], "calibrado")

    def test_aprovador_recusa_hash_divergente_loo_reprovado_e_worktree_suja(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            caminho = gravar_proposta(raiz, proposta())
            caminho.write_bytes(caminho.read_bytes() + b" ")
            with (
                patch.object(aprovar_calibracao, "RAIZ", raiz),
                self.assertRaisesRegex(ValueError, "SHA-256"),
            ):
                aprovar_calibracao.aprovar_calibracao(
                    caminho, "L-DVMM", "revisora", raiz=raiz
                )

            proposta_reprovada = proposta()
            proposta_reprovada["leave_one_out"]["reprovadas"] = 1
            proposta_reprovada["leave_one_out"]["resultados"][0][
                "reprovado"
            ] = True
            caminho = gravar_proposta(raiz, proposta_reprovada)
            with (
                patch.object(aprovar_calibracao, "RAIZ", raiz),
                self.assertRaisesRegex(ValueError, "leave-one-out"),
            ):
                aprovar_calibracao.aprovar_calibracao(
                    caminho, "L-DVMM", "revisora", raiz=raiz
                )

            caminho = gravar_proposta(raiz, proposta())
            with (
                patch.object(aprovar_calibracao, "RAIZ", raiz),
                patch.object(
                    aprovar_calibracao.subprocess, "run",
                    side_effect=(
                        CompletedProcess([], 0, "abc123\n", ""),
                        CompletedProcess([], 0, " M scripts/x\n", ""),
                    ),
                ),
                self.assertRaisesRegex(RuntimeError, "worktree suja"),
            ):
                aprovar_calibracao.aprovar_calibracao(
                    caminho, "L-DVMM", "revisora", raiz=raiz
                )
            self.assertFalse((raiz / "config" / "limiares_L-DVMM.json").exists())

    def test_aprovador_recusa_identidade_de_proposta_com_worktree_suja(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            documento = proposta()
            documento["identidade_codigo_proposta"]["worktree_limpo"] = False
            caminho = gravar_proposta(raiz, documento)
            with (
                patch.object(aprovar_calibracao, "RAIZ", raiz),
                self.assertRaisesRegex(ValueError, "worktree suja"),
            ):
                aprovar_calibracao.aprovar_calibracao(
                    caminho, "L-DVMM", "revisora", raiz=raiz
                )
            self.assertFalse((raiz / "config" / "limiares_L-DVMM.json").exists())

    def test_aprovador_recusa_codigo_de_coleta_alterado(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            documento = proposta()
            documento["identidade_codigo_coleta"]["arquivos_sha256"][
                "scripts/baseline.py"
            ] = "0" * 64
            caminho = gravar_proposta(raiz, documento)

            with self.assertRaisesRegex(ValueError, "baseline.py diverge"):
                aprovar_calibracao.aprovar_calibracao(
                    caminho, "L-DVMM", "revisora", raiz=raiz
                )

            self.assertFalse(
                (raiz / "config" / "limiares_L-DVMM.json").exists()
            )

    def test_aprovador_recusa_arquivo_ativo_sem_substituir(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            caminho_proposta = gravar_proposta(raiz, proposta())
            destino = raiz / "config" / "limiares_L-DVMM.json"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text("calibração anterior\n", encoding="utf-8")

            with (
                patch.object(
                    aprovar_calibracao, "_identidade_git",
                    return_value="abc123",
                ),
                self.assertRaisesRegex(FileExistsError, "use --substituir"),
            ):
                aprovar_calibracao.aprovar_calibracao(
                    caminho_proposta, "L-DVMM", "revisora", raiz=raiz
                )

            self.assertEqual(
                destino.read_text(encoding="utf-8"), "calibração anterior\n"
            )
            self.assertFalse((raiz / "config" / "historico").exists())

    def test_substituir_move_calibracao_ativa_e_preserva_hash_no_historico(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            caminho_proposta = gravar_proposta(raiz, proposta())
            destino = raiz / "config" / "limiares_L-DVMM.json"
            destino.parent.mkdir(parents=True, exist_ok=True)
            conteudo_anterior = b"calibracao anterior\n"
            destino.write_bytes(conteudo_anterior)
            instante = datetime(2026, 12, 6, tzinfo=timezone.utc)

            with (
                patch.object(
                    aprovar_calibracao, "_identidade_git",
                    return_value="abc123",
                ),
            ):
                novo_destino = aprovar_calibracao.aprovar_calibracao(
                    caminho_proposta, "L-DVMM", "revisora",
                    raiz=raiz, agora=instante, substituir=True,
                )

            arquivo_historico = (
                raiz / "config" / "historico"
                / "limiares_L-DVMM_20261206T000000Z_substituido.json"
            )
            sidecar = arquivo_historico.with_suffix(
                arquivo_historico.suffix + ".sha256"
            )
            self.assertEqual(arquivo_historico.read_bytes(), conteudo_anterior)
            self.assertEqual(
                sidecar.read_text(encoding="ascii"),
                f"{hashlib.sha256(conteudo_anterior).hexdigest()}  "
                f"{arquivo_historico.name}\n",
            )
            self.assertEqual(novo_destino, destino)
            self.assertNotEqual(destino.read_bytes(), conteudo_anterior)

    def test_substituir_recusa_colisao_de_nome_no_historico_sem_mover_ativo(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            caminho_proposta = gravar_proposta(raiz, proposta())
            destino = raiz / "config" / "limiares_L-DVMM.json"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text("calibração anterior\n", encoding="utf-8")
            historico = (
                raiz / "config" / "historico"
                / "limiares_L-DVMM_20261206T000000Z_substituido.json"
            )
            historico.parent.mkdir(parents=True)
            historico.write_text("preservar\n", encoding="utf-8")

            with (
                patch.object(
                    aprovar_calibracao, "_identidade_git",
                    return_value="abc123",
                ),
                self.assertRaisesRegex(FileExistsError, "histórico já existe"),
            ):
                aprovar_calibracao.aprovar_calibracao(
                    caminho_proposta, "L-DVMM", "revisora",
                    raiz=raiz,
                    agora=datetime(2026, 12, 6, tzinfo=timezone.utc),
                    substituir=True,
                )

            self.assertEqual(destino.read_text(encoding="utf-8"), "calibração anterior\n")
            self.assertEqual(historico.read_text(encoding="utf-8"), "preservar\n")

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
            raiz = Path(temporario)
            with patch.object(
                calibrar_baseline, "carregar_baselines", return_value=proposta()
            ), patch.object(
                calibrar_baseline, "identidade_calibracao",
                return_value=identidade_teste(),
            ), patch.object(calibrar_baseline, "RAIZ", raiz):
                codigo = calibrar_baseline.principal([
                    "--backend", "L-DVMM",
                    "--diretorio", str(raiz / "baselines"),
                ])
            diretorio_propostas = raiz / "config" / "propostas"
            arquivos = list(diretorio_propostas.glob("*.json"))
            self.assertEqual(len(arquivos), 1)
            destino = arquivos[0]
            resultado = json.loads(destino.read_text(encoding="utf-8"))
            hash_sidecar = destino.with_suffix(destino.suffix + ".sha256")
            conteudo_sidecar = hash_sidecar.read_text(encoding="ascii")
            hash_esperado = hashlib.sha256(destino.read_bytes()).hexdigest()

        self.assertEqual(codigo, 0)
        self.assertEqual(resultado["tipo"], "proposta_nao_oficial")
        self.assertEqual(
            resultado["identidade_codigo_proposta"], identidade_teste()
        )
        self.assertIn(hash_esperado, conteudo_sidecar)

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
