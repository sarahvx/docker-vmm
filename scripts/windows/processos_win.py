"""Tempo de CPU acumulado por processo no início e no fim da janela de carga.

Só DUAS leituras por rodada (uma no início e outra no fim da janela medida),
para não pôr outro amostrador rodando durante a carga. A diferença dá, por
processo, quanto CPU ele gastou na janela; o arquivo lista os 15 maiores.

Motivo: no piloto Sysbench W-DVMM de 30/12/2026, N=16 deu 9.375 eps com o host
em 6,1 CPUs lógicas equivalentes (W-WSL2: 4,1) e atividade do Instalador de
Módulos do Windows; as três repetições deram ~10.500 eps. A rodada saiu
válida, e nada registrava quem gastou CPU no host.

CPU externa (30/12/2026): o pid 0 ("System Idle Process") é o tempo OCIOSO das
CPUs e fica fora do total e do ranking (antes ele entrava e o total dava ~12 CPUs
lógicas, o número de CPUs da máquina). Cada processo é classificado:
- "backend": a VM e o Docker Desktop (NOMES_BACKEND: com.docker.*, vmmemWSL);
- "kit": o processo do kit (pid de quem chama) e seus filhos diretos (docker.exe
  lançados pelo kit);
- "coletor": o processo do coletor do host;
- "externo": todo o resto. cpu_externa_cpus_logicas é a soma dos externos na
  janela, dividida pela duração da janela.
`Docker Desktop.exe` (interface) conta como backend (aprovado pela autora,
DECISOES_WINDOWS.md, 13.1). `vmmem`, `wslservice.exe` e `wslhost.exe` não estão
na lista e contam como externos.

Interferência externa (APROVADO, DECISOES_WINDOWS.md, 13.2): rodada inválida se
a CPU externa média na janela de carga passar de L = 0,5 CPU lógica, igual nos
dois backends; leitura de processos com erro = rodada não validada.

Limites [HIPÓTESE, conferir na primeira execução]:
- psutil pode negar `cpu_times()` de processos protegidos para usuário comum;
  eles são contados em `acesso_negado` e ficam fora do ranking.
- Um processo que começou E terminou dentro da janela não aparece em nenhuma
  das duas leituras; um que terminou na janela só aparece no início (contado em
  `encerrados_na_janela`, sem consumo atribuído).
"""
import os
import time

TOP = 15
PID_OCIOSO = 0
# Nomes sem ".exe", em minúsculas. Prefixos terminam em ".".
NOMES_BACKEND = ("com.docker.", "com.docker.sailor", "vmmemwsl", "docker desktop")
CATEGORIAS = ("backend", "kit", "coletor", "externo")


def _nome_base(nome):
    nome = (nome or "").lower()
    return nome[:-4] if nome.endswith(".exe") else nome


def classificar(processo, *, pids_kit=(), pids_coletor=()):
    """Categoria de um processo (pid 0 nunca chega aqui)."""
    if processo["pid"] in pids_coletor:
        return "coletor"
    if processo["pid"] in pids_kit or processo.get("ppid") in pids_kit:
        return "kit"
    base = _nome_base(processo["nome"])
    if any(base.startswith(n) if n.endswith(".") else base == n for n in NOMES_BACKEND):
        return "backend"
    return "externo"


def foto_processos():
    """Uma leitura: pid, nome, criação e CPU (user+system, s) de cada processo."""
    import psutil

    inicio = time.monotonic_ns()
    processos, negados = [], 0
    for p in psutil.process_iter(["pid", "ppid", "name", "create_time"]):
        try:
            t = p.cpu_times()
        except (psutil.AccessDenied, psutil.ZombieProcess):
            negados += 1
            continue
        except psutil.NoSuchProcess:
            continue
        processos.append({"pid": p.info["pid"], "ppid": p.info.get("ppid"),
                          "nome": p.info.get("name") or "",
                          "criado": p.info.get("create_time"),
                          "cpu_s": float(t.user) + float(t.system)})
    fim = time.monotonic_ns()
    return {"monotonic_ns": fim, "epoch_ns": time.time_ns(),
            "duracao_leitura_ms": round((fim - inicio) / 1e6, 3),
            "processos": processos, "acesso_negado": negados}


def fotografar(funcao):
    """Leitura que nunca derruba a rodada: erro fica registrado."""
    try:
        return funcao()
    except Exception as erro:  # registro, não decisão
        return {"erro": f"{type(erro).__name__}: {erro}"}


def comparar(inicio, fim, top=TOP, *, pids_kit=None, pids_coletor=()):
    """Consumo de CPU por processo entre as duas leituras, em s e em CPUs lógicas.

    O pid 0 (tempo ocioso) fica fora de tudo. pids_kit: padrão, o próprio processo.
    """
    pids_kit = set(pids_kit if pids_kit is not None else {os.getpid()})
    pids_coletor = {p for p in pids_coletor if p is not None}
    if not inicio or not fim or "erro" in inicio or "erro" in fim:
        return {"estado": "nao_avaliavel",
                "motivo": (inicio or {}).get("erro") or (fim or {}).get("erro") or "leitura ausente"}
    janela_s = (fim["monotonic_ns"] - inicio["monotonic_ns"]) / 1e9
    if janela_s <= 0:
        return {"estado": "nao_avaliavel", "motivo": "janela não positiva"}
    antes = {(p["pid"], p["criado"]): p for p in inicio["processos"]
             if p["pid"] != PID_OCIOSO}
    consumos, novos = [], 0
    for p in fim["processos"]:
        if p["pid"] == PID_OCIOSO:
            continue
        chave = (p["pid"], p["criado"])
        anterior = antes.pop(chave, None)
        if anterior is None:
            novos += 1
            delta = p["cpu_s"]          # nasceu na janela: todo o tempo dele é da janela
        else:
            delta = p["cpu_s"] - anterior["cpu_s"]
        if delta > 0:
            consumos.append({"pid": p["pid"], "nome": p["nome"], "cpu_s": round(delta, 3),
                             "cpus_logicas": round(delta / janela_s, 3),
                             "novo_na_janela": anterior is None,
                             "categoria": classificar(p, pids_kit=pids_kit,
                                                      pids_coletor=pids_coletor)})
    consumos.sort(key=lambda c: c["cpu_s"], reverse=True)
    total = sum(c["cpu_s"] for c in consumos)
    por_nome = {}
    for c in consumos:
        por_nome[c["nome"]] = por_nome.get(c["nome"], 0.0) + c["cpu_s"]
    categorias = {c: round(sum(x["cpu_s"] for x in consumos if x["categoria"] == c), 3)
                  for c in CATEGORIAS}
    externos = [c for c in consumos if c["categoria"] == "externo"]
    return {
        "estado": "ok", "janela_s": round(janela_s, 3),
        "pid_0_excluido": True,
        "cpu_por_categoria": {c: {"cpu_s": s, "cpus_logicas": round(s / janela_s, 3)}
                              for c, s in categorias.items()},
        "cpu_externa_cpus_logicas": round(categorias["externo"] / janela_s, 3),
        "top_externos": externos[:top],
        "pids_kit": sorted(pids_kit), "pids_coletor": sorted(pids_coletor),
        "cpu_total_processos_s": round(total, 3),
        "cpus_logicas_total": round(total / janela_s, 3),
        "top": consumos[:top],
        "top_por_nome": [{"nome": n, "cpu_s": round(s, 3), "cpus_logicas": round(s / janela_s, 3)}
                         for n, s in sorted(por_nome.items(), key=lambda x: x[1], reverse=True)[:top]],
        "processos_com_consumo": len(consumos), "novos_na_janela": novos,
        "encerrados_na_janela": len(antes),
        "acesso_negado": {"inicio": inicio.get("acesso_negado"), "fim": fim.get("acesso_negado")},
        "duracao_leitura_ms": {"inicio": inicio.get("duracao_leitura_ms"),
                               "fim": fim.get("duracao_leitura_ms")},
    }


def resumo_curto(comparacao):
    if comparacao.get("estado") != "ok":
        return comparacao
    return {"cpus_logicas_total": comparacao["cpus_logicas_total"],
            "cpu_externa_cpus_logicas": comparacao["cpu_externa_cpus_logicas"],
            "cpu_por_categoria": {c: v["cpus_logicas"]
                                  for c, v in comparacao["cpu_por_categoria"].items()},
            "janela_s": comparacao["janela_s"],
            "top_por_nome": comparacao["top_por_nome"],
            "top_externos": [{k: x[k] for k in ("nome", "cpus_logicas")}
                             for x in comparacao["top_externos"][:5]]}


# ---------------------------------------------------------------- notebook limpo

LIMPEZA_DURACAO_S = 60
LIMITE_CPU_EXTERNA = 0.5      # L, APROVADO (DECISOES_WINDOWS.md, 13.2)
LIMPEZA_LIMITE_CPUS = LIMITE_CPU_EXTERNA   # notebook limpo usa o mesmo L (13.2)
LIMPEZA_TOP = 10


def checar_notebook_limpo(fotografar_processos=None, *, duracao_s=LIMPEZA_DURACAO_S,
                          limite=LIMPEZA_LIMITE_CPUS, dormir=time.sleep):
    """Antes da sessão: 60 s de repouso, CPU externa e os 10 maiores processos.

    Só leitura. Recusa (ok=False) se a CPU externa média passar de `limite` CPUs
    lógicas, ou se a leitura falhar (sem leitura = não validado).
    """
    fotografar_processos = fotografar_processos or foto_processos
    inicio = fotografar(fotografar_processos)
    dormir(duracao_s)
    fim = fotografar(fotografar_processos)
    c = comparar(inicio, fim, top=LIMPEZA_TOP)
    base = {"duracao_s": duracao_s, "limite_cpus_logicas": limite}
    if c.get("estado") != "ok":
        return {**base, "ok": False, "cpu_externa_cpus_logicas": None, "top": [],
                "motivos": [f"checagem de notebook limpo sem leitura: {c.get('motivo', c.get('estado'))}"]}
    externa = c["cpu_externa_cpus_logicas"]
    top = [{k: x[k] for k in ("pid", "nome", "categoria", "cpus_logicas")} for x in c["top"]]
    ok = externa <= limite
    motivos = [] if ok else [
        f"notebook não está limpo: CPU externa {externa:.3f} > {limite} CPU lógica em "
        f"{duracao_s} s de repouso; maiores externos: " + ", ".join(
            f"{x['nome']} {x['cpus_logicas']:.3f}" for x in c["top_externos"][:3])]
    return {**base, "ok": ok, "cpu_externa_cpus_logicas": externa,
            "cpu_por_categoria": {k: v["cpus_logicas"] for k, v in c["cpu_por_categoria"].items()},
            "top": top, "motivos": motivos}


def imprimir_limpeza(resultado):
    print(f"Notebook limpo ({resultado['duracao_s']} s de repouso): CPU externa "
          f"{resultado['cpu_externa_cpus_logicas']} (limite {resultado['limite_cpus_logicas']}) — "
          f"{'ok' if resultado['ok'] else 'RECUSADO'}", flush=True)
    for x in resultado["top"]:
        print(f"  {x['cpus_logicas']:7.3f}  {x['categoria']:8s} {x['nome']} (pid {x['pid']})",
              flush=True)


def avaliar_cpu_externa(cpu_processos, limite=LIMITE_CPU_EXTERNA):
    """Critério de interferência da rodada (13.2). Nunca olha a vazão."""
    externa = (cpu_processos or {}).get("cpu_externa_cpus_logicas")
    if externa is None:
        return {"estado": "nao_verificada", "valida": False, "limite_cpus_logicas": limite,
                "cpu_externa_cpus_logicas": None,
                "motivo": "CPU externa não verificada (leitura de processos ausente ou com erro)"}
    if externa > limite:
        top = ", ".join(f"{x['nome']} {x['cpus_logicas']:.3f}"
                        for x in (cpu_processos.get("top_externos") or [])[:3])
        return {"estado": "interferencia_externa", "valida": False,
                "limite_cpus_logicas": limite, "cpu_externa_cpus_logicas": externa,
                "motivo": f"interferência externa: CPU externa {externa:.3f} > {limite} CPU "
                          f"lógica na janela de carga ({top})"}
    return {"estado": "ok", "valida": True, "limite_cpus_logicas": limite,
            "cpu_externa_cpus_logicas": externa, "motivo": ""}
