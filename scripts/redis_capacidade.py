#!/usr/bin/env python3
"""Resume o piloto de capacidade Redis e estima a duração da campanha.

Uso (da raiz do repositório):
    python3 -B -m scripts.redis_capacidade dados/piloto/redis/<pasta> [...] \
        --conjuntos 1,2,4,8 1,4,16,64

Lê as pastas de sessão do driver Redis (resultado_rodada.json de cada rodada) e
imprime, por backend e N: rodadas válidas, motivos, duração média, alinhamento
e memória livre da VM. Depois ajusta duração(N) = a + b·N (mínimos quadrados) e
estima a campanha para os conjuntos de níveis pedidos.

Tudo aqui é [PROPOSTA]: os critérios de capacidade são decisão da Sarah.
"""

import argparse
import json
import statistics
from pathlib import Path

# [PROPOSTA] critérios do piloto de capacidade.
RODADAS_POR_NIVEL = 2
MEMORIA_VM_LIVRE_MIN = 0.20      # MemAvailable/MemTotal depois de criar os 2N containers
BLOCOS_POR_SESSAO = 15
SESSOES = 4                      # ABBA: 2 sessões × 15 blocos = 30 por condição
# [ESTIMATIVA] reboot + checklist + 300 s de assentamento + preflight + conferências.
PREPARO_SESSAO_S = 15 * 60
BASELINE_SESSAO_S = 60


def ler_rodadas(pastas):
    rodadas = []
    for pasta in pastas:
        pasta = Path(pasta)
        configuracao = json.loads((pasta / "configuracao_sessao.json").read_text(encoding="utf-8"))
        backend = configuracao["backend_declarado"]
        for arquivo in sorted(pasta.glob("rodada_*/resultado_rodada.json")):
            resumo = json.loads(arquivo.read_text(encoding="utf-8"))
            resumo["backend"] = backend
            resumo["sessao"] = pasta.name
            rodadas.append(resumo)
    return rodadas


def _fracao_livre(resumo):
    memoria = resumo.get("memoria_vm_pos_preparo") or {}
    total, livre = memoria.get("memtotal_kib"), memoria.get("memavailable_kib")
    return livre / total if total and livre is not None else None


def _janela(resumo):
    return resumo.get("janela_vm") or resumo.get("diagnostico_janela") or {}


def resumir(rodadas):
    celulas = {}
    for resumo in rodadas:
        chave = (resumo["backend"], resumo["n"])
        celulas.setdefault(chave, []).append(resumo)
    tabela = []
    for (backend, n), itens in sorted(celulas.items()):
        livres = [f for f in map(_fracao_livre, itens) if f is not None]
        dispersoes = [max(_janela(r).get("dispersao_inicio_ms", 0) or 0,
                          _janela(r).get("dispersao_fim_ms", 0) or 0) for r in itens]
        validas = sum(bool(r.get("valida")) for r in itens)
        motivos = sorted({(r.get("erro_validacao") or r.get("erro_execucao") or "")[:80]
                          for r in itens if not r.get("valida")} - {""})
        memoria_ok = bool(livres) and min(livres) >= MEMORIA_VM_LIVRE_MIN
        tabela.append({
            "backend": backend, "n": n, "containers": 2 * n, "tentadas": len(itens),
            "validas": validas,
            "duracao_media_s": statistics.fmean(r["duracao_rodada_s"] for r in itens),
            "dispersao_max_ms": max(dispersoes) if dispersoes else None,
            "memoria_vm_livre_min": min(livres) if livres else None,
            "get_s_mediana": statistics.median(
                [r["metricas"]["throughput"]["get_s_redis_agregado"] for r in itens
                 if r.get("metricas")] or [float("nan")]),
            "aprovado": validas == len(itens) >= RODADAS_POR_NIVEL and memoria_ok,
            "motivos": motivos,
        })
    return tabela


def n_maximo(tabela):
    """Maior N aprovado em todos os backends, sem nenhum N menor reprovado."""
    backends = sorted({linha["backend"] for linha in tabela})
    maximo = None
    niveis = sorted({linha["n"] for linha in tabela})
    for n in niveis:
        linhas = [l for l in tabela if l["n"] == n]
        if len(linhas) != len(backends) or not all(l["aprovado"] for l in linhas):
            break
        maximo = n
    return maximo


def ajustar_duracao(tabela):
    """duração(N) = a + b·N, pelo pior backend em cada N."""
    por_n = {}
    for linha in tabela:
        por_n[linha["n"]] = max(por_n.get(linha["n"], 0), linha["duracao_media_s"])
    xs, ys = list(por_n), list(por_n.values())
    if len(xs) == 1:
        return ys[0], 0.0
    media_x, media_y = statistics.fmean(xs), statistics.fmean(ys)
    b = (sum((x - media_x) * (y - media_y) for x, y in zip(xs, ys))
         / sum((x - media_x) ** 2 for x in xs))
    return media_y - b * media_x, b


def estimar_campanha(niveis, a, b):
    bloco_s = sum(a + b * n for n in niveis)
    sessao_s = PREPARO_SESSAO_S + BASELINE_SESSAO_S + BLOCOS_POR_SESSAO * bloco_s
    return {"niveis": list(niveis), "bloco_min": bloco_s / 60,
            "sessao_h": sessao_s / 3600, "campanha_h": SESSOES * sessao_s / 3600,
            "rodadas_validas_previstas": 2 * 30 * len(niveis)}


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pastas", nargs="+", type=Path)
    parser.add_argument("--conjuntos", nargs="*", default=[],
                        help="conjuntos de níveis, por exemplo 1,2,4,8 1,4,16,64")
    parser.add_argument("--json", type=Path, help="grava o resumo em JSON")
    args = parser.parse_args(argv)
    tabela = resumir(ler_rodadas(args.pastas))
    if not tabela:
        parser.error("nenhuma rodada encontrada nas pastas informadas")
    print("backend | N | containers | válidas | duração média (s) | dispersão máx (ms) "
          "| VM livre mín | GET/s mediana | aprovado | motivos")
    for l in tabela:
        livre = "?" if l["memoria_vm_livre_min"] is None else f"{100 * l['memoria_vm_livre_min']:.0f}%"
        print(f"{l['backend']} | {l['n']} | {l['containers']} | {l['validas']}/{l['tentadas']} "
              f"| {l['duracao_media_s']:.0f} | {l['dispersao_max_ms']} | {livre} "
              f"| {'-' if l['get_s_mediana'] != l['get_s_mediana'] else round(l['get_s_mediana'])} "
              f"| {'SIM' if l['aprovado'] else 'NÃO'} "
              f"| {'; '.join(l['motivos'])}")
    maximo = n_maximo(tabela)
    print(f"N máximo aprovado em todos os backends: {maximo}")
    a, b = ajustar_duracao(tabela)
    print(f"Duração por rodada ajustada: {a:.0f} s + {b:.1f} s × N")
    estimativas = []
    for texto in args.conjuntos:
        niveis = [int(x) for x in texto.split(",")]
        estimativa = estimar_campanha(niveis, a, b)
        estimativa["dentro_da_capacidade"] = maximo is not None and max(niveis) <= maximo
        estimativas.append(estimativa)
        print(f"Níveis {texto}: bloco {estimativa['bloco_min']:.0f} min, sessão "
              f"{estimativa['sessao_h']:.1f} h, campanha ({SESSOES} sessões) "
              f"{estimativa['campanha_h']:.1f} h"
              f"{'' if estimativa['dentro_da_capacidade'] else '  [ACIMA DA CAPACIDADE]'}")
    if args.json:
        args.json.write_text(json.dumps({"tabela": tabela, "n_maximo": maximo,
                                         "duracao_s": {"a": a, "b": b},
                                         "estimativas": estimativas},
                                        indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
