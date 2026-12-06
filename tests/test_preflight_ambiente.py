"""Testes do relatório de pré-voo sem consultas reais ao host ou Docker."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import preflight_ambiente as preflight


def ambiente_simulado(
    *, virtualbox=False, aplicativos=(), vbox_module=False, ac=True,
    processos_estado="ok", free_estado="ok",
):
    processos = []
    if virtualbox:
        processos.append({
            "pid": 10, "comando": "VBoxHeadless --startvm vm",
            "virtualbox_usuario": True, "aplicativo_pesado": False,
        })
    processos.extend({
        "pid": indice + 20, "comando": nome,
        "virtualbox_usuario": False, "aplicativo_pesado": True,
    } for indice, nome in enumerate(aplicativos))
    energia_estado = "ok" if ac is not None else "indisponivel"
    return {
        "hipervisor_concorrente_detectado": (
            virtualbox if processos_estado == "ok" else None
        ),
        "processos_hipervisores": {
            "estado": processos_estado,
            "valor": {"processos": processos},
        },
        "modulos_kvm_vbox": {
            "estado": "ok",
            "valor": {
                "linhas_kvm_vbox": ["vboxdrv 1 0 - Live 0"] if vbox_module else [],
            },
        },
        "energia_sysfs": {
            "alimentacao_ac": {
                "estado": energia_estado,
                "valor": ac,
                "fontes": [],
            },
        },
        "free_k": {
            "estado": free_estado,
            "valor": [
                "Mem.: 16000000 4000000 1000000 0 2000000 10000000",
                "Swap: 8000000 500000 7500000",
            ],
        },
        "uptime_inicio": {"estado": "ok", "valor": "2026-12-05 08:00:00"},
        "powerprofilesctl_get": {"estado": "ok", "valor": "balanced"},
        "systemd_inhibitors": {"estado": "ok", "valor": ["inhibitor list"]},
    }


class TesteAvaliacaoPreflight(unittest.TestCase):
    def test_virtualbox_e_aplicativos_bloqueiam_oficial_e_avisam_piloto(self):
        ambiente = ambiente_simulado(
            virtualbox=True, aplicativos=("/usr/bin/firefox",), ac=False
        )

        oficial = preflight.avaliar_preflight(ambiente, "oficial")
        piloto = preflight.avaliar_preflight(ambiente, "piloto")

        oficiais = {item["item"]: item["status"] for item in oficial["checks"]}
        pilotos = {item["item"]: item["status"] for item in piloto["checks"]}
        self.assertEqual(oficial["status"], "FAIL")
        self.assertEqual(oficiais["virtualbox_usuario"], "FAIL")
        self.assertEqual(oficiais["aplicativos_pesados"], "FAIL")
        self.assertEqual(oficiais["alimentacao_ac"], "FAIL")
        self.assertEqual(pilotos["aplicativos_pesados"], "WARN")
        self.assertEqual(pilotos["alimentacao_ac"], "WARN")

    def test_modulo_vbox_so_gera_aviso_e_itens_indisponiveis_nao_reprovam(self):
        ambiente = ambiente_simulado(vbox_module=True, ac=None)
        ambiente["processos_hipervisores"]["estado"] = "indisponivel"
        ambiente["free_k"]["estado"] = "indisponivel"

        relatorio = preflight.avaliar_preflight(
            ambiente, "oficial", "inativo"
        )
        checks = {item["item"]: item["status"] for item in relatorio["checks"]}

        self.assertEqual(relatorio["status"], "PASS")
        self.assertEqual(checks["modulo_vbox"], "WARN")
        self.assertEqual(checks["virtualbox_usuario"], "indisponivel")
        self.assertEqual(checks["ram_disponivel_kib"], "indisponivel")
        self.assertEqual(checks["alimentacao_ac"], "indisponivel")

    def test_resource_saver_ativo_ou_desconhecido_falha_oficial_e_gera_aviso_piloto(self):
        ambiente = ambiente_simulado()
        for estado in ("ativo", "desconhecido"):
            with self.subTest(estado=estado):
                oficial = preflight.avaliar_preflight(
                    ambiente, "oficial", estado
                )
                piloto = preflight.avaliar_preflight(
                    ambiente, "piloto", estado
                )
                checks_oficial = {
                    item["item"]: item["status"]
                    for item in oficial["checks"]
                }
                checks_piloto = {
                    item["item"]: item["status"]
                    for item in piloto["checks"]
                }
                self.assertEqual(oficial["status"], "FAIL")
                self.assertEqual(checks_oficial["resource_saver"], "FAIL")
                self.assertEqual(piloto["status"], "PASS")
                self.assertEqual(checks_piloto["resource_saver"], "WARN")

    def test_resource_saver_inativo_passes_em_ambos_os_modos(self):
        ambiente = ambiente_simulado()
        for modo in ("oficial", "piloto"):
            with self.subTest(modo=modo):
                relatorio = preflight.avaliar_preflight(
                    ambiente, modo, "inativo"
                )
                checks = {
                    item["item"]: item["status"]
                    for item in relatorio["checks"]
                }
                self.assertEqual(checks["resource_saver"], "PASS")

    def test_cli_reutiliza_captura_e_grava_json_sem_docker(self):
        ambiente = ambiente_simulado()
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "preflight.json"
            with (
                patch.object(preflight, "capturar_ambiente_host", return_value=ambiente) as captura,
                patch("sys.stdout"),
            ):
                codigo = preflight.principal([
                    "--modo", "piloto", "--resource-saver", "inativo",
                    "--saida", str(destino),
                ])

            documento = json.loads(destino.read_text(encoding="utf-8"))
        captura.assert_called_once_with()
        self.assertEqual(codigo, 0)
        self.assertEqual(documento["modo"], "piloto")
        self.assertEqual(documento["resource_saver"]["estado"], "inativo")
        self.assertEqual(documento["leituras"]["ram_disponivel_kib"], 10000000)
        self.assertEqual(documento["leituras"]["swap_usada_kib"], 500000)
