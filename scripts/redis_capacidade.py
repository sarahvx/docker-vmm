#!/usr/bin/env python3
"""Resume o piloto de capacidade Redis e estima a duração da campanha.

Uso (da raiz do repositório):
    python3 -B -m scripts.redis_capacidade dados/piloto/redis/<pasta> [...] \
        --conjuntos 1,2,4,8 1,4,16,64

Lê as pastas de sessão do driver Redis (resultado_rodada.json de cada rodada) e
imprime, por backend e N: rodadas válidas, motivos, duração média, alinhamento
e memória livre da VM. Depois ajusta duração(N) = a + b·N (mínimos quadrados) POR
BACKEND e estima a campanha (2 sessões de cada backend) para os conjuntos pedidos.

Sem pastas, `--referencia-sysbench` estima a partir dos tempos MEDIDOS no piloto
de capacidade do Sysbench (PROTOCOLO_SYSBENCH.md, seção 10.2), com a equivalência
[HIPÓTESE] Redis com N pares ≈ Sysbench com 2N containers.

Tudo aqui é [PROPOSTA]: os critérios de capacidade são decisão da Sarah.
"""

import argparse
import json
import statistics
from pathlib import Path

# [PROPOSTA] critérios do piloto de capacidade.
RODADAS_POR_NIVEL = 2
# Rodada 4 (06/12): teto oficial de 32 pares; 64 pares só exploratório.
TETO_PARES_OFICIAL = 32
# MemAvailable/MemTotal da VM: menor valor entre pós-preparo, meio do aquecimento e
# entre-fases (rodada 8). Freio por projeção do pico para o próximo N: 25 %.
MEMORIA_VM_LIVRE_MIN = 0.20
MEMORIA_VM_PROJETADA_MIN = 0.25
# Emenda de 07/12/2026: a leitura do aquecimento é melhor esforço. Sem ela validada
# (timestamps dos clientes), o pico da rodada = menor leitura ociosa (pós-preparo,
# entre-fases) − esta folga. [VERIFICADO nos pilotos de 07/12] a leitura do
# aquecimento ficou no máximo 1,73 p.p. abaixo da menor ociosa (L-DVMM, 32 pares;
# ≤ 0,85 p.p. nos outros níveis): 3 p.p. ≈ 1,7 × o maior valor observado.
FOLGA_SEM_AQUECIMENTO = 0.03
# Piloto: falha de infraestrutura não é capacidade; a rodada é excluída e reposta,
# até 2 reposições por nível (o bloco RP aplica).
MAX_REPOSICOES = 2
BLOCOS_POR_SESSAO = 15
# Recuperação das sessões oficiais (= DURACAO_RECUPERACAO_S de scripts/baseline.py).
# Rodadas do piloto com recuperação mais longa (curva de retorno da RAM) entram na
# duração média descontando o excesso, para a projeção continuar com 30 s.
RECUPERACAO_OFICIAL_S = 30
SESSOES = 4                      # ABBA: 2 sessões × 15 blocos = 30 por condição
# [ESTIMATIVA] reboot + checklist + 300 s de assentamento + preflight + conferências.
PREPARO_SESSAO_S = 15 * 60
BASELINE_SESSAO_S = 60

# [VERIFICADO em PROTOCOLO_SYSBENCH.md §10.2, origin/v0.6-baseline] 1 rodada por N:
# containers -> (duração da rodada, logs + limpeza), em s. (A outra coluna da
# tabela, 1,5 … 753,6, é o skew de início em ms, não logs + limpeza.)
SYSBENCH_MEDIDO = {
    "L-DVMM": {8: (127.3, 0.5), 16: (129.1, 0.8), 32: (133.1, 1.6), 64: (141.8, 3.1),
               128: (160.3, 6.1)},
    "L-QEMU": {8: (129.2, 0.7), 16: (132.3, 1.0), 32: (138.9, 1.9), 64: (152.5, 3.7),
               128: (179.1, 7.7)},
}
# [HIPÓTESE] Rodada Redis nominal = 20 + 3 + (2 + 10) + (2 + 60) + 30 = 127 s, contra
# 125 s do Sysbench (20 + 3 + 72 + 30): +2 s. Logs + limpeza somados (conservador).
EXTRA_NOMINAL_REDIS_S = 2.0
# [HIPÓTESE] faixa pessimista: ~6 docker exec a mais por par (PING, INFO server,
# pré-carga, DBSIZE, INFO stats ×3) a ~0,2 s cada, em série.
EXTRA_EXEC_POR_PAR_S = 1.2


def ler_rodadas(pastas):
    rodadas = []
    for pasta in pastas:
        pasta = Path(pasta)
        if not (pasta / "configuracao_sessao.json").is_file():
            continue    # sessão bloqueada antes das rodadas
        configuracao = json.loads((pasta / "configuracao_sessao.json").read_text(encoding="utf-8"))
        backend = configuracao["backend_declarado"]
        for arquivo in sorted(pasta.glob("rodada_*/resultado_rodada.json")):
            resumo = json.loads(arquivo.read_text(encoding="utf-8"))
            resumo["backend"] = backend
            resumo["sessao"] = pasta.name
            rodadas.append(resumo)
    return rodadas


def _fracao(memoria):
    memoria = memoria or {}
    total, livre = memoria.get("memtotal_kib"), memoria.get("memavailable_kib")
    return livre / total if total and livre is not None else None


def leitura_aquecimento_valida(resumo):
    """A leitura do aquecimento vale como pico? Desde a emenda de 07/12/2026, só com
    leitura_aquecimento_ok (timestamps dos clientes). Antes, o driver só gravava
    memavailable_kib com todos os clientes confirmados e a leitura a tempo."""
    fracao = _fracao(resumo.get("memoria_vm_aquecimento"))
    if "leitura_aquecimento_ok" in resumo:
        return bool(resumo["leitura_aquecimento_ok"]) and fracao is not None
    return fracao is not None


def _fracao_aquecimento(resumo):
    """Fração livre da VM no meio do aquecimento (o pico), só se a leitura vale."""
    return _fracao(resumo.get("memoria_vm_aquecimento")) if leitura_aquecimento_valida(resumo) else None


def _ociosas(resumo):
    return [f for f in (_fracao(resumo.get(c)) for c in ("memoria_vm_pos_preparo",
                                                          "memoria_vm_entre_fases"))
            if f is not None]


def pico_estimado(resumo):
    """Fração livre da VM no pico: a leitura do aquecimento validada; sem ela, a menor
    leitura ociosa − FOLGA_SEM_AQUECIMENTO. None sem leituras (fail-closed)."""
    aquecimento = _fracao_aquecimento(resumo)
    if aquecimento is not None:
        return aquecimento
    ociosas = _ociosas(resumo)
    return min(ociosas) - FOLGA_SEM_AQUECIMENTO if ociosas else None


def _fracao_livre(resumo):
    """Menor fração livre da VM na rodada (pico estimado e leituras ociosas)."""
    pico = pico_estimado(resumo)
    return None if pico is None else min([pico, *_ociosas(resumo)])


def _pico_host(resumo):
    """Mínimo do MemAvailable do host.csv na carga, em % do MemTotal do host (o pico)."""
    livre = (resumo.get("memoria_host_carga") or {}).get("livre_min_pct_carga")
    return livre / 100 if livre is not None else None


def memoria_aprovada(livres, itens):
    """Fail-closed: sem rodadas, ou alguma sem leitura da VM, não aprova."""
    return bool(itens) and len(livres) == len(itens) and min(livres) >= MEMORIA_VM_LIVRE_MIN


def _tempos_aquecimento(resumo):
    return resumo.get("tempos_leitura_aquecimento") or {}


def _janela(resumo):
    return resumo.get("janela_vm") or resumo.get("diagnostico_janela") or {}


def falha_infraestrutura(resumo):
    """Rodada inválida por falha do Docker (prazo esgotado ou erro do daemon), não do N.

    Rodadas anteriores à classificação (07/12) têm o TimeoutExpired como falha_workload,
    e as anteriores à emenda de 07/12 têm o freio por falha da leitura do aquecimento
    (docker exec sob carga) como freio_memoria: a leitura reclassifica pelo texto do
    erro, sem alterar os arquivos. Freio por % livre baixo continua sendo capacidade.
    """
    if resumo.get("valida"):
        return False
    erro = str(resumo.get("erro_execucao") or "")
    return ("falha_infraestrutura" in (resumo.get("categorias_falha") or [])
            or bool(resumo.get("falha_docker"))
            or erro.startswith("TimeoutExpired")
            or "leitura da VM falhou no meio do aquecimento" in erro)


def duracao_com_recuperacao_oficial(resumo):
    """Duração da rodada como se a recuperação fosse a oficial (30 s)."""
    recuperacao = resumo.get("recuperacao_s") or RECUPERACAO_OFICIAL_S
    return resumo["duracao_rodada_s"] - (recuperacao - RECUPERACAO_OFICIAL_S)


def resumir(rodadas):
    celulas = {}
    for resumo in rodadas:
        chave = (resumo["backend"], resumo["n"])
        celulas.setdefault(chave, []).append(resumo)
    tabela = []
    for (backend, n), todas in sorted(celulas.items()):
        # Todas as tentativas são reportadas; as falhas de infraestrutura (Docker) não
        # contam na aprovação nem na duração média: a capacidade do N não foi avaliada nelas.
        itens = [r for r in todas if not falha_infraestrutura(r)] or todas
        infraestrutura = sum(map(falha_infraestrutura, todas))
        livres = [f for f in map(_fracao_livre, itens) if f is not None]
        picos = [f for f in map(_pico_host, itens) if f is not None]
        aquecimentos = [f for f in map(_fracao_aquecimento, itens) if f is not None]
        validas_r = [r for r in itens if r.get("valida")]
        livres_validas = [f for f in map(_fracao_livre, validas_r) if f is not None]
        dispersoes = [max(_janela(r).get("dispersao_inicio_ms", 0) or 0,
                          _janela(r).get("dispersao_fim_ms", 0) or 0) for r in itens]
        skews = [_janela(r)["dispersao_inicio_ms"] for r in itens
                 if _janela(r).get("dispersao_inicio_ms") is not None]
        sobreposicoes = [_janela(r)["sobreposicao_ms"] for r in itens
                         if _janela(r).get("sobreposicao_ms") is not None]
        validas = len(validas_r)
        motivos = sorted({("[infraestrutura] " if falha_infraestrutura(r) else "")
                          + (r.get("erro_validacao") or r.get("erro_execucao") or "")[:80]
                          for r in todas if not r.get("valida")} - {""})
        memoria_ok = memoria_aprovada(livres_validas, validas_r)
        consultas = [v for v in (_tempos_aquecimento(r).get("consulta_clientes_s") for r in itens)
                     if v is not None]
        leituras_vm = [v for v in (_tempos_aquecimento(r).get("leitura_vm_s") for r in itens)
                       if v is not None]
        margens = [v for v in (_tempos_aquecimento(r).get("margem_s") for r in itens)
                   if v is not None]
        tabela.append({
            "backend": backend, "n": n, "containers": 2 * n, "tentadas": len(todas),
            "validas": validas, "falhas_infraestrutura": infraestrutura,
            # Só as válidas: uma rodada interrompida (freio, falha) dura menos e puxaria a reta.
            "duracao_media_s": statistics.fmean(map(duracao_com_recuperacao_oficial,
                                                    validas_r or itens)),
            "recuperacao_max_s": max(r.get("recuperacao_s") or RECUPERACAO_OFICIAL_S
                                     for r in itens),
            "dispersao_max_ms": max(dispersoes) if dispersoes else None,
            "skew_inicio_mediana_ms": statistics.median(skews) if skews else None,
            "skew_inicio_max_ms": max(skews) if skews else None,
            "skew_acima_250_ms": sum(v > 250 for v in skews),
            "sobreposicao_min_ms": min(sobreposicoes) if sobreposicoes else None,
            "exploratorio": n > TETO_PARES_OFICIAL,
            "memoria_vm_livre_min": min(livres) if livres else None,
            "memoria_vm_aquecimento_min": min(aquecimentos) if aquecimentos else None,
            "aquecimento_validadas": sum(map(leitura_aquecimento_valida, validas_r)),
            "host_livre_pico_min": min(picos) if picos else None,   # só registro
            "aquecimento_consulta_max_s": max(consultas) if consultas else None,
            "aquecimento_leitura_vm_max_s": max(leituras_vm) if leituras_vm else None,
            "aquecimento_margem_min_s": min(margens) if margens else None,
            "get_s_mediana": statistics.median(
                [r["metricas"]["throughput"]["get_s_redis_agregado"] for r in itens
                 if r.get("metricas")] or [float("nan")]),
            # Falhas de infraestrutura ficam fora; qualquer outra inválida reprova.
            "aprovado": (validas == len(itens) >= RODADAS_POR_NIVEL and memoria_ok
                         and not all(map(falha_infraestrutura, itens))),
            "motivos": motivos,
        })
    return tabela


def _pct(fracao):
    return "?" if fracao is None else f"{100 * fracao:.0f}%"


def avaliar_nivel(rodadas, n, esperadas, anterior=0, proximo=0, sessao=None):
    """Decisão do bloco RP num nível, com TODAS as tentativas do backend (piloto e
    continuações). Falha de infraestrutura não é capacidade: a rodada é excluída (e o
    bloco a repõe). Devolve (código, mensagens, contagem).

    Códigos: 0 aprovado; 4 aprovado, mas a projeção freia o próximo N; 1 reprovado
    (VM abaixo do limite, freio do driver por % livre ou outra rodada inválida);
    3 sessão anormal (inclui freio cego); 5 faltam rodadas válidas (nenhuma reprovação).
    """
    mensagens = []
    do_n = [r for r in rodadas if r["n"] == n]
    infra = [r for r in do_n if falha_infraestrutura(r)]
    validas = [r for r in do_n if not falha_infraestrutura(r) and r.get("valida")]
    reprovadas = [r for r in do_n if not falha_infraestrutura(r) and not r.get("valida")]
    contagem = {"tentadas": len(do_n), "validas": len(validas), "infra": len(infra),
                "faltam": max(0, esperadas - len(validas))}
    if sessao is not None:
        status = sessao.get("status")
        if status == "freio_cego":
            mensagens.append(f"N={n}: FREIO CEGO: o /proc/meminfo do container não bate com o docker info")
            return 3, mensagens, contagem
        if status not in ("concluida", "concluida_com_invalidas", "freio_memoria"):
            mensagens.append(f"N={n}: sessão terminou com status {status}")
            return 3, mensagens, contagem
    livres = [_fracao_livre(r) for r in validas]
    sem_aquecimento = sum(not leitura_aquecimento_valida(r) for r in validas)
    motivos = sorted({("[falha de infraestrutura, excluída] " if falha_infraestrutura(r) else "")
                      + (r.get("erro_validacao") or r.get("erro_execucao") or "")[:90]
                      for r in infra + reprovadas} - {""})
    conhecidos = [v for v in livres if v is not None]
    mensagens.append(
        f"N={n}: tentadas={len(do_n)} válidas={len(validas)} falhas de infraestrutura={len(infra)} "
        f"VM livre mín={_pct(min(conhecidos)) if conhecidos else '?'} "
        f"leitura do aquecimento validada em {len(validas) - sem_aquecimento}/{len(validas)}"
        + (f" (sem ela: ociosas − {100 * FOLGA_SEM_AQUECIMENTO:.0f} p.p.)" if sem_aquecimento else "")
        + (f" motivos: {'; '.join(motivos)}" if motivos else ""))
    if reprovadas:
        freio = any(r.get("freio_memoria") for r in reprovadas)
        mensagens.append(f"N={n}: " + ("FREIO DE MEMÓRIA do driver (VM abaixo do limite): a escalada para aqui"
                                       if freio else "rodada inválida que não é de infraestrutura: N reprovado"))
        return 1, mensagens, contagem
    if len(conhecidos) != len(livres):
        mensagens.append(f"N={n}: rodada válida sem leitura da VM: N NÃO aprovado (fail-closed)")
        return 1, mensagens, contagem
    if conhecidos and min(conhecidos) < MEMORIA_VM_LIVRE_MIN:
        mensagens.append(f"N={n}: VM livre {_pct(min(conhecidos))} < {_pct(MEMORIA_VM_LIVRE_MIN)}: "
                         "capacidade atingida")
        return 1, mensagens, contagem
    if len(validas) < esperadas:
        mensagens.append(
            f"N={n}: faltam {esperadas - len(validas)} rodada(s) válida(s)"
            + (f"; {len(infra)} FALHA(S) DE INFRAESTRUTURA (Docker), não capacidade: excluída(s)"
               if infra else ""))
        return 5, mensagens, contagem
    if proximo and anterior:
        atual = [pico_estimado(r) for r in validas]
        antes = [pico_estimado(r) for r in rodadas if r["n"] == anterior and r.get("valida")
                 and not falha_infraestrutura(r)]
        if None in atual or not antes or None in antes:
            mensagens.append(f"N={n}: sem o pico da VM em {anterior} ou {n}: FREIO, não sobe")
            return 4, mensagens, contagem
        por_par = (min(antes) - min(atual)) / (n - anterior)
        projetada = min(atual) - por_par * (proximo - n)
        mensagens.append(f"N={n}: VM livre no pico projetada para N={proximo}: {_pct(projetada)} "
                         f"({100 * por_par:.2f} p.p. por par; freio abaixo de "
                         f"{_pct(MEMORIA_VM_PROJETADA_MIN)})")
        if projetada < MEMORIA_VM_PROJETADA_MIN:
            return 4, mensagens, contagem
    return 0, mensagens, contagem


def n_maximo(tabela):
    """Maior N aprovado em todos os backends, sem nenhum N menor reprovado (até o teto)."""
    backends = sorted({linha["backend"] for linha in tabela})
    maximo = None
    niveis = sorted({linha["n"] for linha in tabela if not linha["exploratorio"]})
    for n in niveis:
        linhas = [l for l in tabela if l["n"] == n]
        if len(linhas) != len(backends) or not all(l["aprovado"] for l in linhas):
            break
        maximo = n
    return maximo


def ajustar_duracao(tabela, backend=None):
    """duração(N) = a + b·N; sem backend, usa o pior backend em cada N."""
    por_n = {}
    for linha in tabela:
        if backend is None or linha["backend"] == backend:
            por_n[linha["n"]] = max(por_n.get(linha["n"], 0), linha["duracao_media_s"])
    xs, ys = list(por_n), list(por_n.values())
    if len(xs) == 1:
        return ys[0], 0.0
    media_x, media_y = statistics.fmean(xs), statistics.fmean(ys)
    b = (sum((x - media_x) * (y - media_y) for x, y in zip(xs, ys))
         / sum((x - media_x) ** 2 for x in xs))
    return media_y - b * media_x, b


def rodada_referencia_sysbench(backend, n, pessimista=False):
    """Duração prevista (s) da rodada Redis de N pares pelo Sysbench com 2N containers.

    Abaixo de 8 containers usa o valor de 8 (o menor medido; conservador).
    """
    medidos = SYSBENCH_MEDIDO[backend]
    containers = max(2 * n, min(medidos))
    if containers not in medidos:
        raise ValueError(f"sem medida do Sysbench para {containers} containers")
    duracao, limpeza = medidos[containers]
    return (duracao + limpeza + EXTRA_NOMINAL_REDIS_S
            + (EXTRA_EXEC_POR_PAR_S * n if pessimista else 0.0))


def estimar_campanha(niveis, duracao_por_backend):
    """duracao_por_backend: {backend: função n -> s}. 2 sessões por backend (ABBA)."""
    por_backend = {}
    for backend, duracao in duracao_por_backend.items():
        bloco_s = sum(duracao(n) for n in niveis)
        sessao_s = PREPARO_SESSAO_S + BASELINE_SESSAO_S + BLOCOS_POR_SESSAO * bloco_s
        por_backend[backend] = {"rodadas_s": [round(duracao(n), 1) for n in niveis],
                                "bloco_min": bloco_s / 60, "sessao_h": sessao_s / 3600}
    sessoes_por_backend = SESSOES / len(por_backend)
    return {"niveis": list(niveis), "por_backend": por_backend,
            "campanha_h": sum(sessoes_por_backend * b["sessao_h"] for b in por_backend.values()),
            "rodadas_validas_previstas": 2 * 30 * len(niveis)}


def _imprimir_estimativa(texto, estimativa, sufixo=""):
    partes = [f"{backend}: rodadas {b['rodadas_s']} s, bloco {b['bloco_min']:.1f} min, "
              f"sessão {b['sessao_h']:.2f} h" for backend, b in estimativa["por_backend"].items()]
    print(f"Níveis {texto}: {'; '.join(partes)}; campanha ({SESSOES} sessões) "
          f"{estimativa['campanha_h']:.1f} h{sufixo}")


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pastas", nargs="*", type=Path)
    parser.add_argument("--conjuntos", nargs="*", default=[],
                        help="conjuntos de níveis, por exemplo 1,2,4,8 1,4,16,64")
    parser.add_argument("--json", type=Path, help="grava o resumo em JSON")
    parser.add_argument("--referencia-sysbench", action="store_true",
                        help="estimativa pelos tempos medidos do Sysbench (sem pastas)")
    avaliacao = parser.add_argument_group("decisão do bloco RP num nível (código de saída)")
    avaliacao.add_argument("--avaliar-nivel", type=int, metavar="N")
    avaliacao.add_argument("--backend")
    avaliacao.add_argument("--esperadas", type=int, default=RODADAS_POR_NIVEL)
    avaliacao.add_argument("--anterior", type=int, default=0, help="N aprovado anterior (projeção)")
    avaliacao.add_argument("--proximo", type=int, default=0, help="próximo N (projeção); 0 = sem")
    avaliacao.add_argument("--sessao", type=Path, help="pasta da sessão que acabou de rodar")
    args = parser.parse_args(argv)
    if args.avaliar_nivel is not None:
        if not args.backend:
            parser.error("--avaliar-nivel exige --backend")
        rodadas = [r for r in ler_rodadas(args.pastas) if r["backend"] == args.backend]
        sessao = None
        if args.sessao is not None:
            arquivo = args.sessao / "resultado_sessao.json"
            sessao = (json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.is_file()
                      else {"status": "sem resultado_sessao.json"})
        codigo, mensagens, contagem = avaliar_nivel(rodadas, args.avaliar_nivel, args.esperadas,
                                                    args.anterior, args.proximo, sessao)
        print("\n".join(mensagens))
        print("RESULTADO " + " ".join(f"{k}={v}" for k, v in contagem.items()))
        return codigo
    conjuntos = [[int(x) for x in texto.split(",")] for texto in args.conjuntos]
    if args.referencia_sysbench:
        estimativas = []
        for texto, niveis in zip(args.conjuntos, conjuntos):
            for pessimista in (False, True):
                estimativa = estimar_campanha(niveis, {
                    b: (lambda n, b=b, p=pessimista: rodada_referencia_sysbench(b, n, p))
                    for b in SYSBENCH_MEDIDO})
                estimativa["pessimista"] = pessimista
                estimativas.append(estimativa)
                _imprimir_estimativa(texto, estimativa,
                                     "  [pessimista]" if pessimista else "")
        if args.json:
            args.json.write_text(json.dumps({"referencia": "sysbench", "estimativas": estimativas},
                                            indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0
    if not args.pastas:
        parser.error("informe as pastas do piloto ou --referencia-sysbench")
    tabela = resumir(ler_rodadas(args.pastas))
    if not tabela:
        parser.error("nenhuma rodada encontrada nas pastas informadas")
    print("backend | N | containers | válidas | duração média com recuperação de 30 s (s) | skew início mediana/máx (ms) "
          "| skew > 250 ms | sobreposição mín (ms) | VM livre mín | VM no aquecimento (validadas) "
          "| host livre na carga (registro) | aquec. consulta/leitura máx, margem mín (s) "
          "| GET/s mediana "
          "| aprovado | motivos")
    for l in tabela:
        livre = "?" if l["memoria_vm_livre_min"] is None else f"{100 * l['memoria_vm_livre_min']:.0f}%"
        pico = "?" if l["host_livre_pico_min"] is None else f"{100 * l['host_livre_pico_min']:.0f}%"
        aquec = ("?" if l["memoria_vm_aquecimento_min"] is None
                 else f"{100 * l['memoria_vm_aquecimento_min']:.0f}%")
        aquec += f" ({l['aquecimento_validadas']}/{l['validas']})"
        tempos = "/".join("?" if l[c] is None else f"{l[c]:.2f}" for c in (
            "aquecimento_consulta_max_s", "aquecimento_leitura_vm_max_s"))
        margem = "?" if l["aquecimento_margem_min_s"] is None else f"{l['aquecimento_margem_min_s']:.2f}"
        infra = f" ({l['falhas_infraestrutura']} infra)" if l["falhas_infraestrutura"] else ""
        print(f"{l['backend']} | {l['n']} | {l['containers']} | {l['validas']}/{l['tentadas']}{infra} "
              f"| {l['duracao_media_s']:.0f} | {l['skew_inicio_mediana_ms']}/{l['skew_inicio_max_ms']} "
              f"| {l['skew_acima_250_ms']} | {l['sobreposicao_min_ms']} | {livre} | {aquec} | {pico} "
              f"| {tempos}, {margem} "
              f"| {'-' if l['get_s_mediana'] != l['get_s_mediana'] else round(l['get_s_mediana'])} "
              f"| {'EXPLORATÓRIO' if l['exploratorio'] else 'SIM' if l['aprovado'] else 'NÃO'} "
              f"| {'; '.join(l['motivos'])}")
    maximo = n_maximo(tabela)
    print(f"N máximo aprovado em todos os backends: {maximo}")
    ajustes = {}
    for backend in sorted({l["backend"] for l in tabela}):
        a, b = ajustes[backend] = ajustar_duracao(tabela, backend)
        print(f"Duração por rodada ajustada ({backend}): {a:.0f} s + {b:.1f} s × N")
    print("[ESTIMATIVA] fora dos N medidos a reta é extrapolação.")
    estimativas = []
    for texto, niveis in zip(args.conjuntos, conjuntos):
        estimativa = estimar_campanha(niveis, {
            backend: (lambda n, a=a, b=b: a + b * n) for backend, (a, b) in ajustes.items()})
        estimativa["dentro_da_capacidade"] = maximo is not None and max(niveis) <= maximo
        estimativas.append(estimativa)
        _imprimir_estimativa(texto, estimativa,
                             "" if estimativa["dentro_da_capacidade"] else "  [ACIMA DA CAPACIDADE]")
    if args.json:
        args.json.write_text(json.dumps({"tabela": tabela, "n_maximo": maximo,
                                         "duracao_s": {k: {"a": a, "b": b}
                                                       for k, (a, b) in ajustes.items()},
                                         "estimativas": estimativas},
                                        indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
