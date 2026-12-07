import json
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import baseline, redis_prototipo as redis

RAIZ_REPO = Path(__file__).resolve().parent.parent


def calibracao_ausente(backend, caminho=None):
    """Carregador real lendo um diretório vazio: o teste não depende do config/ do repositório.

    O campo "arquivo" continua sendo o caminho que o código pediu, relativo à raiz."""
    pedido = (Path(caminho) if caminho is not None
              else baseline.caminho_calibracao_baseline(backend))
    with tempfile.TemporaryDirectory() as vazio:
        resultado = baseline.carregar_calibracao_baseline(backend, Path(vazio) / pedido.name)
    resultado["arquivo"] = pedido.resolve().relative_to(RAIZ_REPO).as_posix()
    return resultado


def info_redis(hits, misses=0, erros=0):
    return (
        f"keyspace_hits:{hits}\nkeyspace_misses:{misses}\ntotal_error_replies:{erros}\n"
        f"cmdstat_get:calls={hits + misses},usec=0,rejected_calls=0,failed_calls=0\n"
    )


def json_memtier(inicio, segundos, ops):
    taxa = ops / segundos
    return {
        "run information": {"Format version": 2, "Seconds": segundos},
        "ALL STATS": {
            "Runtime": {"Time unit": "MILLISECONDS", "Interrupted": "false", "Start time": inicio,
                        "Finish time": inicio + segundos * 1000, "Total duration": segundos * 1000},
            "Totals": {"Count": ops, "Connection Errors": 0},
            "Gets": {"Count": ops, "Ops/sec": taxa, "Hits/sec": taxa, "Misses/sec": 0,
                     "Percentile Latencies": {"p50.000": 0.1, "p95.000": 0.2, "p99.000": 0.4}},
        },
    }


def capturar_janela_simulada(coletor, _pasta, nome, duracao):
    coletor.registrar(f"{nome}_inicio")
    coletor.registrar(f"{nome}_fim")
    return {
        "duracao_nominal_s": duracao,
        "resumo": {},
        "suficiencia": {"estado": True, "amostras": 60},
    }


class DockerSimulado:
    def __init__(self, problema=None):
        self.problema = problema
        self.recursos = {"container": {}, "network": {}, "volume": {}}
        self.chamadas = []
        self.contadores = {}
        self.alvos = {"aquecimento": 10 * 10**9, "medicao": 24 * 10**9}

    def __call__(self, *args, entrada=None, **kwargs):
        self.chamadas.append(args)
        tipo, verbo, *parametros = args
        stdout = ""
        if verbo == "create":
            nome = parametros[parametros.index("--name") + 1] if tipo == "container" else parametros[-1]
            identificador = nome + "-id" if tipo != "volume" else nome
            papel = "cliente" if "--entrypoint" in parametros else "servidor"
            self.recursos[tipo][identificador] = {"nome": nome, "papel": papel, "status": "created"}
            if self.problema == "resposta_perdida" and tipo == "container":
                raise subprocess.TimeoutExpired(args, timeout=20)
            stdout = identificador
        elif verbo == "ls":
            if self.problema == "consulta_limpeza_falha":
                raise RuntimeError("daemon indisponível")
            if self.problema == "consulta_redes_falha" and tipo == "network":
                raise RuntimeError("consulta de rede indisponível")
            stdout = "\n".join(self.recursos[tipo])
        elif verbo == "start":
            self.recursos[tipo][parametros[0]]["status"] = "running"
        elif verbo == "exec":
            if "--pipe" in parametros:
                if self.problema == "pre_carga":
                    return subprocess.CompletedProcess(args, 1, "errors: 1, replies: 10000\n", "")
                if entrada.count("SET\r\n") != 10_000:
                    raise AssertionError("Pré-carga incorreta.")
                stdout = "errors: 0, replies: 10000\n"
            elif "PING" in parametros:
                stdout = "PONG\n"
            elif "DBSIZE" in parametros:
                stdout = "10000\n"
            elif "server" in parametros:
                stdout = "redis_version:8.2.11\n"
            elif "commandstats" in parametros:
                servidor = parametros[0]
                passo = self.contadores.get(servidor, 0)
                idx = int(self.recursos["container"][servidor]["nome"].split("-")[-1])
                self.contadores[servidor] = passo + 1
                em_voo = 5 if self.problema == "em_voo" and passo == 2 else 0
                stdout = info_redis((0, 100 * idx, 700 * idx)[passo] + em_voo,
                                    misses=int(self.problema == "miss" and passo == 2))
            elif redis.PUBLICAR_LIBERACAO in parametros:
                stdout = str(self.alvos[parametros[-2]])
            elif redis.CONSULTAR_ESTADOS in parametros:
                caminhos = parametros[parametros.index(redis.CONSULTAR_ESTADOS) + 1:]
                if self.problema == "sem_aquecimento" and caminhos[0].endswith("aquecimento-iniciado.json"):
                    return subprocess.CompletedProcess(args, 0, "", "")
                estados = [{"codigo": 0} for _ in caminhos]
                if self.problema == "aquecimento" and caminhos[0].endswith("aquecimento-estado.json"):
                    estados[-1] = {"codigo": 1, "erro": "falha de aquecimento simulada"}
                stdout = json.dumps(estados)
            else:
                raise AssertionError(args)
        elif verbo == "wait":
            if self.problema in ("sigterm", "ctrl_c"):
                sinal = signal.SIGTERM if self.problema == "sigterm" else signal.SIGINT
                self.problema = "consulta_limpeza_falha"
                raise redis.Interrupcao(sinal)
            self.recursos[tipo][parametros[0]]["status"] = "exited"
            stdout = "0\n"
        elif verbo == "inspect":
            estado = self.recursos[tipo][parametros[-1]]["status"]
            stdout = json.dumps({"Status": estado, "Running": estado == "running",
                                 "ExitCode": 0, "OOMKilled": False})
        elif verbo == "stop":
            self.recursos[tipo][parametros[-1]]["status"] = "exited"
        elif verbo == "logs":
            stdout = "log simulado\n"
        elif verbo == "cp":
            if ":/tmp/redis-resultados/." in parametros[0]:
                if self.problema == "copia_falha":
                    Path(parametros[1], "resultado-parcial.json").write_text(
                        '{"parcial": true}\n', encoding="utf-8"
                    )
                    return subprocess.CompletedProcess(args, 1, "", "falha simulada de cópia")
                self.copiar_cliente(*parametros)
        elif verbo == "rm":
            self.recursos[tipo].pop(parametros[-1])
        else:
            raise AssertionError(args)
        return subprocess.CompletedProcess(args, 0, stdout, "")

    def copiar_cliente(self, origem, destino):
        cliente = self.recursos["container"][origem.split(":")[0]]
        nome = cliente["nome"]
        idx = int(nome.split("-")[-1])
        pasta = Path(destino)
        if len(self.contadores) == 0:
            return
        redis.salvar_json(pasta / "pronto.json", {
            "par": idx, "servidor": nome.replace("-memtier-", "-redis-"),
            "versao_memtier": redis.VERSAO_MEMTIER, "pronto": True,
        })
        offset = 1_795_000_000_000_000_000
        for fase, duracao in redis.FASES.items():
            alvo = self.alvos[fase]
            inicio = alvo + idx * 10**7
            if self.problema == "desalinhado" and idx == 2 and fase == "medicao":
                inicio += 10**9
            if self.problema == "skew_alerta" and idx == 2 and fase == "medicao":
                inicio += 4 * 10**8
            fim = inicio + (duracao * 1000 + 10) * 10**6
            redis.salvar_json(pasta / f"{fase}-estado.json", {
                "codigo": 0, "alvo_monotonic_ns": alvo,
                "inicio_monotonic_ns": inicio, "fim_monotonic_ns": fim,
                "inicio_epoch_ns": offset + inicio, "fim_epoch_ns": offset + fim,
            })
            redis.salvar_json(pasta / f"{fase}.json",
                             json_memtier((offset + inicio) // 10**6, duracao, duracao * idx * 10))
            (pasta / f"{fase}-falhas.csv").write_text("timestamp,command,key,status,retries\n")
            (pasta / f"{fase}-latencia_GET_command_run_1.hgrm").touch()


class TestRedisPrototipo(unittest.TestCase):
    def test_falha_na_recuperacao_ainda_encerra_o_coletor(self):
        codigo = {
            "commit": "abc", "worktree_limpo": True,
            "arquivos_sha256": {},
        }
        with tempfile.TemporaryDirectory() as temporario, (
            patch.object(redis, "identidade_codigo", return_value=codigo)
        ):
            pasta = Path(temporario) / "tentativa"
            pasta.mkdir()
            rodada = redis.RodadaRedis(
                pasta, "tentativa", "L-DVMM", 1, "redis", "memtier"
            )
            rodada.iniciou_coletor = True
            rodada.carga_iniciada = True
            rodada.baseline_host["baseline_rodada"] = {"suficiencia": {"estado": True}}
            with (
                patch.object(
                    redis, "capturar_janela",
                    side_effect=RuntimeError("falha simulada de recuperação"),
                ) as capturar,
                patch.object(redis, "avaliar_suficiencia", return_value={
                    "estado": "nao_avaliavel", "motivos": ["marcadores ausentes"],
                }),
                patch.object(redis.ColetorHost, "parar", return_value=0) as parar,
            ):
                erros = rodada.finalizar()

        capturar.assert_called_once()
        parar.assert_called_once()
        self.assertIn("baseline de recuperação: falha simulada de recuperação", erros)

    def executar_simulado(
        self, problema=None, n=2, *, args_extra=(), captura=None, gate_estado="nao_calibrado",
        identidade=None,
    ):
        fake = DockerSimulado(problema)
        imagens = {"redis": {"id": "sha256:redis"}, "memtier": {"id": "sha256:memtier"}}
        identidade = identidade or {
            "commit": "abc", "worktree_limpo": True,
            "worktree_status_porcelain": [],
            "arquivos_sha256": {"scripts/redis_prototipo.py": "hash"},
        }

        def pre_voo(rodada):
            rodada.configuracao["imagens"] = imagens

        with tempfile.TemporaryDirectory() as raiz, (
            patch.object(redis, "RAIZ", Path(raiz))
        ), patch.object(redis, "ColetorHost") as coletor, patch.object(redis, "docker", fake), (
            patch.object(redis.RodadaRedis, "pre_voo", pre_voo)
        ), patch.object(redis, "capturar_processos", return_value={}), (
            patch.object(
                redis, "avaliar_suficiencia",
            return_value={"estado": True, "motivos": [], "amostras": 60},
            )
        ), patch.object(
            redis, "avaliar_gate_sessao",
            return_value={"estado": gate_estado, "motivos": []},
        ), patch.object(
            redis, "identidade_codigo",
            return_value=identidade,
        ), patch.object(
            redis, "carregar_calibracao_baseline", side_effect=calibracao_ausente,
        ), patch.object(redis.time, "sleep"):
            coletor.return_value.parar.return_value = 0
            with patch.object(
                redis, "capturar_janela",
                side_effect=captura or capturar_janela_simulada,
            ):
                codigo = redis.principal([
                    "--ambiente", "L-DVMM", "--n", str(n), *args_extra,
                ])
            categoria = (
                args_extra[args_extra.index("--categoria") + 1]
                if "--categoria" in args_extra else "piloto"
            )
            pasta, = (Path(raiz) / "dados" / categoria / "prototipo_redis").iterdir()
            dados = {str(f.relative_to(pasta)): json.loads(f.read_text())
                     for f in pasta.rglob("*.json")}
        return codigo, dados, fake

    def test_pre_carga_resp_exata_com_chaves_unicas_e_256_bytes(self):
        campos = redis.carga_inicial().split("\r\n")
        self.assertEqual(len(campos), 7 * redis.CHAVES + 1)
        for numero, i in enumerate(range(0, len(campos) - 1, 7), 1):
            chave = f"piloto:{numero}"
            self.assertEqual(campos[i:i + 6], ["*3", "$3", "SET", f"${len(chave)}", chave, "$256"])
            self.assertEqual(len(campos[i + 6]), 256)

    def test_oficial_exige_metadados_de_sessao_antes_de_criar_dados(self):
        with tempfile.TemporaryDirectory() as raiz, patch.object(redis, "RAIZ", Path(raiz)):
            with self.assertRaisesRegex(ValueError, "exige"):
                redis.principal([
                    "--ambiente", "L-DVMM", "--categoria", "oficial",
                ])
            self.assertFalse((Path(raiz) / "dados").exists())

    def test_oficial_recusa_arvore_suja_antes_de_iniciar_coletor_ou_docker(self):
        codigo, dados, fake = self.executar_simulado(
            n=1,
            args_extra=(
                "--categoria", "oficial", "--sessao-id", "sessao-1",
                "--sequencia", "AB", "--posicao-sessao", "1",
                "--origem-sorteio", "sequência registrada",
            ),
            identidade={
                "commit": "abc", "worktree_limpo": False,
                "worktree_status_porcelain": [" M scripts/redis_prototipo.py"],
                "arquivos_sha256": {},
            },
        )

        self.assertEqual(codigo, 1)
        self.assertEqual(fake.chamadas, [])
        configuracao = dados["configuracao_usada.json"]
        resultado = dados["resultado.json"]
        self.assertEqual(configuracao["sessao"]["sessao_id"], "sessao-1")
        self.assertFalse(configuracao["codigo"]["worktree_limpo"])
        self.assertEqual(resultado["status"], "bloqueado_worktree_sujo")

    def test_baseline_insuficiente_bloqueia_oficial_antes_de_criar_recursos(self):
        def capturar(_coletor, _pasta, nome, duracao):
            estado = nome != "baseline_rodada"
            return {
                "duracao_nominal_s": duracao,
                "resumo": {},
                "suficiencia": {
                    "estado": estado,
                    "motivos": [] if estado else ["cadência insuficiente"],
                    "amostras": 60 if estado else 10,
                },
            }

        codigo, dados, fake = self.executar_simulado(
            n=1,
            args_extra=(
                "--categoria", "oficial", "--sessao-id", "sessao-1",
                "--sequencia", "AB", "--posicao-sessao", "1",
                "--origem-sorteio", "sequência registrada",
            ),
            captura=capturar,
            gate_estado="aprovado",
        )

        self.assertEqual(codigo, 1)
        self.assertFalse(any(c[:2] == ("network", "create") for c in fake.chamadas))
        self.assertFalse(any(c[:2] == ("container", "create") for c in fake.chamadas))
        resultado = dados["resultado.json"]
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertFalse(resultado["rodadas_validas"])
        self.assertTrue(any(
            falha["etapa"] == "baseline_rodada"
            for falha in resultado["falhas_instrumentacao"]
        ))

    def test_ctrl_c_durante_recuperacao_grava_resultado_antes_de_finalizar(self):
        def capturar(coletor, pasta, nome, duracao):
            if nome == "recuperacao":
                raise redis.Interrupcao(signal.SIGINT)
            return capturar_janela_simulada(coletor, pasta, nome, duracao)

        mascara_original = redis.signal.pthread_sigmask

        def verificar_antes_de_desbloquear(modo, mascara):
            if modo == redis.signal.SIG_SETMASK:
                resultados = list(
                    (Path(redis.RAIZ) / "dados" / "piloto" / "prototipo_redis")
                    .glob("*/resultado.json")
                )
                self.assertEqual(len(resultados), 1)
                gravado = json.loads(resultados[0].read_text())
                self.assertEqual(gravado["interrupcao"], "SIGINT")
            return mascara_original(modo, mascara)

        with patch.object(
            redis.signal, "pthread_sigmask", side_effect=verificar_antes_de_desbloquear,
        ):
            codigo, dados, _ = self.executar_simulado(n=1, captura=capturar)

        self.assertEqual(codigo, 130)
        resultado = dados["resultado.json"]
        self.assertEqual(resultado["status"], "interrompida")
        self.assertEqual(resultado["interrupcao"], "SIGINT")
        self.assertEqual(
            dados["baseline_host.json"]["recuperacao"]["estado"], "interrompida"
        )
        self.assertTrue(any(
            falha["etapa"] == "recuperacao" and falha["estado"] == "interrompida"
            for falha in resultado["falhas_instrumentacao"]
        ))

    def test_falha_na_recuperacao_invalida_rodada_oficial_sem_repetir(self):
        def capturar(coletor, pasta, nome, duracao):
            if nome == "recuperacao":
                raise RuntimeError("recuperação simulada falhou")
            return capturar_janela_simulada(coletor, pasta, nome, duracao)

        codigo, dados, _ = self.executar_simulado(
            n=1,
            args_extra=(
                "--categoria", "oficial", "--sessao-id", "sessao-1",
                "--sequencia", "AB", "--posicao-sessao", "1",
                "--origem-sorteio", "sequência registrada",
            ),
            captura=capturar,
            gate_estado="aprovado",
        )

        resultado = dados["resultado.json"]
        self.assertEqual(codigo, 1)
        self.assertEqual(resultado["rodadas_tentadas"], 1)
        self.assertEqual(resultado["rodadas_validas"], 0)
        self.assertEqual(resultado["rodadas_invalidas"], 1)
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertEqual(
            dados["baseline_host.json"]["recuperacao"]["estado"],
            "falha_instrumentacao",
        )
        self.assertTrue(any(
            falha["etapa"] == "recuperacao" and falha["estado"] == "falha"
            for falha in resultado["falhas_instrumentacao"]
        ))

    def test_deltas_rejeitam_miss_resposta_erro_e_get_divergente(self):
        antes = redis.contadores_redis(info_redis(0).split("cmdstat_get:")[0])
        self.assertEqual(redis.validar_get(antes, redis.contadores_redis(info_redis(3)),
                                           {"ops_get": 3})["keyspace_hits"], 3)
        for texto in (info_redis(3, misses=1), info_redis(3, erros=1), info_redis(2)):
            with self.subTest(texto=texto), self.assertRaises(ValueError):
                redis.validar_get(antes, redis.contadores_redis(texto), {"ops_get": 3})

    def test_dois_pares_validados_em_bridge_e_limpos(self):
        codigo, dados, fake = self.executar_simulado()
        self.assertEqual(codigo, 0)
        resumo = dados["resultado.json"]
        self.assertEqual(resumo["get_bem_sucedidos_s_agregado"], 30)
        self.assertIsNone(resumo["percentis_agregados"])
        self.assertAlmostEqual(resumo["janela_vm"]["sobreposicao_ms"], 59_990)
        self.assertAlmostEqual(resumo["janela_vm"]["dispersao_inicio_ms"], 10)
        self.assertEqual(resumo["janela_vm"]["intervalos_entre_processos_ms"], [3990, 3990])
        self.assertEqual(dados["par-2/metricas.json"]["fases"]["medicao"]["get_bem_sucedidos"], 1200)
        self.assertEqual(dados["par-2/metricas.json"]["fases"]["medicao"]["p99_ms"], 0.4)
        self.assertEqual(dados["limpeza.json"]["depois"], {"containers": [], "redes": [], "volumes": []})
        configuracao = dados["configuracao_usada.json"]
        self.assertEqual(configuracao["categoria"], "piloto")
        self.assertEqual(configuracao["sessao"]["sessao_id"], resumo["tentativa"])
        self.assertEqual(configuracao["codigo"]["commit"], "abc")
        self.assertIn("scripts/redis_prototipo.py", configuracao["codigo"]["arquivos_sha256"])
        self.assertEqual(configuracao["gate_baseline_sessao"]["estado"], "nao_calibrado")
        self.assertEqual(
            configuracao["calibracao_baseline"]["estado"], "nao_calibrado"
        )
        self.assertIsNone(configuracao["calibracao_baseline"]["sha256"])
        self.assertEqual(
            configuracao["calibracao_baseline"]["arquivo"],
            "config/limiares_L-DVMM.json",
        )
        self.assertIsNotNone(configuracao["baseline_rodada"])
        self.assertIsNotNone(configuracao["baseline_host"]["recuperacao"])
        self.assertIs(resumo["suficiencia_amostral_host"]["estado"], True)
        self.assertEqual(configuracao["containers_carga"], 4)
        criacoes = [c for c in fake.chamadas if c[:2] == ("container", "create")]
        self.assertEqual(len(criacoes), 4)
        for args in criacoes:
            self.assertIn("--network", args)
            self.assertIn("never", args)
            self.assertIn(configuracao["rotulo"], args)
            self.assertFalse({"--publish", "-p", "--publish-all", "-P"}.intersection(args))
        rede, = [c for c in fake.chamadas if c[:2] == ("network", "create")]
        self.assertIn("bridge", rede)
        self.assertIn("--internal", rede)
        self.assertFalse(any(fake.recursos.values()))

    def test_um_par_valido_tem_dois_containers_e_vazao_do_par(self):
        codigo, dados, fake = self.executar_simulado(n=1)
        self.assertEqual(codigo, 0)
        self.assertEqual(dados["configuracao_usada.json"]["containers_carga"], 2)
        self.assertEqual(dados["resultado.json"]["get_bem_sucedidos_s_agregado"], 10)
        self.assertEqual(dados["resultado.json"]["janela_vm"]["sobreposicao_ms"], 60_000)
        self.assertFalse(any(fake.recursos.values()))

    def test_aquecimento_com_falha_nao_libera_medicao(self):
        codigo, dados, fake = self.executar_simulado("aquecimento")
        self.assertEqual(codigo, 1)
        self.assertIn("falha de aquecimento", dados["resultado.json"]["erro_execucao"])
        self.assertNotIn("get_bem_sucedidos_s_agregado", dados["resultado.json"])
        liberacoes = [c for c in fake.chamadas if redis.PUBLICAR_LIBERACAO in c]
        self.assertEqual([c[-2] for c in liberacoes], ["aquecimento"])
        self.assertFalse(any(fake.recursos.values()))

    def test_miss_e_desalinhamento_impedem_agregado(self):
        for problema in ("miss", "desalinhado"):
            with self.subTest(problema=problema):
                codigo, dados, fake = self.executar_simulado(problema)
                self.assertEqual(codigo, 1)
                self.assertNotIn("get_bem_sucedidos_s_agregado", dados["resultado.json"])
                self.assertIn("erro_validacao", dados["resultado.json"])
                self.assertFalse(any(fake.recursos.values()))

    def test_captura_falha_na_pre_carga_e_recurso_de_criacao_sem_resposta(self):
        for problema in ("pre_carga", "resposta_perdida"):
            with self.subTest(problema=problema):
                codigo, dados, fake = self.executar_simulado(problema)
                self.assertEqual(codigo, 1)
                self.assertIn("erro_execucao", dados["resultado.json"])
                self.assertFalse(any(fake.recursos.values()))
                self.assertFalse(any(dados["limpeza.json"]["depois"].values()))

    def test_falha_de_copia_preserva_cliente_e_resultados_parciais(self):
        codigo, dados, fake = self.executar_simulado("copia_falha", n=1)
        self.assertEqual(codigo, 1)
        self.assertNotIn("get_bem_sucedidos_s_agregado", dados["resultado.json"])
        pasta_par = "par-1/resultado-parcial.json"
        self.assertEqual(dados[pasta_par], {"parcial": True})
        limpeza = dados["limpeza.json"]
        cliente, = limpeza["clientes_preservados"]
        rede = dados["configuracao_usada.json"]["rede_bridge_interna"]
        self.assertEqual(cliente["id"], f"{rede}-memtier-1-id")
        self.assertEqual(cliente["nome"], f"{rede}-memtier-1")
        self.assertIn("falha simulada de cópia", cliente["erro"])
        self.assertEqual(cliente["estado_observado"]["Status"], "exited")
        self.assertTrue(cliente["resultados_path"].endswith("par-1"))
        self.assertEqual(len(limpeza["recursos_preservados_por_dependencia"]), 2)
        removidos = [chamada[-1] for chamada in fake.chamadas
                     if chamada[:3] == ("container", "rm", "--force")]
        self.assertNotIn(cliente["id"], removidos)
        self.assertEqual(fake.recursos["container"][cliente["id"]]["status"], "exited")
        self.assertIn(cliente["id"], limpeza["depois"]["containers"])
        self.assertTrue(limpeza["depois"]["redes"])
        self.assertTrue(limpeza["depois"]["volumes"])
        self.assertTrue(fake.recursos["network"])
        self.assertTrue(fake.recursos["volume"])

    def test_falha_de_um_inventario_nao_impede_limpeza_dos_outros(self):
        codigo, dados, fake = self.executar_simulado("consulta_redes_falha", n=1)
        self.assertEqual(codigo, 1)
        self.assertNotIn("get_bem_sucedidos_s_agregado", dados["resultado.json"])
        limpeza = dados["limpeza.json"]
        self.assertEqual(len(limpeza["antes"]["containers"]), 2)
        self.assertIsNone(limpeza["antes"]["redes"])
        self.assertEqual(len(limpeza["antes"]["volumes"]), 1)
        self.assertEqual(limpeza["depois"]["containers"], [])
        self.assertIsNone(limpeza["depois"]["redes"])
        self.assertEqual(limpeza["depois"]["volumes"], [])
        self.assertIn("redes", limpeza["depois"]["falhas_consulta"])
        self.assertFalse(fake.recursos["container"])
        self.assertFalse(fake.recursos["volume"])
        self.assertTrue(fake.recursos["network"])

    def test_interrupcao_preservada_quando_consulta_de_limpeza_falha(self):
        for problema, sinal in (("sigterm", signal.SIGTERM), ("ctrl_c", signal.SIGINT)):
            with self.subTest(sinal=sinal):
                codigo, dados, _ = self.executar_simulado(problema)
                self.assertEqual(codigo, 128 + sinal)
                self.assertEqual(dados["resultado.json"]["interrupcao"], sinal.name)
                self.assertTrue(dados["resultado.json"]["erros_limpeza"])
                self.assertIsNone(dados["limpeza.json"]["depois"]["containers"])
                self.assertIsNone(dados["limpeza.json"]["depois"]["redes"])
                self.assertIsNone(dados["limpeza.json"]["depois"]["volumes"])

    def test_categoria_oficial_bloqueia_antes_de_consultar_docker(self):
        fake = DockerSimulado()
        with tempfile.TemporaryDirectory() as raiz, (
            patch.object(redis, "RAIZ", Path(raiz))
        ), patch.object(redis, "ColetorHost") as coletor, patch.object(
            redis, "docker", fake
        ), patch.object(redis.RodadaRedis, "pre_voo") as pre_voo, patch.object(
            redis, "capturar_processos", return_value={}
        ), patch.object(
            redis, "capturar_janela", side_effect=capturar_janela_simulada,
        ), patch.object(
            redis, "avaliar_suficiencia",
            return_value={"estado": True, "motivos": [], "amostras": 60},
        ), patch.object(
            redis, "avaliar_gate_sessao",
            return_value={"estado": "nao_calibrado", "motivos": ["limiares não calibrados"]},
        ), patch.object(
            redis, "identidade_codigo",
            return_value={
                "commit": "abc", "worktree_limpo": True,
                "arquivos_sha256": {"scripts/redis_prototipo.py": "hash"},
            },
        ), patch.object(redis.time, "sleep"):
            coletor.return_value.parar.return_value = 0
            codigo = redis.principal([
                "--ambiente", "L-DVMM", "--n", "1", "--categoria", "oficial",
                "--sessao-id", "sessao-1", "--sequencia", "AB",
                "--posicao-sessao", "1", "--origem-sorteio", "sequência registrada",
            ])

            pre_voo.assert_not_called()
            self.assertEqual(fake.chamadas, [])
            pasta, = (Path(raiz) / "dados" / "oficial" / "prototipo_redis").iterdir()
            configuracao = json.loads((pasta / "configuracao_usada.json").read_text())
            resultado = json.loads((pasta / "resultado.json").read_text())

        self.assertEqual(codigo, 1)
        self.assertEqual(configuracao["categoria"], "oficial")
        self.assertEqual(configuracao["gate_baseline_sessao"]["estado"], "nao_calibrado")
        self.assertEqual(resultado["status"], "bloqueado_por_gate_baseline")



class TestErroDocker(unittest.TestCase):
    def rodar(self, codigo, *argumentos):
        resultado = subprocess.CompletedProcess(["docker"], codigo, "", "falhou")
        with patch.object(redis.subprocess, "run", return_value=resultado):
            redis.docker(*argumentos)

    def test_erro_do_docker_e_do_comando_no_container(self):
        with self.assertRaises(redis.ErroDocker):
            self.rodar(1, "container", "start", "x")
        with self.assertRaises(redis.ErroDocker):
            self.rodar(redis.CODIGO_ERRO_DAEMON, "container", "exec", "x", "true")
        with self.assertRaises(RuntimeError) as contexto:
            self.rodar(1, "container", "exec", "x", "false")
        self.assertNotIsInstance(contexto.exception, redis.ErroDocker)


class TestConsultaDoAquecimento(unittest.TestCase):
    def consultar(self, agora, prazo):
        rodada = object.__new__(redis.RodadaRedis)
        rodada.pares = [redis.Par(1, "srv", "cli", servidor="srv", cliente="cli")]
        limites = []

        def falso_docker(*argumentos, limite=20, **_):
            limites.append(limite)
            return subprocess.CompletedProcess(["docker"], 0, '[{"codigo": 0}]', "")

        with patch.object(redis, "docker", side_effect=falso_docker), \
                patch.object(redis.time, "monotonic", return_value=agora):
            self.assertTrue(rodada.clientes_aquecendo(prazo))
        return limites

    def test_prazo_do_exec_vai_ate_o_prazo_de_confirmacao(self):
        self.assertEqual(self.consultar(agora=100.0, prazo=106.0), [6.0])
        self.assertEqual(self.consultar(agora=100.0, prazo=100.2), [1.0])

    def test_janela_da_consulta_e_da_leitura_cabe_no_aquecimento(self):
        # A consulta começa em alvo + 2 s; o prazo de confirmação (alvo + 8 s) e o fim do
        # aquecimento (alvo + 10 s) deixam 6 s para a consulta e 8 s para consulta + leitura.
        inicio = redis.LEITURA_AQUECIMENTO_S
        self.assertEqual(redis.PRAZO_CONFIRMAR_AQUECIMENTO_S - inicio, 6)
        self.assertEqual(redis.FASES["aquecimento"] - inicio, 8)


if __name__ == "__main__":
    unittest.main()
