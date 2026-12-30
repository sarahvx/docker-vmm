"""Diagnóstico da CPU do host Windows: compara fontes, a 1 Hz, no mesmo instante.

NÃO É COLETA OFICIAL. Serve para o CP2b: descobrir de onde vêm os recuos do
tempo ocioso por CPU lógica e qual método de ocupação é confiável.

Em cada tique (1 Hz, prazos no relógio monotônico) lê, em sequência e com o
instante de cada leitura registrado:
  1. NtQuerySystemInformation(SystemProcessorPerformanceInformation) bruto:
     IdleTime, KernelTime (inclui o ocioso), UserTime, DpcTime, InterruptTime,
     por CPU lógica, em segundos;
  2. GetSystemTimes: idle, kernel, user do sistema todo;
  3. psutil.cpu_times(percpu=True) e psutil.cpu_times() (system = kernel - idle);
  4. PDH com nomes em inglês (PdhAddEnglishCounterW, independe do idioma):
     Processor, Processor Information e, se existirem, os contadores do
     hipervisor (Hyper-V Hypervisor Logical Processor, Root Virtual Processor,
     Virtual Processor). Contador que não existe fica registrado como ausente.

Saída (fora do repositório): amostras.jsonl (uma linha por tique), resumo.json
(recuos por fonte e campo; CPU ocupada por fonte e método) e SHA256SUMS.

Uso (PowerShell, na raiz do clone):
  .\\.venv\\Scripts\\python -B -m scripts.windows.diagnostico_cpu_win --rotulo W-WSL2_repouso --duracao-s 120
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from scripts.windows import ocupacao_cpu_win as oc
from scripts.windows import processos_win

RAIZ = Path(__file__).resolve().parents[2]
DESTINO_PADRAO = Path.home() / "evidencias_windows" / "diagnostico_cpu"
CONTADORES_PDH = (
    r"\Processor(*)\% Processor Time",
    r"\Processor(*)\% Idle Time",
    r"\Processor Information(*)\% Processor Time",
    r"\Processor Information(*)\% Processor Utility",
    r"\Hyper-V Hypervisor Logical Processor(*)\% Total Run Time",
    r"\Hyper-V Hypervisor Logical Processor(*)\% Guest Run Time",
    r"\Hyper-V Hypervisor Logical Processor(*)\% Hypervisor Run Time",
    r"\Hyper-V Hypervisor Logical Processor(*)\% Idle Time",
    r"\Hyper-V Hypervisor Root Virtual Processor(*)\% Total Run Time",
    r"\Hyper-V Hypervisor Root Virtual Processor(*)\% Guest Run Time",
    r"\Hyper-V Hypervisor Virtual Processor(*)\% Total Run Time",
)
TOTAL_PDH = "_Total"


def validar_destino(destino):
    destino = Path(destino).resolve()
    if destino == RAIZ or RAIZ in destino.parents:
        raise ValueError(f"Destino dentro do repositório: {destino}. Use uma pasta fora dele.")
    return destino


# ---------------------------------------------------------------- leitores Windows

def _ctypes_windows():
    import ctypes
    from ctypes import wintypes
    return ctypes, wintypes


def ler_ntquery():
    """SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION por CPU lógica (s)."""
    ctypes, wintypes = _ctypes_windows()

    class SPPI(ctypes.Structure):
        _fields_ = [("IdleTime", ctypes.c_int64), ("KernelTime", ctypes.c_int64),
                    ("UserTime", ctypes.c_int64), ("DpcTime", ctypes.c_int64),
                    ("InterruptTime", ctypes.c_int64), ("InterruptCount", ctypes.c_ulong)]

    n = ctypes.windll.kernel32.GetActiveProcessorCount(0xFFFF)
    vetor = (SPPI * n)()
    retorno = wintypes.ULONG()
    status = ctypes.windll.ntdll.NtQuerySystemInformation(
        8, ctypes.byref(vetor), ctypes.sizeof(vetor), ctypes.byref(retorno))
    if status != 0:
        raise OSError(f"NtQuerySystemInformation: NTSTATUS 0x{status & 0xFFFFFFFF:08x}")
    return [{"idle": s.IdleTime / 1e7, "kernel": s.KernelTime / 1e7, "user": s.UserTime / 1e7,
             "dpc": s.DpcTime / 1e7, "interrupt": s.InterruptTime / 1e7}
            for s in vetor[:retorno.value // ctypes.sizeof(SPPI)]]


def ler_getsystemtimes():
    ctypes, wintypes = _ctypes_windows()
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel),
                                                 ctypes.byref(user)):
        raise ctypes.WinError()

    def s(ft):
        return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7
    return {"idle": s(idle), "kernel": s(kernel), "user": s(user)}


def ler_psutil():
    import psutil
    campos = ("user", "system", "idle", "interrupt", "dpc")
    return {"percpu": [{c: float(getattr(t, c)) for c in campos}
                       for t in psutil.cpu_times(percpu=True)],
            "total": {c: float(getattr(psutil.cpu_times(), c)) for c in campos}}


class Pdh:
    """Consulta PDH com nomes em inglês e curinga de instância."""

    def __init__(self, caminhos=CONTADORES_PDH):
        ctypes, wintypes = _ctypes_windows()
        self.ctypes, self.pdh = ctypes, ctypes.windll.pdh
        self.consulta = ctypes.c_void_p()
        codigo = self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.consulta))
        if codigo != 0:
            raise OSError(f"PdhOpenQueryW: 0x{codigo & 0xFFFFFFFF:08x}")
        self.contadores, self.ausentes = {}, {}
        for caminho in caminhos:
            h = ctypes.c_void_p()
            codigo = self.pdh.PdhAddEnglishCounterW(self.consulta, caminho, None, ctypes.byref(h))
            if codigo == 0:
                self.contadores[caminho] = h
            else:
                self.ausentes[caminho] = f"0x{codigo & 0xFFFFFFFF:08x}"
        self.pdh.PdhCollectQueryData(self.consulta)   # % precisa de duas coletas

    def __call__(self):
        ctypes = self.ctypes

        class VALOR(ctypes.Structure):
            _fields_ = [("CStatus", ctypes.c_ulong), ("doubleValue", ctypes.c_double)]

        class ITEM(ctypes.Structure):
            _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", VALOR)]

        codigo = self.pdh.PdhCollectQueryData(self.consulta)
        if codigo != 0:
            raise OSError(f"PdhCollectQueryData: 0x{codigo & 0xFFFFFFFF:08x}")
        saida = {}
        for caminho, h in self.contadores.items():
            tamanho, quantos = ctypes.c_ulong(0), ctypes.c_ulong(0)
            PDH_FMT_DOUBLE_NOCAP100 = 0x00000200 | 0x00008000
            self.pdh.PdhGetFormattedCounterArrayW(h, PDH_FMT_DOUBLE_NOCAP100,
                                                  ctypes.byref(tamanho), ctypes.byref(quantos), None)
            buffer = ctypes.create_string_buffer(tamanho.value)
            codigo = self.pdh.PdhGetFormattedCounterArrayW(
                h, PDH_FMT_DOUBLE_NOCAP100, ctypes.byref(tamanho), ctypes.byref(quantos), buffer)
            if codigo != 0:
                saida[caminho] = {"erro": f"0x{codigo & 0xFFFFFFFF:08x}"}
                continue
            itens = ctypes.cast(buffer, ctypes.POINTER(ITEM))
            saida[caminho] = {itens[i].szName: (itens[i].FmtValue.doubleValue
                                                if itens[i].FmtValue.CStatus in (0, 1) else None)
                              for i in range(quantos.value)}
        return saida

    def fechar(self):
        self.pdh.PdhCloseQuery(self.consulta)


def leitores_windows():
    pdh = Pdh()
    return {"ntquery": ler_ntquery, "getsystemtimes": ler_getsystemtimes,
            "psutil": ler_psutil, "pdh": pdh}, pdh


# ---------------------------------------------------------------- amostragem

def ler_tique(leitores, relogio=time.monotonic_ns):
    """Lê todas as fontes em sequência; registra o instante de cada uma."""
    tique = {"epoch_ns": time.time_ns(), "monotonic_ns": relogio(), "fontes": {}}
    for nome, ler in leitores.items():
        antes = relogio()
        try:
            valor = ler()
            erro = None
        except Exception as e:  # registro, não decisão
            valor, erro = None, f"{type(e).__name__}: {e}"
        tique["fontes"][nome] = {"t_ns": antes, "dur_us": (relogio() - antes) / 1e3,
                                 "valor": valor, "erro": erro}
    tique["espalhamento_ms"] = (relogio() - tique["monotonic_ns"]) / 1e6
    return tique


def amostrar(leitores, duracao_s, intervalo_s=1.0, *, ao_amostrar=None,
             relogio=time.monotonic_ns, dormir=time.sleep):
    amostras, prazo = [], relogio() / 1e9
    fim = prazo + duracao_s
    while True:
        t = ler_tique(leitores, relogio)
        amostras.append(t)
        if ao_amostrar:
            ao_amostrar(t)
        prazo += intervalo_s
        if prazo > fim + 1e-9:
            break
        dormir(max(0.0, prazo - relogio() / 1e9))
    return amostras


# ---------------------------------------------------------------- resumo

def _psutil_de_nt(cpu):
    return {"user": cpu["user"], "system": cpu["kernel"] - cpu["idle"], "idle": cpu["idle"]}


def _valor(t, fonte):
    f = t["fontes"].get(fonte) or {}
    return None if f.get("erro") else f.get("valor")


def _media(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def resumir(amostras):
    """Recuos por fonte e campo; CPU ocupada (CPUs lógicas) por fonte e método."""
    rec = {}

    def conta(chave, campo, delta):
        r = rec.setdefault(chave, {}).setdefault(campo, {"amostras_com_recuo": 0,
                                                         "cpus_com_recuo": 0, "maior_s": 0.0})
        negativos = [-d for d in delta if d < 0]
        if negativos:
            r["amostras_com_recuo"] += 1
            r["cpus_com_recuo"] += len(negativos)
            r["maior_s"] = round(max(r["maior_s"], max(negativos)), 6)

    ocup = {k: [] for k in ("nt_atual", "nt_bruto", "nt_proposto", "nt_kernel_menos_idle_total",
                            "psutil_atual", "psutil_proposto", "getsystemtimes",
                            "pdh_processor_time", "pdh_hv_total_run_time",
                            "pdh_hv_root_vp_total_run_time")}
    cobertura = []
    intervalos = 0
    for a, b in zip(amostras, amostras[1:]):
        intervalos += 1
        dt = (b["monotonic_ns"] - a["monotonic_ns"]) / 1e9
        nt_a, nt_b = _valor(a, "ntquery"), _valor(b, "ntquery")
        if nt_a and nt_b and len(nt_a) == len(nt_b):
            for campo in ("idle", "kernel", "user", "dpc", "interrupt"):
                conta("ntquery", campo, [y[campo] - x[campo] for x, y in zip(nt_a, nt_b)])
            d = oc.deltas_cpu([_psutil_de_nt(x) for x in nt_a], [_psutil_de_nt(x) for x in nt_b])
            ocup["nt_atual"].append(oc.ocupacao_atual(d))
            ocup["nt_bruto"].append(oc.ocupacao_bruta(d))
            ocup["nt_proposto"].append(oc.ocupacao_proposta(d, dt))
            dur = sum((y["user"] + y["kernel"]) - (x["user"] + x["kernel"])
                      for x, y in zip(nt_a, nt_b))
            cobertura.append(dur / (dt * len(nt_a)) if dt > 0 else None)
        ps_a, ps_b = _valor(a, "psutil"), _valor(b, "psutil")
        if ps_a and ps_b:
            for campo in ("idle", "system", "user"):
                conta("psutil_percpu", campo, [y[campo] - x[campo]
                                               for x, y in zip(ps_a["percpu"], ps_b["percpu"])])
                conta("psutil_total", campo, [ps_b["total"][campo] - ps_a["total"][campo]])
            d = oc.deltas_cpu(ps_a["percpu"], ps_b["percpu"])
            ocup["psutil_atual"].append(oc.ocupacao_atual(d))
            ocup["psutil_proposto"].append(oc.ocupacao_proposta(d, dt))
        gs_a, gs_b = _valor(a, "getsystemtimes"), _valor(b, "getsystemtimes")
        if gs_a and gs_b:
            for campo in ("idle", "kernel", "user"):
                conta("getsystemtimes", campo, [gs_b[campo] - gs_a[campo]])
            n = len(nt_b) if nt_b else None
            di = gs_b["idle"] - gs_a["idle"]
            dk = gs_b["kernel"] - gs_a["kernel"]
            du = gs_b["user"] - gs_a["user"]
            if n and dk + du > 0:
                ocup["getsystemtimes"].append((dk + du - di) / (dk + du) * n)
    for t in amostras[1:]:
        pdh = _valor(t, "pdh") or {}
        for chave, caminho in (("pdh_processor_time", CONTADORES_PDH[0]),
                               ("pdh_hv_total_run_time", CONTADORES_PDH[4]),
                               ("pdh_hv_root_vp_total_run_time", CONTADORES_PDH[8])):
            inst = pdh.get(caminho)
            if isinstance(inst, dict) and "erro" not in inst:
                por_cpu = [v for k, v in inst.items() if k != TOTAL_PDH and v is not None]
                ocup[chave].append(sum(por_cpu) / 100 if por_cpu else None)
    janela = {}
    validas = [t for t in amostras if _valor(t, "ntquery")]
    if len(validas) >= 2:
        a, b = validas[0], validas[-1]
        dt = (b["monotonic_ns"] - a["monotonic_ns"]) / 1e9
        nt_a, nt_b = _valor(a, "ntquery"), _valor(b, "ntquery")
        if dt > 0 and len(nt_a) == len(nt_b):
            d = oc.deltas_cpu([_psutil_de_nt(x) for x in nt_a], [_psutil_de_nt(x) for x in nt_b])
            janela = {"dt_s": round(dt, 3),
                      "nt_proposto_cpus": round(oc.ocupacao_proposta(d, dt), 4),
                      "nt_ocioso_liquido_cpus": round(sum(x["idle"] for x in d) / dt, 4),
                      "nt_kernel_mais_user_sobre_relogio": round(
                          sum((y["user"] + y["kernel"]) - (x["user"] + x["kernel"])
                              for x, y in zip(nt_a, nt_b)) / (dt * len(nt_a)), 4)}
    primeiro_pdh = next((_valor(t, "pdh") for t in amostras if _valor(t, "pdh")), {}) or {}
    return {
        "amostras": len(amostras), "intervalos": intervalos,
        "recuos": rec,
        "cpu_ocupada_media_cpus_logicas": {k: _media(v) for k, v in ocup.items()},
        "cobertura_user_mais_kernel_sobre_relogio": _media(cobertura),
        # Primeira e última leitura: recuo que volta se cancela; deriva não.
        "janela_inteira": janela,
        "pdh_contadores_presentes": sorted(primeiro_pdh),
        "espalhamento_tique_ms": {"medio": _media([t["espalhamento_ms"] for t in amostras]),
                                  "maximo": max((t["espalhamento_ms"] for t in amostras),
                                                default=None)},
        "erros_por_fonte": {f: sum(1 for t in amostras if (t["fontes"].get(f) or {}).get("erro"))
                            for f in (amostras[0]["fontes"] if amostras else {})},
        "leitura": ("Se ntquery.kernel recua junto com ntquery.idle, o método proposto não é "
                    "afetado. Se só o idle recua e volta na leitura seguinte, o proposto se "
                    "compensa na janela (janela_inteira ≈ média). Se só o idle recua e não "
                    "volta (deriva), nenhum método destes contadores serve: comparar com "
                    "pdh_hv_total_run_time."),
    }


# ---------------------------------------------------------------- execução

def principal(argv=None, *, leitores=None, fotografar=processos_win.foto_processos):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rotulo", required=True, help="ex.: W-WSL2_repouso, W-DVMM_N4")
    ap.add_argument("--duracao-s", type=float, default=120.0)
    ap.add_argument("--intervalo-s", type=float, default=1.0)
    ap.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    args = ap.parse_args(argv)
    destino = validar_destino(args.destino)
    pasta = destino / f"DIAG_{args.rotulo}_{datetime.now():%Y%m%d_%H%M%S}"
    pasta.mkdir(parents=True)
    pdh = None
    if leitores is None:
        leitores, pdh = leitores_windows()
    print(f"Diagnóstico de CPU ({args.duracao_s:.0f} s a {1 / args.intervalo_s:.0f} Hz): {pasta}",
          flush=True)
    # CPU por processo: só duas leituras (início e fim), como nos kits; dá a CPU
    # externa dos repousos limpos para o limite de interferência (DECISOES, 7.1).
    fotos = {"inicio": processos_win.fotografar(fotografar)}
    try:
        with (pasta / "amostras.jsonl").open("w", encoding="utf-8") as f:
            amostras = amostrar(leitores, args.duracao_s, args.intervalo_s,
                                ao_amostrar=lambda t: (f.write(json.dumps(t) + "\n"), f.flush()))
    finally:
        fotos["fim"] = processos_win.fotografar(fotografar)
        if pdh is not None:
            pdh.fechar()
    comparacao = processos_win.comparar(fotos["inicio"], fotos["fim"])
    (pasta / "cpu_processos.json").write_text(
        json.dumps({"comparacao": comparacao, "leituras": fotos}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    resumo = resumir(amostras)
    resumo["cpu_processos"] = processos_win.resumo_curto(comparacao)
    resumo.update({"rotulo": args.rotulo, "duracao_s": args.duracao_s,
                   "plataforma": sys.platform,
                   "pdh_ausentes": getattr(pdh, "ausentes", None)})
    (pasta / "resumo.json").write_text(json.dumps(resumo, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    linhas = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
              for p in sorted(pasta.iterdir()) if p.name != "SHA256SUMS"]
    (pasta / "SHA256SUMS").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(json.dumps({k: resumo[k] for k in ("cpu_ocupada_media_cpus_logicas", "recuos",
                                             "cobertura_user_mais_kernel_sobre_relogio")},
                     indent=1, ensure_ascii=False))
    print(f"Pasta: {pasta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
