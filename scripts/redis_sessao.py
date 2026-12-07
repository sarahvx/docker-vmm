"""Sessão Redis: baseline de sessão, gate e blocos aleatorizados de N pares.

Análogo ao orquestrador do Sysbench, sem alterá-lo. Cada rodada reaproveita a
RodadaRedis do protótipo: baseline de 20 s, criação de N pares
servidor/cliente (2N containers) em rede bridge interna, aquecimento de 10 s,
medição de 60 s, barreira por arquivo, limpeza garantida e recuperação de
DURACAO_RECUPERACAO_S (de scripts/baseline.py; 30 s pela emenda 3, D25). Só o
piloto aceita uma recuperação mais longa (--recuperacao-s), para medir a curva
de retorno da RAM do host; a sessão oficial usa sempre 30 s.

Executar a partir da raiz do repositório:
    python3 -B -m scripts.redis_sessao --backend L-DVMM --niveis 1 2 --repeticoes 1
"""

import argparse
import csv
import hashlib
import json
import secrets
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import redis_imagens
from . import redis_prototipo as prototipo
from .baseline import (
    DURACAO_BASELINE_SESSAO_S,
    DURACAO_RECUPERACAO_S,
    _amostras_janela,
    avaliar_gate_sessao,
    capturar_janela,
    capturar_processos,
    carregar_calibracao_baseline,
    identidade_codigo,
    resumir_janela,
    validar_codigo_calibracao,
    validar_metadados_sessao,
)
from .host_monitor import ColetorHost
from .orchestrator import (
    BACKENDS_VALIDOS,
    DockerNaoResponsivo,
    capturar_ambiente_host,
    conferir_backend_sem_criar_container,
    gerar_cronograma,
    gerar_sha256sums,
    registrar_sinal_recebido,
    salvar_json_com_sha256,
    verificar_saude_docker,
)
from .preflight_ambiente import avaliar_preflight
from .redis_latencia import latencia_rodada
from .redis_metricas import ler_memtier

RAIZ = Path(__file__).resolve().parent.parent
REPO_RAIZ = RAIZ
VERSAO = "redis-0.1"
NIVEIS_N = prototipo.NIVEIS_N
MAX_REPETICOES = 30
ARQUIVOS_CODIGO = (
    "scripts/redis_sessao.py", "scripts/redis_prototipo.py", "scripts/redis_cliente.py",
    "scripts/redis_metricas.py", "scripts/redis_latencia.py", "scripts/orchestrator.py",
    "scripts/host_monitor.py", "scripts/baseline.py",
)
COLUNAS = (
    "rodada", "bloco", "posicao", "n", "containers", "valida", "status",
    "categorias_falha", "motivo", "ops_s_memtier_agregado", "get_s_redis_agregado",
    "p50_ms_agregado", "p99_ms_agregado", "p99_ms_mediana_pares", "p99_ms_pior_par",
    "latencia_confiavel", "dispersao_inicio_ms", "dispersao_fim_ms", "sobreposicao_ms",
    "alerta_skew_inicio", "get_em_voo_max", "get_em_voo_por_par",
    "cpu_total_media_pct_carga", "cpu_total_media_pct_baseline",
    "ram_disponivel_min_kib_carga", "host_memtotal_kib", "host_livre_min_pct_carga",
    "pswpin_delta_carga", "pswpout_delta_carga",
    "n_anterior", "recuperacao_s", "ram_disponivel_media_kib_baseline", "queda_ram_kib_carga",
    "ram_disponivel_min_kib_criacao", "ram_disponivel_min_kib_aquecimento",
    "ram_disponivel_min_kib_recuperacao", "ram_disponivel_fim_recuperacao_kib",
    "vm_memtotal_kib", "vm_memavailable_kib_pos_preparo", "vm_memavailable_kib_aquecimento",
    "vm_memavailable_kib_entre_fases", "aquecimento_consulta_clientes_s",
    "aquecimento_leitura_vm_s", "aquecimento_margem_s", "aquecimento_leitura_ok",
    "vm_memavailable_kib_depois_medicao", "duracao_rodada_s", "interrupcao",
)


# SHA-256 dos arquivos congelados na tag pre-k8-codigo-congelado-3 (77a385d).
# [VERIFICADO] iguais em origin/v0.6-baseline 1935767. O gate só compara estes
# arquivos com a identidade da calibração; aqui eles são comparados com a tag.
RAIZ_CODIGO = Path(__file__).resolve().parent.parent
SHA256_CODIGO_CONGELADO = {
    "scripts/host_monitor.py": "09b9968d0b464b5ab4e77f6e3df50cd6e897cb3f3d4e313cc9df8b2b77dabd03",
    "scripts/baseline.py": "35563d56ed5f0f896c85a44b0ebcb395b8ce09c282a63ceed1f284f5a352c837",
}


def conferir_codigo_congelado(raiz=None):
    """None se os arquivos congelados batem com a tag; senão, o motivo."""
    raiz = Path(raiz) if raiz is not None else RAIZ_CODIGO
    for arquivo, esperado in SHA256_CODIGO_CONGELADO.items():
        try:
            atual = hashlib.sha256((raiz / arquivo).read_bytes()).hexdigest()
        except OSError as erro:
            return f"não foi possível ler {arquivo}: {erro}"
        if atual != esperado:
            return f"{arquivo} difere da tag pre-k8-codigo-congelado-3"
    return None


# [PROPOSTA] freio de memória: aborta a rodada ANTES da carga e encerra a sessão.
FREIO_HOST_DISPONIVEL_MIN_KIB = 2 * 1024 * 1024   # MemAvailable do host antes da rodada
FREIO_VM_LIVRE_MIN = 0.15                          # MemAvailable/MemTotal da VM
FREIO_CADA_PARES = 8                               # leitura da VM durante a criação
# MemTotal do /proc/meminfo do container × MemTotal do `docker info`: acima disto o
# container não enxerga a VM e o freio da VM está cego (a sessão para).
FREIO_MEMTOTAL_DIFERENCA_MAX = 0.01
MEMINFO_HOST = Path("/proc/meminfo")


class FreioMemoria(RuntimeError):
    """Memória abaixo do limite: a rodada para antes da carga e a sessão é encerrada."""

    def __init__(self, mensagem, falha_docker=False):
        super().__init__(mensagem)
        # True quando o freio agiu porque a leitura da VM falhou no Docker (prazo ou
        # erro do daemon): o freio continua agindo, mas a falha é de infraestrutura.
        self.falha_docker = falha_docker


class FreioCego(FreioMemoria):
    """O /proc/meminfo do container não é o da VM: o freio da VM não vale."""


def salvar_json(caminho, dados):
    prototipo.salvar_json(Path(caminho), dados)


def pasta_dados(raiz, categoria):
    if categoria not in ("piloto", "oficial"):
        raise ValueError(f"Categoria inválida: {categoria}")
    return Path(raiz) / "dados" / categoria / "redis"


def validar_parametros(niveis, repeticoes, semente, categoria, ordem_fixa=False):
    if not niveis or any(
        isinstance(n, bool) or not isinstance(n, int) or n not in NIVEIS_N for n in niveis
    ):
        raise ValueError(f"--niveis deve conter valores entre {NIVEIS_N}.")
    if len(set(niveis)) != len(niveis):
        raise ValueError("--niveis não pode repetir valores.")
    if (isinstance(repeticoes, bool) or not isinstance(repeticoes, int)
            or not 1 <= repeticoes <= MAX_REPETICOES):
        raise ValueError(f"--repeticoes deve estar entre 1 e {MAX_REPETICOES}.")
    if categoria == "oficial" and semente is None:
        raise ValueError("Modo oficial exige --semente.")
    if categoria == "oficial" and ordem_fixa:
        raise ValueError("--ordem-fixa só vale para piloto (o oficial é aleatorizado).")
    if semente is not None and (
        isinstance(semente, bool) or not isinstance(semente, int) or not 0 <= semente < 2**64
    ):
        raise ValueError("--semente deve ser um inteiro entre 0 e 2^64-1.")


# Piloto: recuperação de até 5 min para medir a curva de retorno da RAM do host.
RECUPERACAO_PILOTO_MAX_S = 300

# RQ3, RAM do host por fase da rodada: (evento de início, evento de fim) no
# eventos_host.csv. A limpeza fica de fora: entre "janela_carga_fim" e
# "recuperacao_inicio" não há fase medida.
FASES_RAM_HOST = {
    "criacao": ("inicio_criacao_recursos", "clientes_prontos"),
    "aquecimento": ("fim_comando_liberar_aquecimento", "fim_aquecimento_observado"),
    "carga": ("janela_carga_inicio", "janela_carga_fim"),
    "recuperacao": ("recuperacao_inicio", "recuperacao_fim"),
}


def validar_recuperacao(recuperacao_s, categoria):
    if isinstance(recuperacao_s, bool) or not isinstance(recuperacao_s, int):
        raise ValueError("--recuperacao-s deve ser um inteiro.")
    if categoria == "oficial" and recuperacao_s != DURACAO_RECUPERACAO_S:
        raise ValueError(f"Modo oficial usa recuperação de {DURACAO_RECUPERACAO_S} s "
                         "(emenda 3, D25); --recuperacao-s só vale para piloto.")
    if not DURACAO_RECUPERACAO_S <= recuperacao_s <= RECUPERACAO_PILOTO_MAX_S:
        raise ValueError(f"--recuperacao-s deve estar entre {DURACAO_RECUPERACAO_S} e "
                         f"{RECUPERACAO_PILOTO_MAX_S}.")


def ram_fase_host(pasta, evento_inicio, evento_fim):
    """Mínimo e última amostra periódica de RAM disponível do host.csv entre dois eventos."""
    # Falha de leitura deixa a fase vazia: o resultado da rodada é gravado mesmo assim.
    try:
        limites, amostras = _amostras_janela(pasta, evento_inicio, evento_fim)
        if limites is None or not amostras:
            return None
        ram = [int(a["ram_disponivel_kib"]) for a in amostras]
    except (OSError, ValueError, TypeError, KeyError, csv.Error):
        return None
    return {"minimo_kib": min(ram), "fim_kib": ram[-1], "amostras": len(ram)}


def ram_host_rodada(pasta, host, n_anterior):
    """RQ3: RAM disponível do host na rodada (só registro; não invalida rodada).

    queda_ram_kib_carga = média do baseline de 20 s da rodada − mínimo na carga
    (positiva = o host perdeu RAM disponível durante a carga).
    """
    fases = {nome: ram_fase_host(pasta, *eventos) for nome, eventos in FASES_RAM_HOST.items()}
    media_baseline = _valor(host or {}, "baseline_rodada", "ram_disponivel_kib", "media")
    minimo_carga = _valor(fases, "carga", "minimo_kib")
    return {
        "n_anterior": n_anterior,
        "ram_disponivel_media_kib_baseline": media_baseline,
        "queda_ram_kib_carga": (round(media_baseline - minimo_carga, 1)
                                if media_baseline is not None and minimo_carga is not None
                                else None),
        "ram_disponivel_min_kib_por_fase": {
            nome: (fase or {}).get("minimo_kib") for nome, fase in fases.items()},
        "ram_disponivel_fim_recuperacao_kib": _valor(fases, "recuperacao", "fim_kib"),
        "amostras_por_fase": {nome: (fase or {}).get("amostras", 0)
                              for nome, fase in fases.items()},
        "eventos_por_fase": {nome: list(eventos) for nome, eventos in FASES_RAM_HOST.items()},
    }


def montar_cronograma(niveis, repeticoes, semente, ordem_fixa=False):
    """Mesmo sorteio do Sysbench (random.Random(semente).shuffle por bloco)."""
    cronograma = gerar_cronograma(list(niveis), repeticoes, semente)
    cronograma["workload"] = "redis"
    if ordem_fixa:
        cronograma["ordem_fixa"] = True
        for bloco in cronograma["blocos"]:
            bloco["ordem_niveis"] = list(niveis)
    return cronograma


def ler_manifesto_imagens(caminho):
    """Manifesto de scripts/redis_imagens.py, conferido pelo sidecar .sha256."""
    dados = redis_imagens.ler_manifesto(caminho)
    ids = {nome: dados["imagens"][nome]["id"] for nome in ("redis", "memtier")}
    return dados, ids


def conferir_imagens(referencias, esperados=None):
    """Confere os IDs locais. Com manifesto, exige os mesmos IDs nos dois backends."""
    encontrados = {}
    for nome, referencia in referencias.items():
        saida = prototipo.docker("image", "inspect", "--format", "{{.Id}}", "--", referencia)
        encontrados[nome] = saida.stdout.strip()
    if esperados is not None and encontrados != esperados:
        raise RuntimeError(f"IDs das imagens divergem do manifesto: {encontrados} != {esperados}")
    return encontrados


def ler_meminfo(texto):
    campos = {}
    for linha in texto.splitlines():
        nome, _, resto = linha.partition(":")
        if nome in ("MemTotal", "MemAvailable") and resto.strip().endswith("kB"):
            campos[nome] = int(resto.split()[0])
    return {"memtotal_kib": campos.get("MemTotal"), "memavailable_kib": campos.get("MemAvailable")}


def falha_do_docker(erro):
    """Prazo de um comando docker esgotado ou erro do próprio Docker: infraestrutura."""
    return isinstance(erro, (subprocess.TimeoutExpired, prototipo.ErroDocker))


def memoria_vm(rodada):
    """[HIPÓTESE] /proc/meminfo dentro do container mostra a memória da VM."""
    try:
        saida = prototipo.docker("container", "exec", rodada.pares[0].servidor,
                                 "cat", "/proc/meminfo", limite=10)
        return ler_meminfo(saida.stdout)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
        return {"erro": f"{type(erro).__name__}: {erro}", "falha_docker": falha_do_docker(erro)}


def validar_leitura_aquecimento(leitura, pastas_pares):
    """A leitura do aquecimento vale como pico só se os N memtier do aquecimento estavam
    ativos durante ela: início ≤ antes_ns e fim ≥ depois_ns, no relógio monotônico da VM
    (aquecimento-estado.json que cada cliente grava). Não usa docker exec.
    Devolve (ok, motivo)."""
    if leitura.get("erro"):
        return False, leitura["erro"]
    antes, depois = leitura.get("antes_ns"), leitura.get("depois_ns")
    if not leitura.get("memtotal_kib") or leitura.get("memavailable_kib") is None:
        return False, "MemTotal/MemAvailable ausentes"
    if not isinstance(antes, int) or not isinstance(depois, int) or depois < antes:
        return False, "marcas de tempo da leitura ausentes ou inválidas"
    for pasta in pastas_pares:
        try:
            estado = json.loads((Path(pasta) / "aquecimento-estado.json").read_text(encoding="utf-8"))
            inicio, fim = estado["inicio_monotonic_ns"], estado["fim_monotonic_ns"]
        except (OSError, ValueError, KeyError, TypeError) as erro:
            return False, f"{Path(pasta).name}: estado do aquecimento ilegível ({type(erro).__name__})"
        if not (isinstance(inicio, int) and isinstance(fim, int) and inicio <= antes and depois <= fim):
            return False, f"{Path(pasta).name}: memtier do aquecimento não estava ativo durante a leitura"
    return True, ""


def conferir_memoria_host(caminho=None):
    try:
        memoria = ler_meminfo((caminho or MEMINFO_HOST).read_text(encoding="utf-8"))
    except OSError as erro:
        raise FreioMemoria(f"freio de memória: leitura do host falhou ({erro})") from erro
    livre = memoria["memavailable_kib"]
    if livre is None:
        raise FreioMemoria("freio de memória: MemAvailable do host ausente; sem leitura não segue")
    if livre < FREIO_HOST_DISPONIVEL_MIN_KIB:
        raise FreioMemoria(f"freio de memória: host com {livre // 1024} MiB disponíveis "
                           f"(< {FREIO_HOST_DISPONIVEL_MIN_KIB // 1024} MiB) antes da rodada")
    return memoria


def pico_memoria_host(resumo):
    """Pico de memória da rodada: mínimo do MemAvailable do host.csv na janela de carga
    (janela_carga_inicio .. janela_carga_fim). Nenhuma leitura da VM pega o memtier da
    medição vivo; este é o único valor que cobre a medição, e não usa docker exec."""
    minimo = _valor(resumo.get("host") or {}, "carga", "ram_disponivel_kib", "minimo")
    total = (resumo.get("memoria_host_pre_rodada") or {}).get("memtotal_kib")
    livre = round(100 * minimo / total, 2) if minimo is not None and total else None
    return {"memavailable_min_kib_carga": minimo, "memtotal_kib": total,
            "livre_min_pct_carga": livre}


def conferir_memoria_vm(memoria, momento):
    """Leitura que falhou também freia: nunca segue sem freio."""
    total, livre = memoria.get("memtotal_kib"), memoria.get("memavailable_kib")
    if not total or livre is None:
        raise FreioMemoria(f"freio de memória: leitura da VM falhou {momento} "
                           f"({memoria.get('erro', 'MemTotal/MemAvailable ausentes')}); "
                           "sem leitura não segue", falha_docker=bool(memoria.get("falha_docker")))
    if livre / total < FREIO_VM_LIVRE_MIN:
        raise FreioMemoria(f"freio de memória: VM com {100 * livre / total:.0f}% livre "
                           f"(< {100 * FREIO_VM_LIVRE_MIN:.0f}%) {momento}")


def conferir_memtotal_vm(memoria, ram_bytes_docker_info):
    """Compara o MemTotal lido no container com o do `docker info` (mesma VM)."""
    total = memoria.get("memtotal_kib")
    if not ram_bytes_docker_info or not total:
        raise FreioCego("freio de memória cego: sem MemTotal do docker info ou do container")
    diferenca = abs(total * 1024 - ram_bytes_docker_info) / ram_bytes_docker_info
    if diferenca > FREIO_MEMTOTAL_DIFERENCA_MAX:
        raise FreioCego(f"freio de memória cego: MemTotal do container difere {100 * diferenca:.1f}% "
                        f"do docker info (> {100 * FREIO_MEMTOTAL_DIFERENCA_MAX:.0f}%)")
    return diferenca


def diagnostico_janela(pasta, n):
    """Alinhamento das medições mesmo quando a auditoria falhou (para o piloto)."""
    inicios, fins, erros = [], [], []
    for numero in range(1, n + 1):
        arquivo = Path(pasta) / f"par-{numero}" / "medicao.json"
        try:
            metricas = ler_memtier(arquivo.read_text(encoding="utf-8"),
                                   prototipo.FASES["medicao"])
        except (OSError, ValueError) as erro:
            erros.append(f"par {numero}: {erro}")
            continue
        inicios.append(metricas["inicio_epoch_ms"])
        fins.append(metricas["fim_epoch_ms"])
    if not inicios:
        return {"pares_lidos": 0, "erros": erros}
    return {
        "pares_lidos": len(inicios), "erros": erros,
        "dispersao_inicio_ms": max(inicios) - min(inicios),
        "dispersao_fim_ms": max(fins) - min(fins),
        "sobreposicao_ms": min(fins) - max(inicios),
        "alerta_skew_inicio": max(inicios) - min(inicios) > prototipo.LIMITE_DISPERSAO_MS,
    }


def metricas_rodada(rodada):
    """Métricas pré-definidas (E2), só para rodadas que passaram na auditoria."""
    pares = []
    ops_memtier = 0.0
    for par in rodada.pares:
        pasta = rodada.pasta_par(par)
        medicao = json.loads((pasta / "metricas.json").read_text(encoding="utf-8"))["fases"]["medicao"]
        ops_memtier += medicao["ops_s"]
        pares.append({"par": par.numero, "pasta": pasta, "p50_ms": medicao["p50_ms"],
                      "p99_ms": medicao["p99_ms"], "ops_get": medicao["ops_get"],
                      "get_s": medicao["get_bem_sucedidos_s"],
                      "get_em_voo": medicao.get("get_em_voo")})
    latencia = latencia_rodada(pares)
    return {
        "throughput": {
            "ops_s_memtier_agregado": ops_memtier,
            "get_s_redis_agregado": sum(p["get_s"] for p in pares),
            "get_s_redis_por_par": {str(p["par"]): p["get_s"] for p in pares},
            "definicao": "soma entre os pares das taxas de GET da janela de 60 s",
            # calls - ops_get por par (GETs em voo no fim da medição; critério 4).
            "get_em_voo_por_par": {str(p["par"]): p["get_em_voo"] for p in pares},
        },
        "latencia": latencia,
    }


def categorias_da_rodada(resumo):
    categorias = []
    if resumo.get("erros_limpeza"):
        categorias.append("falha_infraestrutura")
    if resumo.get("falhas_instrumentacao"):
        categorias.append("falha_instrumentacao")
    if resumo.get("falha_docker"):
        # TimeoutExpired ou erro do Docker: não é capacidade nem workload.
        if "falha_infraestrutura" not in categorias:
            categorias.append("falha_infraestrutura")
    elif resumo.get("erro_execucao") or resumo.get("erro_validacao"):
        categorias.append("falha_workload")
    if resumo.get("freio_memoria"):
        categorias.append("freio_memoria")
    if resumo.get("interrupcao") and "falha_instrumentacao" not in categorias:
        categorias.append("falha_instrumentacao")
    return categorias


def _valor(dados, *caminho):
    for chave in caminho:
        if not isinstance(dados, dict) or dados.get(chave) is None:
            return None
        dados = dados[chave]
    return dados


class Sessao:
    def __init__(self, pasta, backend, categoria, resource_saver, metadados, calibracao,
                 referencias, duracao_recuperacao_s=DURACAO_RECUPERACAO_S):
        self.pasta = pasta
        self.duracao_recuperacao_s = duracao_recuperacao_s
        self.n_anterior = None              # N da rodada anterior nesta sessão
        self.backend = backend
        self.categoria = categoria
        self.resource_saver = resource_saver
        self.metadados = metadados
        self.calibracao = calibracao
        self.referencias = referencias
        self.ultimo_resumo = None

    def executar_rodada(self, bloco, posicao, n):
        id_rodada = f"rodada_b{bloco:02d}_p{posicao:02d}_N{n}"
        pasta = self.pasta / id_rodada
        pasta.mkdir()
        inicio = time.monotonic()
        rodada = prototipo.RodadaRedis(
            pasta, uuid4().hex, self.backend, n, self.referencias["redis"],
            self.referencias["memtier"], self.categoria, self.resource_saver,
            self.metadados, self.calibracao, self.duracao_recuperacao_s,
        )
        resumo = {"rodada": id_rodada, "bloco": bloco, "posicao": posicao, "n": n,
                  "containers": 2 * n, "tentativa": rodada.tentativa,
                  "n_anterior": self.n_anterior,
                  "recuperacao_s": self.duracao_recuperacao_s,
                  "janela_validada_funcionalmente": False}
        self.n_anterior = n
        codigo = 0
        sinais = (signal.SIGINT, signal.SIGTERM)
        try:
            rodada.iniciou_coletor = True
            rodada.coletor.iniciar()
            rodada.pre_voo()
            resumo["memoria_host_pre_rodada"] = conferir_memoria_host()
            leituras = resumo["memoria_vm_durante_criacao"] = []

            def frear(par):
                if par.numero % FREIO_CADA_PARES == 0 or par.numero == n:
                    leitura = {"servidores_iniciados": par.numero, **memoria_vm(rodada)}
                    leituras.append(leitura)
                    conferir_memoria_vm(leitura, f"com {par.numero} servidores iniciados")
                    if len(leituras) == 1:
                        resumo["memtotal_diferenca_docker_info"] = conferir_memtotal_vm(
                            leitura, (rodada.configuracao.get("vm") or {}).get("ram_bytes"))

            def ler_aquecimento(fim_previsto):
                # Melhor esforço (emenda de 07/12/2026): nenhum docker exec sob carga decide
                # validade ou freio. Falha ou prazo esgotado: só registro. Leitura obtida e
                # abaixo do limite: freia como as outras (o valor é real, mesmo sem validar).
                tempos = resumo["tempos_leitura_aquecimento"] = {
                    "consulta_clientes_s": None, "leitura_vm_s": None, "margem_s": None}
                limite = fim_previsto - time.monotonic()
                if limite < prototipo.LEITURA_AQUECIMENTO_MIN_S:
                    leitura = {"erro": f"sem tempo antes do fim do aquecimento ({limite:.2f} s)"}
                else:
                    inicio_leitura = time.monotonic()
                    try:
                        bruta = rodada.ler_memoria_aquecimento(limite)
                        leitura = {**ler_meminfo(bruta.pop("meminfo")), **bruta,
                                   "pares": n, "container": "cliente do par 1"}
                    except (RuntimeError, OSError, ValueError, TypeError, KeyError, AttributeError,
                            subprocess.SubprocessError) as erro:
                        leitura = {"erro": f"{type(erro).__name__}: {erro}",
                                   "falha_docker": falha_do_docker(erro)}
                    fim_leitura = time.monotonic()
                    # margem = fim previsto do aquecimento − fim da leitura (s); < 0 = atrasada.
                    tempos["leitura_vm_s"] = round(fim_leitura - inicio_leitura, 3)
                    tempos["margem_s"] = round(fim_previsto - fim_leitura, 3)
                resumo["memoria_vm_aquecimento"] = leitura
                # Decidido depois da rodada, pelos timestamps dos clientes.
                resumo["leitura_aquecimento_ok"] = False
                resumo["leitura_aquecimento_motivo"] = leitura.get("erro") or "não conferida"
                total, livre = leitura.get("memtotal_kib"), leitura.get("memavailable_kib")
                if total and livre is not None:
                    conferir_memoria_vm(leitura, "no meio do aquecimento (memtier do aquecimento ativos)")

            def frear_entre_fases():
                resumo["memoria_vm_entre_fases"] = memoria_vm(rodada)
                conferir_memoria_vm(resumo["memoria_vm_entre_fases"],
                                    "entre as fases (clientes ativos, antes da medição)")

            rodada.ao_iniciar_servidor = frear
            rodada.ao_entre_fases = frear_entre_fases
            rodada.ao_aquecimento = ler_aquecimento
            rodada.preparar()
            # A pré-carga (10 000 chaves por servidor) já aconteceu aqui.
            resumo["memoria_vm_pos_preparo"] = memoria_vm(rodada)
            conferir_memoria_vm(resumo["memoria_vm_pos_preparo"], "depois de criar os 2N containers")
            rodada.executar_fases()
            # Só registro: a carga já terminou.
            resumo["memoria_vm_depois_medicao"] = memoria_vm(rodada)
        except KeyboardInterrupt as erro:
            rodada.interrompida = True
            numero = getattr(erro, "sinal", signal.SIGINT)
            resumo["interrupcao"] = signal.Signals(numero).name
            codigo = 128 + numero
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as erro:
            resumo["erro_execucao"] = f"{type(erro).__name__}: {erro}"
            resumo["freio_memoria"] = isinstance(erro, FreioMemoria)
            resumo["freio_cego"] = isinstance(erro, FreioCego)
            resumo["falha_docker"] = falha_do_docker(erro) or getattr(erro, "falha_docker", False)
            codigo = 1
        finally:
            # Limpeza com sinais bloqueados; um sinal pendente só é tratado depois.
            mascara = signal.pthread_sigmask(signal.SIG_BLOCK, sinais)
            try:
                try:
                    resumo["erros_limpeza"] = rodada.finalizar()
                except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
                    resumo["erros_limpeza"] = [str(erro)]
                if rodada.interrupcao_recuperacao:
                    resumo["interrupcao"] = rodada.interrupcao_recuperacao
                    codigo = 128 + signal.Signals[rodada.interrupcao_recuperacao].value
                resumo["falhas_instrumentacao"] = rodada.falhas_instrumentacao
                if "memoria_vm_aquecimento" in resumo:
                    ok, motivo = validar_leitura_aquecimento(
                        resumo["memoria_vm_aquecimento"], [rodada.pasta_par(p) for p in rodada.pares])
                    resumo["leitura_aquecimento_ok"], resumo["leitura_aquecimento_motivo"] = ok, motivo
                if codigo == 0 and not resumo["erros_limpeza"] and not rodada.falhas_instrumentacao:
                    try:
                        resumo.update(rodada.auditar())
                        resumo["metricas"] = metricas_rodada(rodada)
                    except (RuntimeError, OSError, ValueError, KeyError) as erro:
                        resumo["erro_validacao"] = f"{type(erro).__name__}: {erro}"
                        resumo["janela_validada_funcionalmente"] = False
                        codigo = 1
                if "janela_vm" not in resumo:
                    resumo["diagnostico_janela"] = diagnostico_janela(pasta, n)
                resumo["host"] = self.resumo_host(rodada)
                resumo["memoria_host_carga"] = pico_memoria_host(resumo)
                resumo["ram_host"] = ram_host_rodada(pasta, resumo["host"], resumo["n_anterior"])
                codigo = codigo or int(bool(resumo["erros_limpeza"] or rodada.falhas_instrumentacao))
                resumo["codigo"] = codigo
                resumo["valida"] = codigo == 0 and resumo["janela_validada_funcionalmente"] is True
                resumo["categorias_falha"] = categorias_da_rodada(resumo)
                resumo["status"] = (
                    "valida" if resumo["valida"]
                    else "interrompida" if resumo.get("interrupcao") else "invalida"
                )
                resumo["duracao_rodada_s"] = round(time.monotonic() - inicio, 3)
                salvar_json(pasta / "resultado_rodada.json", resumo)
                self.ultimo_resumo = resumo
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, mascara)
        return resumo

    @staticmethod
    def resumo_host(rodada):
        """RQ3: janela de carga (início da medição, com 2 s de antecedência, até o fim
        observado dos clientes) e baseline de 20 s da própria rodada."""
        carga = None
        if rodada.carga_iniciada:
            carga = resumir_janela(rodada.pasta, "janela_carga_inicio", "janela_carga_fim")
        baseline = (rodada.baseline_host.get("baseline_rodada") or {}).get("resumo")
        return {"carga": carga, "baseline_rodada": baseline,
                "suficiencia_carga": rodada.baseline_host.get("suficiencia_amostral_host")}


def linha_csv(resumo):
    metricas = resumo.get("metricas") or {}
    janela = resumo.get("janela_vm") or resumo.get("diagnostico_janela") or {}
    host = resumo.get("host") or {}
    memoria = resumo.get("memoria_vm_pos_preparo") or {}
    motivo = (resumo.get("erro_validacao") or resumo.get("erro_execucao")
              or "; ".join(resumo.get("erros_limpeza") or [])
              or ("falha de instrumentação" if resumo.get("falhas_instrumentacao") else ""))
    confiavel = _valor(metricas, "latencia", "confiavel") is True
    em_voo = _valor(metricas, "throughput", "get_em_voo_por_par") or {}
    ram = resumo.get("ram_host") or {}
    ram_fases = ram.get("ram_disponivel_min_kib_por_fase") or {}
    return {
        "rodada": resumo["rodada"], "bloco": resumo["bloco"], "posicao": resumo["posicao"],
        "n": resumo["n"], "containers": resumo["containers"], "valida": resumo["valida"],
        "status": resumo["status"], "categorias_falha": ";".join(resumo["categorias_falha"]),
        "motivo": motivo[:300],
        "ops_s_memtier_agregado": _valor(metricas, "throughput", "ops_s_memtier_agregado"),
        "get_s_redis_agregado": _valor(metricas, "throughput", "get_s_redis_agregado"),
        # Latência não confiável: só ela fica vazia; o throughput continua.
        **{coluna: (_valor(metricas, "latencia", coluna) if confiavel else None)
           for coluna in ("p50_ms_agregado", "p99_ms_agregado", "p99_ms_mediana_pares",
                          "p99_ms_pior_par")},
        "latencia_confiavel": _valor(metricas, "latencia", "confiavel"),
        "dispersao_inicio_ms": janela.get("dispersao_inicio_ms"),
        "dispersao_fim_ms": janela.get("dispersao_fim_ms"),
        "sobreposicao_ms": janela.get("sobreposicao_ms"),
        "alerta_skew_inicio": janela.get("alerta_skew_inicio"),
        "get_em_voo_max": max((v for v in em_voo.values() if v is not None), default=None),
        "get_em_voo_por_par": ";".join(f"{par}:{v}" for par, v in em_voo.items()),
        "cpu_total_media_pct_carga": _valor(host, "carga", "cpu_pct", "cpu_total_pct", "media"),
        "cpu_total_media_pct_baseline": _valor(
            host, "baseline_rodada", "cpu_pct", "cpu_total_pct", "media"),
        "ram_disponivel_min_kib_carga": _valor(host, "carga", "ram_disponivel_kib", "minimo"),
        "host_memtotal_kib": (resumo.get("memoria_host_carga") or {}).get("memtotal_kib"),
        "host_livre_min_pct_carga": (resumo.get("memoria_host_carga") or {}).get(
            "livre_min_pct_carga"),
        "pswpin_delta_carga": _valor(host, "carga", "pswpin_delta_paginas"),
        "pswpout_delta_carga": _valor(host, "carga", "pswpout_delta_paginas"),
        "n_anterior": resumo.get("n_anterior"),
        "recuperacao_s": resumo.get("recuperacao_s"),
        "ram_disponivel_media_kib_baseline": ram.get("ram_disponivel_media_kib_baseline"),
        "queda_ram_kib_carga": ram.get("queda_ram_kib_carga"),
        **{f"ram_disponivel_min_kib_{fase}": ram_fases.get(fase)
           for fase in ("criacao", "aquecimento", "recuperacao")},
        "ram_disponivel_fim_recuperacao_kib": ram.get("ram_disponivel_fim_recuperacao_kib"),
        "vm_memtotal_kib": memoria.get("memtotal_kib"),
        "vm_memavailable_kib_pos_preparo": memoria.get("memavailable_kib"),
        "vm_memavailable_kib_aquecimento": (resumo.get("memoria_vm_aquecimento") or {}).get(
            "memavailable_kib"),
        "vm_memavailable_kib_entre_fases": (resumo.get("memoria_vm_entre_fases") or {}).get(
            "memavailable_kib"),
        **{coluna: (resumo.get("tempos_leitura_aquecimento") or {}).get(chave)
           for coluna, chave in (("aquecimento_consulta_clientes_s", "consulta_clientes_s"),
                                 ("aquecimento_leitura_vm_s", "leitura_vm_s"),
                                 ("aquecimento_margem_s", "margem_s"))},
        "aquecimento_leitura_ok": resumo.get("leitura_aquecimento_ok"),
        "vm_memavailable_kib_depois_medicao": (resumo.get("memoria_vm_depois_medicao") or {}).get(
            "memavailable_kib"),
        "duracao_rodada_s": resumo.get("duracao_rodada_s"),
        "interrupcao": resumo.get("interrupcao", ""),
    }


class EncerrarSessao(Exception):
    """Encerra a sessão sem novas rodadas (Docker sem resposta, limpeza incerta)."""


def _bloqueio(pasta, status, motivo, **extra):
    salvar_json(pasta / "resultado_sessao.json",
                {"codigo": 1, "status": status, "motivo": motivo, **extra})
    print(motivo, flush=True)
    return 1


def executar_sessao(args, estado_sinal):
    metadados = validar_metadados_sessao(
        args.categoria, sessao_id=args.sessao_id, sequencia=args.sequencia,
        posicao_sessao=args.posicao_sessao, origem_sorteio=args.origem_sorteio,
    )
    validar_parametros(args.niveis, args.repeticoes, args.semente, args.categoria,
                       args.ordem_fixa)
    validar_recuperacao(args.recuperacao_s, args.categoria)
    if args.categoria == "oficial" and args.manifesto_imagens is None:
        raise ValueError("Modo oficial exige --manifesto-imagens (mesmas imagens nos dois backends).")
    semente = args.semente if args.semente is not None else secrets.randbits(64)
    cronograma = montar_cronograma(args.niveis, args.repeticoes, semente, args.ordem_fixa)

    pasta = pasta_dados(RAIZ, args.categoria) / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6])
    pasta.mkdir(parents=True)
    estado_sinal["pasta"] = pasta
    print(f"Pasta da sessão: {pasta}", flush=True)
    if metadados["sessao_id"] is None:
        metadados["sessao_id"] = pasta.name
    cronograma_sha256 = salvar_json_com_sha256(pasta / "cronograma_sessao.json", cronograma)
    caminho_calibracao = Path("config") / f"limiares_{args.backend}.json"
    calibracao = carregar_calibracao_baseline(args.backend, REPO_RAIZ / caminho_calibracao)
    codigo_id = identidade_codigo(REPO_RAIZ, ARQUIVOS_CODIGO, arquivo_calibracao=caminho_calibracao)
    referencias = {"redis": args.imagem_redis, "memtier": args.imagem_cliente}
    configuracao = {
        "versao_sessao_redis": VERSAO, "workload": "redis",
        "backend_declarado": args.backend, "backend_fonte": "flag",
        "categoria": args.categoria, "sessao": metadados,
        "resource_saver": {"estado": args.resource_saver, "origem": "declaracao_operador"},
        "niveis_pares": list(args.niveis), "repeticoes_blocos": args.repeticoes,
        "semente": semente, "ordem_fixa": args.ordem_fixa,
        "cronograma_sessao": {"arquivo": "cronograma_sessao.json", "sha256": cronograma_sha256},
        "referencias_imagens": referencias,
        "fases_s": dict(prototipo.FASES), "recuperacao_s": args.recuperacao_s,
        "data_utc": datetime.now(timezone.utc).isoformat(),
        "codigo": codigo_id,
        "calibracao_baseline": {k: v for k, v in calibracao.items() if k != "limiares"},
    }
    salvar_json(pasta / "configuracao_sessao.json", configuracao)

    if args.categoria == "oficial" and not codigo_id["worktree_limpo"]:
        return _bloqueio(pasta, "bloqueado_worktree_sujo",
                         "Modo oficial recusado: existem alterações rastreadas ou arquivos não rastreados.",
                         worktree_status_porcelain=codigo_id["worktree_status_porcelain"])
    erro_congelado = conferir_codigo_congelado()
    configuracao["codigo_congelado"] = {"arquivos_sha256": SHA256_CODIGO_CONGELADO,
                                        "confere": erro_congelado is None}
    salvar_json(pasta / "configuracao_sessao.json", configuracao)
    if erro_congelado:
        return _bloqueio(pasta, "bloqueado_codigo_congelado_diferente",
                         f"Sessão bloqueada: {erro_congelado}.")
    if args.categoria == "oficial" and calibracao["estado"] == "calibrado":
        erro = validar_codigo_calibracao(calibracao["identidade_codigo_coleta"], REPO_RAIZ)
        if erro:
            return _bloqueio(pasta, "bloqueado_codigo_diferente_da_calibracao",
                             f"Modo oficial bloqueado: código de medição diverge da calibração ({erro}).")
    if args.categoria == "oficial" and args.resource_saver != "inativo":
        return _bloqueio(pasta, "bloqueado_preflight",
                         "Modo oficial bloqueado: Resource Saver deve estar inativo; "
                         f"estado declarado: {args.resource_saver}.")
    try:
        verificar_saude_docker()
    except DockerNaoResponsivo as erro:
        return _bloqueio(pasta, "docker_nao_responsivo", f"ERRO: {erro}",
                         categorias_falha=["falha_infraestrutura"], etapa="inicio")

    ambiente = capturar_ambiente_host()
    configuracao["ambiente_pre_sessao"] = ambiente
    configuracao["preflight_registro"] = avaliar_preflight(
        ambiente, "oficial" if args.categoria == "oficial" else "piloto", args.resource_saver)
    salvar_json(pasta / "configuracao_sessao.json", configuracao)
    if args.categoria == "oficial" and ambiente.get("hipervisor_concorrente_detectado") is True:
        return _bloqueio(pasta, "bloqueado_hipervisor_concorrente",
                         "Modo oficial bloqueado: há um processo de usuário do VirtualBox em execução no host.")

    # Baseline de sessão de 60 s e gate (mesma regra e limiares do Sysbench).
    coletor = ColetorHost(pasta, "baseline_sessao")
    processos = {}
    try:
        coletor.iniciar()
        processos["inicio"] = capturar_processos()
        janela = capturar_janela(coletor, pasta, "baseline_sessao", DURACAO_BASELINE_SESSAO_S)
        processos["fim"] = capturar_processos()
    finally:
        codigo_coletor = coletor.parar()
    if codigo_coletor != 0:
        return _bloqueio(pasta, "falha_instrumentacao",
                         f"Coletor do baseline de sessão encerrou com código {codigo_coletor}.",
                         categorias_falha=["falha_instrumentacao"], etapa="baseline_sessao")
    gate = avaliar_gate_sessao(janela["resumo"], janela["suficiencia"], args.resource_saver,
                               calibracao)
    salvar_json(pasta / "baseline_sessao.json", {
        "duracao_nominal_s": DURACAO_BASELINE_SESSAO_S, "backend_declarado": args.backend,
        "processos_top15": processos, "resumo": janela["resumo"],
        "suficiencia_amostral_host": janela["suficiencia"], "gate": gate,
    })
    configuracao["gate_baseline_sessao"] = gate
    salvar_json(pasta / "configuracao_sessao.json", configuracao)
    if args.categoria == "oficial" and gate["estado"] != "aprovado":
        return _bloqueio(pasta, "bloqueado_por_gate_baseline",
                         f"Sessão oficial bloqueada pelo gate de baseline: {gate['estado']}.",
                         gate_baseline_sessao=gate)

    try:
        verificar_saude_docker()
        configuracao["ambiente"] = conferir_backend_sem_criar_container(args.backend)
        esperados = None
        if args.manifesto_imagens is not None:
            manifesto, esperados = ler_manifesto_imagens(args.manifesto_imagens)
            configuracao["manifesto_imagens"] = {"arquivo": str(args.manifesto_imagens),
                                                 "ids": esperados,
                                                 "tar_sha256": manifesto.get("tar_sha256")}
        configuracao["imagens_ids"] = conferir_imagens(referencias, esperados)
    except DockerNaoResponsivo as erro:
        return _bloqueio(pasta, "docker_nao_responsivo", f"ERRO: {erro}",
                         categorias_falha=["falha_infraestrutura"], etapa="conferencia")
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as erro:
        return _bloqueio(pasta, "falha_infraestrutura", f"ERRO na conferência: {erro}",
                         categorias_falha=["falha_infraestrutura"], etapa="conferencia")
    salvar_json(pasta / "configuracao_sessao.json", configuracao)

    sessao = Sessao(pasta, args.backend, args.categoria, args.resource_saver, metadados,
                    calibracao, referencias, args.recuperacao_s)
    por_celula, categorias_sessao = {}, []
    status_final, etapa_final, codigo_final = None, None, 0
    with (pasta / "resultados_redis.csv").open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS)
        escritor.writeheader()

        def registrar(resumo, contagem):
            contagem["validas" if resumo["valida"] else "invalidas"] += 1
            for categoria in resumo["categorias_falha"]:
                if categoria not in categorias_sessao:
                    categorias_sessao.append(categoria)
            linha = linha_csv(resumo)
            escritor.writerow(linha)
            arquivo.flush()
            print(f"  {'válida' if resumo['valida'] else 'INVÁLIDA'} "
                  f"({resumo['duracao_rodada_s']:.0f} s) {linha['motivo']}", flush=True)

        try:
            for bloco in cronograma["blocos"]:
                for posicao, n in enumerate(bloco["ordem_niveis"], 1):
                    celula = f"{args.backend}|redis|N={n}"
                    contagem = por_celula.setdefault(
                        celula, {"tentadas": 0, "validas": 0, "invalidas": 0})
                    try:
                        verificar_saude_docker()
                    except DockerNaoResponsivo as erro:
                        status_final = "docker_nao_responsivo"
                        etapa_final = f"b{bloco['bloco']}_p{posicao}_N{n}"
                        categorias_sessao.append("falha_infraestrutura")
                        print(f"ERRO: {erro}", flush=True)
                        raise EncerrarSessao from erro
                    print(f"Rodada bloco={bloco['bloco']}, posição={posicao}, N={n}", flush=True)
                    contagem["tentadas"] += 1
                    sessao.ultimo_resumo = None
                    try:
                        resumo = sessao.executar_rodada(bloco["bloco"], posicao, n)
                    except KeyboardInterrupt:
                        # Sinal entregue ao desbloquear, depois da limpeza: a rodada
                        # já tem resultado_rodada.json e entra no CSV como terminou.
                        if sessao.ultimo_resumo is None:
                            contagem["invalidas"] += 1
                        else:
                            registrar(sessao.ultimo_resumo, contagem)
                        raise
                    registrar(resumo, contagem)
                    if resumo.get("interrupcao"):
                        raise prototipo.Interrupcao(signal.Signals[resumo["interrupcao"]].value)
                    if resumo.get("erros_limpeza"):
                        # Recursos podem ter sobrado: as rodadas seguintes seriam contaminadas.
                        status_final, etapa_final = "limpeza_nao_confirmada", resumo["rodada"]
                        categorias_sessao.append("falha_infraestrutura")
                        raise EncerrarSessao
                    if resumo.get("freio_memoria"):
                        # Parar antes de derrubar o Docker: nenhuma rodada a mais nesta sessão.
                        status_final = "freio_cego" if resumo.get("freio_cego") else "freio_memoria"
                        etapa_final = resumo["rodada"]
                        print("ERRO: freio de memória acionado; sessão encerrada.", flush=True)
                        raise EncerrarSessao
        except EncerrarSessao:
            codigo_final = 1
        except KeyboardInterrupt as erro:
            numero = getattr(erro, "sinal", signal.SIGINT)
            (pasta / "SESSAO_INTERROMPIDA.txt").write_text(
                f"{signal.Signals(numero).name} em {datetime.now(timezone.utc).isoformat()}\n",
                encoding="utf-8")
            status_final, codigo_final = "interrompida", 128 + numero
    tentadas = sum(c["tentadas"] for c in por_celula.values())
    validas = sum(c["validas"] for c in por_celula.values())
    if status_final is None:
        codigo_final = int(validas != tentadas)
        status_final = "concluida_com_invalidas" if codigo_final else "concluida"
    salvar_json(pasta / "resultado_sessao.json", {
        "codigo": codigo_final, "status": status_final, "etapa": etapa_final,
        "categoria": args.categoria, "categorias_falha": categorias_sessao,
        "rodadas_tentadas": tentadas, "rodadas_validas": validas,
        "rodadas_invalidas": tentadas - validas, "por_celula": por_celula,
        "blocos_previstos": args.repeticoes,
    })
    print(f"Sessão Redis encerrada ({status_final}): {validas}/{tentadas} rodadas válidas.")
    print(f"Arquivos em: {pasta}", flush=True)
    return codigo_final


def criar_parser():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backend", choices=BACKENDS_VALIDOS)
    parser.add_argument("--categoria", choices=("piloto", "oficial"), default="piloto")
    parser.add_argument("--resource-saver", choices=("ativo", "inativo", "desconhecido"),
                        default="desconhecido")
    parser.add_argument("--sessao-id")
    parser.add_argument("--sequencia")
    parser.add_argument("--posicao-sessao", type=int)
    parser.add_argument("--origem-sorteio")
    parser.add_argument("--niveis", type=int, nargs="+", default=[1],
                        help=f"pares cliente/servidor, entre {NIVEIS_N}")
    parser.add_argument("--repeticoes", type=int, default=1, help="número de blocos")
    parser.add_argument("--semente", type=int)
    parser.add_argument("--recuperacao-s", type=int, default=DURACAO_RECUPERACAO_S,
                        help=f"recuperação depois da limpeza, em s (padrão {DURACAO_RECUPERACAO_S}; "
                             f"só o piloto aceita até {RECUPERACAO_PILOTO_MAX_S})")
    parser.add_argument("--ordem-fixa", action="store_true",
                        help="piloto: roda os níveis na ordem dada (sem sortear)")
    parser.add_argument("--imagem-redis", default=prototipo.IMAGEM_REDIS)
    parser.add_argument("--imagem-cliente", default=prototipo.IMAGEM_CLIENTE)
    parser.add_argument("--manifesto-imagens", type=Path,
                        help="JSON de scripts/redis_imagens.py; obrigatório no oficial")
    parser.add_argument("--mostrar-cronograma", type=Path, metavar="ARQUIVO",
                        help="só grava e imprime o cronograma (exige --semente)")
    return parser


def principal(argv=None):
    parser = criar_parser()
    args = parser.parse_args(argv)
    if args.mostrar_cronograma is not None:
        if args.semente is None:
            parser.error("--mostrar-cronograma exige --semente")
        try:
            validar_parametros(args.niveis, args.repeticoes, args.semente, "piloto")
            cronograma = montar_cronograma(args.niveis, args.repeticoes, args.semente)
            sha256 = salvar_json_com_sha256(args.mostrar_cronograma, cronograma)
        except (OSError, ValueError) as erro:
            parser.error(str(erro))
        print(json.dumps(cronograma, indent=2, ensure_ascii=False))
        print(f"Cronograma salvo em: {args.mostrar_cronograma}\nSHA-256: {sha256}")
        return 0
    if args.backend is None:
        parser.error("--backend é obrigatório")

    estado_sinal = {"pasta": None, "sinal": None}

    def interromper(numero, _):
        try:
            registrar_sinal_recebido(estado_sinal["pasta"], numero)
        except Exception as erro:  # noqa: BLE001 - o registro não pode impedir a parada
            print(f"AVISO: falha ao registrar sinal recebido: {erro}", flush=True)
        if estado_sinal["sinal"] is None:
            estado_sinal["sinal"] = numero
            raise prototipo.Interrupcao(numero)
        # Sinais seguintes só são registrados: não interrompem a limpeza.

    sinais = (signal.SIGINT, signal.SIGTERM)
    anteriores = {s: signal.signal(s, interromper) for s in sinais}
    pasta = None
    try:
        codigo = executar_sessao(args, estado_sinal)
    except KeyboardInterrupt as erro:
        numero = getattr(erro, "sinal", signal.SIGINT)
        print(f"\nINTERROMPIDO: {signal.Signals(numero).name} antes das rodadas.", flush=True)
        if estado_sinal["pasta"] is not None:
            salvar_json(estado_sinal["pasta"] / "resultado_sessao.json", {
                "codigo": 128 + numero, "status": "interrompida", "etapa": "antes_das_rodadas"})
        codigo = 128 + numero
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as erro:
        print(f"ERRO: {erro}", flush=True)
        if estado_sinal["pasta"] is not None:
            salvar_json(estado_sinal["pasta"] / "resultado_sessao.json", {
                "codigo": 1, "status": "falha_execucao", "erro": f"{type(erro).__name__}: {erro}"})
        codigo = 1
    finally:
        pasta = estado_sinal["pasta"]
        if pasta is not None:
            try:
                gerar_sha256sums(pasta)
            except OSError as erro:
                print(f"ERRO: não foi possível gravar SHA256SUMS: {erro}", flush=True)
        for s, anterior in anteriores.items():
            signal.signal(s, anterior)
    return codigo


if __name__ == "__main__":
    raise SystemExit(principal(sys.argv[1:]))
