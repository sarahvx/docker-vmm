#!/usr/bin/env python3
"""Orquestrador das rodadas Sysbench no Docker Desktop (Linux) - versao 0.6.

A versao 0.6 e a versao oficial: foi usada na calibracao K=8, nos pilotos e
nas 4 sessoes oficiais da campanha Sysbench (codigo congelado na tag
pre-k8-codigo-congelado-3 = 77a385d; campanha no commit 1935767, tag
campanha-sysbench-concluida). A campanha Redis reaproveita funcoes deste
arquivo (conferencia do backend, saude do Docker, cronograma, SHA256SUMS e
registro de sinais) sem altera-lo.

Uso (a partir da raiz do repositorio):
    python3 -B scripts/orchestrator.py --backend L-DVMM --categoria piloto ...
Sessoes oficiais sao lancadas por scripts/lancar_sessao.sh (ver REPRODUCAO.md).

Historico de versoes (as anteriores a 0.6 foram so testes da automacao; os
resultados delas nao entram no estudo):
  v0.1 (25/11/2026, 2555fe2): roda N containers Sysbench, com repeticoes, e
        salva os logs; sem inicio sincronizado e sem monitorar o host.
  v0.2 (25/11/2026, e701884): confere QUAL backend esta ligado (Docker VMM ou
        QEMU) e PARA se nao for o declarado. Se algum container falhar, sai
        com codigo 1.
  v0.3 (27/11/2026, 69ed05c): INICIO SINCRONIZADO com barreira (flock). Cada
        container anota a hora em que comecou (T_START), e o programa mostra a
        diferenca entre o primeiro e o ultimo inicio (skew).
  v0.4 (28/11/2026, b28d153): verifica os relatorios 11..70, salva o throughput
        agregado, registra interrupcao por Ctrl+C e limpa os recursos da rodada.
  v0.5a (28/11/2026, f29d950): registra CPU, RAM e swap do hospedeiro numa serie
        separada (host_monitor.py).
  v0.6 (04-06/12/2026, abef8d6..77a385d): baseline de sessao e de rodada com
        suficiencia amostral e gate calibrado por backend (config/limiares_*);
        modo --somente-baseline para o K=8; saude do Docker e diagnostico de
        falha; eventos da barreira; preflight registrado; cronograma de blocos
        aleatorizados com semente; SHA256SUMS ao encerrar a sessao; identidade
        do codigo (SHA-256 de host_monitor.py e baseline.py); sinal_recebido;
        --backend obrigatorio; N em {1, 2, 4, ..., 128}.

Como funciona a barreira (desde a v0.3):
  - Um container "guarda" tranca o arquivo /sync/lock (flock -x) e fica parado.
  - Cada container de teste avisa "cheguei" (cria /sync/ready/<id>) e tenta
    pegar o mesmo arquivo (flock -s): como esta trancado, ele espera sem gastar CPU.
  - Quando todos chegaram, o programa mata o guarda (docker kill). A trava some
    e o sistema acorda todos os containers juntos.
"""

import argparse
import csv
import hashlib
import json
import os
import random
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

if __package__:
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
        identidade_calibracao,
        pasta_categoria,
        validar_identidade_calibracao,
        validar_metadados_sessao,
    )
    from .host_monitor import (
        CAMPOS_EVENTO, ColetorHost, PRE_RODADA_S, configuracao_host,
        registrar_evento,
    )
else:
    from baseline import (
        DURACAO_BASELINE_RODADA_S,
        DURACAO_BASELINE_SESSAO_S,
        DURACAO_RECUPERACAO_S,
        avaliar_gate_sessao,
        avaliar_suficiencia,
        carregar_calibracao_baseline,
        capturar_janela,
        capturar_processos,
        identidade_codigo,
        identidade_calibracao,
        pasta_categoria,
        validar_identidade_calibracao,
        validar_metadados_sessao,
    )
    from host_monitor import (
        CAMPOS_EVENTO, ColetorHost, PRE_RODADA_S, configuracao_host,
        registrar_evento,
    )

VERSAO = "0.6"


# ====== CONFIGURACOES DO WORKLOAD ======
IMAGEM = "dockervmm-benchmark:1.0"
DURACAO = 72              # 10 s de aquecimento + relatorios 11..70 + folga
THREADS = 1               # Threads dentro de cada container
LIMITE_PRIMOS = 10000
AQUECIMENTO = 10           # Descarta os relatorios [1s] a [10s]
FIM_JANELA = 70           # Ultimo relatorio analisado (60 intervalos)
# ======================================================

# Configuracao de referencia da VM nos dois backends (nao mude sem avisar o grupo).
VCPUS_ESPERADAS = 4
MEMORIA_QEMU_MIB = 4084    # valor do "-m" do processo QEMU
BACKENDS_VALIDOS = ("L-DVMM", "L-QEMU")

# Tempos de espera da barreira (segundos). Se estourar, o programa para com erro claro.
LIMITE_GUARDA_S = 30       # esperar o guarda trancar a porta
LIMITE_PRONTOS_BASE_S = 60  # esperar os containers chegarem (soma 2 s por container)
# Programas que a imagem precisa ter para a barreira funcionar.
FERRAMENTAS_IMAGEM = ("flock", "sysbench", "date", "sleep", "touch", "ls", "wc", "test")

RAIZ = Path(__file__).resolve().parent.parent
REPO_RAIZ = RAIZ
PASTA_SESSAO_ATUAL = None
COLUNAS = ["rodada", "containers_na_rodada", "repeticao", "bloco",
           "posicao_no_bloco", "container",
           "status", "codigo_saida", "eventos_por_segundo_diagnostico",
           "total_eventos", "tempo_sysbench_s", "quantidade_relatorios",
           "t_inicio_vm_epoch", "relatorios_janela", "eps_medio_janela",
           "intervalos_ausentes", "intervalos_duplicados", "categoria_falha"]


def salvar_json(caminho, dados):
    Path(caminho).write_text(
        json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def salvar_json_com_sha256(caminho, dados):
    caminho = Path(caminho)
    salvar_json(caminho, dados)
    sha256 = hashlib.sha256(caminho.read_bytes()).hexdigest()
    caminho.with_suffix(caminho.suffix + ".sha256").write_text(
        f"{sha256}  {caminho.name}\n", encoding="ascii"
    )
    return sha256


class FalhaInstrumentacaoRodada(Exception):
    """Interrompe uma rodada quando o baseline oficial impede a carga."""


class FalhaDocker(RuntimeError):
    """Comando Docker falhou ou não pôde ser consultado."""


class FalhaWorkloadRodada(RuntimeError):
    """Worker ou sincronização da carga falhou."""


class FalhaInfraestruturaRodada(RuntimeError):
    """A infraestrutura da rodada não atingiu um estado utilizável."""


class DockerNaoResponsivo(FalhaDocker):
    """A verificação de saúde do daemon expirou ou falhou."""


def executar_docker(*argumentos, limite=60, verificar=True):
    """Executa um comando docker e devolve o resultado, incluindo erros."""
    resultado = subprocess.run(["docker", *argumentos], capture_output=True,
                               text=True, timeout=limite)
    if verificar and resultado.returncode != 0:
        raise FalhaDocker(resultado.stderr.strip() or "Docker retornou erro")
    return resultado


def verificar_saude_docker():
    """Confirma que o daemon responde antes de iniciar uma medição."""
    try:
        resultado = executar_docker("version", limite=15, verificar=False)
    except (OSError, subprocess.TimeoutExpired) as erro:
        raise DockerNaoResponsivo(f"docker version não respondeu em 15 s: {erro}") from erro
    if resultado.returncode != 0:
        detalhe = resultado.stderr.strip() or f"código {resultado.returncode}"
        raise DockerNaoResponsivo(f"docker version falhou: {detalhe}")
    return resultado.stdout.strip()


def _resultado_comando_diagnostico(comando, *, docker=False, limite=10):
    try:
        if docker:
            resultado = executar_docker(*comando[1:], limite=limite, verificar=False)
        else:
            resultado = subprocess.run(
                comando, capture_output=True, text=True, timeout=limite
            )
    except subprocess.TimeoutExpired as erro:
        return {
            "comando": comando,
            "estado": "expirado",
            "erro": str(erro),
            "stdout": "",
            "stderr": "",
        }
    except OSError as erro:
        return {
            "comando": comando,
            "estado": "falhou",
            "erro": f"{type(erro).__name__}: {erro}",
            "stdout": "",
            "stderr": "",
        }
    sem_permissao = any(
        trecho in (resultado.stderr + resultado.stdout).lower()
        for trecho in (
            "permission denied",
            "insufficient permissions",
            "not permitted",
            "must be root",
        )
    )
    return {
        "comando": comando,
        "estado": (
            "ok" if resultado.returncode == 0
            else "sem permissao" if sem_permissao
            else "falhou"
        ),
        "codigo_saida": resultado.returncode,
        "stdout": resultado.stdout,
        "stderr": resultado.stderr,
    }


def _item_ambiente(comando, transformar, *, limite=5):
    resultado = _resultado_comando_diagnostico(comando, limite=limite)
    item = {
        chave: resultado[chave]
        for chave in ("comando", "estado", "codigo_saida", "erro", "stderr")
        if chave in resultado
    }
    if resultado["estado"] == "ok":
        try:
            item["valor"] = transformar(resultado["stdout"])
        except (ValueError, IndexError) as erro:
            item["estado"] = "saida_invalida"
            item["erro"] = f"{type(erro).__name__}: {erro}"
    else:
        item["valor"] = None
    return item


def _parsear_processos_ps(saida, *, rss=False):
    processos = []
    invalidas = []
    for linha in saida.splitlines():
        campos = linha.split(None, 7 if rss else 6)
        quantidade = 8 if rss else 7
        if len(campos) != quantidade:
            invalidas.append(linha)
            continue
        processo = {
            "pid": int(campos[0]),
            "inicio": " ".join(campos[1:6]),
            "comando": campos[7] if rss else campos[6],
        }
        if rss:
            processo["rss_kib"] = int(campos[6])
        processos.append(processo)
    return {"processos": processos, "linhas_invalidas": invalidas}


def _parsear_processos_hipervisores(saida):
    executaveis_virtualbox = {
        "vboxheadless", "virtualboxvm", "virtualbox", "vboxsvc",
    }
    executaveis_hipervisores = {
        "virt-manager", "libvirt", "libvirtd", "virtqemud", "vagrant",
        "gnome-boxes",
    }
    executaveis_aplicativos = {
        "firefox", "firefox-esr", "chrome", "google-chrome",
        "google-chrome-stable", "chromium", "chromium-browser", "code",
        "code-oss", "code-insiders", "vscode", "claude-desktop",
        "copilot-runtime", "discord", "slack", "spotify", "teams",
        "teams-for-linux",
    }
    processos = []
    invalidas = []
    for linha in saida.splitlines():
        campos = linha.split(None, 7)
        if len(campos) != 8:
            invalidas.append(linha)
            continue
        try:
            pid = int(campos[0])
            ppid = int(campos[1])
        except ValueError:
            invalidas.append(linha)
            continue
        comando = campos[7].strip()
        if ppid == 2 or not comando or (
            comando.startswith("[") and comando.endswith("]")
        ):
            continue
        executavel = comando.split(None, 1)[0].rsplit("/", 1)[-1]
        executavel = executavel.casefold()
        aplicativo_pesado = executavel in executaveis_aplicativos
        hipervisor = (
            executavel in executaveis_virtualbox
            or executavel in executaveis_hipervisores
            or executavel.startswith(("qemu", "vbox"))
        )
        if not aplicativo_pesado and not hipervisor:
            continue
        processos.append({
            "pid": pid,
            "ppid": ppid,
            "inicio": " ".join(campos[2:7]),
            "comando": comando,
            "virtualbox_usuario": executavel in executaveis_virtualbox,
            "aplicativo_pesado": aplicativo_pesado,
        })
    return {"processos": processos, "linhas_invalidas": invalidas}


def _parsear_top15_rss(saida):
    resultado = _parsear_processos_ps(saida, rss=True)
    resultado["processos"] = resultado["processos"][:15]
    return resultado


def capturar_energia_sysfs(sysfs=Path("/sys")):
    """Lê alimentação, governor, turbo e zonas térmicas sem alterar o host."""
    energia = {}
    fontes = []
    erros_fontes = []
    try:
        for pasta in sorted((sysfs / "class/power_supply").glob("*")):
            caminho_tipo = pasta / "type"
            caminho_online = pasta / "online"
            if not caminho_tipo.is_file() or not caminho_online.is_file():
                continue
            try:
                tipo = caminho_tipo.read_text(encoding="utf-8").strip()
                online = caminho_online.read_text(encoding="utf-8").strip()
            except OSError as erro:
                erros_fontes.append(f"{pasta.name}: {erro}")
                continue
            if online in ("0", "1"):
                fontes.append({
                    "nome": pasta.name,
                    "tipo": tipo,
                    "online": online == "1",
                })
    except OSError as erro:
        erros_fontes.append(str(erro))
    energia["alimentacao_ac"] = {
        "estado": "ok" if fontes else "indisponivel",
        "valor": any(f["online"] for f in fontes) if fontes else None,
        "fontes": fontes,
        "erro": "; ".join(erros_fontes) or None,
    }

    governors = []
    erros_governor = []
    try:
        caminhos = sorted(
            (sysfs / "devices/system/cpu").glob(
                "cpu[0-9]*/cpufreq/scaling_governor"
            )
        )
    except OSError as erro:
        caminhos = []
        erros_governor.append(str(erro))
    for caminho in caminhos:
        try:
            governors.append({
                "cpu": caminho.parts[-3],
                "governor": caminho.read_text(encoding="utf-8").strip(),
            })
        except OSError as erro:
            erros_governor.append(f"{caminho}: {erro}")
            continue
    energia["governors_cpufreq"] = {
        "estado": "ok" if governors else "indisponivel",
        "valor": governors,
        "erro": "; ".join(erros_governor) or None,
    }

    caminho_turbo = sysfs / "devices/system/cpu/intel_pstate/no_turbo"
    try:
        turbo = caminho_turbo.read_text(encoding="utf-8").strip()
        energia["intel_pstate_no_turbo"] = {
            "estado": "ok",
            "valor": turbo,
        }
    except OSError as erro:
        energia["intel_pstate_no_turbo"] = {
            "estado": "indisponivel",
            "valor": None,
            "erro": str(erro),
        }

    zonas = []
    try:
        caminhos_zonas = sorted((sysfs / "class/thermal").glob("thermal_zone*"))
    except OSError as erro:
        caminhos_zonas = []
        erro_zonas = str(erro)
    else:
        erro_zonas = None
    for caminho in caminhos_zonas:
        try:
            tipo = (caminho / "type").read_text(encoding="utf-8").strip()
            temperatura = int(
                (caminho / "temp").read_text(encoding="utf-8").strip()
            )
        except (OSError, ValueError) as erro:
            erro_zonas = f"{caminho}: {erro}"
            continue
        zonas.append({
            "zona": caminho.name,
            "tipo": tipo,
            "temperatura_millicelsius": temperatura,
            "temperatura_celsius": temperatura / 1000,
        })
    energia["thermal_zones"] = {
        "estado": "ok" if zonas else "indisponivel",
        "valor": zonas,
        "erro": erro_zonas,
    }
    return energia


def _inicio_rodada_para_journal(pasta_rodada):
    caminho = Path(pasta_rodada) / "eventos_host.csv"
    try:
        with caminho.open(newline="", encoding="utf-8") as arquivo:
            eventos = [
                linha for linha in csv.DictReader(arquivo)
                if linha["evento"] == "baseline_rodada_inicio"
            ]
    except (OSError, csv.Error, KeyError) as erro:
        return None, f"{type(erro).__name__}: {erro}"
    if len(eventos) != 1:
        return None, "marcador baseline_rodada_inicio ausente ou duplicado"
    try:
        epoch_ns = int(eventos[0]["epoch_ns"])
    except (KeyError, ValueError) as erro:
        return None, f"{type(erro).__name__}: {erro}"
    inicio = datetime.fromtimestamp(epoch_ns / 1e9, timezone.utc).astimezone()
    return inicio.isoformat(), None


def capturar_ambiente_host(inicio_rodada=None, erro_inicio_rodada=None):
    """Registra evidências somente leitura do host sem consultar Docker."""
    capturado_utc = datetime.now(timezone.utc).isoformat()

    def resumir_modulos(saida):
        linhas = [
            linha for linha in saida.splitlines()
            if re.search(r"kvm|vbox", linha, re.IGNORECASE)
        ]
        kvm_intel = next(
            (linha for linha in linhas if linha.split()[:1] == ["kvm_intel"]),
            None,
        )
        if kvm_intel is None:
            registro_kvm = {"linha": None, "contagem_uso": None}
        else:
            campos = kvm_intel.split()
            try:
                contagem = int(campos[2])
            except (IndexError, ValueError):
                contagem = None
            registro_kvm = {"linha": kvm_intel, "contagem_uso": contagem}
        return {"linhas_kvm_vbox": linhas, "kvm_intel": registro_kvm}

    modulos = _item_ambiente(
        ["cat", "/proc/modules"],
        resumir_modulos,
    )
    processos = _item_ambiente(
        ["ps", "-eo", "pid=,ppid=,lstart=,args="],
        _parsear_processos_hipervisores,
    )
    if processos["estado"] == "ok":
        processos_validos = processos["valor"]["processos"]
        encontrado = any(p["virtualbox_usuario"] for p in processos_validos)
        concorrente = (
            True if encontrado
            else False if not processos["valor"]["linhas_invalidas"]
            else None
        )
    else:
        concorrente = None
    if concorrente:
        print(
            "AVISO: processo VirtualBox detectado; registrado sem bloquear a sessão.",
            flush=True,
        )

    topo_rss = _item_ambiente(
        ["ps", "-eo", "pid=,lstart=,rss=,args=", "--sort=-rss"],
        _parsear_top15_rss,
    )
    if inicio_rodada is None:
        journal = {
            "comando": ["journalctl", "-k", "--since", None],
            "estado": "nao_disponivel",
            "erro": erro_inicio_rodada or "início da rodada não fornecido",
            "valor": None,
        }
    else:
        journal = _item_ambiente(
            ["journalctl", "-k", "--since", inicio_rodada],
            lambda saida: saida,
            limite=10,
        )

    ambiente = {
        "capturado_utc": capturado_utc,
        "uname_r": _item_ambiente(
            ["uname", "-r"], lambda saida: saida.strip()
        ),
        "modulos_kvm_vbox": modulos,
        "processos_hipervisores": processos,
        "uptime_inicio": _item_ambiente(
            ["uptime", "-s"], lambda saida: saida.strip()
        ),
        "swapon_show": _item_ambiente(
            ["swapon", "--show"],
            lambda saida: saida.splitlines()[:20],
        ),
        "free_k": _item_ambiente(
            ["free", "-k"], lambda saida: saida.splitlines()[:20]
        ),
        "free_h": _item_ambiente(
            ["free", "-h"], lambda saida: saida.splitlines()[:20]
        ),
        "top15_rss": topo_rss,
        "docker_desktop_dpkg": _item_ambiente(
            ["dpkg-query", "-W", "-f=${Version}", "docker-desktop"],
            lambda saida: saida.strip(),
        ),
        "virtualbox_7_2_dpkg": _item_ambiente(
            ["dpkg-query", "-W", "-f=${Version}", "virtualbox-7.2"],
            lambda saida: saida.strip(),
        ),
        "qemu_system_x86_dpkg": _item_ambiente(
            ["dpkg-query", "-W", "-f=${Version}", "qemu-system-x86"],
            lambda saida: saida.strip(),
        ),
        "powerprofilesctl_get": _item_ambiente(
            ["powerprofilesctl", "get"], lambda saida: saida.strip()
        ),
        "systemd_inhibitors": _item_ambiente(
            ["systemd-inhibit", "--list"],
            lambda saida: saida.splitlines()[:30],
        ),
        "energia_sysfs": capturar_energia_sysfs(),
        "hipervisor_concorrente_detectado": concorrente,
        "journalctl_kernel": journal,
    }
    return ambiente


def avaliar_preflight_host(modo, estado_resource_saver="desconhecido"):
    if __package__:
        from .preflight_ambiente import avaliar_preflight
    else:
        from preflight_ambiente import avaliar_preflight
    return avaliar_preflight(
        capturar_ambiente_host(), modo, estado_resource_saver
    )


def capturar_diagnostico_falha(pasta_rodada, rotulo, nome_guarda, criados):
    """Salva consultas de melhor esforço sem fazer a limpeza depender delas."""
    comando_ps = [
        "docker", "ps", "-a", "--filter", f"label={rotulo}",
        "--format", "{{.ID}} {{.Names}}",
    ]
    consulta_ps = _resultado_comando_diagnostico(comando_ps, docker=True)
    containers = {}
    if consulta_ps["estado"] == "ok":
        for linha in consulta_ps["stdout"].splitlines():
            campos = linha.split(None, 1)
            if campos:
                container_id = campos[0]
                containers[container_id] = {
                    "id": container_id,
                    "nome": campos[1] if len(campos) == 2 else None,
                }

    por_nome = {item["nome"]: item["id"] for item in containers.values()}
    for _, container_id in criados:
        if container_id and container_id not in containers:
            containers[container_id] = {"id": container_id, "nome": None}
    alvo_guarda = por_nome.get(nome_guarda, nome_guarda)
    containers.setdefault(alvo_guarda, {"id": alvo_guarda, "nome": nome_guarda})

    detalhes = []
    for container_id, identidade in containers.items():
        inspect = _resultado_comando_diagnostico(
            ["docker", "inspect", "--format", "{{json .State}}", container_id],
            docker=True,
        )
        logs = _resultado_comando_diagnostico(
            ["docker", "logs", "--tail", "50", container_id], docker=True,
        )
        detalhes.append({
            **identidade,
            "inspect_estado": inspect,
            "logs_tail_50": logs,
        })

    free = _resultado_comando_diagnostico(["free", "-h"])
    swapon = _resultado_comando_diagnostico(["swapon", "--show"])
    free["stdout"] = "\n".join(free["stdout"].splitlines()[:20])
    swapon["stdout"] = "\n".join(swapon["stdout"].splitlines()[:20])
    inicio_rodada, erro_inicio_rodada = _inicio_rodada_para_journal(pasta_rodada)
    diagnostico = {
        "horario_utc": datetime.now(timezone.utc).isoformat(),
        "rotulo_rodada": rotulo,
        "docker_ps": consulta_ps,
        "containers": detalhes,
        "memoria_host": {"free_h": free, "swapon_show": swapon},
        "ambiente_falha": capturar_ambiente_host(
            inicio_rodada, erro_inicio_rodada
        ),
    }
    salvar_json(Path(pasta_rodada) / "diagnostico_falha.json", diagnostico)
    return diagnostico


def _iniciar_diagnostico_falha(pasta_rodada, rotulo, nome_guarda, criados):
    def capturar():
        try:
            capturar_diagnostico_falha(pasta_rodada, rotulo, nome_guarda, criados)
        except OSError as erro:
            print(f"  AVISO: falha ao salvar diagnostico_falha.json: {erro}", flush=True)

    thread = threading.Thread(target=capturar, name="diagnostico-falha", daemon=True)
    thread.start()
    return thread


def _comando_docker_da_falha(erro):
    if isinstance(erro, FalhaDocker):
        return True
    comando = getattr(erro, "cmd", None)
    if isinstance(comando, (list, tuple)) and comando:
        return comando[0] == "docker"
    return isinstance(erro, OSError) and getattr(erro, "filename", None) == "docker"


def _categoria_falha_erro(erro):
    if isinstance(erro, (FalhaDocker, FalhaInfraestruturaRodada)):
        return "falha_infraestrutura"
    if isinstance(erro, FalhaWorkloadRodada):
        return "falha_workload"
    if _comando_docker_da_falha(erro):
        return "falha_infraestrutura"
    return "falha_instrumentacao"


def _adicionar_categoria(categorias, categoria):
    if categoria not in categorias:
        categorias.append(categoria)


# Cada linha tem um indice em segundos e as metricas daquele intervalo.
RE_RELATORIO = re.compile(
    r"^\[\s*(\d+)s\s*\]\s+thds:\s*(\d+)\s+eps:\s*([0-9.]+)\s+lat \(ms,95%\):\s*([0-9.]+)",
    re.MULTILINE,
)


def extrair_resultados(saida):
    """Le os relatorios por indice, sem presumir se existe a linha [72s].

    A metrica da janela so existe quando TODOS os 60 indices estao presentes
    exatamente uma vez, com a quantidade esperada de threads.
    """
    def numero(padrao, conversor):
        encontrado = re.search(padrao, saida, re.MULTILINE)
        return conversor(encontrado.group(1)) if encontrado else None

    por_segundo = {}
    duplicados = set()
    for m in RE_RELATORIO.finditer(saida):
        segundo, threads, eps = int(m.group(1)), int(m.group(2)), float(m.group(3))
        if segundo in por_segundo:
            duplicados.add(segundo)
        por_segundo[segundo] = {"threads": threads, "eps": eps}

    janela = range(AQUECIMENTO + 1, FIM_JANELA + 1)
    ausentes = [t for t in janela if t not in por_segundo]
    repetidos = sorted(t for t in duplicados if t in janela)
    threads_erradas = [t for t in janela if t in por_segundo
                      and por_segundo[t]["threads"] != THREADS]
    valida = not (ausentes or repetidos or threads_erradas)
    eps_janela = ({t: por_segundo[t]["eps"] for t in janela}
                  if valida else {})
    media = sum(eps_janela.values()) / len(janela) if valida else None

    return {
        "eventos_por_segundo_diagnostico": numero(
            r"^\s*events per second:\s*([\d.]+)", float),
        "total_eventos": numero(r"total number of events:\s*(\d+)", int),
        "tempo_sysbench_s": numero(r"total time:\s*([\d.]+)s", float),
        "quantidade_relatorios": len(list(RE_RELATORIO.finditer(saida))),
        "t_inicio_vm_epoch": numero(r"^T_START\s+(\d+\.\d+)", float),
        "relatorios_janela": sum(t in por_segundo for t in janela),
        "eps_medio_janela": round(media, 3) if media is not None else None,
        "intervalos_ausentes": ",".join(map(str, ausentes)),
        "intervalos_duplicados": ",".join(map(str, repetidos)),
        "threads_incorretas": threads_erradas,
        "eps_por_segundo": eps_janela,
        "janela_valida": valida,
    }


NIVEIS_ACEITOS = (1, 2, 4, 8, 16, 32, 64, 128)


def validar_parametros_campanha(niveis, repeticoes, semente, categoria):
    if not niveis or any(
        isinstance(n, bool) or not isinstance(n, int) or n not in NIVEIS_ACEITOS
        for n in niveis
    ):
        raise ValueError(
            "--niveis deve conter valores únicos entre 1, 2, 4, 8, 16, 32, 64 e 128."
        )
    if len(set(niveis)) != len(niveis):
        raise ValueError("--niveis não pode repetir valores.")
    if isinstance(repeticoes, bool) or not isinstance(repeticoes, int) or not 1 <= repeticoes <= 30:
        raise ValueError("--repeticoes deve estar entre 1 e 30.")
    if DURACAO != 72 or AQUECIMENTO != 10 or FIM_JANELA != 70:
        raise ValueError("Sysbench deve manter duração 72 s, aquecimento 10 s e janela até 70 s.")
    if categoria == "oficial" and semente is None:
        raise ValueError("Modo oficial exige --semente.")
    if semente is not None and (
        isinstance(semente, bool) or not isinstance(semente, int)
        or not 0 <= semente < 2**64
    ):
        raise ValueError("--semente deve ser um inteiro entre 0 e 2^64-1.")


def gerar_cronograma(niveis, repeticoes, semente):
    gerador = random.Random(semente)
    blocos = []
    for bloco in range(1, repeticoes + 1):
        ordem = list(niveis)
        gerador.shuffle(ordem)
        blocos.append({"bloco": bloco, "ordem_niveis": ordem})
    return {
        "versao": 1,
        "semente": semente,
        "niveis": list(niveis),
        "repeticoes": repeticoes,
        "blocos": blocos,
    }


def mostrar_cronograma(semente, destino, niveis=(1, 2, 4), repeticoes=15):
    if isinstance(semente, bool) or not isinstance(semente, int) or not 0 <= semente < 2**64:
        raise ValueError("--semente deve ser um inteiro entre 0 e 2^64-1.")
    validar_parametros_campanha(list(niveis), repeticoes, semente, "piloto")
    cronograma = gerar_cronograma(list(niveis), repeticoes, semente)
    sha256 = salvar_json_com_sha256(destino, cronograma)
    print(json.dumps(cronograma, indent=2, ensure_ascii=False))
    print(f"Cronograma salvo em: {destino}")
    print(f"SHA-256: {sha256}")
    return cronograma


def esperar_ate(condicao, limite_s, descricao, intervalo_s=0.5):
    """Repete condicao() ate dar verdadeiro. Se passar de limite_s, para com erro."""
    fim = time.monotonic() + limite_s
    while True:
        if condicao():
            return
        if time.monotonic() >= fim:
            raise RuntimeError(f"Tempo esgotado ({limite_s} s) esperando {descricao}.")
        time.sleep(intervalo_s)


def script_do_container():
    """Texto que cada container de teste executa (numa unica linha de shell).

    1) cria /sync/ready/<id>  -> "cheguei na porta"
    2) flock -s /sync/lock    -> espera a porta abrir (sem gastar CPU)
    3) anota T_START          -> hora em que realmente comecou
    4) exec sysbench          -> o Sysbench passa a ser o proprio processo do container
    """
    sysbench = (f"exec sysbench cpu --threads={THREADS} --cpu-max-prime={LIMITE_PRIMOS} "
                f"--time={DURACAO} --events=0 --report-interval=1 run")
    return ("mkdir -p /sync/ready && : > /sync/ready/$CID && "
            "flock -s /sync/lock true && echo T_START $(date +%s.%N) && " + sysbench)


def listar_processos_kvm(pasta_proc=Path("/proc")):
    """Lista os processos que estao usando KVM agora (mesma ideia do quem_usa_kvm.sh).

    Le /proc/<pid>/fd e conta os descritores que apontam para /dev/kvm ou
    anon_inode:kvm*. So enxerga processos do proprio usuario, o que basta aqui,
    porque o Docker Desktop roda como o usuario. (pasta_proc existe so para teste.)
    """
    achados = []
    for pasta in Path(pasta_proc).iterdir():
        if not pasta.name.isdigit():
            continue
        try:
            descritores = list((pasta / "fd").iterdir())
        except OSError:                      # sem permissao ou processo ja encerrou
            continue
        usos_kvm = 0
        for descritor in descritores:
            try:
                alvo = os.readlink(descritor)
            except OSError:
                continue
            if alvo == "/dev/kvm" or alvo.startswith("anon_inode:kvm"):
                usos_kvm += 1
        if usos_kvm:
            try:
                comando = (pasta / "cmdline").read_bytes().replace(
                    b"\0", b" ").decode("utf-8", "replace").strip()
            except OSError:
                comando = ""
            achados.append({"pid": int(pasta.name), "fds_kvm": usos_kvm,
                            "comando": comando[:300]})
    return achados


def avaliar_backend(processos_kvm, ambiente):
    """Decide se o backend ligado e o declarado. Nao usa o docker: so a lista recebida.

    Devolve (ok, mensagem). Regras:
      L-QEMU : existe processo qemu-system usando KVM, com -smp 4 e -m 4084.
      L-DVMM : NAO existe QEMU usando KVM, e existe algum processo do
               Docker Desktop usando KVM (hoje: com.docker.sailor).
    """
    qemu = [p for p in processos_kvm if "qemu-system" in p["comando"]]
    docker_desktop = [p for p in processos_kvm if "docker-desktop" in p["comando"]]

    if ambiente == "L-QEMU":
        if not qemu:
            return False, ("Declarado L-QEMU, mas nenhum processo qemu-system "
                           "esta usando KVM. O backend ligado deve ser outro.")
        comando = qemu[0]["comando"]
        smp = re.search(r"-smp\s+(\d+)", comando)
        mem = re.search(r"(?:^|\s)-m\s+(\d+)", comando)
        if not smp or int(smp.group(1)) != VCPUS_ESPERADAS:
            return False, f"QEMU sem '-smp {VCPUS_ESPERADAS}' (achei: {smp.group(0) if smp else 'nada'})."
        if not mem or int(mem.group(1)) != MEMORIA_QEMU_MIB:
            return False, f"QEMU sem '-m {MEMORIA_QEMU_MIB}' (achei: {mem.group(0) if mem else 'nada'})."
        return True, (f"QEMU confirmado (pid {qemu[0]['pid']}, -smp {smp.group(1)}, "
                      f"-m {mem.group(1)}).")

    if ambiente == "L-DVMM":
        if qemu:
            return False, (f"Declarado L-DVMM, mas ha QEMU usando KVM (pid {qemu[0]['pid']}). "
                           "O backend ligado e o QEMU.")
        if not docker_desktop:
            return False, ("Declarado L-DVMM, mas nenhum processo do Docker Desktop "
                           "esta usando KVM (VM parada? Resource Saver ligado?).")
        return True, (f"Docker VMM confirmado (sem QEMU; pid {docker_desktop[0]['pid']} "
                      f"usando KVM com {docker_desktop[0]['fds_kvm']} descritores).")

    return False, f"Backend desconhecido: {ambiente!r}. Use um de {BACKENDS_VALIDOS}."


def conferir_ambiente(backend):
    """Impede um teste acidental em outro backend, contexto ou sem imagem local."""
    if backend not in BACKENDS_VALIDOS:
        raise RuntimeError(f"Backend {backend!r} inválido. Use um de {BACKENDS_VALIDOS}.")
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Esta versao so sabe conferir o backend no Linux.")

    contexto = executar_docker("context", "show").stdout.strip()
    if contexto != "desktop-linux":
        raise RuntimeError(f"Contexto atual: {contexto!r}; esperado: 'desktop-linux'")

    info = json.loads(executar_docker("info", "--format", "{{json .}}").stdout)
    if info.get("OperatingSystem") != "Docker Desktop":
        raise RuntimeError(f"Esperado 'Docker Desktop', mas o docker diz: "
                           f"{info.get('OperatingSystem')!r} (Docker Engine nativo?).")
    if info.get("NCPU") != VCPUS_ESPERADAS or info.get("OSType") != "linux":
        raise RuntimeError(f"Esperada uma VM Docker Linux com {VCPUS_ESPERADAS} CPUs.")

    processos_kvm = listar_processos_kvm()
    backend_ok, backend_mensagem = avaliar_backend(processos_kvm, backend)
    if not backend_ok:
        raise RuntimeError(backend_mensagem)

    imagem_id = executar_docker("image", "inspect", "--format", "{{.Id}}",
                                 IMAGEM).stdout.strip()

    # A barreira precisa de alguns programas dentro da imagem (principalmente o flock).
    faltando = executar_docker(
        "run", "--rm", "--network", "none", "--entrypoint", "sh", IMAGEM, "-c",
        "for b in " + " ".join(FERRAMENTAS_IMAGEM) +
        "; do command -v $b >/dev/null || echo FALTA:$b; done", limite=120).stdout.split()
    if faltando:
        raise RuntimeError("A imagem nao tem programas necessarios para a barreira: "
                           + ", ".join(item.replace("FALTA:", "") for item in faltando))

    print(f"Backend: {backend_mensagem}", flush=True)

    return {"contexto": contexto, "sistema_docker": info.get("OperatingSystem"),
            "kernel_vm": info.get("KernelVersion"), "cpus_vm": info["NCPU"],
            "memoria_vm_bytes": info.get("MemTotal"), "imagem_id": imagem_id,
            "ferramentas_na_imagem": "ok: " + " ".join(FERRAMENTAS_IMAGEM),
            "backend_declarado": backend, "backend_conferido": backend_mensagem,
            "processos_kvm": processos_kvm}


def conferir_backend_sem_criar_container(backend):
    """Conferência curta do backend para baselines, sem usar o pré-voo com docker run."""
    if backend not in BACKENDS_VALIDOS:
        raise RuntimeError(f"Backend {backend!r} inválido. Use um de {BACKENDS_VALIDOS}.")
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Esta versao so sabe conferir o backend no Linux.")
    try:
        contexto = executar_docker("context", "show", limite=15).stdout.strip()
        info = json.loads(executar_docker(
            "info", "--format", "{{json .}}", limite=15
        ).stdout)
    except (FalhaDocker, OSError, subprocess.TimeoutExpired) as erro:
        raise DockerNaoResponsivo(f"consulta do backend não respondeu: {erro}") from erro
    if contexto != "desktop-linux":
        raise RuntimeError(f"Contexto atual: {contexto!r}; esperado: 'desktop-linux'")
    if info.get("OperatingSystem") != "Docker Desktop":
        raise RuntimeError(
            f"Esperado 'Docker Desktop', mas o docker diz: "
            f"{info.get('OperatingSystem')!r} (Docker Engine nativo?)."
        )
    if info.get("NCPU") != VCPUS_ESPERADAS or info.get("OSType") != "linux":
        raise RuntimeError(f"Esperada uma VM Docker Linux com {VCPUS_ESPERADAS} CPUs.")
    processos_kvm = listar_processos_kvm()
    backend_ok, mensagem = avaliar_backend(processos_kvm, backend)
    if not backend_ok:
        raise RuntimeError(mensagem)
    return {
        "contexto": contexto,
        "sistema_docker": info.get("OperatingSystem"),
        "kernel_vm": info.get("KernelVersion"),
        "cpus_vm": info["NCPU"],
        "backend_declarado": backend,
        "backend_conferido": mensagem,
        "processos_kvm": processos_kvm,
    }


def salvar_logs_de_diagnostico(criados, pasta_rodada):
    """Se a barreira falhar, guarda o log de cada container para ver o que houve."""
    for indice, container_id in criados:
        logs = executar_docker("logs", container_id, verificar=False)
        (pasta_rodada / f"erro_barreira_{indice:03d}.log").write_text(
            logs.stdout + logs.stderr, encoding="utf-8")


def salvar_erro_parcial(pasta_rodada, motivo, criados):
    """Preserva diagnosticos antes de remover os containers da rodada."""
    (pasta_rodada / "estado_rodada.txt").write_text(
        f"{datetime.now(timezone.utc).isoformat()} | {motivo}\n", encoding="utf-8")
    falhas = []
    for indice, cid in criados:
        try:
            logs = executar_docker("logs", cid, verificar=False, limite=15)
            (pasta_rodada / f"parcial_{indice:03d}.log").write_text(
                logs.stdout + logs.stderr, encoding="utf-8")
            if logs.returncode != 0:
                falhas.append(f"docker logs {cid}: código {logs.returncode}: {logs.stderr.strip()}")
        except (OSError, subprocess.TimeoutExpired) as erro:
            falhas.append(f"docker logs {cid}: {type(erro).__name__}: {erro}")
    if falhas:
        with (pasta_rodada / "estado_rodada.txt").open("a", encoding="utf-8") as arquivo:
            arquivo.write("\n".join(falhas) + "\n")
    return falhas


def limpar_rodada(criados, nome_guarda, volume, rotulo, pasta_rodada):
    """Limpa SOMENTE recursos identificados pelo nome/rotulo desta rodada."""
    erros = []

    def remover(*args, opcional=False):
        try:
            p = executar_docker(*args, limite=45, verificar=False)
            if p.returncode != 0 and not opcional:
                erros.append(f"docker {' '.join(args)}: {p.stderr.strip()}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            erros.append(f"docker {' '.join(args)}: {exc}")

    # Remover trabalhadores PRIMEIRO evita libera-los acidentalmente da barreira.
    if criados:
        remover("rm", "-f", *(cid for _, cid in criados))

    # Se um docker run foi interrompido antes de devolver o ID, ele tera o rotulo.
    try:
        p = executar_docker("ps", "-a", "--format", "{{.ID}} {{.Names}}",
                            "--filter", f"label={rotulo}", limite=20,
                            verificar=False)
        if p.returncode == 0:
            desconhecidos = [linha.split()[0] for linha in p.stdout.splitlines()
                            if linha.split() and linha.split()[-1] != nome_guarda]
            if desconhecidos:
                remover("rm", "-f", *desconhecidos)
        else:
            erros.append("nao foi possivel listar containers por rotulo")
    except (OSError, subprocess.TimeoutExpired) as exc:
        erros.append(f"falha na consulta por rotulo: {exc}")

    remover("rm", "-f", nome_guarda, opcional=True)
    remover("volume", "rm", volume, opcional=True)  # Confere depois se restou.

    # Conferencia final obrigatoria para NAO ocultar recursos remanescentes.
    try:
        p = executar_docker("ps", "-aq", "--filter", f"label={rotulo}",
                            limite=20, verificar=False)
        if p.returncode != 0 or p.stdout.strip():
            erros.append("containers com rotulo ainda presentes ou consulta falhou")
        p = executar_docker("volume", "inspect", volume, limite=20, verificar=False)
        if p.returncode == 0:
            erros.append(f"volume {volume} ainda existe")
        # O CLI usa código não zero tanto para ausência quanto para falhas de consulta.
        elif p.stderr.strip() != f"Error response from daemon: get {volume}: no such volume":
            detalhe = p.stderr.strip() or f"código {p.returncode}"
            erros.append(f"não foi possível confirmar a ausência do volume {volume}: {detalhe}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        erros.append(f"nao foi possivel conferir limpeza: {exc}")
    if erros:
        (pasta_rodada / "limpeza_pendente.txt").write_text(
            "\n".join(erros) + "\n", encoding="utf-8")
        print("  AVISO: limpeza incompleta; confira limpeza_pendente.txt", flush=True)
    return not erros


def testar_rodada(n, repeticao, pasta, escritor, categoria="piloto", posicao=1):
    """Sincroniza N workers, valida janela 11..70, guarda logs e limpa."""
    verificar_saude_docker()
    bloco = repeticao
    id_rodada = f"bloco{bloco:02d}_pos{posicao:02d}_N{n}"
    pasta_rodada = pasta / id_rodada
    pasta_rodada.mkdir()
    uid = uuid4().hex[:8]
    rotulo = f"dvmm.rodada={uid}"
    volume = f"dvmm_basico_sync_{uid}"
    nome_guarda = f"dvmm_basico_guarda_{uid}"
    criados = []
    falhas = 0
    coletor = ColetorHost(pasta_rodada, id_rodada)
    coletor_iniciado = False
    carga_iniciada = False
    janela_completa = False
    erro_recuperacao = None
    interrupcao_recuperacao = False
    diagnostico_thread = None
    baseline_host = {
        "baseline_rodada": None,
        "recuperacao": None,
    }
    falhas_instrumentacao = []
    falhas_workload = []
    categorias_falha = []
    resultado_rodada = {
        "rodada": id_rodada,
        "categoria": categoria,
        "containers": n,
        "repeticao": repeticao,
        "bloco": bloco,
        "posicao_no_bloco": posicao,
        "status": "em_andamento",
        "valida": False,
        "dados_preservados": True,
        "falhas_instrumentacao": falhas_instrumentacao,
        "falhas_workload": falhas_workload,
        "categorias_falha": categorias_falha,
    }

    try:
        coletor.iniciar()
        coletor_iniciado = True
        baseline_host["baseline_rodada"] = capturar_janela(
            coletor, pasta_rodada, "baseline_rodada", DURACAO_BASELINE_RODADA_S
        )
        salvar_json(pasta_rodada / "baseline_host.json", baseline_host)
        suficiencia_baseline = baseline_host["baseline_rodada"]["suficiencia"]
        if suficiencia_baseline["estado"] is not True:
            falhas_instrumentacao.append({
                "etapa": "baseline_rodada",
                "estado": suficiencia_baseline["estado"],
                "motivos": suficiencia_baseline.get("motivos", []),
            })
            if categoria == "oficial":
                raise FalhaInstrumentacaoRodada(
                    "Baseline por rodada insuficiente; carga oficial não iniciada."
                )
        time.sleep(PRE_RODADA_S)
        coletor.registrar("inicio_criacao_recursos", detalhe=f"{rotulo} {nome_guarda} {volume}")
        executar_docker("volume", "create", "--label", rotulo, volume)
        # -F: flock nao cria processo supervisor separado.
        executar_docker("run", "-d", "--name", nome_guarda, "--label", rotulo,
                        "--network", "none", "-v", f"{volume}:/sync",
                        "--entrypoint", "flock", IMAGEM, "-F", "-x", "/sync/lock",
                        "sh", "-c", "touch /sync/locked; exec sleep 86400", limite=120)
        try:
            esperar_ate(lambda: executar_docker(
                "exec", nome_guarda, "test", "-e", "/sync/locked",
                verificar=False).returncode == 0,
                LIMITE_GUARDA_S, "o guarda trancar a porta")
        except RuntimeError as erro:
            if str(erro).startswith("Tempo esgotado"):
                raise FalhaInfraestruturaRodada(str(erro)) from erro
            raise

        for indice in range(1, n + 1):
            nome = f"dvmm_basico_{uuid4().hex[:12]}"
            cid = executar_docker("run", "-d", "--name", nome,
                                  "--label", rotulo, "--network", "none",
                                  "-e", f"CID=c{indice:03d}",
                                  "-v", f"{volume}:/sync", "--entrypoint", "sh",
                                  IMAGEM, "-c", script_do_container(),
                                  limite=120).stdout.strip()
            criados.append((indice, cid))
            print(f"  Container {indice}/{n} criado: {cid[:12]}", flush=True)

        def todos_na_porta():
            morreu = executar_docker("ps", "-a", "-q", "--filter", f"label={rotulo}",
                                     "--filter", "status=exited", verificar=False)
            if morreu.stdout.split():
                raise FalhaWorkloadRodada("Um container encerrou antes da liberacao")
            prontos = executar_docker("exec", nome_guarda, "sh", "-c",
                                      "ls /sync/ready 2>/dev/null | wc -l", verificar=False)
            return prontos.returncode == 0 and prontos.stdout.strip() == str(n)

        try:
            esperar_ate(todos_na_porta, LIMITE_PRONTOS_BASE_S + 2 * n,
                        f"os {n} containers chegarem na barreira")
        except RuntimeError as erro:
            if str(erro).startswith("Tempo esgotado"):
                raise FalhaWorkloadRodada(str(erro)) from erro
            raise
        coletor.registrar("barreira_prontos", detalhe=json.dumps({
            "n_prontos": n,
        }, ensure_ascii=False))
        print(f"  Todos os {n} na barreira. Soltando...", flush=True)
        carga_iniciada = True
        coletor.registrar("janela_carga_inicio")
        antes = (time.time_ns(), time.monotonic_ns())
        retorno_liberacao = None
        try:
            retorno_liberacao = executar_docker(
                "kill", nome_guarda, verificar=False
            )
        finally:
            depois = (time.time_ns(), time.monotonic_ns())
            coletor.registrar("inicio_liberacao_barreira", timestamp=antes)
            coletor.registrar("fim_comando_liberacao_barreira", timestamp=depois)
            coletor.registrar("barreira_liberada", timestamp=depois, detalhe=json.dumps({
                "codigo_saida": (
                    retorno_liberacao.returncode if retorno_liberacao is not None else None
                ),
                "duracao_ms": round((depois[1] - antes[1]) / 1e6, 3),
                "estado": (
                    "ok" if retorno_liberacao is not None
                    and retorno_liberacao.returncode == 0
                    else "falha" if retorno_liberacao is not None
                    else "sem_retorno"
                ),
            }, ensure_ascii=False))
        if retorno_liberacao.returncode != 0:
            raise FalhaDocker(
                retorno_liberacao.stderr.strip()
                or f"docker kill retornou código {retorno_liberacao.returncode}"
            )

        esperas = []
        for indice, cid in criados:
            espera = executar_docker("wait", cid, limite=DURACAO + 120,
                                     verificar=False)
            esperas.append((indice, cid, espera))
            codigo = None
            if espera.returncode == 0:
                try:
                    codigo = int(espera.stdout.strip())
                except ValueError:
                    pass
            evento = "worker_encerramento_observado" if codigo is not None else "worker_wait_falhou"
            coletor.registrar(evento, worker=indice, detalhe=f"codigo={codigo}")

        coletor.registrar("janela_carga_fim")
        inicios, parsed = [], []
        for indice, cid, espera in esperas:
            codigo = None
            if espera.returncode == 0:
                try:
                    codigo = int(espera.stdout.strip())
                except ValueError:
                    pass
            logs = executar_docker("logs", cid, verificar=False)
            (pasta_rodada / f"container_{indice:03d}.log").write_text(
                logs.stdout + logs.stderr, encoding="utf-8")
            dados = extrair_resultados(logs.stdout)
            ok_base = (codigo == 0 and logs.returncode == 0
                       and dados["eventos_por_segundo_diagnostico"] is not None
                       and dados["t_inicio_vm_epoch"] is not None)
            ok = ok_base and dados["janela_valida"]
            categoria_falha = None
            if dados["t_inicio_vm_epoch"] is not None:
                inicios.append(dados["t_inicio_vm_epoch"])
            if not ok:
                falhas += 1
                if espera.returncode != 0 or logs.returncode != 0:
                    categoria_falha = "falha_infraestrutura"
                    _adicionar_categoria(categorias_falha, categoria_falha)
                else:
                    categoria_falha = "falha_workload"
                    _adicionar_categoria(categorias_falha, categoria_falha)
                    falhas_workload.append({
                        "worker": indice,
                        "codigo_saida": codigo,
                        "janela_valida": dados["janela_valida"],
                        "relatorios_janela": dados["relatorios_janela"],
                    })
                (pasta_rodada / f"erro_{indice:03d}.txt").write_text(
                    f"codigo={codigo} | janela_valida={dados['janela_valida']} "
                    f"| ausentes={dados['intervalos_ausentes']} "
                    f"| duplicados={dados['intervalos_duplicados']} "
                    f"| threads_incorretas={dados['threads_incorretas']}\n"
                    f"docker wait: {espera.stderr}\ndocker logs: {logs.stderr}\n",
                    encoding="utf-8")
            escritor.writerow({
                "rodada": id_rodada, "containers_na_rodada": n,
                "repeticao": repeticao, "bloco": bloco,
                "posicao_no_bloco": posicao, "container": indice,
                "status": "ok_tecnico" if ok else "incompleto",
                "codigo_saida": codigo,
                "categoria_falha": categoria_falha,
                **{k: dados[k] for k in COLUNAS if k in dados},
            })
            parsed.append(dados if ok else None)
            print(f"  Container {indice}: {'OK' if ok else 'INCOMPLETO'}; "
                  f"janela={dados['relatorios_janela']}/60", flush=True)

        skew_ms = ((max(inicios) - min(inicios)) * 1000
                   if len(inicios) == n else None)
        # Nao agregar N-1 workers como se fossem N. Uma rodada = uma amostra.
        janela_completa = len(parsed) == n and all(p is not None for p in parsed)
        agg = []
        with (pasta_rodada / "throughput_janela.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["segundo", "eps_agregado", "containers_validos"])
            for t in range(AQUECIMENTO + 1, FIM_JANELA + 1):
                if janela_completa:
                    soma = sum(p["eps_por_segundo"][t] for p in parsed)
                    agg.append(soma)
                    w.writerow([t, round(soma, 3), n])
                else:
                    w.writerow([t, "", sum(p is not None for p in parsed)])
        eps_agregado = sum(agg) / len(agg) if agg else None
        resumo = {
            "rodada": id_rodada, "containers": n,
            "bloco": bloco, "posicao_no_bloco": posicao,
            "status": "ok_tecnico" if janela_completa else "incompleto",
            "janela": [AQUECIMENTO + 1, FIM_JANELA],
            "relatorios_esperados_por_container": FIM_JANELA - AQUECIMENTO,
            "eps_agregado_medio_diagnostico": (round(eps_agregado, 3)
                                                 if eps_agregado is not None else None),
            "soltura_antes_epoch_host": antes[0] / 1e9,
            "soltura_depois_epoch_host": depois[0] / 1e9,
            "docker_kill_ms": round((depois[1] - antes[1]) / 1e6, 1),
            "inicios_vm_epoch": inicios,
            "diferenca_primeiro_ultimo_inicio_ms": (
                round(skew_ms, 3) if skew_ms is not None else None),
            "observacao": "T_START antecede sysbench; intervalos por indice, nao por relogio global",
        }
        (pasta_rodada / "sincronizacao.json").write_text(
            json.dumps(resumo, indent=2) + "\n", encoding="utf-8")
        if skew_ms is not None:
            print(f"  Sincronizacao: {skew_ms:.2f} ms entre o primeiro e ultimo T_START")
        print("  Janela 11..70:", "COMPLETA" if janela_completa else "INCOMPLETA",
              f"| eps agregado (diagnostico) = {resumo['eps_agregado_medio_diagnostico']}")
    except FalhaInstrumentacaoRodada as erro:
        resultado_rodada["status"] = "falha_instrumentacao"
        resultado_rodada["motivo"] = str(erro)
        _adicionar_categoria(categorias_falha, "falha_instrumentacao")
    except KeyboardInterrupt as erro:
        _adicionar_categoria(categorias_falha, "falha_instrumentacao")
        falhas_instrumentacao.append({
            "etapa": "rodada",
            "estado": "interrompida",
            "motivo": "SIGTERM" if isinstance(erro, TerminoSolicitado) else "Ctrl+C",
        })
        motivo = "SIGTERM" if isinstance(erro, TerminoSolicitado) else "Ctrl+C"
        try:
            falhas_parciais = salvar_erro_parcial(
                pasta_rodada, f"interrompida ({motivo})", criados
            )
            if falhas_parciais:
                _adicionar_categoria(categorias_falha, "falha_infraestrutura")
        except Exception as exc:
            print(f"  AVISO: falha ao salvar diagnóstico da interrupção: {exc}", flush=True)
        raise
    except Exception as exc:
        resultado_rodada["status"] = "falha_execucao"
        resultado_rodada["erro_execucao"] = f"{type(exc).__name__}: {exc}"
        comando = getattr(exc, "cmd", None)
        if (
            isinstance(exc, subprocess.TimeoutExpired)
            and isinstance(comando, (list, tuple))
            and len(comando) > 1
            and comando[0] == "docker"
            and comando[1] == "wait"
        ):
            _adicionar_categoria(categorias_falha, "falha_infraestrutura")
            diagnostico_thread = _iniciar_diagnostico_falha(
                pasta_rodada, rotulo, nome_guarda, criados
            )
        elif isinstance(exc, FalhaInfraestruturaRodada) or _comando_docker_da_falha(exc):
            _adicionar_categoria(categorias_falha, "falha_infraestrutura")
        elif isinstance(exc, FalhaWorkloadRodada):
            _adicionar_categoria(categorias_falha, "falha_workload")
            falhas_workload.append({"erro": str(exc)})
        else:
            _adicionar_categoria(categorias_falha, "falha_instrumentacao")
            falhas_instrumentacao.append({
                "etapa": "rodada",
                "estado": "falha",
                "motivo": f"{type(exc).__name__}: {exc}",
            })
        falhas_parciais = salvar_erro_parcial(
            pasta_rodada, f"falha: {type(exc).__name__}: {exc}", criados
        )
        if falhas_parciais:
            _adicionar_categoria(categorias_falha, "falha_infraestrutura")
        raise
    finally:
        interrupcao_em_curso = isinstance(sys.exc_info()[1], KeyboardInterrupt)
        limpeza_ok = False
        codigo_coletor = None
        erro_limpeza = None
        erro_coletor = None
        try:
            try:
                limpeza_ok = limpar_rodada(criados, nome_guarda, volume, rotulo, pasta_rodada)
            except Exception as exc:
                erro_limpeza = exc
                _adicionar_categoria(categorias_falha, "falha_infraestrutura")
                if interrupcao_em_curso:
                    print(f"  AVISO: falha na limpeza Docker após interrupção: {exc}", flush=True)
            if not limpeza_ok:
                _adicionar_categoria(categorias_falha, "falha_infraestrutura")
                if diagnostico_thread is None:
                    try:
                        capturar_diagnostico_falha(
                            pasta_rodada, rotulo, nome_guarda, criados
                        )
                    except OSError as exc:
                        print(f"  AVISO: falha ao salvar diagnostico_falha.json: {exc}",
                              flush=True)
            if diagnostico_thread is not None:
                diagnostico_thread.join()
            if not interrupcao_em_curso and limpeza_ok and coletor_iniciado and carga_iniciada:
                try:
                    baseline_host["recuperacao"] = capturar_janela(
                        coletor, pasta_rodada, "recuperacao", DURACAO_RECUPERACAO_S
                    )
                except KeyboardInterrupt as exc:
                    erro_recuperacao = exc
                    interrupcao_recuperacao = True
                    interrupcao_em_curso = True
                    resultado_rodada["interrupcao"] = (
                        "SIGTERM" if isinstance(exc, TerminoSolicitado) else "Ctrl+C"
                    )
                    baseline_host["recuperacao"] = {
                        "estado": "interrompida",
                        "interrupcao": resultado_rodada["interrupcao"],
                    }
                    falhas_instrumentacao.append({
                        "etapa": "recuperacao",
                        "estado": "interrompida",
                        "motivo": resultado_rodada["interrupcao"],
                    })
                except Exception as exc:
                    erro_recuperacao = exc
            elif carga_iniciada:
                baseline_host["recuperacao"] = {
                    "estado": "nao_avaliavel",
                    "motivos": ["limpeza não confirmada ou sessão interrompida"],
                }
            else:
                baseline_host["recuperacao"] = {
                    "estado": "nao_avaliavel",
                    "motivos": ["carga não foi iniciada"],
                }
        finally:
            try:
                codigo_coletor = coletor.parar()
            except KeyboardInterrupt:
                if erro_limpeza:
                    print(f"  AVISO: falha na limpeza Docker antes da interrupção: {erro_limpeza}",
                          flush=True)
                raise
            except Exception as exc:
                erro_coletor = exc
                if interrupcao_em_curso:
                    print(f"  AVISO: falha ao parar o coletor após interrupção: {exc}", flush=True)
            if erro_limpeza:
                resultado_rodada["erro_limpeza"] = f"{type(erro_limpeza).__name__}: {erro_limpeza}"
            if erro_coletor or (coletor_iniciado and codigo_coletor != 0):
                falhas_instrumentacao.append({
                    "etapa": "coletor",
                    "estado": "falha",
                    "motivo": str(erro_coletor or f"código {codigo_coletor}"),
                })
            if codigo_coletor not in (None, 0):
                (pasta_rodada / "falha_coletor.txt").write_text(
                    f"Coletor encerrou com código {codigo_coletor}. Consulte estado_coletor.json.\n",
                    encoding="utf-8")
            try:
                baseline_host["suficiencia_amostral_host"] = avaliar_suficiencia(
                    pasta_rodada, "janela_carga_inicio", "janela_carga_fim"
                ) if coletor_iniciado else {
                    "estado": "nao_avaliavel",
                    "motivos": ["coletor não iniciado"],
                    "amostras": 0,
                }
                if (
                    carga_iniciada
                    and baseline_host["suficiencia_amostral_host"]["estado"] is not True
                ):
                    falhas_instrumentacao.append({
                        "etapa": "janela_carga_host",
                        "estado": baseline_host["suficiencia_amostral_host"]["estado"],
                        "motivos": baseline_host["suficiencia_amostral_host"].get("motivos", []),
                    })
                if not limpeza_ok:
                    resultado_rodada["limpeza_confirmada"] = False
                else:
                    resultado_rodada["limpeza_confirmada"] = True
                if erro_recuperacao is not None and not interrupcao_recuperacao:
                    baseline_host["recuperacao"] = {
                        "estado": "falha_instrumentacao",
                        "erro": f"{type(erro_recuperacao).__name__}: {erro_recuperacao}",
                    }
                    falhas_instrumentacao.append({
                        "etapa": "recuperacao",
                        "estado": "falha",
                        "erro": f"{type(erro_recuperacao).__name__}: {erro_recuperacao}",
                    })
                recuperacao = baseline_host["recuperacao"]
                if (
                    recuperacao is not None
                    and "suficiencia" in recuperacao
                    and recuperacao["suficiencia"]["estado"] is not True
                ):
                    suf_recuperacao = recuperacao["suficiencia"]
                    falhas_instrumentacao.append({
                        "etapa": "recuperacao",
                        "estado": suf_recuperacao["estado"],
                        "motivos": suf_recuperacao.get("motivos", []),
                    })
                salvar_json(pasta_rodada / "baseline_host.json", baseline_host)
                sincronizacao = pasta_rodada / "sincronizacao.json"
                if sincronizacao.exists():
                    dados_sincronizacao = json.loads(sincronizacao.read_text(encoding="utf-8"))
                    dados_sincronizacao["suficiencia_amostral_host"] = (
                        baseline_host["suficiencia_amostral_host"]
                    )
                    salvar_json(sincronizacao, dados_sincronizacao)
            except Exception as exc:
                if interrupcao_em_curso:
                    print(f"  AVISO: falha ao salvar qualidade do host após interrupção: {exc}",
                          flush=True)
                else:
                    raise
        resultado_rodada["falhas_instrumentacao"] = falhas_instrumentacao
        if falhas_instrumentacao:
            _adicionar_categoria(categorias_falha, "falha_instrumentacao")
        if falhas_workload:
            _adicionar_categoria(categorias_falha, "falha_workload")
        if "falha_infraestrutura" in categorias_falha:
            resultado_rodada["status"] = "falha_infraestrutura"
        elif "falha_instrumentacao" in categorias_falha:
            resultado_rodada["status"] = "falha_instrumentacao"
        elif "falha_workload" in categorias_falha:
            resultado_rodada["status"] = "falha_workload"
        elif resultado_rodada["status"] != "falha_execucao":
            resultado_rodada["status"] = "ok_tecnico" if janela_completa else "incompleta"
        resultado_rodada["valida"] = (
            not categorias_falha and janela_completa and limpeza_ok
            and codigo_coletor == 0
        )
        try:
            salvar_json(pasta_rodada / "resultado_rodada.json", resultado_rodada)
        except OSError as exc:
            if not interrupcao_em_curso:
                raise
            print(f"  AVISO: falha ao salvar resultado da rodada interrompida: {exc}", flush=True)
    if interrupcao_recuperacao:
        raise erro_recuperacao
    return {
        "falhas_clientes": falhas,
        "falhas_instrumentacao": len(falhas_instrumentacao),
        "categorias_falha": categorias_falha,
        "status": resultado_rodada["status"],
        "valida": resultado_rodada["valida"],
    }


def coletar_baselines(quantidade, estado_resource_saver, backend):
    """Coleta referências consecutivas sem executar carga ou criar containers."""
    global PASTA_SESSAO_ATUAL
    identidade = identidade_calibracao(REPO_RAIZ)
    erro_identidade = validar_identidade_calibracao(identidade)
    if erro_identidade:
        raise ValueError(
            f"--somente-baseline exige worktree limpa e identidade completa: "
            f"{erro_identidade}"
        )
    base = RAIZ / "dados" / "piloto" / "calibracao"
    pasta = base / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6]
    )
    pasta.mkdir(parents=True)
    PASTA_SESSAO_ATUAL = pasta
    coletados = []
    backend_info = None
    preflight_relatorio = None
    preflight_sha256 = None
    ambiente_pre_sessao = None
    id_coleta_k8 = None
    boot_id = None

    def salvar_resumo(status, erro=None):
        dados = {
            "status": status,
            "backend_declarado": backend,
            "backend_fonte": "flag",
            "backend_conferido": backend_info,
            "ambiente_pre_sessao": ambiente_pre_sessao,
            "preflight_ambiente": (
                None if preflight_relatorio is None else {
                    "arquivo": "preflight_ambiente.json",
                    "status": preflight_relatorio["status"],
                }
            ),
            "resource_saver": estado_resource_saver,
            "identidade_codigo": identidade,
            "id_coleta_k8": id_coleta_k8,
            "boot_id": boot_id,
            "preflight_sha256": preflight_sha256,
            "quantidade_solicitada": quantidade,
            "baselines_coletados": coletados,
        }
        if erro is not None:
            dados["erro"] = f"{type(erro).__name__}: {erro}"
        salvar_json(pasta / "resumo.json", dados)

    try:
        preflight_relatorio = avaliar_preflight_host(
            "oficial", estado_resource_saver
        )
    except (OSError, RuntimeError, ValueError) as erro:
        salvar_resumo("falha_preflight", erro)
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "falha_preflight",
            "categoria": "piloto",
            "etapa": "preflight",
            "erro": f"{type(erro).__name__}: {erro}",
        })
        print(f"ERRO: pré-voo oficial falhou: {erro}")
        return 1
    if (
        not isinstance(preflight_relatorio, dict)
        or preflight_relatorio.get("modo") != "oficial"
        or preflight_relatorio.get("status") not in ("PASS", "FAIL")
        or not isinstance(preflight_relatorio.get("ambiente"), dict)
        or not isinstance(preflight_relatorio.get("checks"), list)
        or not isinstance(preflight_relatorio.get("resource_saver"), dict)
        or preflight_relatorio["resource_saver"].get("estado") != "inativo"
    ):
        erro = ValueError("relatório de pré-voo oficial incompleto ou inválido")
        salvar_resumo("falha_preflight", erro)
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "falha_preflight",
            "categoria": "piloto",
            "etapa": "preflight",
            "erro": str(erro),
        })
        print(f"ERRO: {erro}")
        return 1

    salvar_json(pasta / "preflight_ambiente.json", preflight_relatorio)
    ambiente_pre_sessao = preflight_relatorio["ambiente"]
    if preflight_relatorio["status"] == "FAIL":
        salvar_resumo("bloqueado_preflight")
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "bloqueado_preflight",
            "categoria": "piloto",
            "etapa": "preflight",
            "preflight": "preflight_ambiente.json",
        })
        print("Pré-voo oficial FAIL; coleta de baselines cancelada.")
        return 1

    preflight_sha256 = hashlib.sha256(
        (pasta / "preflight_ambiente.json").read_bytes()
    ).hexdigest()
    boot_id = configuracao_host().get("boot_id")
    if not isinstance(boot_id, str) or not boot_id.strip():
        erro = ValueError("boot_id do host indisponível para rastrear o K=8")
        salvar_resumo("falha_preflight", erro)
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "falha_preflight",
            "categoria": "piloto",
            "etapa": "boot_id",
            "erro": str(erro),
        })
        print(f"ERRO: {erro}")
        return 1
    id_coleta_k8 = str(uuid4())

    for indice in range(1, quantidade + 1):
        try:
            verificar_saude_docker()
        except DockerNaoResponsivo as erro:
            salvar_resumo("docker_nao_responsivo", erro)
            salvar_json(pasta / "resultado_sessao.json", {
                "codigo": 1,
                "status": "docker_nao_responsivo",
                "categoria": "piloto",
                "categorias_falha": ["falha_infraestrutura"],
                "etapa": f"baseline_{indice:02d}",
                "erro": f"{type(erro).__name__}: {erro}",
            })
            print(f"ERRO: {erro}")
            return 1

        if ambiente_pre_sessao is None:
            ambiente_pre_sessao = capturar_ambiente_host()

        if backend_info is None:
            try:
                backend_info = conferir_backend_sem_criar_container(backend)
            except DockerNaoResponsivo as erro:
                salvar_resumo("docker_nao_responsivo", erro)
                salvar_json(pasta / "resultado_sessao.json", {
                    "codigo": 1,
                    "status": "docker_nao_responsivo",
                    "categoria": "piloto",
                    "categorias_falha": ["falha_infraestrutura"],
                    "etapa": "conferencia_backend",
                    "erro": f"{type(erro).__name__}: {erro}",
                })
                print(f"ERRO: {erro}")
                return 1
            except RuntimeError as erro:
                salvar_resumo("falha_preflight", erro)
                salvar_json(pasta / "resultado_sessao.json", {
                    "codigo": 1,
                    "status": "falha_preflight",
                    "categoria": "piloto",
                    "etapa": "conferencia_backend",
                    "erro": f"{type(erro).__name__}: {erro}",
                })
                print(f"ERRO: {erro}")
                return 1

        nome = f"baseline_{indice:02d}"
        pasta_bruta = pasta / f"brutos_{nome}"
        pasta_bruta.mkdir()
        coletor = ColetorHost(pasta_bruta, nome)
        processos = {}
        janela = None
        codigo_coletor = None
        try:
            coletor.iniciar()
            processos["inicio"] = capturar_processos()
            janela = capturar_janela(
                coletor, pasta_bruta, nome, DURACAO_BASELINE_SESSAO_S
            )
            processos["fim"] = capturar_processos()
        except KeyboardInterrupt as erro:
            salvar_resumo("interrompida", erro)
            raise
        except Exception as erro:
            salvar_resumo("falha_execucao", erro)
            raise
        finally:
            codigo_coletor = coletor.parar()

        host_csv = pasta_bruta / "host.csv"
        try:
            if not host_csv.is_file():
                raise FileNotFoundError(f"CSV do host ausente: {host_csv}")
            host_csv_sha256 = hashlib.sha256(host_csv.read_bytes()).hexdigest()
        except OSError as erro:
            salvar_resumo("falha_instrumentacao", erro)
            salvar_json(pasta / "resultado_sessao.json", {
                "codigo": 1,
                "status": "falha_instrumentacao",
                "categoria": "piloto",
                "etapa": f"baseline_{indice:02d}",
                "erro": f"{type(erro).__name__}: {erro}",
            })
            print(f"ERRO: {erro}")
            return 1

        baseline = {
            "indice": indice,
            "horario_utc": datetime.now(timezone.utc).isoformat(),
            "id_coleta_k8": id_coleta_k8,
            "boot_id": boot_id,
            "preflight_sha256": preflight_sha256,
            "host_csv_sha256": host_csv_sha256,
            "backend_declarado": backend,
            "backend_fonte": "flag",
            "backend": backend_info["backend_declarado"],
            "backend_conferido": backend_info["backend_conferido"],
            "resource_saver": estado_resource_saver,
            "duracao_nominal_s": DURACAO_BASELINE_SESSAO_S,
            "resumo": janela["resumo"],
            "suficiencia": janela["suficiencia"],
            "processos_top15": processos,
            "codigo_coletor": codigo_coletor,
            "identidade_codigo": identidade,
            "arquivos_brutos": str(pasta_bruta.relative_to(pasta)),
        }
        salvar_json(pasta / f"{nome}.json", baseline)
        coletados.append({
            "arquivo": f"{nome}.json",
            "suficiencia": janela["suficiencia"].get("estado"),
            "codigo_coletor": codigo_coletor,
        })
        salvar_resumo("coletando")

    insuficientes = [
        item for item in coletados
        if item["suficiencia"] is not True or item["codigo_coletor"] != 0
    ]
    status = "coletada_com_baselines_insuficientes" if insuficientes else "concluida"
    salvar_resumo(status)
    salvar_json(pasta / "resultado_sessao.json", {
        "codigo": int(bool(insuficientes)),
        "status": status,
        "categoria": "piloto",
        "baselines_coletados": len(coletados),
    })
    print(f"Baselines coletados em: {pasta}")
    return int(bool(insuficientes))


def _executar_main(
    categoria="piloto", estado_resource_saver="desconhecido",
    metadados_sessao=None, niveis=(1,), repeticoes=1, semente=None,
    somente_baseline=None, *, backend,
):
    """Roda todas as rodadas. Devolve o total de containers com falha."""
    if backend not in BACKENDS_VALIDOS:
        raise ValueError(f"--backend deve ser um de {BACKENDS_VALIDOS}.")
    if somente_baseline is not None:
        if categoria != "piloto":
            raise ValueError("--somente-baseline só pode ser usado na categoria piloto.")
        if isinstance(somente_baseline, bool) or somente_baseline < 1:
            raise ValueError("K de --somente-baseline deve ser positivo.")
        return coletar_baselines(somente_baseline, estado_resource_saver, backend)
    if __package__:
        from .baseline import (
            metadados_codigo_calibracao, validar_codigo_calibracao,
        )
    else:
        from baseline import metadados_codigo_calibracao, validar_codigo_calibracao

    metadados_sessao = validar_metadados_sessao(
        categoria, **(metadados_sessao or {})
    )
    validar_parametros_campanha(niveis, repeticoes, semente, categoria)
    if semente is None:
        semente = secrets.randbits(64)
    cronograma = gerar_cronograma(niveis, repeticoes, semente)

    raiz_dados = pasta_categoria(RAIZ, categoria, "testes_basicos")
    pasta = raiz_dados / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6])
    pasta.mkdir(parents=True)
    global PASTA_SESSAO_ATUAL
    PASTA_SESSAO_ATUAL = pasta
    if metadados_sessao["sessao_id"] is None:
        metadados_sessao["sessao_id"] = pasta.name
    cronograma_sha256 = salvar_json_com_sha256(
        pasta / "cronograma_sessao.json", cronograma
    )
    caminho_calibracao = Path("config") / f"limiares_{backend}.json"
    calibracao = carregar_calibracao_baseline(
        backend, REPO_RAIZ / caminho_calibracao
    )
    codigo = identidade_codigo(
        REPO_RAIZ,
        ("scripts/orchestrator.py", "scripts/host_monitor.py", "scripts/baseline.py"),
        arquivo_calibracao=caminho_calibracao,
    )
    parametros = {
        "versao_orquestrador": VERSAO,
        "backend_declarado": backend,
        "backend_fonte": "flag",
        "ambiente_declarado": backend,
        "categoria": categoria,
        "sessao": metadados_sessao,
        "resource_saver": {
            "estado": estado_resource_saver, "origem": "declaracao_operador",
        },
        "imagem": IMAGEM, "niveis": list(niveis), "repeticoes": repeticoes,
        "semente": semente,
        "cronograma_sessao": {
            "arquivo": "cronograma_sessao.json",
            "sha256": cronograma_sha256,
        },
        "duracao_s": DURACAO, "aquecimento_s": AQUECIMENTO,
        "janela_relatorios": [AQUECIMENTO + 1, FIM_JANELA],
        "threads": THREADS,
        "limite_primos": LIMITE_PRIMOS,
        "sincronizacao": "barreira com flock: guarda tranca, containers esperam, docker kill solta",
        "data_utc": datetime.now(timezone.utc).isoformat(),
        "uso": "APENAS_TESTE_FUNCIONAL_NAO_PUBLICAR_COMO_RESULTADO",
        "codigo": codigo,
        "calibracao_codigo": metadados_codigo_calibracao(
            calibracao, REPO_RAIZ
        ) if calibracao["estado"] == "calibrado" else {
            "commit_coleta": None,
            "commit_aprovacao": None,
            "orchestrator_diferente_da_calibracao": None,
        },
        "calibracao_baseline": {
            chave: valor for chave, valor in calibracao.items()
            if chave != "limiares"
        },
    }
    salvar_json(pasta / "configuracao_usada.json", parametros)
    salvar_json(pasta / "cronograma.json", cronograma)
    if categoria == "oficial" and not codigo["worktree_limpo"]:
        motivo = "Modo oficial recusado: existem alterações rastreadas ou arquivos não rastreados."
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "bloqueado_worktree_sujo",
            "categoria": categoria,
            "motivo": motivo,
            "worktree_status_porcelain": codigo["worktree_status_porcelain"],
        })
        print(motivo)
        return 1
    if categoria == "oficial" and calibracao["estado"] == "calibrado":
        erro_codigo_calibracao = validar_codigo_calibracao(
            calibracao["identidade_codigo_coleta"], REPO_RAIZ
        )
        if erro_codigo_calibracao:
            motivo = (
                "Modo oficial bloqueado: código de medição diverge da "
                f"calibração ({erro_codigo_calibracao})."
            )
            salvar_json(pasta / "resultado_sessao.json", {
                "codigo": 1,
                "status": "bloqueado_codigo_diferente_da_calibracao",
                "categoria": categoria,
                "motivo": motivo,
                "calibracao_codigo": parametros["calibracao_codigo"],
            })
            print(motivo)
            return 1
    if categoria == "oficial" and estado_resource_saver != "inativo":
        motivo = (
            "Modo oficial bloqueado: Resource Saver deve estar inativo; "
            f"estado declarado: {estado_resource_saver}."
        )
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "bloqueado_preflight",
            "categoria": categoria,
            "etapa": "resource_saver",
            "resource_saver": estado_resource_saver,
            "motivo": motivo,
        })
        print(motivo)
        return 1
    try:
        verificar_saude_docker()
    except DockerNaoResponsivo as erro:
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "docker_nao_responsivo",
            "categoria": categoria,
            "categorias_falha": ["falha_infraestrutura"],
            "etapa": "baseline_sessao",
            "erro": f"{type(erro).__name__}: {erro}",
        })
        print(f"ERRO: {erro}")
        return 1

    ambiente_pre_sessao = capturar_ambiente_host()
    parametros["ambiente_pre_sessao"] = ambiente_pre_sessao
    salvar_json(pasta / "configuracao_usada.json", parametros)
    if (
        categoria == "oficial"
        and ambiente_pre_sessao["hipervisor_concorrente_detectado"] is True
    ):
        motivo = (
            "Modo oficial bloqueado: há um processo de usuário do VirtualBox "
            "em execução no host."
        )
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "bloqueado_hipervisor_concorrente",
            "categoria": categoria,
            "etapa": "ambiente_pre_sessao",
            "motivo": motivo,
            "ambiente_pre_sessao": ambiente_pre_sessao,
        })
        print(motivo)
        return 1

    coletor_sessao = ColetorHost(pasta, "baseline_sessao")
    processos = {}
    try:
        coletor_sessao.iniciar()
        processos["inicio"] = capturar_processos()
        janela_baseline = capturar_janela(
            coletor_sessao, pasta, "baseline_sessao", DURACAO_BASELINE_SESSAO_S
        )
        processos["fim"] = capturar_processos()
    except KeyboardInterrupt as erro:
        registrar_interrupcao(pasta, erro)
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 143 if isinstance(erro, TerminoSolicitado) else 130,
            "status": "interrompida",
            "categoria": categoria,
            "etapa": "baseline_sessao",
        })
        raise
    except Exception as erro:
        (pasta / "erro_baseline.txt").write_text(
            f"{type(erro).__name__}: {erro}\n", encoding="utf-8"
        )
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "falha_instrumentacao",
            "categoria": categoria,
            "categorias_falha": ["falha_instrumentacao"],
            "etapa": "baseline_sessao",
            "erro": f"{type(erro).__name__}: {erro}",
        })
        raise
    finally:
        codigo_coletor_sessao = coletor_sessao.parar()
    if codigo_coletor_sessao != 0:
        erro = RuntimeError(
            f"Coletor do baseline de sessão encerrou com código {codigo_coletor_sessao}."
        )
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "falha_instrumentacao",
            "categoria": categoria,
            "categorias_falha": ["falha_instrumentacao"],
            "etapa": "baseline_sessao",
            "erro": str(erro),
        })
        raise erro

    suf_baseline = janela_baseline["suficiencia"]
    gate = avaliar_gate_sessao(
        janela_baseline["resumo"], suf_baseline, estado_resource_saver,
        calibracao,
    )
    baseline_sessao = {
        "duracao_nominal_s": DURACAO_BASELINE_SESSAO_S,
        "backend_declarado": backend,
        "backend_fonte": "flag",
        "ambiente_pre_sessao": ambiente_pre_sessao,
        "calibracao_baseline": {
            chave: valor for chave, valor in calibracao.items()
            if chave != "limiares"
        },
        "resource_saver": parametros["resource_saver"],
        "processos_top15": processos,
        "resumo": janela_baseline["resumo"],
        "suficiencia_amostral_host": suf_baseline,
        "gate": gate,
    }
    salvar_json(pasta / "baseline_sessao.json", baseline_sessao)
    parametros["gate_baseline_sessao"] = gate
    salvar_json(pasta / "configuracao_usada.json", parametros)
    if categoria == "oficial" and gate["estado"] != "aprovado":
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "bloqueado_por_gate_baseline",
            "categoria": categoria,
            "gate_baseline_sessao": gate,
        })
        print(f"Sessão oficial bloqueada pelo gate de baseline: {gate['estado']}.")
        return 1

    try:
        verificar_saude_docker()
        parametros["ambiente"] = conferir_ambiente(backend)
        parametros["monitoramento_host"] = configuracao_host()
    except KeyboardInterrupt as erro:
        registrar_interrupcao(pasta, erro)
        raise
    except DockerNaoResponsivo as erro:
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": "docker_nao_responsivo",
            "categoria": categoria,
            "categorias_falha": ["falha_infraestrutura"],
            "etapa": "preflight",
            "erro": f"{type(erro).__name__}: {erro}",
        })
        print(f"ERRO: {erro}")
        return 1
    except Exception as erro:
        (pasta / "erro_preflight.txt").write_text(str(erro), encoding="utf-8")
        categoria_falha = _categoria_falha_erro(erro)
        salvar_json(pasta / "resultado_sessao.json", {
            "codigo": 1,
            "status": categoria_falha,
            "categoria": categoria,
            "categorias_falha": [categoria_falha],
            "etapa": "preflight",
            "erro": f"{type(erro).__name__}: {erro}",
        })
        raise
    salvar_json(pasta / "configuracao_usada.json", parametros)

    total_falhas = 0
    total_falhas_instrumentacao = 0
    categorias_falha_sessao = []
    estatisticas = {}
    with (pasta / "resultados.csv").open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUNAS)
        escritor.writeheader()
        try:
            for bloco in cronograma["blocos"]:
                repeticao = bloco["bloco"]
                for posicao, n in enumerate(bloco["ordem_niveis"], 1):
                    celula = f"{backend}|sysbench|N={n}"
                    contagem = estatisticas.setdefault(celula, {
                        "tentadas": 0, "validas": 0, "invalidas": 0,
                        "falhas_instrumentacao": 0,
                    })
                    contagem["tentadas"] += 1
                    print(
                        f"Rodada bloco={repeticao}, posição={posicao}, N={n}",
                        flush=True,
                    )
                    try:
                        resultado_rodada = testar_rodada(
                            n, repeticao, pasta, escritor, categoria, posicao=posicao
                        )
                    except DockerNaoResponsivo as erro:
                        contagem["invalidas"] += 1
                        salvar_json(pasta / "resultado_sessao.json", {
                            "codigo": 1,
                            "status": "docker_nao_responsivo",
                            "categoria": categoria,
                            "categorias_falha": ["falha_infraestrutura"],
                            "etapa": f"rodada_{repeticao:02d}_pos{posicao:02d}_N{n}",
                            "erro": f"{type(erro).__name__}: {erro}",
                            "por_celula": estatisticas,
                        })
                        print(f"ERRO: {erro}")
                        return 1
                    except KeyboardInterrupt:
                        contagem["invalidas"] += 1
                        contagem["falhas_instrumentacao"] += 1
                        total_falhas_instrumentacao += 1
                        raise
                    except Exception:
                        contagem["invalidas"] += 1
                        raise
                    contagem["validas"] += int(resultado_rodada["valida"])
                    contagem["invalidas"] += int(not resultado_rodada["valida"])
                    contagem["falhas_instrumentacao"] += (
                        resultado_rodada["falhas_instrumentacao"]
                    )
                    total_falhas += resultado_rodada["falhas_clientes"]
                    total_falhas_instrumentacao += (
                        resultado_rodada["falhas_instrumentacao"]
                    )
                    for categoria_falha in resultado_rodada["categorias_falha"]:
                        _adicionar_categoria(categorias_falha_sessao, categoria_falha)
                    f.flush()
        except KeyboardInterrupt as erro:
            registrar_interrupcao(pasta, erro)
            salvar_json(pasta / "resultado_sessao.json", {
                "codigo": 143 if isinstance(erro, TerminoSolicitado) else 130,
                "status": "interrompida",
                "categoria": categoria,
                "falhas_instrumentacao": total_falhas_instrumentacao,
                "por_celula": estatisticas,
            })
            raise
        except Exception as erro:
            categoria_falha = _categoria_falha_erro(erro)
            salvar_json(pasta / "resultado_sessao.json", {
                "codigo": 1,
                "status": categoria_falha,
                "categoria": categoria,
                "categorias_falha": [categoria_falha],
                "erro": f"{type(erro).__name__}: {erro}",
                "por_celula": estatisticas,
            })
            raise
    print(f"\nTeste funcional encerrado. Arquivos em: {pasta}")
    if total_falhas or total_falhas_instrumentacao:
        print(f"ATENCAO: {total_falhas} container(s) com FALHA; "
              f"{total_falhas_instrumentacao} falha(s) de instrumentação. "
              "Veja a coluna 'status' do resultados.csv e os arquivos erro_*.txt.")
    print("ATENCAO: dados diagnósticos, fora do artigo.")
    codigo_saida = int(bool(
        total_falhas or total_falhas_instrumentacao or categorias_falha_sessao
    ))
    salvar_json(pasta / "resultado_sessao.json", {
        "codigo": codigo_saida,
        "status": "concluida_com_falhas" if codigo_saida else "concluida",
        "categoria": categoria,
        "categorias_falha": categorias_falha_sessao,
        "rodadas_tentadas": sum(c["tentadas"] for c in estatisticas.values()),
        "rodadas_validas": sum(c["validas"] for c in estatisticas.values()),
        "rodadas_invalidas": sum(c["invalidas"] for c in estatisticas.values()),
        "falhas_instrumentacao": total_falhas_instrumentacao,
        "por_celula": estatisticas,
    })
    return codigo_saida


def gerar_sha256sums(pasta):
    pasta = Path(pasta)
    manifesto = pasta / "SHA256SUMS"
    linhas = []
    for caminho in sorted(p for p in pasta.rglob("*") if p.is_file() and p != manifesto):
        digest = hashlib.sha256()
        with caminho.open("rb") as arquivo:
            for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
                digest.update(bloco)
        linhas.append(f"{digest.hexdigest()}  {caminho.relative_to(pasta).as_posix()}")
    manifesto.write_text("\n".join(linhas) + "\n", encoding="ascii")
    return manifesto


def main(
    categoria="piloto", estado_resource_saver="desconhecido",
    metadados_sessao=None, niveis=(1,), repeticoes=1, semente=None,
    somente_baseline=None, *, backend,
):
    """Executa a sessão e grava hashes de todos os artefatos ao sair."""
    global PASTA_SESSAO_ATUAL
    PASTA_SESSAO_ATUAL = None
    try:
        return _executar_main(
            categoria, estado_resource_saver, metadados_sessao, niveis,
            repeticoes, semente, somente_baseline, backend=backend,
        )
    finally:
        if PASTA_SESSAO_ATUAL is not None:
            erro_em_curso = sys.exc_info()[0] is not None
            try:
                gerar_sha256sums(PASTA_SESSAO_ATUAL)
            except OSError as erro:
                print(f"ERRO: não foi possível gravar SHA256SUMS: {erro}", flush=True)
                if not erro_em_curso:
                    raise


class TerminoSolicitado(KeyboardInterrupt):
    """Permite ao SIGTERM seguir o mesmo caminho de limpeza do Ctrl+C."""


def registrar_interrupcao(pasta, erro):
    motivo = "SIGTERM" if isinstance(erro, TerminoSolicitado) else "Ctrl+C"
    try:
        (pasta / "SESSAO_INTERROMPIDA.txt").write_text(
            f"{motivo} em {datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8")
    except OSError as exc:
        print(f"  AVISO: falha ao registrar interrupção da sessão: {exc}", flush=True)


def registrar_sinal_recebido(pasta, numero):
    if pasta is None:
        return
    pasta = Path(pasta)
    eventos = pasta / "eventos_host.csv"
    if not eventos.exists():
        try:
            with eventos.open("x", newline="", encoding="utf-8") as arquivo:
                csv.writer(arquivo).writerow(CAMPOS_EVENTO)
        except FileExistsError:
            pass
    registrar_evento(
        pasta, "sessao", "sinal_recebido",
        detalhe=signal.Signals(numero).name,
    )


def principal(argv=None):
    """Chama main() e traduz o resultado em codigo de saida (0 = tudo ok, 1 = problema)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=BACKENDS_VALIDOS)
    parser.add_argument("--categoria", choices=("piloto", "oficial"), default="piloto")
    parser.add_argument(
        "--resource-saver",
        choices=("ativo", "inativo", "desconhecido"),
        default="desconhecido",
        help="estado declarado pelo operador no início da sessão",
    )
    parser.add_argument("--sessao-id")
    parser.add_argument("--sequencia", help="ordem de sessões A/B definida para a campanha")
    parser.add_argument("--posicao-sessao", type=int)
    parser.add_argument("--origem-sorteio", help="método/registro da origem da sequência")
    parser.add_argument("--niveis", type=int, nargs="+")
    parser.add_argument("--repeticoes", type=int)
    parser.add_argument("--semente", type=int)
    parser.add_argument(
        "--mostrar-cronograma",
        action="store_true",
        help=(
            "imprime e salva os blocos aleatorizados de --niveis e --repeticoes "
            "(padrão: 15 blocos de N=1,2,4) sem executar a sessão"
        ),
    )
    parser.add_argument("--arquivo-cronograma", type=Path)
    parser.add_argument(
        "--somente-baseline",
        type=int,
        metavar="K",
        help="coleta K baselines consecutivos de 60 s sem executar carga",
    )
    args = parser.parse_args(argv or [])
    if args.mostrar_cronograma:
        if args.semente is None:
            parser.error("--mostrar-cronograma exige --semente")
        niveis = args.niveis if args.niveis is not None else [1, 2, 4]
        repeticoes = args.repeticoes if args.repeticoes is not None else 15
        destino = args.arquivo_cronograma or Path(
            f"cronograma_{repeticoes}blocos_{args.semente}.json"
        )
        try:
            mostrar_cronograma(args.semente, destino, niveis, repeticoes)
        except (OSError, ValueError) as erro:
            parser.error(str(erro))
        return 0
    if args.niveis is None:
        args.niveis = [1]
    if args.repeticoes is None:
        args.repeticoes = 1
    if args.backend is None:
        parser.error("--backend é obrigatório para sessões e --somente-baseline")
    if args.arquivo_cronograma is not None:
        parser.error("--arquivo-cronograma só pode ser usado com --mostrar-cronograma")
    if args.somente_baseline is not None and args.categoria != "piloto":
        parser.error("--somente-baseline só pode ser usado na categoria piloto")
    if args.somente_baseline is not None and args.somente_baseline < 1:
        parser.error("K de --somente-baseline deve ser positivo")

    def interromper(numero, _):
        try:
            registrar_sinal_recebido(PASTA_SESSAO_ATUAL, numero)
        except Exception as erro:
            print(f"AVISO: falha ao registrar sinal recebido: {erro}", flush=True)
        raise TerminoSolicitado() if numero == signal.SIGTERM else KeyboardInterrupt()

    sinais = (signal.SIGTERM, signal.SIGINT)
    anteriores = {s: signal.signal(s, interromper) for s in sinais}
    try:
        falhas_totais = main(
            args.categoria,
            args.resource_saver,
            {
                "sessao_id": args.sessao_id,
                "sequencia": args.sequencia,
                "posicao_sessao": args.posicao_sessao,
                "origem_sorteio": args.origem_sorteio,
            },
            args.niveis,
            args.repeticoes,
            args.semente,
            args.somente_baseline,
            backend=args.backend,
        )
    except KeyboardInterrupt as erro:
        term = isinstance(erro, TerminoSolicitado)
        print(f"\nINTERROMPIDO: {'SIGTERM' if term else 'Ctrl+C'}. Confira containers e volumes.")
        return 143 if term else 130
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as erro:
        print(f"ERRO: {erro}")
        return 1
    finally:
        for s, anterior in anteriores.items():
            signal.signal(s, anterior)
    return 1 if falhas_totais else 0


if __name__ == "__main__":
    raise SystemExit(principal(sys.argv[1:]))
