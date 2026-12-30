"""Tempo de CPU acumulado por processo no início e no fim da janela de carga.

Só DUAS leituras por rodada (uma no início e outra no fim da janela medida),
para não pôr outro amostrador rodando durante a carga. A diferença dá, por
processo, quanto CPU ele gastou na janela; o arquivo lista os 15 maiores.

Motivo: no piloto Sysbench W-DVMM de 30/12/2026, N=16 deu 9.375 eps com o host
em 6,1 CPUs lógicas equivalentes (W-WSL2: 4,1) e atividade do Instalador de
Módulos do Windows; as três repetições deram ~10.500 eps. A rodada saiu
válida, e nada registrava quem gastou CPU no host.

Limites [HIPÓTESE, conferir na primeira execução]:
- psutil pode negar `cpu_times()` de processos protegidos para usuário comum;
  eles são contados em `acesso_negado` e ficam fora do ranking.
- Um processo que começou E terminou dentro da janela não aparece em nenhuma
  das duas leituras; um que terminou na janela só aparece no início (contado em
  `encerrados_na_janela`, sem consumo atribuído).
"""
import time

TOP = 15


def foto_processos():
    """Uma leitura: pid, nome, criação e CPU (user+system, s) de cada processo."""
    import psutil

    inicio = time.monotonic_ns()
    processos, negados = [], 0
    for p in psutil.process_iter(["pid", "name", "create_time"]):
        try:
            t = p.cpu_times()
        except (psutil.AccessDenied, psutil.ZombieProcess):
            negados += 1
            continue
        except psutil.NoSuchProcess:
            continue
        processos.append({"pid": p.info["pid"], "nome": p.info.get("name") or "",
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


def comparar(inicio, fim, top=TOP):
    """Consumo de CPU por processo entre as duas leituras, em s e em CPUs lógicas."""
    if not inicio or not fim or "erro" in inicio or "erro" in fim:
        return {"estado": "nao_avaliavel",
                "motivo": (inicio or {}).get("erro") or (fim or {}).get("erro") or "leitura ausente"}
    janela_s = (fim["monotonic_ns"] - inicio["monotonic_ns"]) / 1e9
    if janela_s <= 0:
        return {"estado": "nao_avaliavel", "motivo": "janela não positiva"}
    antes = {(p["pid"], p["criado"]): p for p in inicio["processos"]}
    consumos, novos = [], 0
    for p in fim["processos"]:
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
                             "novo_na_janela": anterior is None})
    consumos.sort(key=lambda c: c["cpu_s"], reverse=True)
    total = sum(c["cpu_s"] for c in consumos)
    por_nome = {}
    for c in consumos:
        por_nome[c["nome"]] = por_nome.get(c["nome"], 0.0) + c["cpu_s"]
    return {
        "estado": "ok", "janela_s": round(janela_s, 3),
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
            "janela_s": comparacao["janela_s"],
            "top_por_nome": comparacao["top_por_nome"]}
