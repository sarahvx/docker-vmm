"""Conferências de instrumento do host Windows (CP2c), só leitura.

NÃO É COLETA OFICIAL. Duas conferências na mesma medição de 5 min, 1 Hz:

(a) Relógio da VM × relógio monotônico do host. Um container mínimo
    (`dockervmm-benchmark:1.0`, `--network none`, `--memory 32m`, `--pull never`)
    imprime a cada ~1 s uma linha `T <date +%s.%N> <uptime>`: o relógio de parede
    da VM (CLOCK_REALTIME) e o /proc/uptime (CLOCK_BOOTTIME, resolução de 10 ms).
    O host carimba cada linha com time.monotonic_ns() assim que a lê do pipe.
    Por mínimos quadrados, desvio = (inclinação − 1) × 10⁶ ppm, resíduos (jitter
    do método) e saltos. Controle: relógio de parede do host × monotônico.
(b) RAM disponível do Windows: psutil.virtual_memory().available (no psutil
    7.x vem de GetPerformanceInfo.PhysicalAvailable) × GlobalMemoryStatusEx
    (ullAvailPhys) e × PDH `\\Memory\\Available Bytes` (nome em inglês), lidos
    em sequência no mesmo tique. GetPerformanceInfo também é lido direto, como
    conferência de identidade com o psutil.

Saída (fora do repositório): amostras.jsonl, resumo.json, SHA256SUMS.
Critérios de aceite: CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md (definidos antes
dos dados); `avaliar` aplica os mesmos limiares.

Uso (PowerShell, na raiz do clone):
  .\\.venv\\Scripts\\python -B -m scripts.windows.conferencia_instrumento_win --rotulo W-WSL2_repouso
"""
import argparse
import hashlib
import json
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DESTINO_PADRAO = Path.home() / "evidencias_windows" / "conferencia_instrumento"
IMAGEM = "dockervmm-benchmark:1.0"
SCRIPT_VM = 'while :; do read up resto < /proc/uptime; echo "T $(date +%s.%N) $up"; sleep 1; done'
MIB = 1024 * 1024

# Limiares do CP2c [PROPOSTA], fixados antes dos dados (ver o checkpoint).
LIMITES = {
    "amostras_minimas": 290,          # de ~300 em 5 min
    "jitter_p99_max_ms": 25.0,        # qualidade do método (pipe do docker)
    "desvio_max_ppm": 100.0,          # |VM × host| (100 ppm = 6 ms em 60 s)
    "salto_max_ms": 50.0,             # degrau entre leituras seguidas
    "diferenca_desvio_carga_max_ppm": 50.0,   # 4 containers × repouso, mesmo backend
    "ram_mediana_max_mib": 16.0,
    "ram_p95_max_mib": 64.0,
}


def validar_destino(destino):
    destino = Path(destino).resolve()
    if destino == RAIZ or RAIZ in destino.parents:
        raise ValueError(f"Destino dentro do repositório: {destino}. Use uma pasta fora dele.")
    return destino


# ---------------------------------------------------------------- fontes de memória (Windows)

def _ctypes():
    import ctypes
    from ctypes import wintypes
    return ctypes, wintypes


def ler_globalmemorystatusex():
    ctypes, wintypes = _ctypes()

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        raise ctypes.WinError()
    return {"disponivel_bytes": m.ullAvailPhys, "total_bytes": m.ullTotalPhys}


def ler_getperformanceinfo():
    ctypes, wintypes = _ctypes()
    T = ctypes.c_size_t

    class PERFORMANCE_INFORMATION(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", T), ("CommitLimit", T),
                    ("CommitPeak", T), ("PhysicalTotal", T), ("PhysicalAvailable", T),
                    ("SystemCache", T), ("KernelTotal", T), ("KernelPaged", T),
                    ("KernelNonpaged", T), ("PageSize", T), ("HandleCount", wintypes.DWORD),
                    ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD)]

    p = PERFORMANCE_INFORMATION()
    p.cb = ctypes.sizeof(p)
    if not ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(p), p.cb):
        raise ctypes.WinError()
    return {"disponivel_bytes": p.PhysicalAvailable * p.PageSize,
            "total_bytes": p.PhysicalTotal * p.PageSize}


def ler_psutil():
    import psutil
    m = psutil.virtual_memory()
    return {"disponivel_bytes": int(m.available), "total_bytes": int(m.total)}


def leitor_pdh():
    from scripts.windows.diagnostico_cpu_win import Pdh
    caminho = r"\Memory\Available Bytes"
    pdh = Pdh((caminho,))
    if caminho in pdh.ausentes:
        raise OSError(f"PDH sem {caminho}: {pdh.ausentes[caminho]}")

    def ler():
        valores = pdh()[caminho]
        if "erro" in valores:
            raise OSError(f"PDH: {valores['erro']}")
        return {"disponivel_bytes": next(iter(valores.values()))}
    return ler, pdh


def fontes_memoria_windows():
    ler_pdh, pdh = leitor_pdh()
    return {"psutil": ler_psutil, "globalmemorystatusex": ler_globalmemorystatusex,
            "pdh_available_bytes": ler_pdh, "getperformanceinfo": ler_getperformanceinfo}, pdh


def ler_memoria(fontes):
    saida = {}
    for nome, ler in fontes.items():
        try:
            saida[nome] = ler()
        except Exception as erro:  # registro, não decisão
            saida[nome] = {"erro": f"{type(erro).__name__}: {erro}"}
    return saida


# ---------------------------------------------------------------- relógio da VM

def parsear_linha(linha):
    """'T 1767100000.123456789 12345.67' → (realtime_s, uptime_s) ou None."""
    partes = linha.split()
    if len(partes) != 3 or partes[0] != "T":
        return None
    try:
        return float(partes[1]), float(partes[2])
    except ValueError:
        return None


def linhas_do_container(nome, *, executar=subprocess.Popen):
    """Gera (host_mono_ns, host_epoch_ns, linha) carimbando cada linha ao chegar."""
    processo = executar(
        ["docker", "run", "--rm", "--pull", "never", "--name", nome, "--label", "cp2c=1",
         "--network", "none", "--memory", "32m", "--entrypoint", "sh", IMAGEM, "-c", SCRIPT_VM],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)

    def gerar():
        try:
            for linha in processo.stdout:
                yield time.monotonic_ns(), time.time_ns(), linha.strip()
        finally:
            subprocess.run(["docker", "kill", nome], capture_output=True, timeout=60)
            try:
                processo.wait(timeout=30)
            finally:
                for canal in (processo.stdout, processo.stderr):
                    if canal:
                        canal.close()
    return gerar()


def coletar(linhas, fontes_memoria, duracao_s, ao_amostrar=None):
    """Consome linhas carimbadas até `duracao_s` de host; lê a memória em cada uma."""
    amostras, inicio = [], None
    for mono, epoch, linha in linhas:
        vm = parsear_linha(linha)
        if vm is None:
            continue
        inicio = mono if inicio is None else inicio
        a = {"host_mono_ns": mono, "host_epoch_ns": epoch, "vm_realtime_s": vm[0],
             "vm_uptime_s": vm[1], "memoria": ler_memoria(fontes_memoria)}
        amostras.append(a)
        if ao_amostrar:
            ao_amostrar(a)
        if (mono - inicio) / 1e9 >= duracao_s:
            break
    return amostras


# ---------------------------------------------------------------- análise

def regressao(xs, ys):
    """Mínimos quadrados y = a + b·x; resíduos em s."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    a = my - b * mx
    residuos = [y - (a + b * x) for x, y in zip(xs, ys)]
    ep = (sum(r * r for r in residuos) / max(1, n - 2) / sxx) ** 0.5
    return b, a, residuos, ep


def _p(valores, q):
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))] if ordenados else None


def analisar_relogio(xs, ys):
    b, _, res, ep = regressao(xs, ys)
    abs_ms = [abs(r) * 1000 for r in res]
    saltos = [round((r2 - r1) * 1000, 3) for r1, r2 in zip(res, res[1:])
              if abs(r2 - r1) * 1000 > LIMITES["salto_max_ms"]]
    return {"desvio_ppm": round((b - 1) * 1e6, 3), "erro_padrao_ppm": round(ep * 1e6, 3),
            "jitter_p99_ms": round(_p(abs_ms, 0.99), 3), "residuo_max_ms": round(max(abs_ms), 3),
            "saltos_ms": saltos}


def _dif_mib(amostras, a, b):
    difs = []
    for s in amostras:
        m = s["memoria"]
        if "erro" in m.get(a, {"erro": 1}) or "erro" in m.get(b, {"erro": 1}):
            continue
        difs.append((m[a]["disponivel_bytes"] - m[b]["disponivel_bytes"]) / MIB)
    if not difs:
        return {"amostras": 0}
    absolutas = [abs(d) for d in difs]
    return {"amostras": len(difs), "mediana_abs_mib": round(statistics.median(absolutas), 3),
            "p95_abs_mib": round(_p(absolutas, 0.95), 3), "max_abs_mib": round(max(absolutas), 3),
            "media_mib": round(statistics.fmean(difs), 3)}


def resumir(amostras):
    if len(amostras) < 3:
        return {"amostras": len(amostras), "erro": "amostras insuficientes para a regressão"}
    x0, r0, u0 = amostras[0]["host_mono_ns"], amostras[0]["vm_realtime_s"], amostras[0]["vm_uptime_s"]
    e0 = amostras[0]["host_epoch_ns"]
    xs = [(a["host_mono_ns"] - x0) / 1e9 for a in amostras]
    return {
        "amostras": len(amostras), "duracao_host_s": round(xs[-1], 3),
        "relogio": {
            "vm_realtime_x_host_monotonico": analisar_relogio(
                xs, [a["vm_realtime_s"] - r0 for a in amostras]),
            "vm_uptime_x_host_monotonico": analisar_relogio(
                xs, [a["vm_uptime_s"] - u0 for a in amostras]),
            "controle_host_realtime_x_host_monotonico": analisar_relogio(
                xs, [(a["host_epoch_ns"] - e0) / 1e9 for a in amostras]),
        },
        "memoria": {
            "psutil_x_globalmemorystatusex": _dif_mib(amostras, "psutil", "globalmemorystatusex"),
            "psutil_x_pdh_available_bytes": _dif_mib(amostras, "psutil", "pdh_available_bytes"),
            "psutil_x_getperformanceinfo": _dif_mib(amostras, "psutil", "getperformanceinfo"),
        },
        "erros_memoria": {f: sum(1 for a in amostras if "erro" in a["memoria"].get(f, {}))
                          for f in amostras[0]["memoria"]},
    }


def avaliar(resumo):
    """Aplica os limiares do CP2c a UMA medição. Comparação entre cargas: avaliar_par."""
    L, motivos = LIMITES, []
    if resumo.get("amostras", 0) < L["amostras_minimas"]:
        motivos.append(f"método: {resumo.get('amostras', 0)} amostras < {L['amostras_minimas']}")
        return {"metodo_ok": False, "relogio_ok": None, "ram_ok": None, "motivos": motivos}
    rel = resumo["relogio"]
    metodo_ok = rel["vm_realtime_x_host_monotonico"]["jitter_p99_ms"] <= L["jitter_p99_max_ms"]
    if not metodo_ok:
        motivos.append("método: jitter p99 acima do limite (medição inconclusiva)")
    relogio_ok = True
    for chave in ("vm_realtime_x_host_monotonico", "vm_uptime_x_host_monotonico"):
        r = rel[chave]
        if abs(r["desvio_ppm"]) > L["desvio_max_ppm"]:
            relogio_ok = False
            motivos.append(f"{chave}: {r['desvio_ppm']} ppm")
        if r["saltos_ms"]:
            relogio_ok = False
            motivos.append(f"{chave}: saltos {r['saltos_ms']} ms")
    ram_ok = True
    for chave in ("psutil_x_globalmemorystatusex", "psutil_x_pdh_available_bytes"):
        m = resumo["memoria"][chave]
        if not m.get("amostras"):
            ram_ok = False
            motivos.append(f"{chave}: sem amostras")
        elif m["mediana_abs_mib"] > L["ram_mediana_max_mib"] or m["p95_abs_mib"] > L["ram_p95_max_mib"]:
            ram_ok = False
            motivos.append(f"{chave}: mediana {m['mediana_abs_mib']} / p95 {m['p95_abs_mib']} MiB")
    return {"metodo_ok": metodo_ok, "relogio_ok": relogio_ok if metodo_ok else None,
            "ram_ok": ram_ok, "motivos": motivos}


def avaliar_par(repouso, carga):
    """Mesmo backend: desvio com 4 containers × repouso."""
    d = (carga["relogio"]["vm_realtime_x_host_monotonico"]["desvio_ppm"]
         - repouso["relogio"]["vm_realtime_x_host_monotonico"]["desvio_ppm"])
    return {"diferenca_ppm": round(d, 3),
            "ok": abs(d) <= LIMITES["diferenca_desvio_carga_max_ppm"]}


# ---------------------------------------------------------------- execução

def principal(argv=None, *, linhas=None, fontes=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rotulo", required=True, help="ex.: W-WSL2_repouso, W-DVMM_N4")
    ap.add_argument("--duracao-s", type=float, default=300.0)
    ap.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    args = ap.parse_args(argv)
    destino = validar_destino(args.destino)
    pasta = destino / f"CP2c_{args.rotulo}_{datetime.now():%Y%m%d_%H%M%S}"
    pasta.mkdir(parents=True)
    pdh = None
    if fontes is None:
        fontes, pdh = fontes_memoria_windows()
    if linhas is None:
        linhas = linhas_do_container(f"cp2c-relogio-{int(time.time())}")
    print(f"Conferência de instrumento ({args.duracao_s:.0f} s): {pasta}", flush=True)
    try:
        with (pasta / "amostras.jsonl").open("w", encoding="utf-8") as f:
            amostras = coletar(linhas, fontes, args.duracao_s,
                               ao_amostrar=lambda a: (f.write(json.dumps(a) + "\n"), f.flush()))
    finally:
        fechar = getattr(linhas, "close", None)
        if fechar:
            fechar()
        if pdh is not None:
            pdh.fechar()
    resumo = resumir(amostras)
    resumo.update({"rotulo": args.rotulo, "limites": LIMITES, "plataforma": sys.platform})
    if "erro" not in resumo:
        resumo["avaliacao"] = avaliar(resumo)
    (pasta / "resumo.json").write_text(json.dumps(resumo, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    (pasta / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
        for p in sorted(pasta.iterdir()) if p.name != "SHA256SUMS"), encoding="utf-8")
    print(json.dumps({k: resumo.get(k) for k in ("amostras", "relogio", "memoria", "avaliacao")},
                     indent=1, ensure_ascii=False))
    print(f"Pasta: {pasta}")
    return 0 if resumo.get("avaliacao", {}).get("metodo_ok") else 1


if __name__ == "__main__":
    raise SystemExit(principal())
