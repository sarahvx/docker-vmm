#!/usr/bin/env python3
"""Análises exploratórias (não pré-registradas) da campanha Redis.

Complementa `scripts/analise_redis.py` (análise congelada), sem alterá-la:
reutiliza a leitura das rodadas, o bootstrap com semente fixa (20270101 +
rótulo) e a correção de Holm daquele script. Grava em
`resultados/redis/exploratoria/`. Tudo aqui foi escolhido depois de ver os
resultados primários e serve para avaliar robustez, não para confirmar.

E1  Diferença relativa e IC de Bonferroni (98,75 %) do GET/s agregado.
E2  Sessão: médias por sessão, estimativa ABBA, pares de sessões vizinhas,
    degrau entre as metades e sessão como unidade (gl = 2).
E3  Tendência no tempo dentro da sessão (%/h).
E4  RQ4: variação do GET/s agregado a partir de N=4.
E5  Latência recalculada a partir das tabelas de percentis (.txt) do memtier.
E6  RQ3 com comparação entre backends (CPU e RAM do host), Welch + Holm.
E7  RAM do host: N=1 → N=32, carryover pelo N anterior, curva da rodada N=32.
E8  Alinhamento: skew de início, sobreposição e oscilação do relógio da VM.
E9  Sensibilidade do GET/s agregado: sem a 1ª rodada de cada sessão; sem as
    rodadas com CPU do host atípica; diferença de medianas.
E10 Rodadas inválidas: motivo e valores recalculados (só descritivo).
"""

import argparse
import csv
import json
import math
import platform
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import scipy
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analise_redis as primaria  # noqa: E402
import figuras_redis as fig  # noqa: E402
import redis_latencia as lat  # noqa: E402

RAIZ = primaria.RAIZ
NIVEIS = primaria.NIVEIS_OFICIAIS
BACKENDS = primaria.BACKENDS
K_COMPARACOES = len(NIVEIS)
NIVEL_BONFERRONI = 1 - (1 - primaria.NIVEL_IC) / K_COMPARACOES      # 0,9875
FUSO = timezone(timedelta(hours=-3))
ORDEM_SESSOES = ("redis-sessao-1", "redis-sessao-2", "redis-sessao-3", "redis-sessao-4")
SESSOES_A = ("redis-sessao-1", "redis-sessao-4")      # L-DVMM (ABBA)
SESSOES_B = ("redis-sessao-2", "redis-sessao-3")      # L-QEMU
NOME_CURTO = {s: f"S{i}" for i, s in enumerate(ORDEM_SESSOES, 1)}
CHAVES_ABBA = ("abba", "par_S1_S2", "par_S4_S3", "degrau_2a_metade")
ARQUIVO_LATENCIA = "medicao-latencia_GET_command_run_1.txt"
# O .txt do memtier imprime o valor com 2 casas (ms) e o JSON com 3: a conferência
# aceita meia unidade de cada arredondamento.
FOLGA_LATENCIA_MS = 0.005 + 0.0005
LIMITE_SKEW_MS = 250
LIMITE_OSCILACAO_MS = 50
CPU_ATIPICA_PP = 2.0          # E9: acima da mediana da condição + 2 p.p.
KIB = 1024.0
N_CURVA = 32
METRICAS_SESSAO = (           # (coluna, relativa?)
    ("get_s_redis_agregado", True),
    ("cpu_total_media_pct_carga", False),
    ("queda_ram_mib", False),
)
METRICAS_RQ3 = (              # (coluna, rótulo, unidade)
    ("cpu_total_media_pct_carga", "CPU total média na medição", "%"),
    ("cpu_total_delta_pp", "CPU total: medição − baseline da rodada", "p.p."),
    ("queda_ram_mib", "Queda de RAM disponível na medição", "MiB"),
    ("ram_min_carga_mib", "RAM disponível mínima na medição", "MiB"),
    ("ram_residual_fim_rec_mib", "RAM no fim da recuperação − média do baseline", "MiB"),
    ("ram_baseline_mib", "RAM disponível média no baseline da rodada", "MiB"),
)


# ------------------------------------------------------------------ leitura

def _json(caminho):
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def _eventos(pasta):
    with (Path(pasta) / "eventos_host.csv").open(newline="", encoding="utf-8") as arquivo:
        eventos = {}
        for e in csv.DictReader(arquivo):
            eventos.setdefault(e["evento"], (int(e["epoch_ns"]), int(e["monotonic_ns"])))
        return eventos


def oscilacao_relogio_ms(pasta, n):
    """Mesma grandeza da guarda do driver (epoch − monotônico da VM nas bordas das
    duas fases de todos os clientes), recalculada a partir dos *-estado.json."""
    offsets = []
    for i in range(1, n + 1):
        for fase in ("aquecimento", "medicao"):
            e = _json(Path(pasta) / f"par-{i}" / f"{fase}-estado.json")
            offsets += [e["inicio_epoch_ns"] - e["inicio_monotonic_ns"],
                        e["fim_epoch_ns"] - e["fim_monotonic_ns"]]
    return (max(offsets) - min(offsets)) / 1e6


def latencia_txt(pasta, n):
    """p50/p99 agregados a partir das tabelas de percentis (.txt) dos N pares, com as
    funções congeladas de redis_latencia (ler_hgrm, contagens, somar, percentil,
    faixa_resolucao). Conferência por par contra o JSON do memtier com folga de
    FOLGA_LATENCIA_MS e contagem de operações igual ao ops_get do par."""
    histogramas, p99_pares, falhas = [], [], []
    for i in range(1, n + 1):
        pasta_par = Path(pasta) / f"par-{i}"
        medicao = _json(pasta_par / "metricas.json")["fases"]["medicao"]
        hist = lat.contagens(lat.ler_hgrm((pasta_par / ARQUIVO_LATENCIA).read_text(
            encoding="utf-8")))
        for nome, q in (("p50", 0.50), ("p99", 0.99)):
            minimo, maximo = lat.faixa_resolucao(hist, q)
            ref = medicao[f"{nome}_ms"]
            if not minimo - FOLGA_LATENCIA_MS <= ref <= maximo + FOLGA_LATENCIA_MS:
                falhas.append(f"par {i} {nome}")
        if sum(c for _, c in hist) != medicao["ops_get"]:
            falhas.append(f"par {i} operações")
        histogramas.append(hist)
        p99_pares.append(medicao["p99_ms"])
    soma = lat.somar(histogramas)
    return {"p50_ms_txt": lat.percentil(soma, 0.50), "p99_ms_txt": lat.percentil(soma, 0.99),
            "p99_ms_mediana_pares": statistics.median(p99_pares),
            "p99_ms_pior_par": max(p99_pares),
            "latencia_txt_conferida": not falhas, "latencia_txt_falhas": ";".join(falhas)}


def complementar(linhas, sessoes):
    """Acrescenta às linhas da análise congelada os campos usados aqui."""
    pastas = {s["sessao_id"]: Path(s["pasta"]) for s in sessoes}
    for linha in linhas:
        pasta = pastas[linha["sessao_id"]] / linha["rodada"]
        linha["pasta"] = pasta
        linha["pasta_sessao"] = pastas[linha["sessao_id"]].name
        n = linha["N"]
        medicao = _json(pasta / "par-1" / "metricas.json")["fases"]["medicao"]
        linha["inicio_medicao_epoch_ms"] = medicao["inicio_epoch_ms"]
        linha["oscilacao_relogio_ms"] = oscilacao_relogio_ms(pasta, n)
        linha["get_s_recalculado"] = sum(
            _json(pasta / f"par-{i}" / "metricas.json")["fases"]["medicao"][
                "get_bem_sucedidos_s"] for i in range(1, n + 1))
        linha["primeira_da_sessao"] = linha["n_anterior"] is None
        kib = {k: linha[k] for k in ("queda_ram_kib_carga", "ram_disponivel_min_kib_carga",
                                     "ram_disponivel_media_kib_baseline",
                                     "ram_disponivel_fim_recuperacao_kib")}
        linha["queda_ram_mib"] = (kib["queda_ram_kib_carga"] / KIB
                                  if kib["queda_ram_kib_carga"] is not None else None)
        linha["ram_min_carga_mib"] = (kib["ram_disponivel_min_kib_carga"] / KIB
                                      if kib["ram_disponivel_min_kib_carga"] is not None
                                      else None)
        linha["ram_baseline_mib"] = (kib["ram_disponivel_media_kib_baseline"] / KIB
                                     if kib["ram_disponivel_media_kib_baseline"] is not None
                                     else None)
        linha["ram_residual_fim_rec_mib"] = (
            (kib["ram_disponivel_fim_recuperacao_kib"] - kib["ram_disponivel_media_kib_baseline"])
            / KIB if None not in (kib["ram_disponivel_fim_recuperacao_kib"],
                                  kib["ram_disponivel_media_kib_baseline"]) else None)
        if linha["valida"]:
            linha.update(latencia_txt(pasta, n))
    inicio = {}
    for linha in linhas:
        s = linha["sessao_id"]
        inicio[s] = min(inicio.get(s, linha["inicio_medicao_epoch_ms"]),
                        linha["inicio_medicao_epoch_ms"])
    for linha in linhas:
        linha["horas_desde_inicio_sessao"] = (
            (linha["inicio_medicao_epoch_ms"] - inicio[linha["sessao_id"]]) / 3.6e6)
        linha["inicio_medicao_local"] = datetime.fromtimestamp(
            linha["inicio_medicao_epoch_ms"] / 1000, FUSO).strftime("%d/%m %H:%M:%S")
    return linhas


# ------------------------------------------------------------------ estatística

def _validas(linhas, **filtro):
    return [l for l in linhas if l["valida"] and all(l[k] == v for k, v in filtro.items())]


def _vals(linhas, metrica, **filtro):
    return [l[metrica] for l in _validas(linhas, **filtro) if l.get(metrica) is not None]


def _quantis(valores, nivel):
    alfa = (1 - nivel) / 2
    return float(np.quantile(valores, alfa)), float(np.quantile(valores, 1 - alfa))


def _boot(x, rng):
    x = np.asarray(x, dtype=float)
    return rng.choice(x, (primaria.REAMOSTRAGENS, len(x)), replace=True).mean(axis=1)


def welch(x, y):
    """Welch bilateral; None quando as duas amostras são constantes (ex.: p50 na grade
    de 0,01 ms), caso em que o teste não se aplica."""
    if len(set(x)) == 1 and len(set(y)) == 1:
        return None, None
    r = stats.ttest_ind(x, y, equal_var=False)
    return float(r.statistic), float(r.pvalue)


def comparar(x, y, rotulo, relativa=True):
    """Diferença x − y com IC 95% bootstrap (e relativa a y, em %), Welch."""
    rng = primaria._rng(rotulo)
    bx, by = _boot(x, rng), _boot(y, rng)
    mx, my = statistics.fmean(x), statistics.fmean(y)
    saida = {"n_L-DVMM": len(x), "n_L-QEMU": len(y), "media_L-DVMM": mx, "media_L-QEMU": my,
             "diferenca": mx - my}
    saida["dif_ic95_inf"], saida["dif_ic95_sup"] = _quantis(bx - by, primaria.NIVEL_IC)
    if relativa:
        saida["dif_rel_pct"] = (mx - my) / my * 100
        saida["rel_ic95_inf"], saida["rel_ic95_sup"] = _quantis((bx - by) / by * 100,
                                                                primaria.NIVEL_IC)
    saida["welch_t"], saida["welch_p"] = welch(x, y)
    return saida


def holm_em(registros, chave="welch_p", destino="welch_p_holm"):
    for registro, ajustado in zip(registros, primaria.holm([r[chave] for r in registros])):
        registro[destino] = ajustado
    return registros


def inclinacao(x, y):
    r = stats.linregress(x, y)
    t = float(stats.t.ppf(0.975, len(x) - 2))
    return float(r.slope), float(r.slope - t * r.stderr), float(r.slope + t * r.stderr)


# ------------------------------------------------------------------ E1

def tabela_bonferroni(linhas):
    """Repete as reamostragens da comparação primária (mesmo rótulo, mesma ordem de
    sorteio) e acrescenta a diferença relativa e o IC de Bonferroni."""
    saida = []
    for n in NIVEIS:
        x = np.asarray(_vals(linhas, "get_s_redis_agregado", backend="L-DVMM", N=n))
        y = np.asarray(_vals(linhas, "get_s_redis_agregado", backend="L-QEMU", N=n))
        rng = primaria._rng(f"comparacao_primaria|{n}")
        bx, by = _boot(x, rng), _boot(y, rng)
        dif, rel = bx - by, (bx - by) / by * 100
        mx, my = float(x.mean()), float(y.mean())
        linha = {"N": n, "n_L-DVMM": len(x), "n_L-QEMU": len(y), "diferenca": mx - my,
                 "dif_rel_pct": (mx - my) / my * 100, "nivel_bonferroni": NIVEL_BONFERRONI}
        linha["dif_ic95_inf"], linha["dif_ic95_sup"] = _quantis(dif, primaria.NIVEL_IC)
        linha["dif_ic_bonf_inf"], linha["dif_ic_bonf_sup"] = _quantis(dif, NIVEL_BONFERRONI)
        linha["rel_ic95_inf"], linha["rel_ic95_sup"] = _quantis(rel, primaria.NIVEL_IC)
        linha["rel_ic_bonf_inf"], linha["rel_ic_bonf_sup"] = _quantis(rel, NIVEL_BONFERRONI)
        saida.append(linha)
    return saida


# ------------------------------------------------------------------ E2

def estimativas_abba(m):
    abba = (m["redis-sessao-1"] + m["redis-sessao-4"]) / 2 - (
        m["redis-sessao-2"] + m["redis-sessao-3"]) / 2
    par_12 = m["redis-sessao-1"] - m["redis-sessao-2"]
    par_43 = m["redis-sessao-4"] - m["redis-sessao-3"]
    degrau = (m["redis-sessao-3"] + m["redis-sessao-4"]) / 2 - (
        m["redis-sessao-1"] + m["redis-sessao-2"]) / 2
    return {"abba": abba, "par_S1_S2": par_12, "par_S4_S3": par_43,
            "degrau_2a_metade": degrau,
            "ref_abba": (m["redis-sessao-2"] + m["redis-sessao-3"]) / 2,
            "ref_par_S1_S2": m["redis-sessao-2"], "ref_par_S4_S3": m["redis-sessao-3"],
            "ref_degrau_2a_metade": (m["redis-sessao-1"] + m["redis-sessao-2"]) / 2}


def sessao_como_unidade(m):
    a = [m[s] for s in SESSOES_A]
    b = [m[s] for s in SESSOES_B]
    dif = statistics.fmean(a) - statistics.fmean(b)
    var = (statistics.variance(a) + statistics.variance(b)) / 2
    ep = math.sqrt(var)                 # sqrt(var/2 + var/2)
    t = float(stats.t.ppf(0.975, 2))
    ref = statistics.fmean(b)
    return {"diferenca": dif, "ep": ep, "gl": 2, "ic_inf": dif - t * ep,
            "ic_sup": dif + t * ep, "dif_rel_pct": dif / ref * 100,
            "rel_ic_inf": (dif - t * ep) / ref * 100, "rel_ic_sup": (dif + t * ep) / ref * 100,
            "dp_entre_sessoes": math.sqrt(var)}


def tabela_sessoes(linhas):
    saida = []
    for metrica, _rel in METRICAS_SESSAO:
        for n in NIVEIS:
            for s in ORDEM_SESSOES:
                v = _vals(linhas, metrica, sessao_id=s, N=n)
                saida.append({"metrica": metrica, "N": n, "sessao": NOME_CURTO[s],
                              "backend": "L-DVMM" if s in SESSOES_A else "L-QEMU",
                              "n": len(v), "media": statistics.fmean(v),
                              "dp": statistics.stdev(v), "mediana": statistics.median(v),
                              "minimo": min(v), "maximo": max(v)})
    return saida


def tabela_abba(linhas):
    saida = []
    for metrica, relativa in METRICAS_SESSAO:
        for n in NIVEIS:
            por_sessao = {s: _vals(linhas, metrica, sessao_id=s, N=n) for s in ORDEM_SESSOES}
            m = {s: statistics.fmean(v) for s, v in por_sessao.items()}
            est = estimativas_abba(m)
            rng = primaria._rng(f"exploratoria|abba|{metrica}|{n}")
            boot = estimativas_abba({s: _boot(por_sessao[s], rng) for s in ORDEM_SESSOES})
            linha = {"metrica": metrica, "N": n,
                     **{f"media_{NOME_CURTO[s]}": m[s] for s in ORDEM_SESSOES}}
            for chave in CHAVES_ABBA:
                linha[chave] = est[chave]
                linha[chave + "_ic_inf"], linha[chave + "_ic_sup"] = _quantis(
                    boot[chave], primaria.NIVEL_IC)
                if relativa:
                    linha[chave + "_rel_pct"] = est[chave] / est["ref_" + chave] * 100
                    linha[chave + "_rel_ic_inf"], linha[chave + "_rel_ic_sup"] = _quantis(
                        boot[chave] / boot["ref_" + chave] * 100, primaria.NIVEL_IC)
            unidade = sessao_como_unidade(m)
            if not relativa:
                for k in ("dif_rel_pct", "rel_ic_inf", "rel_ic_sup"):
                    unidade.pop(k)
            linha.update({f"unidade_sessao_{k}": v for k, v in unidade.items()})
            saida.append(linha)
    return saida


# ------------------------------------------------------------------ E3

def tabela_tendencia(linhas):
    saida = []
    for s in ORDEM_SESSOES:
        for n in NIVEIS:
            v = _validas(linhas, sessao_id=s, N=n)
            x = [l["horas_desde_inicio_sessao"] for l in v]
            y = [l["get_s_redis_agregado"] for l in v]
            media = statistics.fmean(y)
            b, inf, sup = inclinacao(x, y)
            saida.append({"sessao": NOME_CURTO[s], "backend": v[0]["backend"], "N": n,
                          "n": len(v), "inicio_local": min(l["inicio_medicao_local"] for l in v),
                          "fim_local": max(l["inicio_medicao_local"] for l in v),
                          "inclinacao_pct_h": b / media * 100,
                          "ic95_inf_pct_h": inf / media * 100,
                          "ic95_sup_pct_h": sup / media * 100})
    return saida


# ------------------------------------------------------------------ E4

def tabela_rq4_desde_n4(linhas):
    saida = []
    for destino in (16, 32):
        boots, linha = {}, {"de_N": 4, "para_N": destino}
        rng = primaria._rng(f"exploratoria|rq4_desde_N4|{destino}")
        for backend in BACKENDS:
            a = _vals(linhas, "get_s_redis_agregado", backend=backend, N=4)
            b = _vals(linhas, "get_s_redis_agregado", backend=backend, N=destino)
            ba, bb = _boot(a, rng), _boot(b, rng)
            boots[backend] = (bb / ba - 1) * 100
            linha[f"{backend}_variacao_pct"] = (statistics.fmean(b) / statistics.fmean(a) - 1) * 100
            linha[f"{backend}_ic95_inf"], linha[f"{backend}_ic95_sup"] = _quantis(
                boots[backend], primaria.NIVEL_IC)
        linha["dif_pp"] = linha["L-DVMM_variacao_pct"] - linha["L-QEMU_variacao_pct"]
        linha["dif_ic95_inf"], linha["dif_ic95_sup"] = _quantis(
            boots["L-DVMM"] - boots["L-QEMU"], primaria.NIVEL_IC)
        saida.append(linha)
    return saida


# ------------------------------------------------------------------ E5

def tabela_latencia(linhas):
    resumo, comparacoes = [], []
    for metrica in ("p50_ms_txt", "p99_ms_txt", "p99_ms_mediana_pares", "p99_ms_pior_par"):
        for backend in BACKENDS:
            for n in NIVEIS:
                v = _vals(linhas, metrica, backend=backend, N=n)
                r = primaria.resumo(v, f"exploratoria|latencia|{metrica}|{backend}|{n}")
                resumo.append({"metrica": metrica, "backend": backend, "N": n, **r})
        bloco = []
        for n in NIVEIS:
            x = _vals(linhas, metrica, backend="L-DVMM", N=n)
            y = _vals(linhas, metrica, backend="L-QEMU", N=n)
            bloco.append({"metrica": metrica, "N": n,
                          **comparar(x, y, f"exploratoria|latencia_comp|{metrica}|{n}")})
        comparacoes += holm_em(bloco)
    return resumo, comparacoes


# ------------------------------------------------------------------ E6

def tabela_rq3(linhas):
    resumo, comparacoes = [], []
    for metrica, rotulo, unidade in METRICAS_RQ3:
        for backend in BACKENDS:
            for n in NIVEIS:
                v = _vals(linhas, metrica, backend=backend, N=n)
                r = primaria.resumo(v, f"exploratoria|rq3|{metrica}|{backend}|{n}")
                resumo.append({"metrica": metrica, "unidade": unidade, "backend": backend,
                               "N": n, **r})
        bloco = []
        for n in NIVEIS:
            x = _vals(linhas, metrica, backend="L-DVMM", N=n)
            y = _vals(linhas, metrica, backend="L-QEMU", N=n)
            bloco.append({"metrica": metrica, "unidade": unidade, "N": n,
                          **comparar(x, y, f"exploratoria|rq3_comp|{metrica}|{n}",
                                     relativa=False)})
        comparacoes += holm_em(bloco)
    return resumo, comparacoes


# ------------------------------------------------------------------ E7

def tabela_ram_n1_n32(linhas):
    """Mudança de N=1 para N=32 dentro de cada backend, com todas as válidas e sem a
    1ª rodada de cada sessão (a que encontra a VM recém-iniciada)."""
    saida = []
    for metrica, sem_primeira in ((m, f) for f in (False, True)
                                  for m in ("queda_ram_mib", "ram_min_carga_mib",
                                            "ram_residual_fim_rec_mib")):
        linha = {"metrica": metrica,
                 "rodadas": "sem 1ª da sessão" if sem_primeira else "todas válidas"}
        rng = primaria._rng(f"exploratoria|ram_n1_n32|{metrica}|{sem_primeira}")
        for backend in BACKENDS:
            a, b = ([l[metrica] for l in _validas(linhas, backend=backend, N=n)
                     if not (sem_primeira and l["primeira_da_sessao"])] for n in (1, 32))
            linha[f"{backend}_mudanca"] = statistics.fmean(b) - statistics.fmean(a)
            linha[f"{backend}_ic95_inf"], linha[f"{backend}_ic95_sup"] = _quantis(
                _boot(b, rng) - _boot(a, rng), primaria.NIVEL_IC)
        saida.append(linha)
    return saida


def tabela_ram_sessoes(linhas):
    saida = []
    for metrica in ("queda_ram_mib", "ram_baseline_mib", "ram_residual_fim_rec_mib"):
        for n in NIVEIS:
            linha = {"metrica": metrica, "N": n}
            for s in ORDEM_SESSOES:
                linha[NOME_CURTO[s]] = statistics.fmean(_vals(linhas, metrica, sessao_id=s, N=n))
            saida.append(linha)
    return saida


def tabela_carryover(linhas):
    saida = []
    for backend in BACKENDS:
        for n in NIVEIS:
            for anterior in (None, 1, 4, 16, 32):
                v = [l for l in _validas(linhas, backend=backend, N=n)
                     if l["n_anterior"] == anterior]
                if not v:
                    continue
                saida.append({
                    "backend": backend, "N": n,
                    "n_anterior": "1ª da sessão" if anterior is None else anterior,
                    "rodadas": len(v),
                    "get_s_media": statistics.fmean(l["get_s_redis_agregado"] for l in v),
                    "ram_baseline_mib_media": statistics.fmean(l["ram_baseline_mib"] for l in v),
                    "queda_ram_mib_media": statistics.fmean(l["queda_ram_mib"] for l in v),
                    "residual_fim_rec_mib_media": statistics.fmean(
                        l["ram_residual_fim_rec_mib"] for l in v)})
    return saida


def curva_ram(pasta):
    eventos = _eventos(pasta)
    t0 = eventos["janela_carga_inicio"][1]
    base = statistics.fmean(
        int(x["ram_disponivel_kib"]) / KIB for x in _amostras(pasta)
        if eventos["baseline_rodada_inicio"][1] <= int(x["monotonic_ns"])
        <= eventos["baseline_rodada_fim"][1])
    return [((int(x["monotonic_ns"]) - t0) / 1e9, int(x["ram_disponivel_kib"]) / KIB - base)
            for x in _amostras(pasta)]


def _amostras(pasta):
    with (Path(pasta) / "host.csv").open(newline="", encoding="utf-8") as arquivo:
        return [x for x in csv.DictReader(arquivo)
                if x.get("tipo_amostra") == "periodica" and x.get("monotonic_ns")]


def curvas_ram(linhas, n=N_CURVA):
    """Mediana, por segundo inteiro relativo ao início da medição, do delta de RAM
    disponível (vs. média do baseline da rodada) nas rodadas N=32 de cada sessão."""
    saida = []
    for s in ORDEM_SESSOES:
        por_segundo = {}
        for l in _validas(linhas, sessao_id=s, N=n):
            for t, d in curva_ram(l["pasta"]):
                por_segundo.setdefault(round(t), []).append(d)
        for t in sorted(por_segundo):
            if len(por_segundo[t]) >= 10:
                saida.append({"sessao": NOME_CURTO[s], "t_s": t,
                              "rodadas": len(por_segundo[t]),
                              "delta_mib_mediana": statistics.median(por_segundo[t])})
    return saida


def eventos_medianos(linhas, n=N_CURVA):
    """Tempos medianos (s, relativos ao início da medição) dos eventos da rodada."""
    nomes = ("baseline_rodada_inicio", "inicio_criacao_recursos",
             "fim_comando_liberar_aquecimento", "janela_carga_fim", "recuperacao_inicio",
             "recuperacao_fim")
    tempos = {k: [] for k in nomes}
    for l in _validas(linhas, N=n):
        e = _eventos(l["pasta"])
        for k in nomes:
            tempos[k].append((e[k][1] - e["janela_carga_inicio"][1]) / 1e9)
    return {k: statistics.median(v) for k, v in tempos.items()}


# ------------------------------------------------------------------ E8

def tabela_alinhamento(linhas):
    saida = []
    for backend in BACKENDS:
        for n in NIVEIS:
            v = _validas(linhas, backend=backend, N=n)
            skew = [l["dispersao_inicio_ms"] for l in v]
            osc = [l["oscilacao_relogio_ms"] for l in v]
            saida.append({"backend": backend, "N": n, "rodadas": len(v),
                          "skew_min_ms": min(skew), "skew_mediana_ms": statistics.median(skew),
                          "skew_max_ms": max(skew),
                          "alertas_skew_acima_250ms": sum(x > LIMITE_SKEW_MS for x in skew),
                          "sobreposicao_min_ms": min(l["sobreposicao_ms"] for l in v),
                          "oscilacao_relogio_mediana_ms": statistics.median(osc),
                          "oscilacao_relogio_max_ms": max(osc)})
    return saida


# ------------------------------------------------------------------ E9

def tabela_sensibilidade(linhas):
    medianas_cpu = {(b, n): statistics.median(_vals(linhas, "cpu_total_media_pct_carga",
                                                    backend=b, N=n))
                    for b in BACKENDS for n in NIVEIS}

    def cpu_tipica(l):
        return (l["cpu_total_media_pct_carga"]
                <= medianas_cpu[(l["backend"], l["N"])] + CPU_ATIPICA_PP)

    cenarios = (
        ("todas_validas", lambda l: True),
        ("sem_1a_rodada_da_sessao", lambda l: not l["primeira_da_sessao"]),
        ("sem_cpu_host_atipica", cpu_tipica),
    )
    saida = []
    for nome, filtro in cenarios:
        bloco = []
        for n in NIVEIS:
            x = [l["get_s_redis_agregado"] for l in _validas(linhas, backend="L-DVMM", N=n)
                 if filtro(l)]
            y = [l["get_s_redis_agregado"] for l in _validas(linhas, backend="L-QEMU", N=n)
                 if filtro(l)]
            # "todas_validas" usa o fluxo da comparação primária: IC idêntico ao dela.
            rotulo = (f"comparacao_primaria|{n}" if nome == "todas_validas"
                      else f"exploratoria|sensibilidade|{nome}|{n}")
            linha = {"cenario": nome, "N": n, **comparar(x, y, rotulo)}
            linha["dif_medianas"] = statistics.median(x) - statistics.median(y)
            bloco.append(linha)
        saida += holm_em(bloco)
    excluidas = [{"cenario": "sem_cpu_host_atipica", "sessao": NOME_CURTO[l["sessao_id"]],
                  "rodada": l["rodada"], "backend": l["backend"], "N": l["N"],
                  "cpu_total_media_pct_carga": l["cpu_total_media_pct_carga"],
                  "mediana_cpu_condicao": medianas_cpu[(l["backend"], l["N"])],
                  "get_s_redis_agregado": l["get_s_redis_agregado"]}
                 for l in _validas(linhas) if not cpu_tipica(l)]
    return saida, excluidas


# ------------------------------------------------------------------ E10

def tabela_invalidas(linhas):
    return [{"sessao": NOME_CURTO[l["sessao_id"]], "rodada": l["rodada"],
             "backend": l["backend"], "N": l["N"], "status": l["status"],
             "categorias_falha": l["categorias_falha"],
             "erro_validacao": _json(l["pasta"] / "resultado_rodada.json").get(
                 "erro_validacao"),
             "oscilacao_relogio_ms": l["oscilacao_relogio_ms"],
             "limite_ms": LIMITE_OSCILACAO_MS,
             "get_s_recalculado_nao_usado": l["get_s_recalculado"]}
            for l in linhas if not l["valida"]]


# ------------------------------------------------------------------ figuras

def figuras(saida, linhas, lat_resumo, lat_comp, curvas, eventos):
    plt = fig.pyplot("analise_redis_exploratoria")
    arquivos = []
    series = []
    for backend in BACKENDS:
        r = sorted((x for x in lat_resumo if x["metrica"] == "p99_ms_txt"
                    and x["backend"] == backend), key=lambda x: x["N"])
        series.append((backend, [x["N"] for x in r], [x["media"] for x in r],
                       [x["ic95_inf"] for x in r], [x["ic95_sup"] for x in r]))
    c = sorted((x for x in lat_comp if x["metrica"] == "p99_ms_txt"), key=lambda x: x["N"])
    dif = ("L-DVMM − L-QEMU (%)", [x["N"] for x in c], [x["dif_rel_pct"] for x in c],
           [x["rel_ic95_inf"] for x in c], [x["rel_ic95_sup"] for x in c])
    arquivos += fig.grafico(
        plt, saida, "fig_latencia_p99", "p99 agregado da latência GET (exploratório)",
        "p99 agregado (ms)", series, diferenca=dif,
        nota=("Barras: IC 95% bootstrap. Painel inferior: diferença relativa a L-QEMU (%). "
              "Recalculado das tabelas .txt; loop fechado"))

    # Rodadas individuais por sessão (dispersão), um painel por N.
    figura, eixos = plt.subplots(1, 4, figsize=(11, 4.2))
    for ax, n in zip(eixos, NIVEIS):
        for i, s in enumerate(ORDEM_SESSOES):
            backend = "L-DVMM" if s in SESSOES_A else "L-QEMU"
            v = [l["get_s_redis_agregado"] / 1000 for l in _validas(linhas, sessao_id=s, N=n)]
            segunda = s in ("redis-sessao-3", "redis-sessao-4")
            cor = fig.CORES[backend]
            xs = [i + (j % 5 - 2) * 0.06 for j in range(len(v))]
            ax.scatter(xs, v, s=16, marker=fig.MARCADORES[backend],
                       facecolors="white" if segunda else cor, edgecolors=cor, linewidths=1.0)
            ax.hlines(statistics.median(v), i - 0.3, i + 0.3, color="#333333", linewidth=1.2)
        ax.set_xticks(range(4))
        ax.set_xticklabels(["S1\nDVMM", "S2\nQEMU", "S3\nQEMU", "S4\nDVMM"], fontsize=8)
        ax.set_title(f"N={n}", fontsize=10)
        fig.eixo(ax)
    eixos[0].set_ylabel("GET/s agregado (mil operações/s)")
    figura.suptitle("GET/s agregado de cada rodada válida, por sessão", fontsize=11)
    figura.text(0.01, 0.01, "Azul/círculo = L-DVMM; laranja/quadrado = L-QEMU; cheio = 1ª "
                "sessão do backend, vazado = 2ª; traço = mediana da sessão", fontsize=7,
                color="#555555")
    figura.tight_layout(rect=(0, 0.04, 1, 1))
    fig.salvar_figura(figura, Path(saida) / "fig_rodadas_sessao")
    plt.close(figura)
    arquivos += ["fig_rodadas_sessao.png", "fig_rodadas_sessao.svg"]

    # Tendência pela ordem na sessão (N=4 e N=32).
    figura, eixos = plt.subplots(1, 2, figsize=(10, 4.2), sharex=True)
    for ax, n in zip(eixos, (4, 32)):
        for s in ORDEM_SESSOES:
            backend = "L-DVMM" if s in SESSOES_A else "L-QEMU"
            segunda = s in ("redis-sessao-3", "redis-sessao-4")
            v = _validas(linhas, sessao_id=s, N=n)
            x = [l["horas_desde_inicio_sessao"] for l in v]
            y = [l["get_s_redis_agregado"] / 1000 for l in v]
            cor = fig.CORES[backend]
            ax.scatter(x, y, s=16, marker=fig.MARCADORES[backend],
                       facecolors="white" if segunda else cor, edgecolors=cor, linewidths=1.0)
            r = stats.linregress(x, y)
            xx = np.array([min(x), max(x)])
            ax.plot(xx, r.intercept + r.slope * xx, color=cor,
                    linestyle="--" if segunda else "-", linewidth=1.4,
                    label=f"{NOME_CURTO[s]} {backend}")
        ax.set_title(f"N={n}", fontsize=10)
        ax.set_xlabel("Horas desde a 1ª rodada da sessão")
        fig.eixo(ax)
    eixos[0].set_ylabel("GET/s agregado (mil operações/s)")
    eixos[1].legend(fontsize=8, frameon=False, ncol=2)
    figura.suptitle("GET/s agregado ao longo da sessão", fontsize=11)
    figura.text(0.01, 0.01, "Pontos: rodadas válidas; retas: mínimos quadrados por sessão",
                fontsize=7, color="#555555")
    figura.tight_layout(rect=(0, 0.04, 1, 1))
    fig.salvar_figura(figura, Path(saida) / "fig_tendencia_sessao")
    plt.close(figura)
    arquivos += ["fig_tendencia_sessao.png", "fig_tendencia_sessao.svg"]

    # Curva de RAM da rodada N=32.
    figura, ax = plt.subplots(figsize=(7.2, 4.4))
    for s in ORDEM_SESSOES:
        backend = "L-DVMM" if s in SESSOES_A else "L-QEMU"
        pontos = [c for c in curvas if c["sessao"] == NOME_CURTO[s]]
        ax.plot([p["t_s"] for p in pontos], [p["delta_mib_mediana"] for p in pontos],
                color=fig.CORES[backend],
                linestyle="--" if s in ("redis-sessao-3", "redis-sessao-4") else "-",
                linewidth=1.5, label=f"{NOME_CURTO[s]} {backend}")
    for chave, rotulo in (("inicio_criacao_recursos", "criação"),
                          ("fim_comando_liberar_aquecimento", "aquec."),
                          ("janela_carga_fim", "fim med."),
                          ("recuperacao_inicio", "recup.")):
        ax.axvline(eventos[chave], color="#999999", linewidth=0.8, linestyle=":")
        ax.text(eventos[chave], 1.0, rotulo, transform=ax.get_xaxis_transform(), fontsize=7,
                ha="center", va="bottom", color="#555555")
    ax.axvline(0, color="#999999", linewidth=0.8, linestyle=":")
    ax.text(0, 1.0, "medição", transform=ax.get_xaxis_transform(), fontsize=7, ha="center",
            va="bottom", color="#555555")
    ax.axhline(0, color="#888888", linewidth=1)
    ax.set_xlabel("Tempo desde o início da medição (s)")
    ax.set_ylabel("RAM disponível − média do baseline (MiB)")
    ax.legend(fontsize=8, frameon=False, ncol=2, loc="center", bbox_to_anchor=(0.44, 0.45))
    fig.eixo(ax)
    figura.suptitle(f"RAM disponível do host ao longo da rodada N={N_CURVA}", fontsize=11,
                    y=0.99)
    figura.text(0.01, 0.01, "Mediana por segundo das rodadas N=32 de cada sessão; linhas "
                "verticais: tempos medianos dos eventos", fontsize=7, color="#555555")
    figura.tight_layout(rect=(0, 0.04, 1, 0.97))
    fig.salvar_figura(figura, Path(saida) / "fig_ram_rodada_N32")
    plt.close(figura)
    arquivos += ["fig_ram_rodada_N32.png", "fig_ram_rodada_N32.svg"]
    return arquivos


# ------------------------------------------------------------------ execução

COLUNAS_RODADAS = (
    "sessao_id", "backend", "rodada", "bloco", "posicao", "N", "valida", "n_anterior",
    "primeira_da_sessao", "inicio_medicao_local", "horas_desde_inicio_sessao",
    "get_s_redis_agregado", "get_s_recalculado", "oscilacao_relogio_ms",
    "dispersao_inicio_ms", "sobreposicao_ms", "p50_ms_txt", "p99_ms_txt",
    "p99_ms_mediana_pares", "p99_ms_pior_par", "latencia_txt_conferida",
    "latencia_txt_falhas", "cpu_total_media_pct_carga", "queda_ram_mib", "ram_baseline_mib",
    "ram_min_carga_mib", "ram_residual_fim_rec_mib",
)


def analisar(raiz_dados, saida, gerar_figuras=True):
    raiz_dados, saida = Path(raiz_dados), Path(saida)
    sessoes = primaria.descobrir_sessoes(raiz_dados)
    linhas = complementar(primaria.ler_rodadas(sessoes), sessoes)
    if sorted({l["sessao_id"] for l in linhas}) != sorted(ORDEM_SESSOES):
        raise primaria.FalhaAnalise("as sessões não são as 4 sessões ABBA esperadas")
    saida.mkdir(parents=True, exist_ok=True)
    lat_resumo, lat_comp = tabela_latencia(linhas)
    rq3_resumo, rq3_comp = tabela_rq3(linhas)
    sens, sens_excluidas = tabela_sensibilidade(linhas)
    curvas = curvas_ram(linhas)
    eventos = eventos_medianos(linhas)
    tabelas = {
        "rodadas_exploratoria.csv": [{k: l.get(k) for k in COLUNAS_RODADAS} for l in linhas],
        "bonferroni_diferencas.csv": tabela_bonferroni(linhas),
        "sessoes_resumo.csv": tabela_sessoes(linhas),
        "abba_backend.csv": tabela_abba(linhas),
        "tendencia_inclinacoes.csv": tabela_tendencia(linhas),
        "rq4_variacao_desde_N4.csv": tabela_rq4_desde_n4(linhas),
        "latencia_resumo.csv": lat_resumo,
        "latencia_comparacoes.csv": lat_comp,
        "rq3_resumo.csv": rq3_resumo,
        "rq3_comparacoes.csv": rq3_comp,
        "ram_variacao_N1_N32.csv": tabela_ram_n1_n32(linhas),
        "ram_sessoes.csv": tabela_ram_sessoes(linhas),
        "ram_carryover.csv": tabela_carryover(linhas),
        "ram_curva_N32.csv": curvas,
        "alinhamento.csv": tabela_alinhamento(linhas),
        "sensibilidade_get.csv": sens,
        "sensibilidade_excluidas.csv": sens_excluidas,
        "invalidas.csv": tabela_invalidas(linhas),
    }
    for nome, registros in tabelas.items():
        primaria._csv(saida / nome, registros)
    arquivos = figuras(saida, linhas, lat_resumo, lat_comp, curvas, eventos) \
        if gerar_figuras else []
    import matplotlib
    validas = [l for l in linhas if l["valida"]]
    meta = {
        "analise": "Redis — exploratória (não pré-registrada)",
        "script": "scripts/analise_redis_exploratoria.py",
        "reamostragens": primaria.REAMOSTRAGENS,
        "semente_bootstrap": primaria.SEMENTE_BOOTSTRAP,
        "nivel_bonferroni": NIVEL_BONFERRONI,
        "folga_latencia_ms": FOLGA_LATENCIA_MS,
        "arquivo_latencia": ARQUIVO_LATENCIA,
        "cpu_atipica_pp_acima_da_mediana": CPU_ATIPICA_PP,
        "rodadas": len(linhas), "rodadas_validas": len(validas),
        "latencia_txt_conferida": sum(bool(l.get("latencia_txt_conferida")) for l in validas),
        "eventos_medianos_N32_s": eventos,
        "python": platform.python_version(), "numpy": np.__version__,
        "scipy": scipy.__version__,
        "matplotlib": matplotlib.__version__,
        "figuras": arquivos,
    }
    (saida / "metadados.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return meta


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dados", type=Path, default=RAIZ / "dados/oficial/redis")
    parser.add_argument("--saida", type=Path, default=RAIZ / "resultados/redis/exploratoria")
    parser.add_argument("--sem-figuras", action="store_true")
    args = parser.parse_args(argv)
    try:
        meta = analisar(args.dados, args.saida, gerar_figuras=not args.sem_figuras)
    except primaria.FalhaAnalise as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    print(f"{meta['rodadas']} rodadas ({meta['rodadas_validas']} válidas); latência .txt "
          f"conferida em {meta['latencia_txt_conferida']}; saídas em {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
