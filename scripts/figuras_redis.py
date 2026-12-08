#!/usr/bin/env python3
"""Figuras dos resultados pré-registrados da campanha Redis.

Lê somente os CSV gravados por `scripts/analise_redis.py` (análise congelada)
em `resultados/redis/` e desenha as figuras no mesmo estilo do relatório
Sysbench: Okabe-Ito (L-DVMM azul, círculo cheio, linha contínua; L-QEMU
laranja, quadrado vazado, linha tracejada), deslocamento horizontal de ±0,08,
IC 95% bootstrap e painel de diferença quando há comparação pré-registrada.
Não recalcula nenhuma estatística. PNG (200 dpi) e SVG sem data, com
`svg.hashsalt` fixo: saídas idênticas byte a byte entre execuções.
"""

import argparse
import csv
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BACKENDS = ("L-DVMM", "L-QEMU")
CORES = {"L-DVMM": "#0072B2", "L-QEMU": "#E69F00"}
MARCADORES = {"L-DVMM": "o", "L-QEMU": "s"}
LINHAS = {"L-DVMM": "-", "L-QEMU": "--"}
PREENCHIDO = {"L-DVMM": True, "L-QEMU": False}
DESLOCAMENTO = {"L-DVMM": -0.08, "L-QEMU": 0.08}
COR_DIFERENCA = "#333333"
DPI_FIGURA = 200
KIB_POR_MIB = 1024.0


def estilo_backend(backend):
    cor = CORES[backend]
    return {"color": cor, "marker": MARCADORES[backend], "linestyle": LINHAS[backend],
            "markerfacecolor": cor if PREENCHIDO[backend] else "white",
            "markeredgecolor": cor, "markeredgewidth": 1.5}


def pyplot(hashsalt):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["svg.hashsalt"] = hashsalt
    return plt


def salvar_figura(fig, caminho_sem_ext):
    for ext in ("png", "svg"):
        fig.savefig(f"{caminho_sem_ext}.{ext}", dpi=DPI_FIGURA,
                    metadata=None if ext == "png" else {"Date": None})


def eixo(ax):
    ax.grid(True, color="#e5e5e5", linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)


def _barras(ys, infs, sups):
    # max(0, ·): com amostras constantes o quantil pode diferir da média no último bit.
    return [[max(0.0, y - i) for y, i in zip(ys, infs)],
            [max(0.0, s - y) for y, s in zip(ys, sups)]]


def grafico(plt, saida, nome, titulo, rotulo_y, series, diferenca=None, simples=None,
            nota="Barras: IC 95% bootstrap da média (29 ou 30 rodadas por ponto)"):
    """series: [(backend, Ns, médias, IC inf, IC sup)]; diferenca: (rótulo, Ns, dif,
    inf, sup) num painel inferior com a linha do zero; simples: idem, sozinha."""
    niveis = sorted({n for s in series for n in s[1]} if series else set(simples[1]))
    pos = {n: i for i, n in enumerate(niveis)}
    if diferenca:
        fig, (ax, axd) = plt.subplots(2, 1, figsize=(6.4, 6.2), sharex=True,
                                      gridspec_kw={"height_ratios": [2.2, 1]})
    else:
        fig, ax = plt.subplots(figsize=(6.4, 4.6))
        axd = None
    for backend, xs, ys, infs, sups in series:
        ax.errorbar([pos[x] + DESLOCAMENTO[backend] for x in xs], ys,
                    yerr=_barras(ys, infs, sups), markersize=6, linewidth=1.8,
                    elinewidth=1.2, capsize=4, alpha=0.85, label=backend,
                    **estilo_backend(backend))
    if simples:
        rotulo, xs, ys, infs, sups = simples
        ax.errorbar([pos[x] for x in xs], ys, yerr=_barras(ys, infs, sups),
                    color=COR_DIFERENCA, marker="o", markersize=6, linewidth=1.8,
                    elinewidth=1.2, capsize=4, alpha=0.85, label=rotulo)
        ax.axhline(0, color="#888888", linewidth=1)
    ax.set_ylabel(rotulo_y)
    ax.margins(y=0.08)
    eixo(ax)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, frameon=False,
              fontsize=9)
    fig.suptitle(titulo, fontsize=11)
    base = ax
    if axd is not None:
        rotulo, xs, ys, infs, sups = diferenca
        axd.errorbar([pos[x] for x in xs], ys, yerr=_barras(ys, infs, sups),
                     color=COR_DIFERENCA, marker="D", markersize=5, linewidth=1.5,
                     elinewidth=1.2, capsize=4, alpha=0.85)
        axd.axhline(0, color="#888888", linewidth=1)
        axd.set_ylabel(rotulo, fontsize=9)
        axd.margins(y=0.15)
        eixo(axd)
        base = axd
    base.set_xticks(range(len(niveis)))
    base.set_xticklabels([str(n) for n in niveis])
    base.set_xlim(-0.5, len(niveis) - 0.5)
    base.set_xlabel("N (pares cliente/servidor; 2N containers)")
    fig.text(0.01, 0.01, nota, fontsize=7, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    salvar_figura(fig, Path(saida) / nome)
    plt.close(fig)
    return [f"{nome}.png", f"{nome}.svg"]


def ler_csv(caminho):
    with Path(caminho).open(newline="", encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


def _f(valor):
    return float(valor) if valor not in (None, "") else None


def series_resumo(resumo, metrica, escala=1.0):
    series = []
    for backend in BACKENDS:
        r = sorted((x for x in resumo if x["metrica"] == metrica and x["backend"] == backend
                    and x["n"] not in ("", "0")), key=lambda x: int(x["N"]))
        if r:
            series.append((backend, [int(x["N"]) for x in r],
                           *([_f(x[k]) / escala for x in r]
                             for k in ("media", "ic95_inf", "ic95_sup"))))
    return series


def figuras(entrada, saida):
    entrada, saida = Path(entrada), Path(saida)
    resumo = ler_csv(entrada / "resumo_backend_N.csv")
    comp = ler_csv(entrada / "comparacoes_primarias.csv")
    escala = ler_csv(entrada / "escalabilidade.csv")
    plt = pyplot("figuras_redis")
    mil = 1000.0
    dif = ("L-DVMM − L-QEMU (mil GET/s)", [int(c["N"]) for c in comp],
           *([_f(c[k]) / mil for c in comp]
             for k in ("diferenca_media", "diferenca_ic95_inf", "diferenca_ic95_sup")))
    nota_dif = ("Barras: IC 95% bootstrap (29 ou 30 rodadas por ponto). "
                "Painel inferior: L-DVMM − L-QEMU, com IC 95% e linha do zero")
    arquivos = []
    arquivos += grafico(plt, saida, "fig_get_agregado", "GET/s agregado por N",
                        "GET/s agregado (mil operações/s)",
                        series_resumo(resumo, "get_s_redis_agregado", mil),
                        diferenca=dif, nota=nota_dif)
    arquivos += grafico(plt, saida, "fig_diferenca_get",
                        "GET/s agregado: diferença L-DVMM − L-QEMU",
                        "Diferença de médias (mil GET/s)", [], simples=dif,
                        nota="Barras: IC 95% bootstrap da diferença (29–30 + 29–30 rodadas)")
    arquivos += grafico(plt, saida, "fig_get_por_par", "GET/s por par por N",
                        "GET/s por par (mil operações/s)",
                        series_resumo(resumo, "get_s_redis_por_par", mil))
    series_escala = []
    for backend in BACKENDS:
        r = sorted((x for x in escala if x["backend"] == backend), key=lambda x: int(x["N"]))
        if r:
            series_escala.append((backend, [int(x["N"]) for x in r],
                                  *([_f(x[k]) for x in r] for k in
                                    ("escala_get_s_vs_N1", "escala_ic95_inf",
                                     "escala_ic95_sup"))))
    arquivos += grafico(plt, saida, "fig_escalabilidade",
                        "GET/s agregado relativo ao N=1 do mesmo backend",
                        "GET/s agregado / GET/s em N=1 (adimensional)", series_escala,
                        nota="Barras: IC 95% bootstrap da razão de médias")
    arquivos += grafico(plt, saida, "fig_cpu_host", "CPU total do host na janela de medição",
                        "CPU total média (%)",
                        series_resumo(resumo, "cpu_total_media_pct_carga"))
    arquivos += grafico(plt, saida, "fig_ram_queda",
                        "Queda de RAM disponível do host durante a medição",
                        "Média do baseline − mínimo na medição (MiB)",
                        series_resumo(resumo, "queda_ram_kib_carga", KIB_POR_MIB))
    return arquivos


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--entrada", type=Path, default=RAIZ / "resultados/redis")
    parser.add_argument("--saida", type=Path, default=None,
                        help="padrão: a mesma pasta da entrada")
    args = parser.parse_args(argv)
    saida = args.saida or args.entrada
    saida.mkdir(parents=True, exist_ok=True)
    arquivos = figuras(args.entrada, saida)
    print(f"{len(arquivos)} arquivos de figura em {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
