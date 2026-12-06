import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import baseline


class TestBaseline(unittest.TestCase):
    def setUp(self):
        self.temporario = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporario.cleanup)
        self.pasta = Path(self.temporario.name)

    def calibracao_valida(self, overrides=None, backend="L-DVMM"):
        limiares = {
            "cpu_total_media_pct_max": 15,
            "cpu_total_desvio_pct_max": 3,
            "cpu_logica_mais_ocupada_media_pct_max": 40,
            "ram_disponivel_min_kib": 1_000_000,
            "pswpin_max_paginas": 0,
            "pswpout_max_paginas": 0,
            "resource_saver_esperado": "inativo",
            "cpu_logicas": ["cpu0_pct", "cpu1_pct"],
        }
        limiares.update(overrides or {})
        caminho = self.pasta / "calibracao.json"
        identidade = {
            "commit": "abc123",
            "worktree_limpo": True,
            "arquivos_sha256": {
                arquivo: "a" * 64
                for arquivo in baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
            },
            "versao_python": "Python 3.12.0",
        }
        proposta = {
            "tipo": "proposta_nao_oficial",
            "regra": "v1",
            "backend": backend,
            "k": 8,
            "identidade_codigo_coleta": identidade,
            "identidade_codigo_proposta": identidade,
            "limiares_propostos": limiares,
            "leave_one_out": {
                "total": 8,
                "reprovadas": 0,
                "resultados": [
                    {"baseline": indice, "reprovado": False, "motivos": []}
                    for indice in range(1, 9)
                ],
            },
        }
        proposta_original = json.dumps(proposta, indent=2, ensure_ascii=False)
        documento = {
            **proposta,
            "proposta_original_json": proposta_original,
            "aprovacao": {
                "status": "aprovada",
                "aprovado_por": "teste",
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
        caminho.write_text(json.dumps(documento), encoding="utf-8")
        return baseline.carregar_calibracao_baseline(backend, caminho)

    def test_identidade_calibracao_registra_hashes_dos_quatro_scripts_e_python(self):
        identidade_git = {
            "commit": "abc123",
            "worktree_limpo": True,
            "arquivos_sha256": {
                arquivo: "a" * 64
                for arquivo in baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
            },
        }
        with patch.object(
            baseline, "identidade_codigo", return_value=identidade_git
        ) as capturar:
            identidade = baseline.identidade_calibracao(self.pasta)

        capturar.assert_called_once_with(
            self.pasta, baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
        )
        self.assertNotIn("worktree_status_porcelain", identidade)
        self.assertEqual(identidade["versao_python"], sys.version)
        self.assertIsNone(baseline.validar_identidade_calibracao(identidade))

    def test_codigo_de_coleta_compara_host_monitor_e_baseline(self):
        raiz = Path(__file__).resolve().parents[1]
        identidade = {
            "arquivos_sha256": {
                arquivo: hashlib.sha256((raiz / arquivo).read_bytes()).hexdigest()
                for arquivo in (
                    "scripts/host_monitor.py", "scripts/baseline.py",
                )
            }
        }

        self.assertIsNone(baseline.validar_codigo_calibracao(identidade, raiz))
        identidade["arquivos_sha256"]["scripts/baseline.py"] = "0" * 64
        erro = baseline.validar_codigo_calibracao(identidade, raiz)

        self.assertIn("baseline.py diverge", erro)

    def test_metadados_da_calibracao_registram_commits_e_divergencia_orquestrador(self):
        raiz = Path(__file__).resolve().parents[1]
        calibracao = {
            "identidade_codigo_coleta": {
                "commit": "commit-coleta",
                "arquivos_sha256": {"scripts/orchestrator.py": "0" * 64},
            },
            "aprovacao": {"commit_codigo": "commit-aprovacao"},
        }

        metadados = baseline.metadados_codigo_calibracao(calibracao, raiz)

        self.assertEqual(metadados["commit_coleta"], "commit-coleta")
        self.assertEqual(metadados["commit_aprovacao"], "commit-aprovacao")
        self.assertTrue(metadados["orchestrator_diferente_da_calibracao"])

    @staticmethod
    def resumo_valido():
        return {
            "cpu_pct": {
                "cpu_total_pct": {"media": 12.5, "desvio_padrao": 2.0},
                "cpu0_pct": {"media": 20.0, "desvio_padrao": 8.0},
                "cpu1_pct": {"media": 30.0, "desvio_padrao": 9.0},
            },
            "ram_disponivel_kib": {"minimo": 2_000_000},
            "swap_usada_kib": {"maximo": 3_000_000},
            "pswpin_delta_paginas": 0,
            "pswpout_delta_paginas": 0,
        }

    def gravar_janela(self, amostras=58, *, duracao_s=60, evento_fim=True, alterar=None):
        eventos = self.pasta / "eventos_host.csv"
        with eventos.open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.writer(arquivo)
            escritor.writerow(("rodada", "evento", "epoch_ns", "monotonic_ns", "worker", "detalhe"))
            escritor.writerow(("sessao", "baseline_inicio", 1, 0, "", ""))
            if evento_fim:
                escritor.writerow(("sessao", "baseline_fim", 2, duracao_s * 1_000_000_000, "", ""))

        campos = (
            "tipo_amostra", "monotonic_ns", "intervalo_s", "cpu_total_pct",
            "cpu0_pct", "ram_disponivel_kib", "swap_usada_kib",
            "pswpin_delta_paginas", "pswpout_delta_paginas",
            "prazos_periodicos_pulados", "amostra_com_valores_invalidos", "deltas_invalidos",
        )
        with (self.pasta / "host.csv").open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.DictWriter(arquivo, fieldnames=campos)
            escritor.writeheader()
            for indice in range(amostras):
                amplitude_ns = (duracao_s - 2) * 1_000_000_000
                timestamp = round(
                    1_000_000_000 + indice * amplitude_ns / max(amostras - 1, 1)
                )
                linha = {
                    "tipo_amostra": "periodica",
                    "monotonic_ns": timestamp,
                    "intervalo_s": "",
                    "cpu_total_pct": 12.5,
                    "cpu0_pct": 20.0,
                    "ram_disponivel_kib": 2_000_000,
                    "swap_usada_kib": 3_000_000,
                    "pswpin_delta_paginas": 0,
                    "pswpout_delta_paginas": 0,
                    "prazos_periodicos_pulados": 0,
                    "amostra_com_valores_invalidos": "False",
                    "deltas_invalidos": "",
                }
                if indice and amostras > 1:
                    anterior = round(
                        1_000_000_000 + (indice - 1) * amplitude_ns / (amostras - 1)
                    )
                    linha["intervalo_s"] = (timestamp - anterior) / 1e9
                if alterar:
                    alterar(indice, linha)
                escritor.writerow(linha)

    def test_suficiencia_por_cobertura_com_58_amostras(self):
        self.gravar_janela()

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertIs(resultado["estado"], True)
        self.assertEqual(resultado["amostras"], 58)
        self.assertEqual(resultado["tolerancia_cadencia_s"], 1.05)

    def test_suficiencia_falha_com_prazo_pulado(self):
        self.gravar_janela(alterar=lambda i, linha: linha.update(
            prazos_periodicos_pulados=1 if i == 20 else 0
        ))

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertIs(resultado["estado"], False)
        self.assertIn("há prazos periódicos pulados", resultado["motivos"])

    def test_suficiencia_de_baseline_curto_usa_piso_da_duracao(self):
        self.gravar_janela(amostras=19, duracao_s=20)

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim", duracao_s=20
        )

        self.assertIs(resultado["estado"], True)
        self.assertEqual(resultado["amostras_minimas"], 18)

    def test_suficiencia_reprova_campo_de_qualidade_invalido(self):
        self.gravar_janela(alterar=lambda i, linha: linha.update(
            prazos_periodicos_pulados="x" if i == 20 else 0
        ))

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertEqual(resultado["estado"], "nao_avaliavel")
        self.assertTrue(any(
            "há campos de qualidade ausentes ou inválidos" in motivo
            for motivo in resultado["motivos"]
        ))

    def test_suficiencia_nao_avaliavel_sem_marcador(self):
        self.gravar_janela(evento_fim=False)

        resultado = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertEqual(resultado["estado"], "nao_avaliavel")

    def test_gate_sem_limiares_fica_nao_calibrado(self):
        resultado = baseline.avaliar_gate_sessao(
            {"cpu_pct": {}}, {"estado": True}, "inativo"
        )

        self.assertEqual(resultado["estado"], "nao_calibrado")

    def test_gate_calibrado_exige_topologia_logica_completa(self):
        resultado = baseline.avaliar_gate_sessao(
            {"cpu_pct": {"cpu_total_pct": {"media": 12.5}}},
            {"estado": True}, "inativo", self.calibracao_valida(),
        )

        self.assertEqual(resultado["estado"], "nao_calibrado")
        self.assertIn("topologia lógica observada diverge dos limiares calibrados",
                      resultado["motivos"])

    def test_gate_aprova_resumo_dentro_dos_limites(self):
        resultado = baseline.avaliar_gate_sessao(
            self.resumo_valido(), {"estado": True}, "inativo",
            self.calibracao_valida(),
        )

        self.assertEqual(resultado, {"estado": "aprovado", "motivos": []})

    def test_gate_nao_usa_media_de_cpu_de_processos(self):
        resumo = self.resumo_valido()
        resumo["processos_top15"] = {
            "metodo_cpu_processo": "média desde o início do processo",
            "top15_cpu_media_desde_inicio": [
                {"cpu_pct_media_desde_inicio": 100_000}
            ],
        }

        resultado = baseline.avaliar_gate_sessao(
            resumo, {"estado": True}, "inativo", self.calibracao_valida(),
        )

        self.assertEqual(resultado, {"estado": "aprovado", "motivos": []})

    def test_gate_reprova_separadamente_cada_limite_agregado(self):
        casos = (
            ("CPU total média acima do limite", {"cpu_total_media_pct_max": 12},
             lambda r: r["cpu_pct"]["cpu_total_pct"].update(media=13)),
            ("dispersão da CPU total acima do limite", {"cpu_total_desvio_pct_max": 1},
             lambda r: r["cpu_pct"]["cpu_total_pct"].update(desvio_padrao=2)),
            ("média da CPU lógica mais ocupada acima do limite",
             {"cpu_logica_mais_ocupada_media_pct_max": 25}, None),
            ("RAM disponível abaixo do limite", {"ram_disponivel_min_kib": 2_100_000},
             lambda r: r["ram_disponivel_kib"].update(minimo=2_000_000)),
            ("atividade de swap-in acima do limite", {"pswpin_max_paginas": 0},
             lambda r: r.update(pswpin_delta_paginas=1)),
            ("atividade de swap-out acima do limite", {"pswpout_max_paginas": 0},
             lambda r: r.update(pswpout_delta_paginas=1)),
        )
        for motivo, overrides, alterar in casos:
            with self.subTest(motivo=motivo):
                resumo = self.resumo_valido()
                if alterar:
                    alterar(resumo)
                else:
                    resumo["cpu_pct"]["cpu1_pct"]["media"] = 30.1
                resultado = baseline.avaliar_gate_sessao(
                    resumo, {"estado": True}, "inativo",
                    self.calibracao_valida(overrides),
                )
                self.assertEqual(resultado["estado"], "reprovado")
                self.assertIn(motivo, resultado["motivos"])

    def test_gate_resource_saver_desconhecido_e_divergente_reprovam(self):
        calibracao = self.calibracao_valida()
        for estado, esperado in (
            ("desconhecido", "estado do Resource Saver não declarado"),
            ("ativo", "estado do Resource Saver diverge do esperado"),
        ):
            with self.subTest(estado=estado):
                resultado = baseline.avaliar_gate_sessao(
                    self.resumo_valido(), {"estado": True}, estado, calibracao
                )
                self.assertEqual(resultado["estado"], "reprovado")
                self.assertIn(esperado, resultado["motivos"])

    def test_gate_reprova_suficiencia_falsa(self):
        resultado = baseline.avaliar_gate_sessao(
            self.resumo_valido(), {"estado": False}, "inativo",
            self.calibracao_valida(),
        )

        self.assertEqual(resultado["estado"], "reprovado")
        self.assertIn("baseline sem amostragem suficiente", resultado["motivos"])

    def test_ausencia_backend_ou_limiar_incompleto_nao_calibra(self):
        ausente = baseline.carregar_calibracao_baseline(
            "L-DVMM", self.pasta / "nao_existe.json"
        )
        caminho = self.pasta / "sem_backend.json"
        identidade = {
            "commit": "abc123",
            "worktree_limpo": True,
            "arquivos_sha256": {
                arquivo: "a" * 64
                for arquivo in baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
            },
            "versao_python": "Python 3.12.0",
        }
        proposta = {
            "tipo": "proposta_nao_oficial",
            "regra": "v1",
            "backend": "L-DVMM",
            "k": 8,
            "identidade_codigo_coleta": identidade,
            "identidade_codigo_proposta": identidade,
            "limiares_propostos": {
                "cpu_total_media_pct_max": 15,
                "cpu_total_desvio_pct_max": 3,
                "cpu_logica_mais_ocupada_media_pct_max": 40,
                "ram_disponivel_min_kib": 1_000_000,
                "pswpin_max_paginas": 0,
                "pswpout_max_paginas": 0,
                "resource_saver_esperado": "inativo",
                "cpu_logicas": ["cpu0_pct"],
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
        proposta_original = json.dumps(proposta)
        caminho.write_text(json.dumps({
            **proposta,
            "proposta_original_json": proposta_original,
            "aprovacao": {
                "status": "aprovada",
                "aprovado_por": "teste",
                "aprovado_em": "2026-01-01T00:00:00+00:00",
                "sha256_proposta": hashlib.sha256(
                    proposta_original.encode("utf-8")
                ).hexdigest(),
                "commit_codigo": "abc123",
                "worktree_limpa": True,
                "k": 8,
                "loo_reprovacoes": 0,
            },
        }), encoding="utf-8")
        sem_backend = baseline.carregar_calibracao_baseline("L-QEMU", caminho)
        incompleta = self.calibracao_valida({"pswpout_max_paginas": None})

        self.assertEqual(ausente["estado"], "nao_calibrado")
        self.assertIsNone(ausente["sha256"])
        self.assertIn("arquivo de calibração ausente", ausente["motivos"])
        self.assertEqual(sem_backend["estado"], "nao_calibrado")
        self.assertIn("backend da proposta diverge", sem_backend["motivos"][0])
        self.assertEqual(incompleta["estado"], "nao_calibrado")
        self.assertIn("limiar inválido", incompleta["motivos"][0])

    def test_formato_legado_conjuntos_com_aprovacao_falsa_nao_calibra(self):
        caminho = self.pasta / "legado.json"
        proposta = {
            "versao": "1",
            "regra": "gate-agregado-baseline-v1",
            "conjuntos": {"L-DVMM": {"cpu_total_media_pct_max": 15}},
        }
        proposta_original = json.dumps(proposta)
        documento = {
            **proposta,
            "proposta_original_json": proposta_original,
            "aprovacao": {
                "status": "aprovada",
                "aprovado_por": "teste",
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
        caminho.write_text(json.dumps(documento), encoding="utf-8")

        resultado = baseline.carregar_calibracao_baseline("L-DVMM", caminho)

        self.assertEqual(resultado["estado"], "nao_calibrado")
        self.assertIn("formato legado", resultado["motivos"][0])

    def test_calibracao_registra_sha256_do_arquivo(self):
        calibracao = self.calibracao_valida()
        caminho = self.pasta / "calibracao.json"

        self.assertEqual(
            calibracao["sha256"],
            hashlib.sha256(caminho.read_bytes()).hexdigest(),
        )
        self.assertEqual(calibracao["versao"], "v1")

    def test_linha_final_truncada_e_ignorada(self):
        self.gravar_janela()
        with (self.pasta / "host.csv").open("a", encoding="utf-8") as arquivo:
            arquivo.write("periodica,")

        resumo = baseline.resumir_janela(
            self.pasta, "baseline_inicio", "baseline_fim"
        )
        suficiencia = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertEqual(resumo["amostras_periodicas"], 58)
        self.assertIs(suficiencia["estado"], True)

    def test_linha_truncada_interna_retira_janela_de_avaliacao(self):
        self.gravar_janela()
        caminho = self.pasta / "host.csv"
        linhas = caminho.read_text(encoding="utf-8").splitlines()
        linhas.insert(5, "periodica")
        caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")

        resumo = baseline.resumir_janela(
            self.pasta, "baseline_inicio", "baseline_fim"
        )
        suficiencia = baseline.avaliar_suficiencia(
            self.pasta, "baseline_inicio", "baseline_fim"
        )

        self.assertEqual(resumo["estado"], "nao_avaliavel")
        self.assertIn("NoneType", resumo["motivos"][0])
        self.assertEqual(suficiencia["estado"], "nao_avaliavel")
        self.assertIn("NoneType", suficiencia["motivos"][0])

    @patch.object(baseline.subprocess, "run")
    def test_cpu_de_processos_e_rotulada_como_media_desde_inicio(self, executar):
        saida = (
            "123 12.5 2048 Web Content\n"
            "124 3.2 512 Isolated Web Co\n"
            "125 0.5 256 DOM Worker\n"
            "126 1.0 1024 renderer (GPU)\n"
        )
        executar.side_effect = (
            subprocess.CompletedProcess(["ps"], 0, saida, ""),
            subprocess.CompletedProcess(["ps"], 0, saida, ""),
        )

        resultado = baseline.capturar_processos()

        self.assertIn("média desde o início", resultado["metodo_cpu_processo"])
        self.assertEqual(
            resultado["top15_cpu_media_desde_inicio"][0]["cpu_pct_media_desde_inicio"],
            12.5,
        )
        self.assertEqual(
            resultado["top15_cpu_media_desde_inicio"][0]["comando"],
            "Web Content",
        )
        self.assertEqual(
            [processo["comando"] for processo in resultado["top15_cpu_media_desde_inicio"]],
            ["Web Content", "Isolated Web Co", "DOM Worker", "renderer (GPU)"],
        )
        self.assertEqual(
            [processo["rss_kib"] for processo in resultado["top15_ram"]],
            [2048, 512, 256, 1024],
        )
        self.assertNotIn("top15_cpu", resultado)
        self.assertEqual(len(executar.call_args_list), 2)
        self.assertEqual(
            executar.call_args_list[0].args[0],
            ["ps", "-eo", "pid=,%cpu=,rss=,comm=", "--sort=-%cpu"],
        )

    @patch.object(baseline.subprocess, "run")
    def test_capturar_processos_rejeita_linha_com_menos_de_quatro_campos(self, executar):
        executar.return_value = subprocess.CompletedProcess(
            ["ps"], 0, "123 12.5 2048\n", ""
        )

        with self.assertRaisesRegex(ValueError, "Linha inesperada"):
            baseline.capturar_processos()

    def test_piloto_e_oficial_usam_diretorios_separados(self):
        piloto = baseline.pasta_categoria(self.pasta, "piloto", "testes_basicos")
        oficial = baseline.pasta_categoria(self.pasta, "oficial", "testes_basicos")

        self.assertNotEqual(piloto, oficial)
        self.assertEqual(piloto.parts[-2:], ("piloto", "testes_basicos"))
        self.assertEqual(oficial.parts[-2:], ("oficial", "testes_basicos"))
        with self.assertRaises(ValueError):
            baseline.pasta_categoria(self.pasta, "campanha", "testes_basicos")

    def test_metadados_de_sessao_oficial_exigem_sequencia_valida(self):
        metadados = baseline.validar_metadados_sessao(
            "oficial", "sessao-1", "ABBA", 3, "sorteio registrado antes da campanha"
        )
        self.assertEqual(metadados["sessao_id"], "sessao-1")
        self.assertEqual(metadados["sequencia"], "ABBA")
        self.assertEqual(metadados["posicao_sessao"], 3)
        with self.assertRaisesRegex(ValueError, "exige"):
            baseline.validar_metadados_sessao("oficial")
        with self.assertRaisesRegex(ValueError, "(?i)posição"):
            baseline.validar_metadados_sessao(
                "piloto", sequencia="AB", posicao_sessao=3
            )
        with self.assertRaisesRegex(ValueError, "somente A e B"):
            baseline.validar_metadados_sessao(
                "piloto", sequencia="ABX", posicao_sessao=1
            )

    def test_captura_de_janela_registra_marcadores_e_duracao(self):
        class ColetorFake:
            def __init__(self):
                self.eventos = []

            def registrar(self, evento):
                self.eventos.append(evento)

        coletor = ColetorFake()
        janela = {
            "resumo": {"amostras_periodicas": 58},
            "suficiencia": {"estado": True, "amostras": 58},
        }
        with (
            patch.object(baseline, "resumir_janela", return_value=janela["resumo"]),
            patch.object(baseline, "avaliar_suficiencia", return_value=janela["suficiencia"]),
            patch.object(baseline.time, "sleep") as dormir,
        ):
            resultado = baseline.capturar_janela(coletor, self.pasta, "baseline_rodada", 20)

        self.assertEqual(coletor.eventos, ["baseline_rodada_inicio", "baseline_rodada_fim"])
        dormir.assert_called_once_with(20)
        self.assertEqual(resultado["resumo"], janela["resumo"])
        self.assertEqual(resultado["suficiencia"], janela["suficiencia"])


if __name__ == "__main__":
    unittest.main()
