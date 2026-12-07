"""Uma tentativa diagnóstica Redis em bridge no Docker Desktop para Linux."""

import argparse
import hashlib
import json
import re
import signal
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .baseline import (
    DURACAO_BASELINE_RODADA_S,
    DURACAO_BASELINE_SESSAO_S,
    DURACAO_RECUPERACAO_S,
    avaliar_gate_sessao,
    avaliar_suficiencia,
    carregar_calibracao_baseline,
    capturar_janela,
    capturar_processos,
    identidade_codigo,
    pasta_categoria,
    validar_metadados_sessao,
)
from .host_monitor import ColetorHost, PRE_RODADA_S, configuracao_host
from .orchestrator import avaliar_backend, listar_processos_kvm
from .redis_cliente import FASES as FASES_CLIENTE
from .redis_metricas import ler_memtier

RAIZ = Path(__file__).resolve().parent.parent
REPO_RAIZ = RAIZ
CONTEXTO = "desktop-linux"
IMAGEM_REDIS = "redis:8.2.11-bookworm"
IMAGEM_CLIENTE = "docker-vmm-memtier:2.5.1"
VERSAO_REDIS = "8.2.11"
VERSAO_MEMTIER = "2.5.1"
CHAVES = 10_000
TAMANHO_VALOR = 256
PREFIXO = "piloto:"
FASES = dict(FASES_CLIENTE)
ANTECEDENCIA_S = 2
# N = pares cliente/servidor; cada N cria 2N containers. O Sysbench oficial vai
# até 64 containers (N = 1, 4, 16, 64; emenda 3); 128 foi só exploratório.
# Aqui 32 pares = 64 containers é o teto do desenho; 64 pares (128 containers)
# só entra como nível EXPLORATÓRIO do piloto, fora do desenho oficial.
NIVEIS_N = (1, 2, 4, 8, 16, 32, 64)
TETO_PARES_OFICIAL = 32

# Limites operacionais da validação funcional. Os pilotos definirão a metodologia.
FOLGA_DURACAO_MS = 1_000
# Rodada 4 (06/12): a dispersão (skew) de início acima deste valor é só ALERTA
# registrado, como no Sysbench; não invalida. Invalida: sobreposição < 59 s.
LIMITE_DISPERSAO_MS = 250
MIN_SOBREPOSICAO_MS = 59_000
# [HIPÓTESE] Critério 4: com pipeline 1 e 16 conexões, até 16 GETs podem estar
# em voo no fim da medição (o Redis respondeu, o memtier não contou).
GET_EM_VOO_MAX = 16
LIMITE_OSCILACAO_RELOGIO_MS = 50
# Rodada 8: leitura da memória da VM durante o aquecimento, com os N memtier do
# aquecimento ativos; só vale se todos os clientes publicarem que começaram até
# alvo + 8 s (o aquecimento acaba em alvo + 10 s). Fora da janela de medição.
# 07/12/2026: a consulta começa em alvo + 2 s (antes, + 5 s) e o seu prazo vai até
# alvo + 8 s; no L-QEMU com a VM saturada um docker exec passou de 5 s (piloto N=4).
LEITURA_AQUECIMENTO_S = 2
PRAZO_CONFIRMAR_AQUECIMENTO_S = 8
# Prazo operacional (não é critério de validade) para os clientes publicarem
# estados e encerrarem. Cresce com N porque as chamadas Docker são sequenciais.
PRAZO_CLIENTES_BASE_S = 25


def prazo_clientes_s(n):
    return PRAZO_CLIENTES_BASE_S + n // 2

PUBLICAR_LIBERACAO = """
import json, sys, time
from pathlib import Path
fase, antecedencia = sys.argv[1:3]
alvo = time.monotonic_ns() + int(antecedencia) * 10**9
destino = Path('/dados') / f'liberar-{fase}.json'
temporario = destino.with_suffix('.tmp')
temporario.write_text(json.dumps({'inicio_monotonic_ns': alvo}))
temporario.replace(destino)
print(alvo)
"""
CONSULTAR_ESTADOS = """
import json, sys
from pathlib import Path
caminhos = [Path(p) for p in sys.argv[1:]]
if all(p.is_file() for p in caminhos):
    print(json.dumps([json.loads(p.read_text()) for p in caminhos]))
"""


def salvar_json(caminho, dados):
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporario.replace(caminho)


class ErroDocker(RuntimeError):
    """Falha do próprio Docker (CLI ou daemon), não do comando rodado no container."""


# Código de saída do CLI quando o erro é do daemon, não do comando no container.
CODIGO_ERRO_DAEMON = 125


def docker(*argumentos, entrada=None, limite=20, verificar=True):
    comando = ["docker", "--context", CONTEXTO, *argumentos]
    resultado = subprocess.run(comando, input=entrada, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=limite)
    if verificar and resultado.returncode:
        mensagem = f"Docker {' '.join(argumentos[:2])}: {resultado.stderr.strip()}"
        # Em exec/run o código pode ser do comando no container (workload); nos
        # demais comandos (create, start, cp, inspect...) é sempre do Docker.
        no_container = bool({"exec", "run"} & set(argumentos[:2]))
        if not no_container or resultado.returncode == CODIGO_ERRO_DAEMON:
            raise ErroDocker(mensagem)
        raise RuntimeError(mensagem)
    return resultado


def carga_inicial():
    """Gera os mesmos comandos RESP para todos os servidores."""
    valor = "x" * TAMANHO_VALOR
    comandos = []
    for numero in range(1, CHAVES + 1):
        chave = f"{PREFIXO}{numero}"
        comandos.append(f"*3\r\n$3\r\nSET\r\n${len(chave)}\r\n{chave}\r\n"
                        f"${TAMANHO_VALOR}\r\n{valor}\r\n")
    return "".join(comandos)


def contadores_redis(texto):
    """Lê INFO stats e commandstats. cmdstat_get inexiste antes do primeiro GET."""
    campos = dict(linha.split(":", 1) for linha in texto.splitlines()
                  if ":" in linha and not linha.startswith("#"))
    nomes = ("keyspace_hits", "keyspace_misses", "total_error_replies")
    contadores = {nome: int(campos[nome]) for nome in nomes}
    if "cmdstat_get" in campos:
        get = dict(parte.split("=", 1) for parte in campos["cmdstat_get"].split(","))
        contadores.update({nome: int(get[nome]) for nome in ("calls", "rejected_calls", "failed_calls")})
    else:
        contadores.update(calls=0, rejected_calls=0, failed_calls=0)
    if min(contadores.values()) < 0:
        raise ValueError("Contadores Redis negativos.")
    return contadores


def validar_get(antes, depois, cliente):
    delta = {nome: depois[nome] - valor for nome, valor in antes.items()}
    if min(delta.values()) < 0:
        raise ValueError("Contadores Redis regrediram.")
    if any(delta[nome] for nome in ("keyspace_misses", "total_error_replies", "rejected_calls", "failed_calls")):
        raise ValueError(f"Redis registrou erros ou misses: {delta}")
    if not delta["calls"] == delta["keyspace_hits"] > 0:
        raise ValueError(f"GETs do Redis divergem entre calls e keyspace_hits: {delta}")
    em_voo = delta["calls"] - cliente["ops_get"]
    if not 0 <= em_voo <= GET_EM_VOO_MAX:
        raise ValueError(f"GETs do memtier divergem dos contadores Redis além de "
                         f"0..{GET_EM_VOO_MAX} em voo (calls - ops_get = {em_voo}): {delta}")
    delta["get_em_voo"] = em_voo
    return delta


def validar_janelas(pares):
    """Validação funcional em relógios da VM. O host permanece separado."""
    for fases in pares:
        for fase, duracao in FASES.items():
            d = fases[fase]
            if abs(d["duracao_real_ms"] - duracao * 1_000) > FOLGA_DURACAO_MS:
                raise ValueError(f"Duração fora da margem funcional em {fase}.")
        if fases["medicao"]["inicio_epoch_ms"] < fases["aquecimento"]["fim_epoch_ms"]:
            raise ValueError("Medição começou antes do fim do aquecimento.")
    medicoes = [f["medicao"] for f in pares]
    inicios = [m["inicio_epoch_ms"] for m in medicoes]
    fins = [m["fim_epoch_ms"] for m in medicoes]
    dispersao_inicio = max(inicios) - min(inicios)
    dispersao_fim = max(fins) - min(fins)
    sobreposicao = min(fins) - max(inicios)
    if sobreposicao < MIN_SOBREPOSICAO_MS:
        raise ValueError(
            "Janelas de medição insuficientemente alinhadas "
            f"(sobreposição {sobreposicao} ms < {MIN_SOBREPOSICAO_MS} ms; dispersão início "
            f"{dispersao_inicio} ms, fim {dispersao_fim} ms)."
        )
    intervalos = [f["medicao"]["inicio_epoch_ms"] - f["aquecimento"]["fim_epoch_ms"] for f in pares]
    return {"dispersao_inicio_ms": dispersao_inicio, "dispersao_fim_ms": dispersao_fim,
            "sobreposicao_ms": sobreposicao, "intervalos_entre_fases_ms": intervalos,
            "alerta_skew_inicio": dispersao_inicio > LIMITE_DISPERSAO_MS}


def auditar_cliente(arquivo, fase, alvo_ns):
    estado = json.loads((arquivo / f"{fase}-estado.json").read_text(encoding="utf-8"))
    if estado["codigo"] != 0 or estado["alvo_monotonic_ns"] != alvo_ns:
        raise ValueError(f"Estado inconsistente em {fase}.")
    inicio_mono, fim_mono = estado["inicio_monotonic_ns"], estado["fim_monotonic_ns"]
    inicio_epoch, fim_epoch = estado["inicio_epoch_ns"], estado["fim_epoch_ns"]
    if not alvo_ns <= inicio_mono < fim_mono:
        raise ValueError(f"Invólucro monotônico inconsistente em {fase}.")
    metricas = ler_memtier((arquivo / f"{fase}.json").read_text(encoding="utf-8"), FASES[fase])
    inicio_interno, fim_interno = metricas["inicio_epoch_ms"], metricas["fim_epoch_ms"]
    # O JSON tem resolução de milissegundos. Permite truncamento na primeira borda.
    if not inicio_epoch // 10**6 <= inicio_interno < fim_interno <= (fim_epoch + 999_999) // 10**6:
        raise ValueError(f"Tempos internos do memtier fora da execução em {fase}.")
    caminho_falhas = arquivo / f"{fase}-falhas.csv"
    linhas = caminho_falhas.read_text(encoding="utf-8").strip().splitlines()
    if linhas != ["timestamp,command,key,status,retries"]:
        raise ValueError(f"CSV de falhas em {fase} tem erros ou cabeçalho inválido.")
    for nome, chave in (("erros_conexao", "erros de conexão"), ("misses_s", "misses")):
        if metricas[nome] != 0:
            raise ValueError(f"memtier registrou {chave} em {fase}.")
    metricas["atraso_disparo_vm_ms"] = (inicio_mono - alvo_ns) / 10**6
    metricas["envoltorio_monotonico_vm_ns"] = [inicio_mono, fim_mono]
    metricas["arquivos_hdr"] = sorted(p.name for p in arquivo.glob(f"{fase}-latencia*.hgrm"))
    return metricas, (inicio_epoch - inicio_mono, fim_epoch - fim_mono)


@dataclass
class Par:
    numero: int
    nome_servidor: str
    nome_cliente: str
    servidor: str = ""
    cliente: str = ""


class RodadaRedis:
    def __init__(
        self, pasta, tentativa, ambiente, n, imagem_redis, imagem_cliente,
        categoria="piloto", estado_resource_saver="desconhecido", metadados_sessao=None,
        calibracao_baseline=None, duracao_recuperacao_s=DURACAO_RECUPERACAO_S,
    ):
        self.pasta = pasta
        # Janela de recuperação depois da limpeza: 30 s (baseline.py) por padrão;
        # o piloto pode alongá-la para medir a curva de retorno da RAM do host.
        self.duracao_recuperacao_s = duracao_recuperacao_s
        self.tentativa = tentativa
        self.ambiente = ambiente
        self.n = n
        self.categoria = categoria
        self.estado_resource_saver = estado_resource_saver
        self.metadados_sessao = metadados_sessao or {}
        self.calibracao_baseline = calibracao_baseline or carregar_calibracao_baseline(
            ambiente
        )
        self.interrompida = False
        self.interrupcao_recuperacao = None
        # Opcionais (freio de memória da sessão): depois de iniciar cada servidor e
        # entre as fases (clientes ativos, antes de liberar a medição).
        self.ao_iniciar_servidor = None
        self.ao_entre_fases = None
        self.ao_aquecimento = None
        self.carga_iniciada = False
        self.falhas_instrumentacao = []
        self.referencias = {"redis": imagem_redis, "memtier": imagem_cliente}
        self.rotulo = f"dvmm.redis.tentativa={tentativa}"
        self.rede = f"dvmm-redis-{tentativa}"
        self.volume = f"{self.rede}-sincronizacao"
        self.pares = [Par(i, f"{self.rede}-redis-{i}", f"{self.rede}-memtier-{i}")
                      for i in range(1, n + 1)]
        self.coletor = ColetorHost(pasta, tentativa)
        self.iniciou_coletor = False
        self.iniciou_recursos = False
        self.alvos = {}
        self.saidas = {}
        self.baseline_host = {"baseline_rodada": None, "recuperacao": None}
        for par in self.pares:
            (pasta / f"par-{par.numero}").mkdir()
        self.configuracao = {
            "tentativa": tentativa, "categoria": categoria,
            "sessao": self.metadados_sessao,
            "ambiente": ambiente, "contexto": CONTEXTO, "n": n,
            "resource_saver": {
                "estado": estado_resource_saver, "origem": "declaracao_operador",
            },
            "calibracao_baseline": {
                chave: valor for chave, valor in self.calibracao_baseline.items()
                if chave != "limiares"
            },
            "containers_carga": 2 * n, "rede_bridge_interna": self.rede,
            "volume_sincronizacao": self.volume, "rotulo": self.rotulo,
            "redis": {"versao": VERSAO_REDIS, "persistencia": False, "chaves": CHAVES,
                      "prefixo": PREFIXO, "valor_bytes": TAMANHO_VALOR, "pre_carga": "SET via RESP"},
            "memtier": {"versao": VERSAO_MEMTIER, "operacao": "GET", "padrao": "R:R",
                        "threads": 1, "conexoes_por_thread": 16, "pipeline": 1,
                        "percentis": [50, 95, 99], "segundos_por_fase": FASES},
            "pre_rodada_s": PRE_RODADA_S, "antecedencia_barreira_s": ANTECEDENCIA_S,
            "leitura_aquecimento_s": LEITURA_AQUECIMENTO_S,
            "prazo_confirmar_aquecimento_s": PRAZO_CONFIRMAR_AQUECIMENTO_S,
            "recuperacao_s": duracao_recuperacao_s,
            "criterios_funcionais_ms": {
                "folga_duracao": FOLGA_DURACAO_MS, "alerta_dispersao": LIMITE_DISPERSAO_MS,
                "minima_sobreposicao": MIN_SOBREPOSICAO_MS,
                "maxima_variacao_offset_vm": LIMITE_OSCILACAO_RELOGIO_MS,
            },
            "referencias_imagens": self.referencias, "uso": "diagnostico_funcional",
            "codigo": identidade_codigo(
                REPO_RAIZ,
                (
                    "scripts/redis_prototipo.py", "scripts/redis_cliente.py",
                    "scripts/redis_metricas.py", "scripts/orchestrator.py",
                    "scripts/host_monitor.py", "scripts/baseline.py",
                ),
                arquivo_calibracao=self.calibracao_baseline.get("arquivo"),
            ),
        }
        self.salvar_configuracao()

    def salvar_configuracao(self):
        self.configuracao["pares"] = [vars(par) for par in self.pares]
        self.configuracao["alvos_monotonicos_vm_ns"] = self.alvos
        salvar_json(self.pasta / "configuracao_usada.json", self.configuracao)

    def pasta_par(self, par):
        return self.pasta / f"par-{par.numero}"

    def evento(self, *args, **kwargs):
        if (self.pasta / "eventos_host.csv").exists():
            self.coletor.registrar(*args, **kwargs)

    def pre_voo(self):
        info = json.loads(docker("info", "--format", "{{json .}}").stdout)
        if (info["OperatingSystem"], info["OSType"], info["NCPU"]) != ("Docker Desktop", "linux", 4):
            raise RuntimeError("Esperado Docker Desktop Linux com 4 vCPUs.")
        processos = listar_processos_kvm()
        ok, evidencia = avaliar_backend(processos, self.ambiente)
        if not ok:
            raise RuntimeError(evidencia)
        self.configuracao["vm"] = {"kernel": info["KernelVersion"], "vcpus": info["NCPU"],
                                   "ram_bytes": info["MemTotal"], "engine": info["ServerVersion"],
                                   "evidencia_backend": evidencia}
        imagens = {}
        for nome, referencia in self.referencias.items():
            imagem, = json.loads(docker("image", "inspect", "--", referencia).stdout)
            if (imagem["Os"], imagem["Architecture"]) != ("linux", "amd64"):
                raise RuntimeError(f"Imagem {referencia} precisa ser linux/amd64.")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", imagem["Id"]):
                raise RuntimeError(f"Identidade da imagem {referencia} ausente.")
            imagens[nome] = {"id": imagem["Id"], "repo_digests": imagem.get("RepoDigests") or [],
                             "plataforma": "linux/amd64",
                             "rotulos": imagem.get("Config", {}).get("Labels") or {}}
        self.configuracao["imagens"] = imagens
        self.configuracao["monitoramento_host"] = configuracao_host()
        self.configuracao["sha256_prototipo"] = {
            nome: hashlib.sha256((RAIZ / "scripts" / nome).read_bytes()).hexdigest()
            for nome in ("redis_prototipo.py", "redis_cliente.py", "redis_metricas.py")
        }
        self.salvar_configuracao()

    def preparar(self):
        self.baseline_host["baseline_rodada"] = capturar_janela(
            self.coletor, self.pasta, "baseline_rodada", DURACAO_BASELINE_RODADA_S
        )
        suficiencia = self.baseline_host["baseline_rodada"]["suficiencia"]
        if suficiencia["estado"] is not True:
            falha = {
                "etapa": "baseline_rodada",
                "estado": suficiencia["estado"],
                "motivos": suficiencia.get("motivos", []),
            }
            self.falhas_instrumentacao.append(falha)
            if self.categoria == "oficial":
                raise RuntimeError(
                    "Baseline por rodada insuficiente; recursos Redis não foram criados."
                )
        salvar_json(self.pasta / "baseline_host.json", self.baseline_host)
        self.configuracao["baseline_rodada"] = self.baseline_host["baseline_rodada"]
        self.salvar_configuracao()
        time.sleep(PRE_RODADA_S)
        self.evento("inicio_criacao_recursos", detalhe=self.rotulo)
        self.iniciou_recursos = True
        rede_id = docker("network", "create", "--driver", "bridge", "--internal",
                         "--label", self.rotulo, self.rede).stdout.strip()
        self.configuracao["rede_id"] = rede_id
        self.salvar_configuracao()
        docker("volume", "create", "--label", self.rotulo, self.volume)
        imagens = self.configuracao["imagens"]
        for par in self.pares:
            par.servidor = docker(
                "container", "create", "--pull", "never", "--network", rede_id,
                "--name", par.nome_servidor, "--label", self.rotulo,
                "--label", f"dvmm.redis.par={par.numero}", "--label", "dvmm.redis.papel=servidor",
                "--tmpfs", "/data", imagens["redis"]["id"], "redis-server",
                "--bind", "0.0.0.0", "--protected-mode", "no", "--save", "", "--appendonly", "no",
            ).stdout.strip()
            self.salvar_configuracao()
            docker("container", "start", par.servidor)
            if self.ao_iniciar_servidor:
                self.ao_iniciar_servidor(par)
        comandos = carga_inicial()
        for par in self.pares:
            self.preparar_servidor(par, comandos)
            par.cliente = docker(
                "container", "create", "--pull", "never", "--network", rede_id, "--init",
                "--mount", f"type=volume,src={self.volume},dst=/dados", "--name", par.nome_cliente,
                "--label", self.rotulo, "--label", f"dvmm.redis.par={par.numero}",
                "--label", "dvmm.redis.papel=cliente", "--entrypoint", "python3",
                imagens["memtier"]["id"], "-B", "-u", "/tmp/redis_cliente.py",
                "--par", str(par.numero), "--pares", str(self.n), "--servidor", par.nome_servidor,
            ).stdout.strip()
            self.salvar_configuracao()
            docker("container", "cp", str(RAIZ / "scripts/redis_cliente.py"),
                   f"{par.cliente}:/tmp/redis_cliente.py")
        for par in self.pares:
            docker("container", "start", par.cliente)
        self.esperar_arquivos("pronto.json")
        self.evento("clientes_prontos")

    def preparar_servidor(self, par, comandos):
        prazo = time.monotonic() + 20
        while True:
            ping = docker("container", "exec", par.servidor, "redis-cli", "PING",
                          verificar=False, limite=5)
            if ping.returncode == 0 and ping.stdout.strip() == "PONG":
                break
            if time.monotonic() >= prazo:
                raise RuntimeError(f"Redis do par {par.numero} não respondeu PONG.")
            time.sleep(0.2)
        versao = docker("container", "exec", par.servidor, "redis-cli", "--raw", "INFO", "server").stdout
        if f"redis_version:{VERSAO_REDIS}" not in versao.splitlines():
            raise ValueError(f"Versão do servidor Redis inesperada no par {par.numero}.")
        (self.pasta_par(par) / "redis-info-server.txt").write_text(versao, encoding="utf-8")
        self.evento("servidor_pronto", worker=par.numero)
        carga = docker("container", "exec", "-i", par.servidor, "redis-cli", "--pipe",
                       "--pipe-timeout", "10", entrada=comandos, limite=25, verificar=False)
        (self.pasta_par(par) / "pre-carga.log").write_text(carga.stdout + carga.stderr, encoding="utf-8")
        quantidade = docker("container", "exec", par.servidor, "redis-cli", "DBSIZE").stdout.strip()
        if carga.returncode or not re.search(rf"^errors: 0, replies: {CHAVES}$", carga.stdout, re.M):
            raise RuntimeError(f"Falha na pré-carga do par {par.numero}.")
        if quantidade != str(CHAVES):
            raise ValueError(f"Par {par.numero} com {quantidade} chaves. Esperadas {CHAVES}.")
        self.evento("pre_carga_concluida", worker=par.numero, detalhe=f"chaves={quantidade}")

    def esperar_arquivos(self, nome):
        caminhos = [f"/dados/par-{par.numero}/{nome}" for par in self.pares]
        prazo = time.monotonic() + prazo_clientes_s(self.n)
        while time.monotonic() < prazo:
            resposta = docker("container", "exec", self.pares[0].cliente, "python3", "-B",
                              "-c", CONSULTAR_ESTADOS, *caminhos, limite=5)
            if resposta.stdout.strip():
                for par, estado in zip(self.pares, json.loads(resposta.stdout), strict=True):
                    if estado["codigo"] != 0:
                        raise RuntimeError(f"Par {par.numero} falhou em {nome}: {estado.get('erro', '')}")
                return
            time.sleep(0.15)
        raise RuntimeError(f"Prazo para todos os clientes publicarem {nome}.")

    def liberar(self, fase):
        self.evento(f"inicio_comando_liberar_{fase}")
        resposta = docker("container", "exec", self.pares[0].cliente, "python3", "-B",
                          "-c", PUBLICAR_LIBERACAO, fase, str(ANTECEDENCIA_S), limite=5)
        self.alvos[fase] = int(resposta.stdout)
        self.evento(f"fim_comando_liberar_{fase}", detalhe=f"alvo_vm_ns={self.alvos[fase]}")
        self.salvar_configuracao()

    def registrar_contadores(self, destino):
        for par in self.pares:
            info = docker("container", "exec", par.servidor, "redis-cli", "--raw",
                          "INFO", "stats", "commandstats").stdout
            (self.pasta_par(par) / f"redis-{destino}.txt").write_text(info, encoding="utf-8")
            contadores_redis(info)

    def clientes_aquecendo(self, prazo):
        """True só se todos os clientes publicaram '<aquecimento>-iniciado.json' até o prazo."""
        caminhos = [f"/dados/par-{par.numero}/aquecimento-iniciado.json" for par in self.pares]
        while True:
            # O exec nunca passa do prazo de confirmação (mínimo de 1 s por tentativa).
            limite = max(1.0, prazo - time.monotonic())
            resposta = docker("container", "exec", self.pares[0].cliente, "python3", "-B",
                              "-c", CONSULTAR_ESTADOS, *caminhos, limite=limite, verificar=False)
            if resposta.returncode == 0 and resposta.stdout.strip():
                try:
                    estados = json.loads(resposta.stdout)
                except ValueError:
                    return False
                return all(e.get("codigo") == 0 for e in estados)
            if time.monotonic() >= prazo:
                return False
            time.sleep(0.15)

    def executar_fases(self):
        self.registrar_contadores("antes-aquecimento")
        self.liberar("aquecimento")
        liberado = time.monotonic()
        fim_aquecimento = liberado + ANTECEDENCIA_S + FASES["aquecimento"]
        if self.ao_aquecimento:
            # Leitura da VM no meio do aquecimento (pico com os memtier ativos). Fora da
            # janela de medição; durante o aquecimento só há estas consultas.
            time.sleep(ANTECEDENCIA_S + LEITURA_AQUECIMENTO_S)
            inicio_consulta = time.monotonic()
            aquecendo = self.clientes_aquecendo(
                liberado + ANTECEDENCIA_S + PRAZO_CONFIRMAR_AQUECIMENTO_S)
            consulta_s = time.monotonic() - inicio_consulta
            self.evento("aquecimento_confirmado" if aquecendo else "aquecimento_nao_confirmado",
                        detalhe=f"consulta_s={consulta_s:.3f}")
            self.ao_aquecimento(aquecendo, fim_aquecimento, consulta_s)
        restante = fim_aquecimento - time.monotonic()
        if restante > 0:
            time.sleep(restante)
        self.esperar_arquivos("aquecimento-estado.json")
        self.evento("fim_aquecimento_observado")
        self.registrar_contadores("entre-fases")
        if self.ao_entre_fases:
            self.ao_entre_fases()
        self.evento("janela_carga_inicio")
        self.carga_iniciada = True
        self.liberar("medicao")
        prazo = time.monotonic() + ANTECEDENCIA_S + FASES["medicao"] + prazo_clientes_s(self.n)
        for par in self.pares:
            restante = prazo - time.monotonic()
            if restante <= 0:
                raise RuntimeError("Prazo de encerramento dos clientes esgotado.")
            try:
                espera = docker("container", "wait", par.cliente, limite=restante)
            except subprocess.TimeoutExpired as erro:
                # Prazo dos clientes (workload), não do Docker: mesma mensagem do caso acima.
                raise RuntimeError("Prazo de encerramento dos clientes esgotado.") from erro
            self.saidas[par.numero] = int(espera.stdout)
            self.evento("cliente_encerramento_observado", worker=par.numero,
                        detalhe=f"codigo={self.saidas[par.numero]}")
        self.evento("janela_carga_fim")
        self.registrar_contadores("depois-medicao")

    def recursos_rotulados(self):
        filtro = f"label={self.rotulo}"
        consultas = {
            "containers": ("container", "ls", "-aq", "--no-trunc", "--filter", filtro),
            "redes": ("network", "ls", "-q", "--no-trunc", "--filter", filtro),
            "volumes": ("volume", "ls", "-q", "--filter", filtro),
        }
        recursos, falhas = {}, {}
        for tipo, comando in consultas.items():
            try:
                recursos[tipo] = docker(*comando).stdout.split()
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                recursos[tipo] = None
                falhas[tipo] = f"{type(erro).__name__}: {erro}"
        if falhas:
            recursos["falhas_consulta"] = falhas
        return recursos

    def finalizar(self):
        """Tenta cada ação mesmo após erro e distingue consulta falha de lista vazia."""
        evidencias = {"rotulo": self.rotulo, "antes": None, "depois": None, "acoes": [], "erros": []}
        erros = evidencias["erros"]

        def tentar(descricao, funcao, *args):
            try:
                return funcao(*args)
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                erros.append(f"{descricao}: {erro}")
                return None

        def acao(*args):
            descricao = " ".join(args[:3])
            try:
                retorno = docker(*args, verificar=False)
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                mensagem = f"{type(erro).__name__}: {erro}"
                evidencias["acoes"].append(
                    {"comando": args, "codigo": None, "erro": mensagem}
                )
                erros.append(f"{descricao}: {mensagem}")
                return None
            registro = {"comando": args, "codigo": retorno.returncode}
            evidencias["acoes"].append(registro)
            if retorno.returncode:
                registro["stderr"] = retorno.stderr
                erros.append(f"{descricao}: {retorno.stderr.strip()}")
                return None
            return retorno

        def observar_estado(cid):
            retorno = acao("container", "inspect", "--format", "{{json .State}}", cid)
            if retorno is None:
                ultima_acao = evidencias["acoes"][-1]
                return None, ultima_acao.get("erro") or ultima_acao.get("stderr")
            try:
                estado = json.loads(retorno.stdout)
            except ValueError as erro:
                mensagem = f"{type(erro).__name__}: {erro}"
                erros.append(f"interpretar estado de {cid}: {mensagem}")
                return None, mensagem
            return estado, None

        def copiar_resultados(cid, pasta):
            comando = ("container", "cp", f"{cid}:/tmp/redis-resultados/.", str(pasta))
            try:
                retorno = docker(*comando, verificar=False)
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                mensagem = f"{type(erro).__name__}: {erro}"
                evidencias["acoes"].append(
                    {"comando": comando, "codigo": None, "erro": mensagem}
                )
                erros.append(f"copiar resultados do cliente {cid}: {mensagem}")
                return False, mensagem
            registro = {"comando": comando, "codigo": retorno.returncode}
            evidencias["acoes"].append(registro)
            if retorno.returncode:
                mensagem = retorno.stderr.strip() or f"docker cp retornou código {retorno.returncode}"
                registro["stderr"] = retorno.stderr
                erros.append(f"copiar resultados do cliente {cid}: {mensagem}")
                return False, mensagem
            return True, None

        if self.iniciou_recursos:
            evidencias["antes"] = self.recursos_rotulados()
            for tipo, erro in evidencias["antes"].get("falhas_consulta", {}).items():
                erros.append(f"Inventário antes: consulta de {tipo} falhou: {erro}")
            conhecidos = {cid: (par, papel) for par in self.pares
                          for cid, papel in ((par.cliente, "cliente"), (par.servidor, "servidor")) if cid}
            encontrados = evidencias["antes"]
            inventario_containers = encontrados.get("containers")
            containers = list(dict.fromkeys([
                *conhecidos, *(inventario_containers if inventario_containers is not None else [])
            ]))
            clientes_preservados = []
            # Clientes criados antes de uma resposta perdida também são descobertos pelo rótulo.
            for cid in containers:
                par, papel = conhecidos.get(cid, (None, "nao_mapeado"))
                pasta = self.pasta_par(par) if par else self.pasta
                nome = papel if par else f"{papel}-{cid}"
                estado_antes, erro_estado = observar_estado(cid)
                if estado_antes is None or estado_antes.get("Running"):
                    acao("container", "stop", "--time", "5", cid)
                    estado_antes, erro_estado = observar_estado(cid)
                if estado_antes is not None:
                    tentar(f"salvar estado de {cid}", (pasta / f"{nome}-estado-docker.json").write_text,
                           json.dumps(estado_antes) + "\n")
                logs = acao("container", "logs", cid)
                if logs is not None:
                    tentar(f"salvar logs de {cid}", (pasta / f"{nome}.log").write_text,
                           logs.stdout + logs.stderr)
                if papel == "cliente":
                    copiado, erro_copia = copiar_resultados(cid, pasta)
                    if not copiado:
                        estado_final = estado_antes
                        erro_estado_final = erro_estado
                        if estado_final is None or estado_final.get("Running"):
                            parada = acao("container", "stop", "--time", "5", cid)
                            ultima_acao = evidencias["acoes"][-1]
                            erro_parada = None if parada else (
                                ultima_acao.get("erro") or ultima_acao.get("stderr")
                            )
                            estado_final, erro_estado_final = observar_estado(cid)
                        else:
                            erro_parada = None
                        clientes_preservados.append(cid)
                        registro = {
                            "id": cid,
                            "nome": par.nome_cliente,
                            "rotulo": self.rotulo,
                            "estado_observado": estado_final,
                            "erro": erro_copia,
                            "resultados_path": str(pasta),
                        }
                        if erro_estado_final:
                            registro["incerteza_estado"] = erro_estado_final
                        if erro_parada:
                            registro["erro_parada"] = erro_parada
                        evidencias.setdefault("clientes_preservados", []).append(registro)
                        continue
                acao("container", "rm", "--force", "--volumes", cid)

            recursos_dependentes = []
            preservar_dependencias = bool(clientes_preservados) or inventario_containers is None
            for tipo, chave in (("volume", "volumes"), ("network", "redes")):
                identificadores = encontrados.get(chave)
                if preservar_dependencias:
                    motivo = (
                        "dependência de cliente preservado"
                        if clientes_preservados
                        else "inventário de containers falhou; cliente não inventariado pode depender do recurso"
                    )
                    if identificadores is None:
                        identificador = (
                            self.volume if tipo == "volume"
                            else self.configuracao.get("rede_id", self.rede)
                        )
                        recursos_dependentes.append({
                            "tipo": tipo, "id": identificador, "estado": "nao_confirmado",
                            "motivo": f"consulta de {chave} falhou; {motivo}",
                        })
                    elif identificadores:
                        recursos_dependentes.extend(
                            {"tipo": tipo, "id": identificador, "estado": "preservado",
                             "motivo": motivo}
                            for identificador in identificadores
                        )
                    else:
                        identificador = (
                            self.volume if tipo == "volume"
                            else self.configuracao.get("rede_id", self.rede)
                        )
                        recursos_dependentes.append({
                            "tipo": tipo, "id": identificador, "estado": "nao_confirmado",
                            "motivo": f"não listado no inventário; {motivo}",
                        })
                    continue
                if identificadores is None:
                    continue
                for identificador in identificadores:
                    acao(tipo, "rm", identificador)
            if recursos_dependentes:
                evidencias["recursos_preservados_por_dependencia"] = recursos_dependentes
            evidencias["depois"] = self.recursos_rotulados()
            for tipo, erro in evidencias["depois"].get("falhas_consulta", {}).items():
                erros.append(f"Inventário depois: consulta de {tipo} falhou: {erro}")
            for tipo in ("containers", "redes", "volumes"):
                restantes = evidencias["depois"].get(tipo)
                if restantes:
                    erros.append(f"Recursos da tentativa ainda presentes em {tipo}: {restantes}")
        if not self.carga_iniciada:
            self.baseline_host["recuperacao"] = {
                "estado": "nao_avaliavel",
                "motivos": ["janela de medição não foi iniciada"],
            }
        elif self.iniciou_coletor and not self.interrompida:
            if erros:
                self.baseline_host["recuperacao"] = {
                    "estado": "nao_avaliavel",
                    "motivos": ["limpeza ou inventário de recursos não foi confirmado"],
                }
            else:
                try:
                    self.baseline_host["recuperacao"] = capturar_janela(
                        self.coletor, self.pasta, "recuperacao", self.duracao_recuperacao_s
                    )
                except KeyboardInterrupt as erro:
                    self.interrompida = True
                    numero = getattr(erro, "sinal", signal.SIGINT)
                    self.interrupcao_recuperacao = signal.Signals(numero).name
                    self.baseline_host["recuperacao"] = {
                        "estado": "interrompida",
                        "interrupcao": self.interrupcao_recuperacao,
                    }
                    self.falhas_instrumentacao.append({
                        "etapa": "recuperacao",
                        "estado": "interrompida",
                        "motivo": self.interrupcao_recuperacao,
                    })
                except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                    self.baseline_host["recuperacao"] = {
                        "estado": "falha_instrumentacao",
                        "erro": f"{type(erro).__name__}: {erro}",
                    }
                    self.falhas_instrumentacao.append({
                        "etapa": "recuperacao",
                        "estado": "falha",
                        "erro": f"{type(erro).__name__}: {erro}",
                    })
                    erros.append(f"baseline de recuperação: {erro}")
            recuperacao = self.baseline_host["recuperacao"]
            if (
                "suficiencia" in recuperacao
                and recuperacao["suficiencia"]["estado"] is not True
            ):
                suf_recuperacao = recuperacao["suficiencia"]
                self.falhas_instrumentacao.append({
                    "etapa": "recuperacao",
                    "estado": suf_recuperacao["estado"],
                    "motivos": suf_recuperacao.get("motivos", []),
                })
                erros.append("baseline de recuperação insuficiente.")
        self.baseline_host["suficiencia_amostral_host"] = (
            avaliar_suficiencia(
                self.pasta, "janela_carga_inicio", "janela_carga_fim"
            ) if self.iniciou_coletor else {
                "estado": "nao_avaliavel",
                "motivos": ["coletor não iniciado"],
                "amostras": 0,
            }
        )
        if (
            self.carga_iniciada
            and self.baseline_host["suficiencia_amostral_host"]["estado"] is not True
        ):
            self.falhas_instrumentacao.append({
                "etapa": "janela_carga_host",
                "estado": self.baseline_host["suficiencia_amostral_host"]["estado"],
                "motivos": self.baseline_host["suficiencia_amostral_host"].get("motivos", []),
            })
        evidencias["recursos_criacao_iniciada"] = self.iniciou_recursos
        evidencias["coletor_codigo"] = (tentar("encerrar coletor", self.coletor.parar)
                                        if self.iniciou_coletor else None)
        if self.iniciou_coletor and evidencias["coletor_codigo"] != 0:
            erros.append("Coletor não encerrou com código 0.")
            self.falhas_instrumentacao.append({
                "etapa": "coletor",
                "estado": "falha",
                "codigo": evidencias["coletor_codigo"],
            })
        if erros and not self.falhas_instrumentacao:
            self.falhas_instrumentacao.append({
                "etapa": "finalizacao",
                "estado": "falha",
                "motivos": list(erros),
            })
        evidencias["falhas_instrumentacao"] = self.falhas_instrumentacao
        try:
            salvar_json(self.pasta / "baseline_host.json", self.baseline_host)
            self.configuracao["baseline_host"] = self.baseline_host
            self.salvar_configuracao()
        except OSError as erro:
            erros.append(f"salvar artefatos do coletor: {erro}")
        try:
            salvar_json(self.pasta / "limpeza.json", evidencias)
        except OSError as erro:
            erros.append(f"salvar limpeza.json: {erro}")
        return erros

    def auditar(self):
        pares, offsets = [], []
        for par in self.pares:
            if self.saidas[par.numero] != 0:
                raise ValueError(f"Cliente do par {par.numero} retornou código {self.saidas[par.numero]}.")
            pasta = self.pasta_par(par)
            pronto = json.loads((pasta / "pronto.json").read_text(encoding="utf-8"))
            if (pronto["versao_memtier"] != VERSAO_MEMTIER or pronto["par"] != par.numero
                    or not pronto["pronto"] or pronto["servidor"] != par.nome_servidor):
                raise ValueError(f"Prontidão inconsistente no par {par.numero}.")
            for papel in ("servidor", "cliente"):
                estado = json.loads((pasta / f"{papel}-estado-docker.json").read_text(encoding="utf-8"))
                if estado["Status"] != "exited" or estado["ExitCode"] != 0 or estado["OOMKilled"]:
                    raise ValueError(f"Saída Docker de {papel} inválida no par {par.numero}.")
            contadores = {nome: contadores_redis((pasta / f"redis-{nome}.txt").read_text(encoding="utf-8"))
                          for nome in ("antes-aquecimento", "entre-fases", "depois-medicao")}
            fases = {}
            for fase, antes, depois in (("aquecimento", "antes-aquecimento", "entre-fases"),
                                       ("medicao", "entre-fases", "depois-medicao")):
                metricas, amostras_offset = auditar_cliente(pasta, fase, self.alvos[fase])
                offsets.extend(amostras_offset)
                delta = validar_get(contadores[antes], contadores[depois], metricas)
                metricas["get_bem_sucedidos"] = delta["keyspace_hits"]
                metricas["erros_redis"] = delta["total_error_replies"]
                metricas["misses_redis"] = delta["keyspace_misses"]
                metricas["get_em_voo"] = delta["get_em_voo"]
                metricas["get_bem_sucedidos_s"] = delta["keyspace_hits"] * 1_000 / metricas["duracao_real_ms"]
                fases[fase] = metricas
            pares.append(fases)
            salvar_json(pasta / "metricas.json", {"par": par.numero, "fases": fases})
        variacao_offset = (max(offsets) - min(offsets)) / 10**6
        if variacao_offset > LIMITE_OSCILACAO_RELOGIO_MS:
            raise ValueError("Relação entre epoch e monotônico da VM oscilou além da guarda funcional.")
        janela = validar_janelas(pares)
        sem_processo = [
            (f["medicao"]["envoltorio_monotonico_vm_ns"][0] -
             f["aquecimento"]["envoltorio_monotonico_vm_ns"][1]) / 10**6
            for f in pares
        ]
        if min(sem_processo) < 0:
            raise ValueError("Invólucros das duas fases se sobrepõem.")
        janela["intervalos_entre_processos_ms"] = sem_processo
        return {"janela_validada_funcionalmente": True, "_uso": "diagnostico",
                "janela_vm": janela, "variacao_offset_vm_ms": variacao_offset,
                "get_bem_sucedidos_s_agregado": sum(f["medicao"]["get_bem_sucedidos_s"] for f in pares),
                "percentis_agregados": None}


class Interrupcao(KeyboardInterrupt):
    def __init__(self, sinal):
        self.sinal = sinal


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ambiente", required=True, choices=("L-DVMM", "L-QEMU"))
    parser.add_argument("--n", type=int, default=1, choices=NIVEIS_N)
    parser.add_argument("--imagem-redis", default=IMAGEM_REDIS)
    parser.add_argument("--imagem-cliente", default=IMAGEM_CLIENTE)
    parser.add_argument("--categoria", choices=("piloto", "oficial"), default="piloto")
    parser.add_argument("--sessao-id")
    parser.add_argument("--sequencia", help="ordem de sessões A/B definida para a campanha")
    parser.add_argument("--posicao-sessao", type=int)
    parser.add_argument("--origem-sorteio", help="método/registro da origem da sequência")
    parser.add_argument(
        "--resource-saver",
        choices=("ativo", "inativo", "desconhecido"),
        default="desconhecido",
        help="estado declarado pelo operador no início da sessão",
    )
    args = parser.parse_args(argv)
    metadados_sessao = validar_metadados_sessao(
        args.categoria,
        sessao_id=args.sessao_id,
        sequencia=args.sequencia,
        posicao_sessao=args.posicao_sessao,
        origem_sorteio=args.origem_sorteio,
    )
    tentativa = uuid4().hex
    if metadados_sessao["sessao_id"] is None:
        metadados_sessao["sessao_id"] = tentativa
    data = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    pasta = pasta_categoria(RAIZ, args.categoria, "prototipo_redis") / f"{data}_{tentativa}"
    pasta.mkdir(parents=True)
    rodada = RodadaRedis(
        pasta, tentativa, args.ambiente, args.n, args.imagem_redis, args.imagem_cliente,
        args.categoria, args.resource_saver, metadados_sessao,
        carregar_calibracao_baseline(args.ambiente),
    )

    def interromper(numero, _):
        raise Interrupcao(numero)

    sinais = (signal.SIGINT, signal.SIGTERM)
    anteriores = {sinal: signal.signal(sinal, interromper) for sinal in sinais}
    resumo = {
        "tentativa": tentativa, "categoria": args.categoria,
        "janela_validada_funcionalmente": False,
    }
    codigo = 0
    print(f"Arquivos da tentativa em {pasta}", flush=True)
    try:
        if args.categoria == "oficial" and not rodada.configuracao["codigo"]["worktree_limpo"]:
            motivo = (
                "Modo oficial recusado: existem alterações rastreadas ou arquivos "
                "não rastreados."
            )
            resumo["status"] = "bloqueado_worktree_sujo"
            resumo["erro_execucao"] = motivo
            raise RuntimeError(motivo)
        rodada.iniciou_coletor = True
        rodada.coletor.iniciar()
        processos = {"inicio": capturar_processos()}
        janela_baseline = capturar_janela(
            rodada.coletor, pasta, "baseline_sessao", DURACAO_BASELINE_SESSAO_S
        )
        processos["fim"] = capturar_processos()
        suficiencia = avaliar_suficiencia(
            pasta, "baseline_sessao_inicio", "baseline_sessao_fim"
        )
        gate = avaliar_gate_sessao(
            janela_baseline["resumo"], suficiencia, args.resource_saver,
            rodada.calibracao_baseline,
        )
        salvar_json(pasta / "baseline_sessao.json", {
            "duracao_nominal_s": DURACAO_BASELINE_SESSAO_S,
            "resource_saver": rodada.configuracao["resource_saver"],
            "processos_top15": processos,
            "resumo": janela_baseline["resumo"],
            "suficiencia_amostral_host": suficiencia,
            "gate": gate,
        })
        rodada.configuracao["gate_baseline_sessao"] = gate
        rodada.salvar_configuracao()
        if args.categoria == "oficial" and gate["estado"] != "aprovado":
            resumo["status"] = "bloqueado_por_gate_baseline"
            resumo["gate_baseline_sessao"] = gate
            raise RuntimeError(f"Gate de baseline oficial: {gate['estado']}.")
        rodada.pre_voo()
        rodada.preparar()
        rodada.executar_fases()
    except KeyboardInterrupt as erro:
        rodada.interrompida = True
        numero = getattr(erro, "sinal", signal.SIGINT)
        resumo["interrupcao"] = signal.Signals(numero).name
        codigo = 128 + numero
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as erro:
        resumo["erro_execucao"] = str(erro)
        if "status" not in resumo:
            resumo["status"] = "falha_execucao"
        codigo = 1
    finally:
        # Um segundo sinal pode encerrar pelo mecanismo do sistema após a limpeza.
        mascara = signal.pthread_sigmask(signal.SIG_BLOCK, sinais)
        try:
            try:
                resumo["erros_limpeza"] = rodada.finalizar()
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                resumo["erros_limpeza"] = [str(erro)]
            except KeyboardInterrupt as erro:
                rodada.interrompida = True
                numero = getattr(erro, "sinal", signal.SIGINT)
                resumo["interrupcao"] = signal.Signals(numero).name
                resumo["erros_limpeza"] = [
                    f"interrupção durante finalização: {type(erro).__name__}"
                ]
                codigo = 128 + numero
            if rodada.interrupcao_recuperacao:
                resumo["interrupcao"] = rodada.interrupcao_recuperacao
                codigo = 128 + signal.Signals[rodada.interrupcao_recuperacao].value
            if codigo == 0 and not resumo["erros_limpeza"] and not rodada.falhas_instrumentacao:
                try:
                    resumo.update(rodada.auditar())
                except (RuntimeError, OSError, ValueError, KeyError) as erro:
                    resumo["erro_validacao"] = str(erro)
                    resumo["status"] = "falha_validacao"
                    codigo = 1
            resumo["codigos_clientes"] = rodada.saidas
            resumo["suficiencia_amostral_host"] = rodada.baseline_host.get(
                "suficiencia_amostral_host",
                {"estado": "nao_avaliavel", "motivos": ["janela de carga indisponível"], "amostras": 0},
            )
            resumo["falhas_instrumentacao"] = rodada.falhas_instrumentacao
            codigo_final = codigo or int(bool(
                resumo["erros_limpeza"] or rodada.falhas_instrumentacao
            ))
            resumo["codigo"] = codigo_final
            resumo["rodadas_tentadas"] = 1
            resumo["rodadas_validas"] = int(
                codigo_final == 0 and resumo.get("janela_validada_funcionalmente") is True
            )
            resumo["rodadas_invalidas"] = 1 - resumo["rodadas_validas"]
            resumo["por_celula"] = {
                f"{args.ambiente}|redis|N={args.n}": {
                    "tentadas": 1,
                    "validas": resumo["rodadas_validas"],
                    "invalidas": resumo["rodadas_invalidas"],
                    "falhas_instrumentacao": len(rodada.falhas_instrumentacao),
                }
            }
            if resumo.get("status") not in {
                "bloqueado_worktree_sujo", "bloqueado_por_gate_baseline", "falha_validacao",
            }:
                if resumo.get("interrupcao"):
                    resumo["status"] = "interrompida"
                elif rodada.falhas_instrumentacao:
                    resumo["status"] = "falha_instrumentacao"
                elif codigo_final:
                    resumo["status"] = "falha_execucao"
                else:
                    resumo["status"] = "concluida"
            salvar_json(pasta / "resultado.json", resumo)
        finally:
            for sinal, anterior in anteriores.items():
                signal.signal(sinal, anterior)
            signal.pthread_sigmask(signal.SIG_SETMASK, mascara)
    print(f"Tentativa {tentativa}: código {resumo['codigo']}. Consulte resultado.json e limpeza.json.")
    return resumo["codigo"]


if __name__ == "__main__":
    raise SystemExit(principal())
