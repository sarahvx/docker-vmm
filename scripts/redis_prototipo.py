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

from .host_monitor import ColetorHost, PRE_RODADA_S, configuracao_host
from .orchestrator import avaliar_backend, listar_processos_kvm
from .redis_cliente import FASES as FASES_CLIENTE
from .redis_metricas import ler_memtier

RAIZ = Path(__file__).resolve().parent.parent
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

# Limites operacionais da validação funcional. Os pilotos definirão a metodologia.
FOLGA_DURACAO_MS = 1_000
LIMITE_DISPERSAO_MS = 250
MIN_SOBREPOSICAO_MS = 59_000
LIMITE_OSCILACAO_RELOGIO_MS = 50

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


def docker(*argumentos, entrada=None, limite=20, verificar=True):
    comando = ["docker", "--context", CONTEXTO, *argumentos]
    resultado = subprocess.run(comando, input=entrada, capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=limite)
    if verificar and resultado.returncode:
        raise RuntimeError(f"Docker {' '.join(argumentos[:2])}: {resultado.stderr.strip()}")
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
    if not (delta["calls"] == delta["keyspace_hits"] == cliente["ops_get"] > 0):
        raise ValueError(f"GETs do memtier divergem dos contadores Redis: {delta}")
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
    if max(dispersao_inicio, dispersao_fim) > LIMITE_DISPERSAO_MS or sobreposicao < MIN_SOBREPOSICAO_MS:
        raise ValueError("Janelas de medição insuficientemente alinhadas.")
    intervalos = [f["medicao"]["inicio_epoch_ms"] - f["aquecimento"]["fim_epoch_ms"] for f in pares]
    return {"dispersao_inicio_ms": dispersao_inicio, "dispersao_fim_ms": dispersao_fim,
            "sobreposicao_ms": sobreposicao, "intervalos_entre_fases_ms": intervalos}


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
    def __init__(self, pasta, tentativa, ambiente, n, imagem_redis, imagem_cliente):
        self.pasta = pasta
        self.tentativa = tentativa
        self.ambiente = ambiente
        self.n = n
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
        for par in self.pares:
            (pasta / f"par-{par.numero}").mkdir()
        self.configuracao = {
            "tentativa": tentativa, "ambiente": ambiente, "contexto": CONTEXTO, "n": n,
            "containers_carga": 2 * n, "rede_bridge_interna": self.rede,
            "volume_sincronizacao": self.volume, "rotulo": self.rotulo,
            "redis": {"versao": VERSAO_REDIS, "persistencia": False, "chaves": CHAVES,
                      "prefixo": PREFIXO, "valor_bytes": TAMANHO_VALOR, "pre_carga": "SET via RESP"},
            "memtier": {"versao": VERSAO_MEMTIER, "operacao": "GET", "padrao": "R:R",
                        "threads": 1, "conexoes_por_thread": 16, "pipeline": 1,
                        "percentis": [50, 95, 99], "segundos_por_fase": FASES},
            "pre_rodada_s": PRE_RODADA_S, "antecedencia_barreira_s": ANTECEDENCIA_S,
            "criterios_funcionais_ms": {
                "folga_duracao": FOLGA_DURACAO_MS, "maxima_dispersao": LIMITE_DISPERSAO_MS,
                "minima_sobreposicao": MIN_SOBREPOSICAO_MS,
                "maxima_variacao_offset_vm": LIMITE_OSCILACAO_RELOGIO_MS,
            },
            "referencias_imagens": self.referencias, "uso": "diagnostico_funcional",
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
        self.iniciou_coletor = True
        self.coletor.iniciar()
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
        comandos = carga_inicial()
        for par in self.pares:
            self.preparar_servidor(par, comandos)
            par.cliente = docker(
                "container", "create", "--pull", "never", "--network", rede_id, "--init",
                "--mount", f"type=volume,src={self.volume},dst=/dados", "--name", par.nome_cliente,
                "--label", self.rotulo, "--label", f"dvmm.redis.par={par.numero}",
                "--label", "dvmm.redis.papel=cliente", "--entrypoint", "python3",
                imagens["memtier"]["id"], "-B", "-u", "/tmp/redis_cliente.py",
                "--par", str(par.numero), "--servidor", par.nome_servidor,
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
        prazo = time.monotonic() + 25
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

    def executar_fases(self):
        self.registrar_contadores("antes-aquecimento")
        self.liberar("aquecimento")
        # Nenhum polling Docker durante os 10 s planejados de carga.
        time.sleep(ANTECEDENCIA_S + FASES["aquecimento"])
        self.esperar_arquivos("aquecimento-estado.json")
        self.evento("fim_aquecimento_observado")
        self.registrar_contadores("entre-fases")
        self.liberar("medicao")
        prazo = time.monotonic() + ANTECEDENCIA_S + FASES["medicao"] + 25
        for par in self.pares:
            restante = prazo - time.monotonic()
            if restante <= 0:
                raise RuntimeError("Prazo de encerramento dos clientes esgotado.")
            espera = docker("container", "wait", par.cliente, limite=restante)
            self.saidas[par.numero] = int(espera.stdout)
            self.evento("cliente_encerramento_observado", worker=par.numero,
                        detalhe=f"codigo={self.saidas[par.numero]}")
        self.registrar_contadores("depois-medicao")

    def recursos_rotulados(self):
        filtro = f"label={self.rotulo}"
        return {
            "containers": docker("container", "ls", "-aq", "--no-trunc", "--filter", filtro).stdout.split(),
            "redes": docker("network", "ls", "-q", "--no-trunc", "--filter", filtro).stdout.split(),
            "volumes": docker("volume", "ls", "-q", "--filter", filtro).stdout.split(),
        }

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
            retorno = tentar(descricao, lambda: docker(*args, verificar=False))
            registro = {"comando": args, "codigo": retorno.returncode if retorno else None}
            evidencias["acoes"].append(registro)
            if retorno is not None and retorno.returncode:
                registro["stderr"] = retorno.stderr
                erros.append(f"{descricao}: {retorno.stderr.strip()}")
                return None
            return retorno

        if self.iniciou_recursos:
            evidencias["antes"] = tentar("inventariar antes da limpeza", self.recursos_rotulados)
            conhecidos = {cid: (par, papel) for par in self.pares
                          for cid, papel in ((par.cliente, "cliente"), (par.servidor, "servidor")) if cid}
            encontrados = evidencias["antes"] or {}
            containers = list(dict.fromkeys([*conhecidos, *encontrados.get("containers", [])]))
            # Clientes criados antes de uma resposta perdida também são descobertos pelo rótulo.
            for cid in containers:
                par, papel = conhecidos.get(cid, (None, "nao_mapeado"))
                pasta = self.pasta_par(par) if par else self.pasta
                nome = papel if par else f"{papel}-{cid}"
                estado = acao("container", "inspect", "--format", "{{json .State}}", cid)
                estado_antes = tentar(f"interpretar estado de {cid}", json.loads, estado.stdout) if estado else None
                if estado_antes is None or estado_antes.get("Running"):
                    acao("container", "stop", "--time", "5", cid)
                    estado = acao("container", "inspect", "--format", "{{json .State}}", cid)
                if estado is not None:
                    tentar(f"salvar estado de {cid}", (pasta / f"{nome}-estado-docker.json").write_text,
                           estado.stdout)
                logs = acao("container", "logs", cid)
                if logs is not None:
                    tentar(f"salvar logs de {cid}", (pasta / f"{nome}.log").write_text,
                           logs.stdout + logs.stderr)
                if papel == "cliente":
                    acao("container", "cp", f"{cid}:/tmp/redis-resultados/.", str(pasta))
                acao("container", "rm", "--force", "--volumes", cid)
            for tipo, chave in (("volume", "volumes"), ("network", "redes")):
                for identificador in encontrados.get(chave, []):
                    acao(tipo, "rm", identificador)
            evidencias["depois"] = tentar("inventariar depois da limpeza", self.recursos_rotulados)
            if evidencias["depois"] is not None and any(evidencias["depois"].values()):
                erros.append("Ainda existem recursos com o rótulo da tentativa.")
        evidencias["recursos_criacao_iniciada"] = self.iniciou_recursos
        evidencias["coletor_codigo"] = (tentar("encerrar coletor", self.coletor.parar)
                                        if self.iniciou_coletor else None)
        if self.iniciou_coletor and evidencias["coletor_codigo"] != 0:
            erros.append("Coletor não encerrou com código 0.")
        salvar_json(self.pasta / "limpeza.json", evidencias)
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
    parser.add_argument("--n", type=int, default=1, choices=(1, 2, 4))
    parser.add_argument("--imagem-redis", default=IMAGEM_REDIS)
    parser.add_argument("--imagem-cliente", default=IMAGEM_CLIENTE)
    args = parser.parse_args(argv)
    tentativa = uuid4().hex
    data = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    pasta = RAIZ / "dados" / "prototipo_redis" / f"{data}_{tentativa}"
    pasta.mkdir(parents=True)
    rodada = RodadaRedis(pasta, tentativa, args.ambiente, args.n, args.imagem_redis, args.imagem_cliente)

    def interromper(numero, _):
        raise Interrupcao(numero)

    sinais = (signal.SIGINT, signal.SIGTERM)
    anteriores = {sinal: signal.signal(sinal, interromper) for sinal in sinais}
    resumo = {"tentativa": tentativa, "janela_validada_funcionalmente": False}
    codigo = 0
    print(f"Arquivos da tentativa em {pasta}", flush=True)
    try:
        rodada.pre_voo()
        rodada.preparar()
        rodada.executar_fases()
    except KeyboardInterrupt as erro:
        numero = getattr(erro, "sinal", signal.SIGINT)
        resumo["interrupcao"] = signal.Signals(numero).name
        codigo = 128 + numero
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as erro:
        resumo["erro_execucao"] = str(erro)
        codigo = 1
    finally:
        # Um segundo sinal pode encerrar pelo mecanismo do sistema após a limpeza.
        mascara = signal.pthread_sigmask(signal.SIG_BLOCK, sinais)
        try:
            try:
                resumo["erros_limpeza"] = rodada.finalizar()
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                resumo["erros_limpeza"] = [str(erro)]
        finally:
            for sinal, anterior in anteriores.items():
                signal.signal(sinal, anterior)
            signal.pthread_sigmask(signal.SIG_SETMASK, mascara)
    if codigo == 0 and not resumo["erros_limpeza"]:
        try:
            resumo.update(rodada.auditar())
        except (RuntimeError, OSError, ValueError, KeyError) as erro:
            resumo["erro_validacao"] = str(erro)
            codigo = 1
    resumo["codigos_clientes"] = rodada.saidas
    resumo["codigo"] = codigo or int(bool(resumo["erros_limpeza"]))
    salvar_json(pasta / "resultado.json", resumo)
    print(f"Tentativa {tentativa}: código {resumo['codigo']}. Consulte resultado.json e limpeza.json.")
    return resumo["codigo"]


if __name__ == "__main__":
    raise SystemExit(principal())
