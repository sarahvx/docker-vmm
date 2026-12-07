"""Sessão Redis com Docker simulado (sem Docker real)."""

import csv
import json
import os
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import orchestrator, redis_imagens
from scripts.baseline import COLUNAS_AMOSTRA
from scripts import redis_prototipo as prototipo
from scripts import redis_sessao as sessao
from test_redis_latencia import hgrm
from test_redis_prototipo import DockerSimulado, capturar_janela_simulada

MEMINFO = "MemTotal:        4058000 kB\nMemFree:  100 kB\nMemAvailable:    3000000 kB\n"
IDS = {"redis": "sha256:" + "a" * 64, "memtier": "sha256:" + "b" * 64}
REFERENCIAS = {prototipo.IMAGEM_REDIS: IDS["redis"], prototipo.IMAGEM_CLIENTE: IDS["memtier"]}


class DockerSessao(DockerSimulado):
    """Acrescenta o que a sessão usa: image inspect, meminfo e .hgrm coerente."""

    def __init__(self, problema=None, ao_esperar=None, ao_parar=None, escala_hgrm=1,
                 meminfo_vm=None, atraso_leitura_aquecimento_s=2):
        super().__init__(problema)
        # Instante da leitura do aquecimento, em s depois do alvo (relógio da VM simulado).
        self.atraso_leitura_aquecimento_s = atraso_leitura_aquecimento_s
        self.escala_hgrm = escala_hgrm
        self.meminfo_vm = meminfo_vm or (lambda: MEMINFO)
        self.ao_esperar = ao_esperar
        self.ao_parar = ao_parar

    def __call__(self, *args, entrada=None, **kwargs):
        if args[:2] == ("image", "inspect"):
            self.chamadas.append(args)
            return subprocess.CompletedProcess(args, 0, REFERENCIAS[args[-1]] + "\n", "")
        if args[:2] == ("container", "exec") and prototipo.LER_MEMORIA_AQUECIMENTO in args:
            self.chamadas.append(args)
            caminhos = args[args.index(prototipo.LER_MEMORIA_AQUECIMENTO) + 1:]
            antes = self.alvos["aquecimento"] + int(self.atraso_leitura_aquecimento_s * 10**9)
            return subprocess.CompletedProcess(args, 0, json.dumps({
                "clientes_iniciados": len(caminhos), "antes_ns": antes, "depois_ns": antes + 10**6,
                "meminfo": self.meminfo_vm()}), "")
        if args[:2] == ("container", "exec") and "/proc/meminfo" in args:
            self.chamadas.append(args)
            return subprocess.CompletedProcess(args, 0, self.meminfo_vm(), "")
        if args[:2] == ("container", "wait") and self.ao_esperar:
            acao, self.ao_esperar = self.ao_esperar, None
            acao()
        if args[:2] == ("container", "stop") and self.ao_parar:
            acao, self.ao_parar = self.ao_parar, None
            acao()
        return super().__call__(*args, entrada=entrada, **kwargs)

    def copiar_cliente(self, origem, destino):
        super().copiar_cliente(origem, destino)
        if self.contadores:
            idx = int(self.recursos["container"][origem.split(":")[0]]["nome"].split("-")[-1])
            ops = 600 * idx
            e = self.escala_hgrm
            (Path(destino) / "medicao-latencia_GET_command_run_1.hgrm").write_text(hgrm([
                (0.05 * e, 0.0, 1), (0.1 * e, 0.5, ops // 2), (0.4 * e, 0.99, ops * 99 // 100),
                (0.5 * e, 1.0, ops)]))


def resumo_host(*_args):
    return {"cpu_pct": {"cpu_total_pct": {"media": 42.0}}, "ram_disponivel_kib": {"minimo": 123},
            "pswpin_delta_paginas": 0, "pswpout_delta_paginas": 0}


class TestSessaoRedis(unittest.TestCase):
    def executar(self, argumentos, fake=None, gate="nao_calibrado", saude=None, manifesto=None,
                 meminfo_host=MEMINFO, ram_bytes_docker_info=4058000 * 1024):
        fake = fake or DockerSessao()
        identidade = {"commit": "abc", "worktree_limpo": True, "worktree_status_porcelain": [],
                      "arquivos_sha256": {}}

        def pre_voo(rodada):
            rodada.configuracao["imagens"] = {"redis": {"id": IDS["redis"]},
                                              "memtier": {"id": IDS["memtier"]}}
            rodada.configuracao["vm"] = {"ram_bytes": ram_bytes_docker_info}

        with tempfile.TemporaryDirectory() as raiz:
            raiz = Path(raiz)
            extra = []
            if manifesto is not None:
                caminho = raiz / "manifesto.json"
                caminho.write_text(json.dumps(manifesto))
                (raiz / "manifesto.json.sha256").write_text(
                    f"{redis_imagens.sha256_arquivo(caminho)}  manifesto.json\n")
                extra = ["--manifesto-imagens", str(caminho)]
            (raiz / "meminfo_host").write_text(meminfo_host)
            memoria_host = patch.object(sessao, "MEMINFO_HOST", raiz / "meminfo_host")
            memoria_host.start()
            self.addCleanup(memoria_host.stop)
            with patch.object(sessao, "RAIZ", raiz), patch.object(sessao, "REPO_RAIZ", raiz), \
                    patch.object(prototipo, "RAIZ", raiz), patch.object(prototipo, "docker", fake), \
                    patch.object(prototipo, "ColetorHost") as coletor_rodada, \
                    patch.object(sessao, "ColetorHost") as coletor_sessao, \
                    patch.object(prototipo.RodadaRedis, "pre_voo", pre_voo), \
                    patch.object(prototipo, "capturar_janela", side_effect=capturar_janela_simulada), \
                    patch.object(sessao, "capturar_janela", side_effect=capturar_janela_simulada), \
                    patch.object(sessao, "capturar_processos", return_value={}), \
                    patch.object(prototipo, "avaliar_suficiencia",
                                 return_value={"estado": True, "motivos": [], "amostras": 60}), \
                    patch.object(sessao, "avaliar_gate_sessao",
                                 return_value={"estado": gate, "motivos": []}), \
                    patch.object(prototipo, "identidade_codigo", return_value=identidade), \
                    patch.object(sessao, "identidade_codigo", return_value=identidade), \
                    patch.object(sessao, "verificar_saude_docker",
                                 side_effect=saude or (lambda: "ok")), \
                    patch.object(sessao, "capturar_ambiente_host",
                                 return_value={"hipervisor_concorrente_detectado": False}), \
                    patch.object(sessao, "avaliar_preflight", return_value={"resultado": "PASS"}), \
                    patch.object(sessao, "conferir_backend_sem_criar_container",
                                 return_value={"backend_conferido": "ok"}), \
                    patch.object(sessao, "resumir_janela", side_effect=resumo_host), \
                    patch.object(prototipo.time, "sleep"):
                coletor_rodada.return_value.parar.return_value = 0
                coletor_sessao.return_value.parar.return_value = 0
                codigo = sessao.principal(["--backend", "L-DVMM", *argumentos, *extra])
            pastas = list((raiz / "dados").glob("*/redis/*")) if (raiz / "dados").exists() else []
            dados = {}
            linhas = []
            if pastas:
                pasta, = pastas
                for arquivo in pasta.rglob("*.json"):
                    dados[str(arquivo.relative_to(pasta))] = json.loads(arquivo.read_text())
                if (pasta / "resultados_redis.csv").exists():
                    with (pasta / "resultados_redis.csv").open(encoding="utf-8") as f:
                        linhas = list(csv.DictReader(f))
                manifesto = pasta / "SHA256SUMS"
                dados["_SHA256SUMS"] = manifesto.read_text() if manifesto.exists() else ""
                eventos = pasta / "eventos_host.csv"
                dados["_eventos"] = eventos.read_text() if eventos.exists() else ""
        return codigo, dados, linhas, fake

    def test_parametros(self):
        sessao.validar_parametros([1, 64], 30, None, "piloto")
        casos = (([3], 1, None, "piloto", False), ([1, 1], 1, None, "piloto", False),
                 ([1], 0, None, "piloto", False), ([1], 31, None, "piloto", False),
                 ([1], 1, None, "oficial", False), ([1], 1, 5, "oficial", True),
                 ([128], 1, None, "piloto", False), ([1], 1, -1, "piloto", False))
        for caso in casos:
            with self.subTest(caso=caso), self.assertRaises(ValueError):
                sessao.validar_parametros(*caso)

    def test_cronograma_igual_ao_do_sysbench_e_ordem_fixa(self):
        niveis = [1, 4, 16, 64]
        cronograma = sessao.montar_cronograma(niveis, 15, 123)
        esperado = orchestrator.gerar_cronograma(niveis, 15, 123)
        self.assertEqual(cronograma["blocos"], esperado["blocos"])
        self.assertEqual(cronograma["workload"], "redis")
        fixo = sessao.montar_cronograma(niveis, 2, 123, ordem_fixa=True)
        self.assertEqual([b["ordem_niveis"] for b in fixo["blocos"]], [niveis, niveis])

    def test_mostrar_cronograma_nao_usa_docker(self):
        with tempfile.TemporaryDirectory() as raiz, patch.object(prototipo, "docker") as docker, \
                patch("sys.stdout"):
            destino = Path(raiz) / "c.json"
            codigo = sessao.principal(["--mostrar-cronograma", str(destino), "--semente", "7",
                                       "--niveis", "1", "8", "--repeticoes", "3"])
            self.assertEqual(codigo, 0)
            self.assertEqual(len(json.loads(destino.read_text())["blocos"]), 3)
            self.assertTrue(Path(str(destino) + ".sha256").exists())
            docker.assert_not_called()

    def test_recuperacao_parametro_so_no_piloto(self):
        sessao.validar_recuperacao(30, "oficial")
        sessao.validar_recuperacao(120, "piloto")
        sessao.validar_recuperacao(300, "piloto")
        for caso in ((120, "oficial"), (29, "piloto"), (301, "piloto"), (True, "piloto"),
                     (30.0, "piloto")):
            with self.subTest(caso=caso), self.assertRaises(ValueError):
                sessao.validar_recuperacao(*caso)

    def test_oficial_recusa_recuperacao_diferente_de_30(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--categoria", "oficial", "--niveis", "1", "--repeticoes", "1",
                 "--semente", "1", "--recuperacao-s", "120"])
        self.assertEqual(codigo, 1)
        self.assertEqual(dados, {})            # recusado antes de criar a pasta da sessão
        self.assertFalse(fake.chamadas)

    def test_piloto_com_recuperacao_longa_e_n_anterior(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "4", "1", "--repeticoes", "1", "--semente", "1", "--ordem-fixa",
                 "--recuperacao-s", "120"])
        self.assertEqual(codigo, 0)
        self.assertEqual(dados["configuracao_sessao.json"]["recuperacao_s"], 120)
        self.assertEqual([(l["n"], l["n_anterior"], l["recuperacao_s"]) for l in linhas],
                         [("4", "", "120"), ("1", "4", "120")])
        for chave, valor in dados.items():
            if chave.endswith("configuracao_usada.json"):
                self.assertEqual(valor["recuperacao_s"], 120)
            if chave.endswith("baseline_host.json"):
                self.assertEqual(valor["recuperacao"]["duracao_nominal_s"], 120)
        rodadas = [v for k, v in dados.items() if k.endswith("resultado_rodada.json")]
        self.assertEqual(sorted((r["n"], r["ram_host"]["n_anterior"]) for r in rodadas),
                         [(1, 4), (4, None)])

    def test_piloto_padrao_usa_30_s(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"])
        self.assertEqual(codigo, 0)
        self.assertEqual(dados["configuracao_sessao.json"]["recuperacao_s"], 30)
        self.assertEqual(linhas[0]["recuperacao_s"], "30")

    def test_ram_do_host_por_fase_sem_a_limpeza(self):
        # Uma amostra por segundo; a limpeza (t = 15 s) tem o menor valor e não entra.
        ram = {1: 9000, 2: 8900, 3: 8700, 4: 8800, 5: 8850, 6: 8600, 7: 8400, 8: 8500,
               9: 8550, 10: 8300, 11: 8000, 12: 8100, 13: 8200, 14: 8250, 15: 5000,
               16: 8400, 17: 8600, 18: 8800, 19: 8900, 20: 9000}
        eventos = {"inicio_criacao_recursos": 2, "clientes_prontos": 5,
                   "fim_comando_liberar_aquecimento": 6, "fim_aquecimento_observado": 9,
                   "janela_carga_inicio": 10, "janela_carga_fim": 14,
                   "recuperacao_inicio": 16, "recuperacao_fim": 19}
        campos = sorted(COLUNAS_AMOSTRA)
        with tempfile.TemporaryDirectory() as raiz:
            pasta = Path(raiz)
            with (pasta / "eventos_host.csv").open("w", newline="") as f:
                escritor = csv.DictWriter(f, fieldnames=["evento", "monotonic_ns"])
                escritor.writeheader()
                for nome, s in eventos.items():
                    escritor.writerow({"evento": nome, "monotonic_ns": s * 10**9 - 1})
            with (pasta / "host.csv").open("w", newline="") as f:
                escritor = csv.DictWriter(f, fieldnames=campos)
                escritor.writeheader()
                for s, valor in ram.items():
                    linha = {c: "0" for c in campos}
                    linha.update(tipo_amostra="periodica", monotonic_ns=str(s * 10**9),
                                 ram_disponivel_kib=str(valor), amostra_com_valores_invalidos="False",
                                 deltas_invalidos="")
                    escritor.writerow(linha)
            host = {"baseline_rodada": {"ram_disponivel_kib": {"media": 9000.0}}}
            resultado = sessao.ram_host_rodada(pasta, host, 16)
        self.assertEqual(resultado["n_anterior"], 16)
        self.assertEqual(resultado["ram_disponivel_media_kib_baseline"], 9000.0)
        # Fases: criação [2, 4], aquecimento [6, 8], carga [10, 13], recuperação [16, 18].
        self.assertEqual(resultado["ram_disponivel_min_kib_por_fase"],
                         {"criacao": 8700, "aquecimento": 8400, "carga": 8000, "recuperacao": 8400})
        self.assertEqual(resultado["queda_ram_kib_carga"], 1000.0)
        self.assertEqual(resultado["ram_disponivel_fim_recuperacao_kib"], 8800)
        self.assertEqual(resultado["amostras_por_fase"],
                         {"criacao": 3, "aquecimento": 3, "carga": 4, "recuperacao": 3})

    def test_ram_do_host_com_amostra_ilegivel_fica_vazia(self):
        campos = sorted(COLUNAS_AMOSTRA)
        with tempfile.TemporaryDirectory() as raiz:
            pasta = Path(raiz)
            (pasta / "eventos_host.csv").write_text(
                "evento,monotonic_ns\njanela_carga_inicio,0\njanela_carga_fim,5000000000\n")
            with (pasta / "host.csv").open("w", newline="") as f:
                escritor = csv.DictWriter(f, fieldnames=campos)
                escritor.writeheader()
                for s, valor in ((1, "8000"), (2, "ilegível"), (3, "8100")):
                    linha = {c: "0" for c in campos}
                    linha.update(tipo_amostra="periodica", monotonic_ns=str(s * 10**9),
                                 ram_disponivel_kib=valor)
                    escritor.writerow(linha)
            resultado = sessao.ram_host_rodada(pasta, {}, 4)
        self.assertIsNone(resultado["ram_disponivel_min_kib_por_fase"]["carga"])
        self.assertIsNone(resultado["queda_ram_kib_carga"])

    def test_ram_do_host_sem_coletor_fica_vazia(self):
        with tempfile.TemporaryDirectory() as raiz:
            resultado = sessao.ram_host_rodada(Path(raiz), {}, None)
        self.assertIsNone(resultado["queda_ram_kib_carga"])
        self.assertIsNone(resultado["ram_disponivel_fim_recuperacao_kib"])
        self.assertEqual(set(resultado["ram_disponivel_min_kib_por_fase"].values()), {None})

    def test_meminfo(self):
        self.assertEqual(sessao.ler_meminfo(MEMINFO),
                         {"memtotal_kib": 4058000, "memavailable_kib": 3000000})

    def test_sessao_piloto_com_dois_niveis_validos_e_limpa(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "2", "--repeticoes", "1", "--semente", "1"])
        self.assertEqual(codigo, 0)
        resultado = dados["resultado_sessao.json"]
        self.assertEqual(resultado["status"], "concluida")
        self.assertEqual((resultado["rodadas_tentadas"], resultado["rodadas_validas"]), (2, 2))
        self.assertEqual(sorted(int(l["n"]) for l in linhas), [1, 2])
        por_n = {int(l["n"]): l for l in linhas}
        self.assertEqual(float(por_n[2]["get_s_redis_agregado"]), 30.0)
        self.assertEqual(float(por_n[2]["ops_s_memtier_agregado"]), 30.0)
        self.assertEqual(por_n[2]["latencia_confiavel"], "True")
        self.assertEqual(float(por_n[2]["p99_ms_agregado"]), 0.4)
        self.assertEqual(float(por_n[2]["cpu_total_media_pct_carga"]), 42.0)
        self.assertEqual(int(por_n[2]["vm_memavailable_kib_pos_preparo"]), 3000000)
        self.assertEqual(por_n[2]["containers"], "4")
        self.assertFalse(any(fake.recursos.values()))
        self.assertTrue(dados["_SHA256SUMS"])
        # O JSON do memtier de cada par (com a série por segundo) fica na pasta da rodada
        # e entra no SHA256SUMS da sessão.
        arquivados = {linha.split("  ", 1)[1] for linha in dados["_SHA256SUMS"].splitlines()}
        for par in (1, 2):
            for fase in ("aquecimento", "medicao"):
                self.assertTrue(any(c.startswith("rodada_") and c.endswith(f"_N2/par-{par}/{fase}.json")
                                    for c in arquivados), (par, fase))
        # Pico de memória: mínimo do MemAvailable do host.csv na janela de carga.
        total = int(por_n[2]["host_memtotal_kib"])
        self.assertEqual(int(por_n[2]["ram_disponivel_min_kib_carga"]), 123)
        self.assertAlmostEqual(float(por_n[2]["host_livre_min_pct_carga"]),
                               round(100 * 123 / total, 2))
        rodada = next(v for k, v in dados.items() if k.endswith("resultado_rodada.json"))
        self.assertTrue(rodada["valida"])
        self.assertEqual(rodada["memoria_host_carga"]["memavailable_min_kib_carga"], 123)
        self.assertEqual(dados["configuracao_sessao.json"]["imagens_ids"], IDS)

    def test_hgrm_divergente_invalida_so_a_latencia(self):
        # .hgrm em µs e JSON em ms: a conferência falha só na latência.
        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "2", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao(escala_hgrm=1000))
        self.assertEqual(codigo, 0)
        linha = linhas[0]
        self.assertEqual(linha["valida"], "True")
        self.assertEqual(linha["latencia_confiavel"], "False")
        self.assertEqual(float(linha["get_s_redis_agregado"]), 30.0)
        for coluna in ("p50_ms_agregado", "p99_ms_agregado", "p99_ms_mediana_pares",
                       "p99_ms_pior_par"):
            self.assertEqual(linha[coluna], "", coluna)
        rodada = next(v for k, v in dados.items() if k.endswith("resultado_rodada.json"))
        self.assertTrue(rodada["valida"])
        self.assertIn("diverge", rodada["metricas"]["latencia"]["erros"][0])

    def test_freio_de_memoria_da_vm_durante_a_criacao_encerra_a_sessao(self):
        # A VM "enche" depois do 8º servidor: o freio para antes da carga.
        leituras = []

        def meminfo_vm():
            leituras.append(1)
            livre = 3000000 if len(leituras) < 2 else 400000
            return f"MemTotal: 4058000 kB\nMemAvailable: {livre} kB\n"

        fake = DockerSessao(meminfo_vm=meminfo_vm)
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "16", "4", "--repeticoes", "1", "--semente", "1", "--ordem-fixa"],
                fake=fake)
        self.assertEqual(codigo, 1)
        resultado = dados["resultado_sessao.json"]
        self.assertEqual(resultado["status"], "freio_memoria")
        self.assertEqual(len(linhas), 1)                     # o N=4 não roda
        self.assertIn("freio_memoria", linhas[0]["categorias_falha"])
        self.assertIn("16 servidores iniciados", linhas[0]["motivo"])
        rodada = next(v for k, v in dados.items() if k.endswith("resultado_rodada.json"))
        self.assertEqual([l["servidores_iniciados"] for l in rodada["memoria_vm_durante_criacao"]],
                         [8, 16])
        self.assertNotIn("janela_carga_inicio", dados["_eventos"])
        self.assertFalse(any(fake.recursos.values()))      # limpeza feita

    def test_leitura_da_vm_que_falha_aciona_o_freio(self):
        fake = DockerSessao(meminfo_vm=lambda: "sem campos\n")
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "4", "--repeticoes", "1", "--semente", "1", "--ordem-fixa"],
                fake=fake)
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "freio_memoria")
        self.assertEqual(len(linhas), 1)
        self.assertIn("leitura da VM falhou", linhas[0]["motivo"])
        self.assertNotIn("janela_carga_inicio", dados["_eventos"])
        self.assertFalse(any(fake.recursos.values()))

    def test_timeout_na_leitura_do_aquecimento_so_fica_registrado(self):
        # 07/12 (L-QEMU, N=4): o docker exec sob carga passou do prazo. Emenda: melhor
        # esforço; não invalida nem freia.
        class ExecLento(DockerSessao):
            def __call__(self, *args, entrada=None, **kwargs):
                if prototipo.LER_MEMORIA_AQUECIMENTO in args:
                    self.chamadas.append(args)
                    raise subprocess.TimeoutExpired(["docker", *args], kwargs.get("limite"))
                return super().__call__(*args, entrada=entrada, **kwargs)

        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "2", "--semente", "1"], fake=ExecLento())
        self.assertEqual(codigo, 0)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "concluida")
        self.assertEqual([l["valida"] for l in linhas], ["True", "True"])
        self.assertEqual([l["aquecimento_leitura_ok"] for l in linhas], ["False", "False"])
        self.assertEqual(linhas[0]["vm_memavailable_kib_aquecimento"], "")
        rodada = dados[f"{linhas[0]['rodada']}/resultado_rodada.json"]
        self.assertIn("TimeoutExpired", rodada["leitura_aquecimento_motivo"])
        self.assertTrue(rodada["memoria_vm_aquecimento"]["falha_docker"])
        self.assertEqual(rodada["categorias_falha"], [])
        self.assertFalse(any(fake.recursos.values()))

    def test_prazo_da_leitura_do_aquecimento_vai_ate_o_fim_previsto(self):
        rodada = object.__new__(prototipo.RodadaRedis)
        rodada.pares = [prototipo.Par(1, "srv", "cli", servidor="srv", cliente="cli")]
        limites = []

        def falso_docker(*argumentos, limite=20, **_):
            limites.append(limite)
            return subprocess.CompletedProcess(["docker"], 0, '{"meminfo": ""}', "")

        with patch.object(prototipo, "docker", side_effect=falso_docker):
            rodada.ler_memoria_aquecimento(7.5)
        self.assertEqual(limites, [7.5])

    def test_leitura_da_vm_sem_resposta_do_docker_freia_como_infraestrutura(self):
        def sem_resposta():
            raise subprocess.TimeoutExpired(["docker", "exec"], 10)

        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao(meminfo_vm=sem_resposta))
        # O freio continua agindo (fail-closed), mas a categoria é de infraestrutura.
        self.assertEqual(dados["resultado_sessao.json"]["status"], "freio_memoria")
        self.assertEqual(linhas[0]["categorias_falha"], "falha_infraestrutura;freio_memoria")
        self.assertTrue(dados[f"{linhas[0]['rodada']}/resultado_rodada.json"]["falha_docker"])

    def test_erro_do_workload_continua_falha_de_workload(self):
        self.assertEqual(sessao.categorias_da_rodada({"erro_execucao": "RuntimeError: Par 1 falhou"}),
                         ["falha_workload"])
        self.assertEqual(sessao.categorias_da_rodada(
            {"erro_execucao": "TimeoutExpired: ...", "falha_docker": True}),
            ["falha_infraestrutura"])

    def test_leitura_do_host_que_falha_aciona_o_freio(self):
        with tempfile.TemporaryDirectory() as raiz, self.assertRaises(sessao.FreioMemoria):
            sessao.conferir_memoria_host(Path(raiz) / "nao_existe")
        with self.assertRaisesRegex(sessao.FreioMemoria, "ausente"):
            with tempfile.NamedTemporaryFile("w", suffix=".txt") as arquivo:
                arquivo.write("MemTotal: 1 kB\n")
                arquivo.flush()
                sessao.conferir_memoria_host(Path(arquivo.name))

    def test_skew_acima_de_250_ms_vira_alerta_e_get_em_voo_vai_ao_csv(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "2", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao("skew_alerta"))
        self.assertEqual(codigo, 0)
        linha, = linhas
        self.assertEqual(linha["valida"], "True")
        self.assertEqual(linha["alerta_skew_inicio"], "True")
        self.assertGreater(float(linha["dispersao_inicio_ms"]), 250)
        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "2", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao("em_voo"))
        linha, = linhas
        self.assertEqual(linha["valida"], "True", linha["motivo"])
        self.assertEqual(linha["alerta_skew_inicio"], "False")
        self.assertEqual(linha["get_em_voo_por_par"], "1:5;2:5")
        self.assertEqual(linha["get_em_voo_max"], "5")
        self.assertEqual(int(linha["vm_memavailable_kib_entre_fases"]), 3000000)
        self.assertEqual(int(linha["vm_memavailable_kib_depois_medicao"]), 3000000)

    def test_freio_entre_as_fases_para_antes_da_medicao(self):
        leituras = []

        def meminfo_vm():
            leituras.append(1)
            # 1ª: criação; 2ª: depois de criar; 3ª: aquecimento; 4ª: entre as fases (VM cheia).
            livre = 400000 if len(leituras) == 4 else 3000000
            return f"MemTotal: 4058000 kB\nMemAvailable: {livre} kB\n"

        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao(meminfo_vm=meminfo_vm))
        self.assertEqual(dados["resultado_sessao.json"]["status"], "freio_memoria")
        self.assertIn("entre as fases", linhas[0]["motivo"])
        self.assertNotIn("janela_carga_inicio", dados["_eventos"])
        self.assertFalse(any(fake.recursos.values()))

    def test_leitura_no_meio_do_aquecimento_freia_e_vai_ao_csv(self):
        leituras = []

        def meminfo_vm():
            leituras.append(1)
            # 3ª leitura: no meio do aquecimento, com os memtier do aquecimento ativos.
            livre = 2000000 if len(leituras) == 3 else 3000000
            return f"MemTotal: 4058000 kB\nMemAvailable: {livre} kB\n"

        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao(meminfo_vm=meminfo_vm))
        self.assertEqual(codigo, 0)
        self.assertEqual(int(linhas[0]["vm_memavailable_kib_aquecimento"]), 2000000)
        # Margem da leitura: consulta dos clientes, leitura da VM e fim do aquecimento − fim da leitura.
        tempos = next(v for k, v in dados.items()
                      if k.endswith("resultado_rodada.json"))["tempos_leitura_aquecimento"]
        self.assertIsNone(tempos["consulta_clientes_s"])   # consulta e leitura numa só chamada
        self.assertGreaterEqual(tempos["leitura_vm_s"], 0)
        self.assertGreater(tempos["margem_s"], 0)
        self.assertEqual(float(linhas[0]["aquecimento_margem_s"]), tempos["margem_s"])
        self.assertEqual(float(linhas[0]["aquecimento_leitura_vm_s"]), tempos["leitura_vm_s"])
        self.assertEqual(linhas[0]["aquecimento_consulta_clientes_s"], "")
        self.assertEqual(linhas[0]["aquecimento_leitura_ok"], "True")
        self.assertEqual(int(linhas[0]["vm_memavailable_kib_entre_fases"]), 3000000)
        # Ordem: libera o aquecimento → uma chamada lê a VM → libera a medição.
        chamadas = fake.chamadas
        liberar = [i for i, c in enumerate(chamadas) if prototipo.PUBLICAR_LIBERACAO in c]
        aquecimento = [i for i, c in enumerate(chamadas) if prototipo.LER_MEMORIA_AQUECIMENTO in c]
        self.assertEqual(len(aquecimento), 1)
        self.assertTrue(liberar[0] < aquecimento[0] < liberar[1])
        self.assertTrue(str(chamadas[aquecimento[0]][-1]).endswith("aquecimento-iniciado.json"))
        self.assertIn("aquecimento", chamadas[liberar[0]])
        self.assertIn("medicao", chamadas[liberar[1]])

        leituras.clear()

        def vm_cheia_no_aquecimento():
            leituras.append(1)
            livre = 400000 if len(leituras) == 3 else 3000000
            return f"MemTotal: 4058000 kB\nMemAvailable: {livre} kB\n"

        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao(meminfo_vm=vm_cheia_no_aquecimento))
        self.assertEqual(dados["resultado_sessao.json"]["status"], "freio_memoria")
        self.assertIn("no meio do aquecimento", linhas[0]["motivo"])
        self.assertFalse(any("medicao" in c for c in fake.chamadas
                             if prototipo.PUBLICAR_LIBERACAO in c))   # medição não liberada
        self.assertFalse(any(fake.recursos.values()))

    def test_leitura_fora_do_aquecimento_dos_clientes_nao_vale_mas_nao_invalida(self):
        # Timestamps dos clientes: no simulador o memtier do par 2 começa em alvo + 20 ms;
        # uma leitura em alvo + 10 ms não pega todos ativos.
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "2", "--repeticoes", "1", "--semente", "1"],
                fake=DockerSessao(atraso_leitura_aquecimento_s=0.01))
        self.assertEqual(codigo, 0)
        self.assertEqual(linhas[0]["valida"], "True")
        self.assertEqual(linhas[0]["aquecimento_leitura_ok"], "False")
        rodada = dados[f"{linhas[0]['rodada']}/resultado_rodada.json"]
        self.assertIn("par-2: memtier do aquecimento não estava ativo", rodada["leitura_aquecimento_motivo"])

    def test_validacao_da_leitura_pelos_timestamps(self):
        with tempfile.TemporaryDirectory() as raiz:
            pasta = Path(raiz) / "par-1"
            pasta.mkdir()
            (pasta / "aquecimento-estado.json").write_text(json.dumps(
                {"inicio_monotonic_ns": 100, "fim_monotonic_ns": 200}))
            leitura = {"memtotal_kib": 10, "memavailable_kib": 5, "antes_ns": 120, "depois_ns": 130}
            self.assertEqual(sessao.validar_leitura_aquecimento(leitura, [pasta]), (True, ""))
            ok, motivo = sessao.validar_leitura_aquecimento({**leitura, "depois_ns": 250}, [pasta])
            self.assertFalse(ok)
            ok, motivo = sessao.validar_leitura_aquecimento(leitura, [Path(raiz) / "par-2"])
            self.assertIn("ilegível", motivo)
            ok, motivo = sessao.validar_leitura_aquecimento({"erro": "x"}, [pasta])
            self.assertEqual((ok, motivo), (False, "x"))

    def test_sem_tempo_para_a_leitura_do_aquecimento_nao_tenta(self):
        with patch("sys.stdout"), patch.object(prototipo, "LEITURA_AQUECIMENTO_MIN_S", 1000):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"])
        self.assertEqual(codigo, 0)
        self.assertEqual(linhas[0]["aquecimento_leitura_ok"], "False")
        self.assertFalse(any(prototipo.LER_MEMORIA_AQUECIMENTO in c for c in fake.chamadas))
        rodada = dados[f"{linhas[0]['rodada']}/resultado_rodada.json"]
        self.assertIn("sem tempo antes do fim do aquecimento", rodada["leitura_aquecimento_motivo"])

    def test_memtotal_do_container_diferente_do_docker_info_cega_o_freio(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"],
                ram_bytes_docker_info=8 * 1024**3)
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "freio_cego")
        self.assertIn("freio de memória cego", linhas[0]["motivo"])
        self.assertIn("freio_memoria", linhas[0]["categorias_falha"])
        self.assertAlmostEqual(sessao.conferir_memtotal_vm({"memtotal_kib": 4058000},
                                                           4058000 * 1024 * 1.005), 0.005, 3)

    def test_freio_de_memoria_do_host_antes_de_criar_containers(self):
        pouca = "MemTotal: 16000000 kB\nMemAvailable: 1000000 kB\n"
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"], meminfo_host=pouca)
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "freio_memoria")
        self.assertIn("host com 976 MiB", linhas[0]["motivo"])
        self.assertFalse([c for c in fake.chamadas if c[:2] == ("container", "create")])

    def test_codigo_congelado_confere_com_a_tag(self):
        self.assertIsNone(sessao.conferir_codigo_congelado())
        with tempfile.TemporaryDirectory() as raiz:
            for arquivo in sessao.SHA256_CODIGO_CONGELADO:
                destino = Path(raiz) / arquivo
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes((sessao.RAIZ_CODIGO / arquivo).read_bytes())
            self.assertIsNone(sessao.conferir_codigo_congelado(raiz))
            with (Path(raiz) / "scripts/baseline.py").open("a") as arquivo:
                arquivo.write("\n")
            self.assertIn("baseline.py difere", sessao.conferir_codigo_congelado(raiz))

    def test_sessao_bloqueada_se_codigo_congelado_mudou(self):
        with patch.object(sessao, "conferir_codigo_congelado",
                          return_value="scripts/baseline.py difere da tag"), patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "--repeticoes", "1", "--semente", "1"])
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"],
                         "bloqueado_codigo_congelado_diferente")
        self.assertEqual(linhas, [])
        self.assertFalse([c for c in fake.chamadas if c[:2] == ("container", "create")])

    def test_oficial_exige_manifesto_antes_de_criar_pasta(self):
        with patch("sys.stdout"):
            codigo, dados, _, fake = self.executar(
                ["--categoria", "oficial", "--semente", "1", "--resource-saver", "inativo",
                 "--sessao-id", "r1", "--sequencia", "ABBA", "--posicao-sessao", "1",
                 "--origem-sorteio", "teste"])
        self.assertEqual(codigo, 1)
        self.assertEqual(dados, {})
        self.assertEqual(fake.chamadas, [])

    def oficial(self, manifesto_ids, gate="aprovado"):
        manifesto = {"imagens": {nome: {"id": valor} for nome, valor in manifesto_ids.items()},
                     "tar_sha256": "c" * 64}
        with patch("sys.stdout"):
            return self.executar(
                ["--categoria", "oficial", "--semente", "1", "--resource-saver", "inativo",
                 "--sessao-id", "r1", "--sequencia", "ABBA", "--posicao-sessao", "1",
                 "--origem-sorteio", "teste", "--niveis", "1"], gate=gate, manifesto=manifesto)

    def test_oficial_bloqueado_pelo_gate_sem_criar_containers(self):
        codigo, dados, _, fake = self.oficial(IDS, gate="nao_calibrado")
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "bloqueado_por_gate_baseline")
        self.assertFalse(any(c[:2] == ("container", "create") for c in fake.chamadas))

    def test_oficial_recusa_imagem_com_id_diferente_do_manifesto(self):
        codigo, dados, _, fake = self.oficial({"redis": IDS["redis"], "memtier": "sha256:" + "f" * 64})
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "falha_infraestrutura")
        self.assertFalse(any(c[:2] == ("container", "create") for c in fake.chamadas))

    def test_oficial_com_manifesto_correto_roda(self):
        codigo, dados, linhas, _ = self.oficial(IDS)
        self.assertEqual(codigo, 0, dados.get("resultado_sessao.json"))
        self.assertEqual(len(linhas), 1)
        self.assertEqual(dados["configuracao_sessao.json"]["manifesto_imagens"]["ids"], IDS)

    def test_docker_sem_resposta_encerra_a_sessao(self):
        chamadas = []

        def saude():
            chamadas.append(1)
            if len(chamadas) == 4:  # início, conferência, rodada 1, rodada 2
                raise orchestrator.DockerNaoResponsivo("sem resposta")
            return "ok"

        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "1", "2", "--semente", "1"], saude=saude)
        self.assertEqual(codigo, 1)
        resultado = dados["resultado_sessao.json"]
        self.assertEqual(resultado["status"], "docker_nao_responsivo")
        self.assertIn("falha_infraestrutura", resultado["categorias_falha"])
        self.assertEqual(resultado["rodadas_tentadas"], 1)
        self.assertEqual(len(linhas), 1)

    def test_limpeza_nao_confirmada_encerra_a_sessao(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, _ = self.executar(
                ["--niveis", "1", "2", "--ordem-fixa"], fake=DockerSessao("copia_falha"))
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "limpeza_nao_confirmada")
        self.assertEqual(len(linhas), 1)
        self.assertEqual(linhas[0]["valida"], "False")
        self.assertIn("falha_infraestrutura", linhas[0]["categorias_falha"])

    def test_desalinhamento_invalida_e_registra_diagnostico(self):
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "2"], fake=DockerSessao("desalinhado"))
        self.assertEqual(codigo, 1)
        self.assertEqual(dados["resultado_sessao.json"]["status"], "concluida_com_invalidas")
        linha, = linhas
        self.assertEqual(linha["valida"], "False")
        self.assertIn("dispersão início", linha["motivo"])
        self.assertGreaterEqual(float(linha["dispersao_inicio_ms"]), 1000)
        self.assertIn("falha_workload", linha["categorias_falha"])
        self.assertFalse(any(fake.recursos.values()))

    def test_um_sinal_real_para_a_sessao_e_o_segundo_so_e_registrado(self):
        def sinal():
            os.kill(os.getpid(), signal.SIGINT)

        fake = DockerSessao(ao_esperar=sinal, ao_parar=sinal)
        with patch("sys.stdout"):
            codigo, dados, linhas, fake = self.executar(
                ["--niveis", "1", "2", "--repeticoes", "2", "--semente", "3"], fake=fake)
        self.assertEqual(codigo, 130)
        resultado = dados["resultado_sessao.json"]
        self.assertEqual(resultado["status"], "interrompida")
        self.assertEqual(resultado["rodadas_tentadas"], 1)
        linha, = linhas
        self.assertEqual(linha["interrupcao"], "SIGINT")
        self.assertEqual(linha["valida"], "False")
        self.assertEqual(dados["_eventos"].count("sinal_recebido"), 2)
        self.assertFalse(any(fake.recursos.values()))
        self.assertTrue(dados["_SHA256SUMS"])
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)


if __name__ == "__main__":
    unittest.main()
