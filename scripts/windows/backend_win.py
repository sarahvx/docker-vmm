"""Evidências do backend do Docker Desktop no Windows e conferência (kit de pilotos).

Nada aqui troca o backend: a troca é manual (Settings > General > Virtual
Machine Manager > Apply & restart). Este módulo só LÊ e decide se as
evidências batem com o backend declarado.

Regras de classificação [HIPÓTESE até o CP1 registrar os valores reais]:
- W-WSL2: distribuição `docker-desktop` em Running e KernelVersion com
  "microsoft" (kernel do WSL 2).
- W-DVMM: `docker-desktop` fora de Running e KernelVersion sem "microsoft".
- Qualquer outra combinação: inconclusivo.
O CP1 registra `docker info`, `wsl -l -v` e os processos nos dois backends; se
os valores reais contrariarem a regra, ela é corrigida antes dos pilotos.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

BACKENDS_WIN = ("W-DVMM", "W-WSL2")
VERSAO_MINIMA = (4, 101, 0)  # W1: Docker VMM "generally available" a partir da 4.101.0
VCPUS_ESPERADAS = 4          # W2
RE_VERSAO_DD = re.compile(r"Docker Desktop\s+(\d+)\.(\d+)\.(\d+)")
RE_PROCESSOS = re.compile(r"vmmem|vmwp|docker|wsl|krun|qemu|hyperv|vmcompute", re.IGNORECASE)


def decodificar(saida):
    """wsl.exe costuma escrever em UTF-16 LE; o resto, em UTF-8."""
    if not saida:
        return ""
    if b"\x00" in saida:
        return saida.decode("utf-16-le", errors="replace").lstrip("\ufeff")
    return saida.decode("utf-8", errors="replace")


def rodar(comando, limite=30):
    """Executa sem shell e devolve (código, stdout, stderr) como texto."""
    try:
        r = subprocess.run(comando, capture_output=True, timeout=limite,
                           env={**os.environ, "WSL_UTF8": "1"})
    except (OSError, subprocess.TimeoutExpired) as erro:
        return None, "", f"{type(erro).__name__}: {erro}"
    return r.returncode, decodificar(r.stdout), decodificar(r.stderr)


def parsear_wsl_lista(texto):
    """Lê `wsl -l -v`: [{nome, estado, versao, padrao}]. Ignora o cabeçalho localizado."""
    distros = []
    for linha in texto.replace("\r", "").splitlines()[1:]:
        padrao = linha.lstrip().startswith("*")
        partes = linha.replace("*", " ").split()
        if len(partes) >= 3 and partes[-1].isdigit():
            distros.append({"nome": " ".join(partes[:-2]), "estado": partes[-2],
                            "versao": int(partes[-1]), "padrao": padrao})
    return distros


def versao_docker_desktop(nome_plataforma):
    encontrado = RE_VERSAO_DD.search(nome_plataforma or "")
    return tuple(int(x) for x in encontrado.groups()) if encontrado else None


def listar_processos_relevantes():
    """Nome, PID e executável dos processos ligados a VM/Docker (psutil)."""
    import psutil

    encontrados = []
    for p in psutil.process_iter(["pid", "name", "exe"]):
        nome = p.info.get("name") or ""
        if RE_PROCESSOS.search(nome):
            encontrados.append({"pid": p.info["pid"], "nome": nome, "exe": p.info.get("exe")})
    return sorted(encontrados, key=lambda d: (d["nome"].lower(), d["pid"]))


def _json_ou_none(texto):
    try:
        return json.loads(texto)
    except (TypeError, ValueError):
        return None


def coletar_evidencias(executor=rodar, processos=listar_processos_relevantes):
    """Junta as evidências da seção 4.2 do desenho. Não falha: registra erros."""
    evid = {"comandos": {}}

    def cmd(chave, comando, limite=30):
        codigo, saida, erro = executor(comando, limite)
        evid["comandos"][chave] = {"comando": comando, "codigo": codigo,
                                   "stdout": saida, "stderr": erro}
        return saida if codigo == 0 else None

    evid["contexto"] = (cmd("context", ["docker", "context", "show"]) or "").strip() or None
    evid["docker_info"] = _json_ou_none(cmd("info", ["docker", "info", "--format", "{{json .}}"]))
    evid["docker_version"] = _json_ou_none(
        cmd("version", ["docker", "version", "--format", "{{json .}}"]))
    cmd("desktop_version", ["docker", "desktop", "version"])
    evid["wsl"] = parsear_wsl_lista(cmd("wsl", ["wsl.exe", "-l", "-v"]) or "")
    try:
        evid["processos"] = processos()
    except Exception as erro:  # registro, não decisão
        evid["processos"] = {"erro": f"{type(erro).__name__}: {erro}"}
    plataforma = ((evid["docker_version"] or {}).get("Server") or {}).get("Platform") or {}
    evid["docker_desktop_plataforma"] = plataforma.get("Name")
    versao = versao_docker_desktop(plataforma.get("Name"))
    evid["docker_desktop_versao"] = ".".join(map(str, versao)) if versao else None
    evid["engine_versao"] = ((evid["docker_version"] or {}).get("Server") or {}).get("Version")
    return evid


def _estado_distro(evid, nome):
    for d in evid.get("wsl") or []:
        if d["nome"].lower() == nome.lower():
            return d["estado"]
    return None


def inferir_backend(evid):
    info = evid.get("docker_info") or {}
    kernel = (info.get("KernelVersion") or "").lower()
    if not kernel:
        return None
    dd_rodando = (_estado_distro(evid, "docker-desktop") or "").lower() == "running"
    kernel_wsl = "microsoft" in kernel
    if dd_rodando and kernel_wsl:
        return "W-WSL2"
    if not dd_rodando and not kernel_wsl:
        return "W-DVMM"
    return None


def conferir_backend(declarado, evid, *, versao_minima=VERSAO_MINIMA,
                     vcpus=VCPUS_ESPERADAS, aceitar_inconclusivo=False):
    """Devolve {ok, motivos, avisos, backend_inferido, ...}. Não lança exceção."""
    if declarado not in BACKENDS_WIN:
        raise ValueError(f"backend {declarado!r} inválido; use {BACKENDS_WIN}")
    motivos, avisos = [], []
    info = evid.get("docker_info")
    if not info:
        motivos.append("docker info não respondeu")
        info = {}
    if info and info.get("OperatingSystem") != "Docker Desktop":
        motivos.append(f"OperatingSystem={info.get('OperatingSystem')!r}, esperado 'Docker Desktop'")
    if info and info.get("OSType") != "linux":
        motivos.append(f"OSType={info.get('OSType')!r}, esperado 'linux'")
    if info and info.get("NCPU") != vcpus:
        motivos.append(f"NCPU={info.get('NCPU')!r}, esperado {vcpus} (W2)")
    versao = versao_docker_desktop(evid.get("docker_desktop_plataforma"))
    if versao is None:
        motivos.append("versão do Docker Desktop não identificada em `docker version`")
    elif versao < versao_minima:
        motivos.append(f"Docker Desktop {'.'.join(map(str, versao))} < "
                       f"{'.'.join(map(str, versao_minima))} (W1)")
    if (_estado_distro(evid, "Ubuntu") or "").lower() == "running":
        motivos.append("distribuição Ubuntu em Running (W11 exige parada)")
    inferido = inferir_backend(evid)
    if inferido is None:
        texto = "backend inconclusivo pelas evidências (regra [HIPÓTESE] até o CP1)"
        (avisos if aceitar_inconclusivo else motivos).append(texto)
    elif inferido != declarado:
        motivos.append(f"backend declarado {declarado}, evidências indicam {inferido}")
    return {"ok": not motivos, "motivos": motivos, "avisos": avisos,
            "backend_declarado": declarado, "backend_inferido": inferido,
            "docker_desktop_versao": ".".join(map(str, versao)) if versao else None,
            "engine_versao": evid.get("engine_versao"),
            "kernel_vm": info.get("KernelVersion"), "ncpu_vm": info.get("NCPU"),
            "memoria_vm_bytes": info.get("MemTotal"), "contexto": evid.get("contexto")}


def copiar_settings_store(destino, appdata=None):
    """Copia %APPDATA%\\Docker\\settings-store.json e devolve o SHA-256 (ou None)."""
    base = appdata if appdata is not None else os.environ.get("APPDATA")
    if not base:
        return None
    origem = Path(base) / "Docker" / "settings-store.json"
    if not origem.is_file():
        return None
    shutil.copyfile(origem, destino)
    return hashlib.sha256(Path(destino).read_bytes()).hexdigest()
