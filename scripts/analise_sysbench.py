#!/usr/bin/env python3
"""Análise da campanha Sysbench pelo plano congelado.

Implementa protocolo/sysbench/PROTOCOLO_SYSBENCH.md, seção 6 (plano de análise, D20),
com o ajuste da emenda 3 (seção 10.3, D24: N = 1, 4, 16, 64; Holm k = 4).
Só lê dados/oficial/; não altera nada em dados/ nem em config/.

Uso:
    python3 scripts/analise_sysbench.py [--dados DIR] [--saida DIR]
"""

import argparse
import csv
import json
import math
import platform
import statistics
import subprocess
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from scipy import stats

try:
    from . import verificar_agregado_independente as verificador
except ImportError:  # execução direta: python3 scripts/analise_sysbench.py
    import verificar_agregado_independente as verificador


RAIZ = Path(__file__).resolve().parent.parent
JANELA_EPS = verificador.JANELA            # índices 11..70 (seção 6, métrica primária)
JANELA_HOST_S = (10, 70)                   # início da carga +10 s até +70 s (seção 6, RQ3)
SEMENTE_BOOTSTRAP = 20261206               # semente mestra S (D19), registrada nas saídas
REAMOSTRAGENS = 10000
NIVEL_IC = 0.95
REFERENCIA = "L-QEMU"                      # diferença = L-DVMM − L-QEMU; relativa a L-QEMU
BACKENDS = ("L-DVMM", "L-QEMU")
TOLERANCIA_SOMA = 1e-6
CPUS_LOGICAS = tuple(f"cpu{i}_pct" for i in range(12))

# Métricas por rodada: (coluna, rótulo, unidade).
METRICAS = (
    ("eps_agregado", "EPS agregado (primária)", "eventos/s"),
    ("eps_por_worker", "EPS por worker (secundária)", "eventos/s"),
    ("cpu_total_media_pct", "CPU total do host, média na janela de carga", "%"),
    ("cpu_total_delta_pp", "CPU total: janela de carga − baseline da rodada", "p.p."),
    ("cpu_logica_max_media_pct", "CPU lógica mais ocupada, média na janela", "%"),
    ("ram_disp_media_mib", "RAM disponível, média na janela", "MiB"),
    ("ram_disp_min_mib", "RAM disponível, mínima na janela", "MiB"),
    ("ram_disp_media_delta_mib", "RAM disponível média: janela − baseline da rodada", "MiB"),
    ("ram_disp_min_delta_mib", "RAM disponível mínima: janela − baseline da rodada", "MiB"),
    ("swapin_paginas", "Swap-in na janela de carga", "páginas"),
    ("swapout_paginas", "Swap-out na janela de carga", "páginas"),
)


class FalhaAnalise(RuntimeError):
    """Os dados não têm a estrutura esperada pelo plano."""


# ---------------------------------------------------------------- leitura

def _ler_json(caminho):
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def descobrir_sessoes(raiz_dados):
    """Sessões com categoria "oficial" (seção 6: o campo uso é legado)."""
    sessoes = []
    for pasta in sorted(Path(raiz_dados).iterdir()):
        arquivo = pasta / "configuracao_usada.json"
        if not pasta.is_dir() or not arquivo.exists():
            continue
        config = _ler_json(arquivo)
        if config.get("categoria") != "oficial":
            continue
        sessao = config.get("sessao") or {}
        sessoes.append({
            "pasta": pasta,
            "sessao_id": sessao.get("sessao_id"),
            "backend": config.get("backend_declarado"),
            "semente": config.get("semente"),
        })
    if not sessoes:
        raise FalhaAnalise(f"nenhuma sessão oficial em {raiz_dados}")
    return sessoes


def eps_da_rodada(pasta, n):
    """EPS agregado a partir dos logs brutos e checagem da identidade da soma.

    Agregado por índice = soma dos N workers; métrica = média dos 60 agregados
    (seção 6). Por linearidade, isso é igual à soma das médias por worker; a
    função confere essa igualdade em toda rodada.
    """
    logs = sorted(Path(pasta).glob("container_*.log"))
    if len(logs) != n:
        raise verificador.FalhaVerificacao(f"{pasta}: {len(logs)} logs para N={n}")
    workers = [verificador.ler_worker(log) for log in logs]
    agregados = [sum(w[s] for w in workers) for s in JANELA_EPS]
    eps_agregado = statistics.fmean(agregados)
    soma_medias = sum(statistics.fmean(w[s] for s in JANELA_EPS) for w in workers)
    if abs(eps_agregado - soma_medias) > TOLERANCIA_SOMA * max(1.0, abs(eps_agregado)):
        raise FalhaAnalise(
            f"{pasta}: média dos agregados {eps_agregado} != soma das médias {soma_medias}")
    return eps_agregado, soma_medias


def janela_host(pasta, inicio_s=JANELA_HOST_S[0], fim_s=JANELA_HOST_S[1]):
    """Amostras periódicas do host com monotonic em (carga+inicio_s, carga+fim_s].

    Cada amostra cobre o segundo anterior, então o intervalo semiaberto pega
    exatamente os 60 s de +10 a +70 a partir do evento janela_carga_inicio.
    """
    pasta = Path(pasta)
    with (pasta / "eventos_host.csv").open(newline="", encoding="utf-8") as arquivo:
        inicios = [int(e["monotonic_ns"]) for e in csv.DictReader(arquivo)
                   if e["evento"] == "janela_carga_inicio"]
    if len(inicios) != 1:
        raise FalhaAnalise(f"{pasta}: esperado 1 evento janela_carga_inicio")
    a = inicios[0] + inicio_s * 1_000_000_000
    b = inicios[0] + fim_s * 1_000_000_000
    with (pasta / "host.csv").open(newline="", encoding="utf-8") as arquivo:
        return [linha for linha in csv.DictReader(arquivo)
                if linha.get("tipo_amostra") == "periodica"
                and linha.get("monotonic_ns") and a < int(linha["monotonic_ns"]) <= b]


def metricas_host(pasta):
    amostras = janela_host(pasta)
    if not amostras:
        raise FalhaAnalise(f"{pasta}: nenhuma amostra do host na janela de carga")
    cpu = [float(x["cpu_total_pct"]) for x in amostras]
    por_cpu = {c: statistics.fmean(float(x[c]) for x in amostras) for c in CPUS_LOGICAS}
    ram = [int(x["ram_disponivel_kib"]) / 1024 for x in amostras]
    base = _ler_json(Path(pasta) / "baseline_host.json")["baseline_rodada"]["resumo"]
    base_cpu = base["cpu_pct"]["cpu_total_pct"]["media"]
    base_ram_media = base["ram_disponivel_kib"]["media"] / 1024
    base_ram_min = base["ram_disponivel_kib"]["minimo"] / 1024
    resultado = {
        "amostras_host": len(amostras),
        "cpu_total_media_pct": statistics.fmean(cpu),
        "cpu_total_baseline_pct": base_cpu,
        "cpu_logica_max_media_pct": max(por_cpu.values()),
        "ram_disp_media_mib": statistics.fmean(ram),
        "ram_disp_min_mib": min(ram),
        "ram_disp_media_baseline_mib": base_ram_media,
        "ram_disp_min_baseline_mib": base_ram_min,
        "swapin_paginas": sum(int(x["pswpin_delta_paginas"] or 0) for x in amostras),
        "swapout_paginas": sum(int(x["pswpout_delta_paginas"] or 0) for x in amostras),
        "swapin_baseline_paginas": base["pswpin_delta_paginas"],
        "swapout_baseline_paginas": base["pswpout_delta_paginas"],
    }
    resultado["cpu_total_delta_pp"] = resultado["cpu_total_media_pct"] - base_cpu
    resultado["ram_disp_media_delta_mib"] = resultado["ram_disp_media_mib"] - base_ram_media
    resultado["ram_disp_min_delta_mib"] = resultado["ram_disp_min_mib"] - base_ram_min
    resultado.update(por_cpu)
    return resultado


def ler_rodadas(sessoes):
    """Uma linha por rodada, válida ou não (D7: nenhuma exclusão por resultado)."""
    linhas = []
    for sessao in sessoes:
        for pasta in sorted(sessao["pasta"].iterdir()):
            casamento = verificador.RE_RODADA.fullmatch(pasta.name)
            if not pasta.is_dir() or not casamento:
                continue
            n = int(casamento["n"])
            resultado = _ler_json(pasta / "resultado_rodada.json")
            sinc = _ler_json(pasta / "sincronizacao.json")
            linha = {
                "sessao_id": sessao["sessao_id"],
                "backend": sessao["backend"],
                "pasta_sessao": sessao["pasta"].name,
                "rodada": pasta.name,
                "bloco": int(pasta.name[5:7]),
                "N": n,
                "valida": resultado.get("valida") is True,
                "status": resultado.get("status"),
                "skew_ms": sinc.get("diferenca_primeiro_ultimo_inicio_ms"),
            }
            try:
                eps, soma = eps_da_rodada(pasta, n)
                linha.update(eps_agregado=eps, eps_por_worker=eps / n,
                             soma_medias_workers=soma)
                diag = sinc.get("eps_agregado_medio_diagnostico")
                if diag is not None and abs(round(eps, 3) - diag) > 0.0015:
                    raise FalhaAnalise(f"{pasta}: EPS {eps} difere do orquestrador {diag}")
            except verificador.FalhaVerificacao as erro:
                if linha["valida"]:
                    raise FalhaAnalise(f"rodada marcada válida sem logs completos: {erro}")
                linha["erro_eps"] = str(erro)
            try:
                linha.update(metricas_host(pasta))
            except (OSError, KeyError, ValueError, FalhaAnalise) as erro:
                if linha["valida"]:
                    raise
                linha["erro_host"] = str(erro)
            linhas.append(linha)
    return linhas


# ------------------------------------------------------------ estatística

def _rng(rotulo):
    """Gerador determinístico: semente fixa + rótulo da estimativa."""
    return np.random.default_rng([SEMENTE_BOOTSTRAP, zlib.crc32(rotulo.encode("utf-8"))])


def _percentis(valores):
    alfa = (1 - NIVEL_IC) / 2
    return float(np.quantile(valores, alfa)), float(np.quantile(valores, 1 - alfa))


def ic_bootstrap_media(valores, rotulo, reamostragens=REAMOSTRAGENS):
    """IC percentil da média, reamostrando rodadas com reposição."""
    x = np.asarray(valores, dtype=float)
    if len(x) == 0:
        return None, None
    rng = _rng(rotulo)
    medias = x[rng.integers(0, len(x), size=(reamostragens, len(x)))].mean(axis=1)
    return _percentis(medias)


def resumo(valores, rotulo):
    x = [float(v) for v in valores]
    if not x:
        return {"n": 0, "media": None, "dp": None, "mediana": None,
                "ic_inf": None, "ic_sup": None}
    inf, sup = ic_bootstrap_media(x, rotulo)
    return {
        "n": len(x),
        "media": statistics.fmean(x),
        "dp": statistics.stdev(x) if len(x) > 1 else 0.0,
        "mediana": statistics.median(x),
        "ic_inf": inf,
        "ic_sup": sup,
    }


def holm(pvalores):
    """Ajuste de Holm-Bonferroni; None passa direto (teste não aplicável)."""
    indices = [i for i, p in enumerate(pvalores) if p is not None]
    k = len(indices)
    ajustados = list(pvalores)
    maximo = 0.0
    for posicao, i in enumerate(sorted(indices, key=lambda j: pvalores[j])):
        maximo = max(maximo, min(1.0, (k - posicao) * pvalores[i]))
        ajustados[i] = maximo
    return ajustados


def comparar(a, b, rotulo, reamostragens=REAMOSTRAGENS):
    """a = L-DVMM, b = L-QEMU. Diferença a − b e relativa a b, com IC bootstrap."""
    xa, xb = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ma, mb = float(xa.mean()), float(xb.mean())
    rng = _rng(rotulo)
    ba = xa[rng.integers(0, len(xa), size=(reamostragens, len(xa)))].mean(axis=1)
    bb = xb[rng.integers(0, len(xb), size=(reamostragens, len(xb)))].mean(axis=1)
    dif_inf, dif_sup = _percentis(ba - bb)
    saida = {
        "media_L-DVMM": ma, "media_L-QEMU": mb, "n_L-DVMM": len(xa), "n_L-QEMU": len(xb),
        "diferenca": ma - mb, "dif_ic_inf": dif_inf, "dif_ic_sup": dif_sup,
        "dif_rel_pct": None, "rel_ic_inf": None, "rel_ic_sup": None,
        "welch_t": None, "welch_gl": None, "welch_p": None,
        "mw_u": None, "mw_p": None, "observacao": "",
    }
    if mb != 0 and np.all(bb != 0):
        saida["dif_rel_pct"] = (ma - mb) / mb * 100
        saida["rel_ic_inf"], saida["rel_ic_sup"] = _percentis((ba - bb) / bb * 100)
    constante = np.ptp(np.concatenate([xa, xb])) == 0
    if constante:
        saida["observacao"] = "valores constantes nos dois grupos; testes não aplicáveis"
        return saida
    welch = stats.ttest_ind(xa, xb, equal_var=False)
    va, vb = xa.var(ddof=1) / len(xa), xb.var(ddof=1) / len(xb)
    gl = (va + vb) ** 2 / (va ** 2 / (len(xa) - 1) + vb ** 2 / (len(xb) - 1)) \
        if (va + vb) > 0 else None
    mw = stats.mannwhitneyu(xa, xb, alternative="two-sided")
    saida.update(welch_t=float(welch.statistic), welch_gl=gl, welch_p=float(welch.pvalue),
                 mw_u=float(mw.statistic), mw_p=float(mw.pvalue))
    return saida


def razao_medias(num, den, rotulo, reamostragens=REAMOSTRAGENS):
    """Razão de médias (num/den) com IC bootstrap, reamostrando cada grupo."""
    xn, xd = np.asarray(num, dtype=float), np.asarray(den, dtype=float)
    rng = _rng(rotulo)
    bn = xn[rng.integers(0, len(xn), size=(reamostragens, len(xn)))].mean(axis=1)
    bd = xd[rng.integers(0, len(xd), size=(reamostragens, len(xd)))].mean(axis=1)
    inf, sup = _percentis(bn / bd)
    return float(xn.mean() / xd.mean()), inf, sup


# ------------------------------------------------------------------ análise

def _validas(linhas, **filtro):
    return [l for l in linhas if l["valida"] and all(l[k] == v for k, v in filtro.items())]


def niveis(linhas):
    return sorted({l["N"] for l in linhas})


def tabela_resumo(linhas):
    saida = []
    for metrica, rotulo, unidade in METRICAS:
        for backend in BACKENDS:
            for n in niveis(linhas):
                valores = [l[metrica] for l in _validas(linhas, backend=backend, N=n)]
                saida.append({"metrica": metrica, "descricao": rotulo, "unidade": unidade,
                              "backend": backend, "N": n,
                              **resumo(valores, f"resumo|{metrica}|{backend}|{n}")})
    return saida


def tabela_comparacoes(linhas):
    """L-DVMM vs L-QEMU em cada N; Holm sobre os k = len(N) testes de cada métrica."""
    saida = []
    for metrica, rotulo, unidade in METRICAS:
        familia = []
        for n in niveis(linhas):
            a = [l[metrica] for l in _validas(linhas, backend="L-DVMM", N=n)]
            b = [l[metrica] for l in _validas(linhas, backend="L-QEMU", N=n)]
            if not a or not b:
                continue
            familia.append({"metrica": metrica, "descricao": rotulo, "unidade": unidade,
                            "N": n, **comparar(a, b, f"comparacao|{metrica}|{n}")})
        for chave in ("welch_p", "mw_p"):
            for linha, p in zip(familia, holm([f[chave] for f in familia])):
                linha[chave + "_holm"] = p
        for linha in familia:
            linha["k_holm"] = sum(f["welch_p"] is not None for f in familia)
        saida.extend(familia)
    return saida


def tabela_rq4(linhas):
    """Tendência em N por backend: escala do agregado e eficiência por worker vs N=1."""
    saida = []
    for backend in BACKENDS:
        base = [l["eps_agregado"] for l in _validas(linhas, backend=backend, N=1)]
        if not base:
            continue
        for n in niveis(linhas):
            agreg = [l["eps_agregado"] for l in _validas(linhas, backend=backend, N=n)]
            worker = [l["eps_por_worker"] for l in _validas(linhas, backend=backend, N=n)]
            esc, esc_inf, esc_sup = razao_medias(agreg, base, f"rq4|escala|{backend}|{n}")
            efi, efi_inf, efi_sup = razao_medias(worker, base, f"rq4|eficiencia|{backend}|{n}")
            saida.append({"backend": backend, "N": n, "n_rodadas": len(agreg),
                          "escala_agregado_vs_N1": esc, "escala_ic_inf": esc_inf,
                          "escala_ic_sup": esc_sup,
                          "eficiencia_worker_vs_N1": efi, "eficiencia_ic_inf": efi_inf,
                          "eficiencia_ic_sup": efi_sup})
    return saida


METRICAS_SESSAO = ("eps_agregado", "eps_por_worker", "cpu_total_media_pct",
                   "ram_disp_media_mib")
PARES_SESSAO = (("L-DVMM", "sessao-1", "sessao-4"), ("L-QEMU", "sessao-2", "sessao-3"))


def tabela_sessoes(linhas):
    """Sessão como bloco: médias por sessão (descritivo, sem teste)."""
    por_sessao, diferencas = [], []
    sessoes = sorted({(l["sessao_id"], l["backend"]) for l in linhas})
    for metrica in METRICAS_SESSAO:
        for sessao_id, backend in sessoes:
            for n in niveis(linhas):
                v = [l[metrica] for l in _validas(linhas, sessao_id=sessao_id, N=n)]
                por_sessao.append({"metrica": metrica, "sessao_id": sessao_id,
                                   "backend": backend, "N": n, "n": len(v),
                                   "media": statistics.fmean(v) if v else None,
                                   "dp": statistics.stdev(v) if len(v) > 1 else None})
        for backend, s1, s2 in PARES_SESSAO:
            for n in niveis(linhas):
                a = [l[metrica] for l in _validas(linhas, sessao_id=s1, N=n)]
                b = [l[metrica] for l in _validas(linhas, sessao_id=s2, N=n)]
                if not a or not b:
                    continue
                ma, mb = statistics.fmean(a), statistics.fmean(b)
                diferencas.append({"metrica": metrica, "backend": backend, "N": n,
                                   "sessao_a": s1, "media_a": ma, "sessao_b": s2,
                                   "media_b": mb, "diferenca_b_menos_a": mb - ma,
                                   "dif_rel_pct": (mb - ma) / ma * 100 if ma else None})
    return por_sessao, diferencas


def tabela_skew(linhas):
    saida = []
    grupos = [(b, None) for b in BACKENDS] + sorted(
        {(l["backend"], l["sessao_id"]) for l in linhas})
    for backend, sessao_id in grupos:
        for n in niveis(linhas):
            v = [l["skew_ms"] for l in linhas if l["backend"] == backend and l["N"] == n
                 and (sessao_id is None or l["sessao_id"] == sessao_id)
                 and l["skew_ms"] is not None]
            if v:
                saida.append({"backend": backend, "sessao_id": sessao_id or "todas",
                              "N": n, "n": len(v), "min_ms": min(v),
                              "mediana_ms": statistics.median(v), "max_ms": max(v)})
    return saida


def tabela_cpu_logica(linhas):
    saida = []
    for backend in BACKENDS:
        for n in niveis(linhas):
            v = _validas(linhas, backend=backend, N=n)
            if v:
                saida.append({"backend": backend, "N": n, "n": len(v), **{
                    c.replace("_pct", ""): statistics.fmean(l[c] for l in v)
                    for c in CPUS_LOGICAS}})
    return saida


def contagem(linhas):
    saida = []
    for backend in BACKENDS:
        for n in niveis(linhas):
            todas = [l for l in linhas if l["backend"] == backend and l["N"] == n]
            saida.append({"backend": backend, "N": n, "rodadas": len(todas),
                          "validas": sum(l["valida"] for l in todas),
                          "invalidas": sum(not l["valida"] for l in todas)})
    return saida


# ------------------------------------------------------------------- saídas

def _fmt(v, casas=3):
    if v is None:
        return ""
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        return f"{v:.{casas}f}" if abs(v) >= 1e-3 or v == 0 else f"{v:.3e}"
    return str(v)


def escrever_csv(caminho, linhas):
    campos = []
    for linha in linhas:
        campos.extend(c for c in linha if c not in campos)
    with Path(caminho).open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos)
        escritor.writeheader()
        for linha in linhas:
            escritor.writerow({c: _fmt(linha.get(c), 6) for c in campos})


def _tabela_md(cabecalho, linhas):
    texto = ["| " + " | ".join(cabecalho) + " |",
             "|" + "|".join("---" for _ in cabecalho) + "|"]
    texto += ["| " + " | ".join(str(c) for c in linha) + " |" for linha in linhas]
    return "\n".join(texto)


def _p(v):
    if v is None:
        return "n/a"
    return "<0,001" if v < 0.001 else f"{v:.3f}".replace(".", ",")


def _n(v, casas=1):
    if v is None:
        return "n/a"
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def escrever_markdown(caminho, meta, cont, resumo_, comp, rq4, sess_dif, skew):
    partes = [
        "# Tabelas da análise Sysbench",
        "",
        f"Geradas por `scripts/analise_sysbench.py` no commit `{meta['commit']}` "
        f"(worktree limpa: {meta['worktree_limpa']}) em {meta['gerado_em_utc']}.",
        f"Bootstrap percentil, {meta['reamostragens']} reamostragens por rodada, "
        f"semente {meta['semente_bootstrap']}. Diferença = L-DVMM − L-QEMU; "
        "relativa a L-QEMU. Holm sobre os 4 N de cada métrica.",
        "",
        "## Contagem de rodadas",
        "",
        _tabela_md(["Backend", "N", "Rodadas", "Válidas", "Inválidas"],
                   [[c["backend"], c["N"], c["rodadas"], c["validas"], c["invalidas"]]
                    for c in cont]),
    ]
    for metrica, rotulo, unidade in METRICAS:
        linhas = [r for r in resumo_ if r["metrica"] == metrica]
        casas = 2 if unidade in ("%", "p.p.") else 1
        partes += ["", f"## {rotulo} ({unidade})", "",
                   _tabela_md(["Backend", "N", "n", "Média", "DP", "Mediana", "IC 95%"],
                              [[r["backend"], r["N"], r["n"], _n(r["media"], casas),
                                _n(r["dp"], casas), _n(r["mediana"], casas),
                                f"[{_n(r['ic_inf'], casas)}; {_n(r['ic_sup'], casas)}]"]
                               for r in linhas])]
        linhas_c = [c for c in comp if c["metrica"] == metrica]
        partes += ["", "Comparação L-DVMM vs L-QEMU:", "",
                   _tabela_md(["N", "Diferença", "IC 95%", "Dif. rel. (%)", "IC 95% (%)",
                               "Welch p", "Welch p (Holm)", "MW p", "MW p (Holm)"],
                              [[c["N"], _n(c["diferenca"], casas),
                                f"[{_n(c['dif_ic_inf'], casas)}; {_n(c['dif_ic_sup'], casas)}]",
                                _n(c["dif_rel_pct"], 2),
                                f"[{_n(c['rel_ic_inf'], 2)}; {_n(c['rel_ic_sup'], 2)}]",
                                _p(c["welch_p"]), _p(c["welch_p_holm"]),
                                _p(c["mw_p"]), _p(c["mw_p_holm"])] for c in linhas_c])]
    partes += ["", "## RQ4: tendência em N (razões de médias em relação ao N=1 do mesmo backend)",
               "", _tabela_md(["Backend", "N", "Escala do agregado", "IC 95%",
                               "Eficiência por worker", "IC 95%"],
                              [[r["backend"], r["N"], _n(r["escala_agregado_vs_N1"], 3),
                                f"[{_n(r['escala_ic_inf'], 3)}; {_n(r['escala_ic_sup'], 3)}]",
                                _n(r["eficiencia_worker_vs_N1"], 3),
                                f"[{_n(r['eficiencia_ic_inf'], 3)}; {_n(r['eficiencia_ic_sup'], 3)}]"]
                               for r in rq4])]
    partes += ["", "## Sessão como bloco (descritivo, sem teste)", "",
               _tabela_md(["Métrica", "Backend", "N", "Sessão A", "Média A", "Sessão B",
                           "Média B", "B − A", "B − A (%)"],
                          [[d["metrica"], d["backend"], d["N"], d["sessao_a"],
                            _n(d["media_a"], 2), d["sessao_b"], _n(d["media_b"], 2),
                            _n(d["diferenca_b_menos_a"], 2), _n(d["dif_rel_pct"], 2)]
                           for d in sess_dif])]
    partes += ["", "## Skew de início (ms)", "",
               _tabela_md(["Backend", "Sessão", "N", "n", "Mín.", "Mediana", "Máx."],
                          [[s["backend"], s["sessao_id"], s["N"], s["n"], _n(s["min_ms"], 2),
                            _n(s["mediana_ms"], 2), _n(s["max_ms"], 2)] for s in skew])]
    Path(caminho).write_text("\n".join(partes) + "\n", encoding="utf-8")


# Okabe-Ito: azul e laranja distinguíveis por daltônicos; além da cor, cada backend tem
# marcador e estilo de linha próprios, e um deslocamento horizontal pequeno, para que as
# duas séries apareçam mesmo quando os valores coincidem.
CORES = {"L-DVMM": "#0072B2", "L-QEMU": "#E69F00"}
MARCADORES = {"L-DVMM": "o", "L-QEMU": "s"}
LINHAS = {"L-DVMM": "-", "L-QEMU": "--"}
PREENCHIDO = {"L-DVMM": True, "L-QEMU": False}
DESLOCAMENTO = {"L-DVMM": -0.08, "L-QEMU": 0.08}
COR_DIFERENCA = "#333333"
DPI_FIGURA = 200


def estilo_backend(backend):
    """Argumentos de errorbar/plot do backend (cor, marcador, linha, preenchimento)."""
    cor = CORES[backend]
    return {"color": cor, "marker": MARCADORES[backend], "linestyle": LINHAS[backend],
            "markerfacecolor": cor if PREENCHIDO[backend] else "white",
            "markeredgecolor": cor, "markeredgewidth": 1.5}


def salvar_figura(fig, caminho_sem_ext):
    """PNG (dpi >= 200) e SVG sem data, com hashsalt fixado por quem chama."""
    for ext in ("png", "svg"):
        fig.savefig(f"{caminho_sem_ext}.{ext}", dpi=DPI_FIGURA,
                    metadata=None if ext == "png" else {"Date": None})


def figuras(saida, resumo_, rq4, comp):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["svg.hashsalt"] = "analise_sysbench"   # SVG reprodutível

    def eixo(ax):
        ax.grid(True, color="#e5e5e5", linewidth=0.8)
        ax.set_axisbelow(True)
        for lado in ("top", "right"):
            ax.spines[lado].set_visible(False)

    def barras(ys, infs, sups):
        return [[y - i for y, i in zip(ys, infs)], [s - y for y, s in zip(ys, sups)]]

    def grafico(nome, titulo, rotulo_y, series, diferenca=None, simples=None,
                nota="Barras: IC 95% bootstrap da média (30 rodadas por ponto)"):
        """series: (backend, Ns, médias, IC inf, IC sup); diferenca: (rótulo, Ns, dif, inf, sup)
        num painel inferior com a linha do zero; simples: idem, como figura de uma série."""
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
                        yerr=barras(ys, infs, sups), markersize=6, linewidth=1.8,
                        elinewidth=1.2, capsize=4, alpha=0.85, label=backend,
                        **estilo_backend(backend))
        if simples:
            rotulo, xs, ys, infs, sups = simples
            ax.errorbar([pos[x] for x in xs], ys, yerr=barras(ys, infs, sups),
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
            axd.errorbar([pos[x] for x in xs], ys, yerr=barras(ys, infs, sups),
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
        base.set_xlabel("N (containers simultâneos)")
        fig.text(0.01, 0.01, nota, fontsize=7, color="#555555")
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        salvar_figura(fig, Path(saida) / nome)
        plt.close(fig)
        return [f"{nome}.png", f"{nome}.svg"]

    def series_resumo(metrica):
        series = []
        for backend in BACKENDS:
            r = sorted((x for x in resumo_ if x["metrica"] == metrica
                        and x["backend"] == backend and x["n"]), key=lambda x: x["N"])
            if r:
                series.append((backend, [x["N"] for x in r], [x["media"] for x in r],
                               [x["ic_inf"] for x in r], [x["ic_sup"] for x in r]))
        return series

    def dif_comp(metrica, rotulo, relativa=True):
        campos = (("dif_rel_pct", "rel_ic_inf", "rel_ic_sup") if relativa
                  else ("diferenca", "dif_ic_inf", "dif_ic_sup"))
        d = sorted((c for c in comp if c["metrica"] == metrica and c[campos[0]] is not None),
                   key=lambda c: c["N"])
        if not d:
            return None
        return (rotulo, [c["N"] for c in d], *([c[k] for c in d] for k in campos))

    nota_dif = ("Barras: IC 95% bootstrap (30 rodadas por ponto). "
                "Painel inferior: L-DVMM − L-QEMU, com IC 95% e linha do zero")
    arquivos = []
    arquivos += grafico("fig_eps_agregado", "EPS agregado por N", "EPS agregado (eventos/s)",
                        series_resumo("eps_agregado"),
                        diferenca=dif_comp("eps_agregado", "L-DVMM − L-QEMU (%)"),
                        nota=nota_dif)
    arquivos += grafico("fig_eps_por_worker", "EPS por worker por N",
                        "EPS por worker (eventos/s)", series_resumo("eps_por_worker"),
                        diferenca=dif_comp("eps_por_worker", "L-DVMM − L-QEMU (%)"),
                        nota=nota_dif)
    series_efi = []
    for backend in BACKENDS:
        r = sorted((x for x in rq4 if x["backend"] == backend), key=lambda x: x["N"])
        if r:
            series_efi.append((backend, [x["N"] for x in r],
                               [x["eficiencia_worker_vs_N1"] for x in r],
                               [x["eficiencia_ic_inf"] for x in r],
                               [x["eficiencia_ic_sup"] for x in r]))
    arquivos += grafico("fig_eficiencia_worker", "Eficiência por worker relativa ao N=1",
                        "EPS por worker / EPS agregado em N=1 (adimensional)", series_efi)
    dif = dif_comp("eps_agregado", "L-DVMM − L-QEMU")
    if dif:
        arquivos += grafico(
            "fig_diferenca_eps", "EPS agregado: diferença relativa L-DVMM − L-QEMU",
            "Diferença relativa a L-QEMU (%)", [], simples=dif,
            nota="Barras: IC 95% bootstrap da diferença relativa (30 + 30 rodadas por ponto)")
    arquivos += grafico("fig_cpu_host", "CPU total do host na janela de carga",
                        "CPU total média (%)", series_resumo("cpu_total_media_pct"),
                        diferenca=dif_comp("cpu_total_media_pct", "L-DVMM − L-QEMU (p.p.)",
                                           relativa=False),
                        nota=nota_dif)
    arquivos += grafico("fig_ram_host", "RAM disponível mínima na janela de carga",
                        "RAM disponível mínima (MiB)", series_resumo("ram_disp_min_mib"))
    return arquivos


def metadados(raiz_dados, sessoes):
    def git(*args):
        try:
            return subprocess.run(["git", "-C", str(RAIZ), *args], capture_output=True,
                                  text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None
    import matplotlib
    import scipy
    status = git("status", "--porcelain", "--untracked-files=normal")
    return {
        "gerado_em_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": git("rev-parse", "--short", "HEAD"),
        "worktree_limpa": status == "" if status is not None else None,
        "dados": str(raiz_dados),
        "sessoes": [{"sessao_id": s["sessao_id"], "backend": s["backend"],
                     "pasta": s["pasta"].name, "semente": s["semente"]} for s in sessoes],
        "semente_bootstrap": SEMENTE_BOOTSTRAP,
        "reamostragens": REAMOSTRAGENS,
        "nivel_ic": NIVEL_IC,
        "janela_eps": [JANELA_EPS[0], JANELA_EPS[-1]],
        "janela_host_s_apos_janela_carga_inicio": list(JANELA_HOST_S),
        "diferenca": "L-DVMM − L-QEMU; relativa a L-QEMU",
        "python": platform.python_version(),
        "numpy": np.__version__, "scipy": scipy.__version__,
        "matplotlib": matplotlib.__version__,
    }


def analisar(raiz_dados, saida, gerar_figuras=True):
    raiz_dados, saida = Path(raiz_dados), Path(saida)
    sessoes = descobrir_sessoes(raiz_dados)
    linhas = ler_rodadas(sessoes)
    saida.mkdir(parents=True, exist_ok=True)
    meta = metadados(raiz_dados, sessoes)
    cont = contagem(linhas)
    resumo_ = tabela_resumo(linhas)
    comp = tabela_comparacoes(linhas)
    rq4 = tabela_rq4(linhas)
    sess, sess_dif = tabela_sessoes(linhas)
    skew = tabela_skew(linhas)
    escrever_csv(saida / "rodadas.csv", linhas)
    escrever_csv(saida / "contagem.csv", cont)
    escrever_csv(saida / "resumo_backend_N.csv", resumo_)
    escrever_csv(saida / "comparacoes_backend.csv", comp)
    escrever_csv(saida / "rq4_tendencia_N.csv", rq4)
    escrever_csv(saida / "sessoes.csv", sess)
    escrever_csv(saida / "sessoes_diferencas.csv", sess_dif)
    escrever_csv(saida / "skew.csv", skew)
    escrever_csv(saida / "cpu_logica.csv", tabela_cpu_logica(linhas))
    escrever_markdown(saida / "tabelas.md", meta, cont, resumo_, comp, rq4, sess_dif, skew)
    meta["figuras"] = figuras(saida, resumo_, rq4, comp) if gerar_figuras else []
    meta["rodadas"] = len(linhas)
    meta["rodadas_validas"] = sum(l["valida"] for l in linhas)
    (saida / "metadados.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False)
                                          + "\n", encoding="utf-8")
    return meta, linhas


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dados", type=Path, default=RAIZ / "dados/oficial/testes_basicos")
    parser.add_argument("--saida", type=Path, default=RAIZ / "resultados/sysbench")
    parser.add_argument("--sem-figuras", action="store_true")
    args = parser.parse_args(argv)
    try:
        meta, linhas = analisar(args.dados, args.saida, not args.sem_figuras)
    except (FalhaAnalise, verificador.FalhaVerificacao) as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    print(f"{meta['rodadas']} rodadas lidas ({meta['rodadas_validas']} válidas); "
          f"saídas em {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
