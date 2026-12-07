#!/usr/bin/env python3
"""Análises EXPLORATÓRIAS (não pré-registradas) da campanha Sysbench.

Nada aqui substitui a análise primária de scripts/analise_sysbench.py, que
segue o plano congelado (protocolo seção 6 + emenda 3). Este script reusa as
funções de leitura e de bootstrap dela sem alterá-las e grava em
resultados/sysbench/exploratoria/:

1. sensibilidade à multiplicidade: IC de Bonferroni (1 − 0,05/4 = 98,75%) da
   diferença relativa, nas mesmas reamostragens do IC 95% primário;
2. efeito de sessão: resumo por sessão × N, diferença entre as sessões do
   mesmo backend, estimativa ABBA e diferenças por par de posições;
3. tendência no tempo: EPS agregado pela ordem da rodada e pelo horário;
4. sessão como unidade (2 por backend; substitui o modelo misto quando o
   statsmodels não está instalado);
5. RAM disponível ao longo da rodada (baseline → carga → recuperação),
   efeito da rodada anterior (carryover) e sensibilidade com o baseline de
   SESSÃO (60 s) no lugar do baseline da rodada;
6. RQ4: variação do EPS agregado de N = 4 para 16 e 64 em cada backend.

Só lê dados/oficial/; não altera nada em dados/ nem em config/.

Uso:
    python3 scripts/analise_sysbench_exploratoria.py [--dados DIR] [--saida DIR]
"""

import argparse
import csv
import importlib.util
import json
import math
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from scipy import stats

try:
    from . import analise_sysbench as primaria
except ImportError:  # execução direta: python3 scripts/analise_sysbench_exploratoria.py
    import analise_sysbench as primaria


RAIZ = primaria.RAIZ
ROTULO = "Exploratória (não pré-registrada)"
K_COMPARACOES = 4
NIVEL_BONFERRONI = 1 - (1 - primaria.NIVEL_IC) / K_COMPARACOES     # 0,9875
FUSO = timezone(timedelta(hours=-3))       # horário local da campanha (-03:00, sem horário de verão)
ORDEM_SESSOES = ("sessao-1", "sessao-2", "sessao-3", "sessao-4")
SESSOES_A = ("sessao-1", "sessao-4")       # L-DVMM nas posições 1 e 4 (ABBA)
SESSOES_B = ("sessao-2", "sessao-3")       # L-QEMU nas posições 2 e 3
# (coluna, rótulo, unidade, casas, diferença relativa faz sentido?). Para os deltas
# de RAM a referência fica perto de zero, então a diferença relativa não é mostrada.
METRICAS_SESSAO = (
    ("eps_agregado", "EPS agregado", "eventos/s", 1, True),
    ("cpu_total_media_pct", "CPU total do host, média na janela", "%", 2, True),
    ("ram_disp_media_delta_mib", "RAM disponível média: janela − baseline", "MiB", 1, False),
    ("ram_disp_min_mib", "RAM disponível mínima na janela", "MiB", 1, True),
)
N_TENDENCIA = (4, 64)
# degrau_2a_metade = média(S3, S4) − média(S1, S2): mudança de nível entre as metades
# da campanha; cada backend tem uma sessão em cada metade (ABBA).
CHAVES_ABBA = ("abba", "par_S1_S2", "par_S4_S3", "degrau_2a_metade")
N_REFERENCIA_RQ4 = 4
JANELA_FINAL_RECUPERACAO_S = 5
LINHA = {"sessao-1": "-", "sessao-4": "--", "sessao-2": "-", "sessao-3": "--"}
NOME_CURTO = {"sessao-1": "S1", "sessao-2": "S2", "sessao-3": "S3", "sessao-4": "S4"}


# ---------------------------------------------------------------- leitura

def _eventos(pasta):
    with (Path(pasta) / "eventos_host.csv").open(newline="", encoding="utf-8") as arquivo:
        eventos = {}
        for e in csv.DictReader(arquivo):
            eventos.setdefault(e["evento"], (int(e["epoch_ns"]), int(e["monotonic_ns"])))
        return eventos


def _pasta_rodada(raiz_dados, linha):
    return Path(raiz_dados) / linha["pasta_sessao"] / linha["rodada"]


def curva_ram(pasta):
    """RAM disponível (MiB) de cada amostra periódica, com o tempo relativo ao
    início da carga (s) e o delta em relação à média do baseline da rodada."""
    eventos = _eventos(pasta)
    t0 = eventos["janela_carga_inicio"][1]
    base = primaria._ler_json(Path(pasta) / "baseline_host.json")
    media_base = base["baseline_rodada"]["resumo"]["ram_disponivel_kib"]["media"] / 1024
    with (Path(pasta) / "host.csv").open(newline="", encoding="utf-8") as arquivo:
        amostras = [(int(x["monotonic_ns"]), int(x["ram_disponivel_kib"]) / 1024)
                    for x in csv.DictReader(arquivo)
                    if x.get("tipo_amostra") == "periodica" and x.get("monotonic_ns")]
    return [{"t_s": (m - t0) / 1e9, "ram_mib": r, "delta_mib": r - media_base}
            for m, r in amostras], media_base


def recuperacao_ram(pasta):
    """Delta de RAM (vs. média do baseline da rodada) nos últimos 5 s da recuperação
    e na média da recuperação inteira."""
    eventos = _eventos(pasta)
    if "recuperacao_inicio" not in eventos or "recuperacao_fim" not in eventos:
        return None
    t0 = eventos["janela_carga_inicio"][1]
    ini = (eventos["recuperacao_inicio"][1] - t0) / 1e9
    fim = (eventos["recuperacao_fim"][1] - t0) / 1e9
    curva, _ = curva_ram(pasta)
    toda = [c["delta_mib"] for c in curva if ini < c["t_s"] <= fim]
    final = [c["delta_mib"] for c in curva
             if fim - JANELA_FINAL_RECUPERACAO_S < c["t_s"] <= fim]
    if not toda or not final:
        return None
    return {"rec_delta_media_mib": statistics.fmean(toda),
            "rec_delta_final_mib": statistics.fmean(final)}


def ram_baseline_sessao(pasta_sessao):
    """RAM disponível (MiB) média e mínima do baseline de sessão de 60 s, ou None."""
    arquivo = Path(pasta_sessao) / "baseline_sessao.json"
    if not arquivo.exists():
        return None
    ram = primaria._ler_json(arquivo)["resumo"]["ram_disponivel_kib"]
    return ram["media"] / 1024, ram["minimo"] / 1024


def complementar(linhas, raiz_dados):
    """Acrescenta horário de início da carga, ordem na sessão, recuperação da RAM,
    N da rodada anterior e deltas de RAM em relação ao baseline de sessão."""
    bases_sessao = {}
    for linha in linhas:
        if not linha["valida"]:
            continue
        if linha["pasta_sessao"] not in bases_sessao:
            bases_sessao[linha["pasta_sessao"]] = ram_baseline_sessao(
                Path(raiz_dados) / linha["pasta_sessao"])
        base_sessao = bases_sessao[linha["pasta_sessao"]]
        if base_sessao is not None:
            linha["ram_disp_media_delta_sessao_mib"] = linha["ram_disp_media_mib"] - base_sessao[0]
            linha["ram_disp_min_delta_sessao_mib"] = linha["ram_disp_min_mib"] - base_sessao[1]
        pasta = _pasta_rodada(raiz_dados, linha)
        epoch = _eventos(pasta)["janela_carga_inicio"][0]
        linha["inicio_carga_epoch_ns"] = epoch
        linha["inicio_carga_local"] = datetime.fromtimestamp(epoch / 1e9, FUSO).isoformat(
            timespec="seconds")
        linha.update(recuperacao_ram(pasta) or {})
    for sessao in sorted({l["sessao_id"] for l in linhas}):
        rodadas = sorted((l for l in linhas if l["sessao_id"] == sessao and l["valida"]),
                         key=lambda l: (l["inicio_carga_epoch_ns"], l["bloco"], l["rodada"]))
        inicio = rodadas[0]["inicio_carga_epoch_ns"]
        for ordem, l in enumerate(rodadas, 1):
            l["ordem_na_sessao"] = ordem
            l["horas_desde_inicio_sessao"] = (l["inicio_carga_epoch_ns"] - inicio) / 3.6e12
        for atual, seguinte in zip(rodadas, rodadas[1:]):
            atual["ram_base_seguinte_menos_atual_mib"] = (
                seguinte["ram_disp_media_baseline_mib"] - atual["ram_disp_media_baseline_mib"])
            seguinte["N_anterior"] = atual["N"]
    return linhas


# ------------------------------------------------------------ estatística

def _reamostrar(x, rng):
    x = np.asarray(x, dtype=float)
    return x[rng.integers(0, len(x), size=(primaria.REAMOSTRAGENS, len(x)))].mean(axis=1)


def _quantis(valores, nivel):
    alfa = (1 - nivel) / 2
    return float(np.quantile(valores, alfa)), float(np.quantile(valores, 1 - alfa))


def bonferroni_diferenca(a, b, metrica, n):
    """Repete as reamostragens de primaria.comparar (mesmo rótulo e mesma ordem de
    sorteio) e devolve os IC 95% e de Bonferroni das diferenças absoluta e relativa."""
    rng = primaria._rng(f"comparacao|{metrica}|{n}")
    ba, bb = _reamostrar(a, rng), _reamostrar(b, rng)
    ma, mb = float(np.mean(a)), float(np.mean(b))
    saida = {"metrica": metrica, "N": n, "diferenca": ma - mb,
             "dif_ic95_inf": None, "dif_ic95_sup": None,
             "dif_ic_bonf_inf": None, "dif_ic_bonf_sup": None,
             "dif_rel_pct": None, "rel_ic95_inf": None, "rel_ic95_sup": None,
             "rel_ic_bonf_inf": None, "rel_ic_bonf_sup": None,
             "nivel_bonferroni": NIVEL_BONFERRONI}
    saida["dif_ic95_inf"], saida["dif_ic95_sup"] = _quantis(ba - bb, primaria.NIVEL_IC)
    saida["dif_ic_bonf_inf"], saida["dif_ic_bonf_sup"] = _quantis(ba - bb, NIVEL_BONFERRONI)
    if mb != 0 and np.all(bb != 0):
        rel = (ba - bb) / bb * 100
        saida["dif_rel_pct"] = (ma - mb) / mb * 100
        saida["rel_ic95_inf"], saida["rel_ic95_sup"] = _quantis(rel, primaria.NIVEL_IC)
        saida["rel_ic_bonf_inf"], saida["rel_ic_bonf_sup"] = _quantis(rel, NIVEL_BONFERRONI)
    return saida


def estimativas_abba(m):
    """m: média por sessão. Com deriva linear d por posição (S1 = a, S2 = b + d,
    S3 = b + 2d, S4 = a + 3d), a estimativa ABBA cancela d; os pares de posições
    vizinhas dão a − b − d e a − b + d."""
    abba = (m["sessao-1"] + m["sessao-4"]) / 2 - (m["sessao-2"] + m["sessao-3"]) / 2
    par_12 = m["sessao-1"] - m["sessao-2"]
    par_43 = m["sessao-4"] - m["sessao-3"]
    degrau = (m["sessao-3"] + m["sessao-4"]) / 2 - (m["sessao-1"] + m["sessao-2"]) / 2
    return {"abba": abba, "par_S1_S2": par_12, "par_S4_S3": par_43,
            "degrau_2a_metade": degrau,
            "ref_degrau_2a_metade": (m["sessao-1"] + m["sessao-2"]) / 2,
            "deriva_linear_por_posicao": (par_43 - par_12) / 2,
            "ref_abba": (m["sessao-2"] + m["sessao-3"]) / 2,
            "ref_par_S1_S2": m["sessao-2"], "ref_par_S4_S3": m["sessao-3"]}


def ic_abba(por_sessao, rotulo):
    """IC bootstrap estratificado: reamostra rodadas dentro de cada sessão."""
    rng = primaria._rng(rotulo)
    medias = {s: _reamostrar(por_sessao[s], rng) for s in ORDEM_SESSOES}
    est = estimativas_abba(medias)
    saida = {}
    for chave in CHAVES_ABBA:
        saida[chave] = _quantis(est[chave], primaria.NIVEL_IC)
        saida[chave + "_rel"] = _quantis(est[chave] / est["ref_" + chave] * 100,
                                         primaria.NIVEL_IC)
    return saida


def sessao_como_unidade(m):
    """Diferença L-DVMM − L-QEMU com as 4 médias de sessão como observações
    (2 por backend). IC t com gl = 2; a variância de sessão sai de 2 + 2 valores."""
    a = [m[s] for s in SESSOES_A]
    b = [m[s] for s in SESSOES_B]
    dif = statistics.fmean(a) - statistics.fmean(b)
    var = (statistics.variance(a) + statistics.variance(b)) / 2    # gl = 1 + 1
    ep = math.sqrt(var / 2 + var / 2)
    t = float(stats.t.ppf(0.975, 2))
    ref = statistics.fmean(b)
    return {"diferenca": dif, "ep": ep, "gl": 2, "t_critico": t,
            "ic_inf": dif - t * ep, "ic_sup": dif + t * ep,
            "dif_rel_pct": dif / ref * 100, "rel_ic_inf": (dif - t * ep) / ref * 100,
            "rel_ic_sup": (dif + t * ep) / ref * 100,
            "dp_entre_sessoes": math.sqrt(var)}


def inclinacao(x, y):
    """Mínimos quadrados de y em x, com IC 95% t (gl = n − 2)."""
    r = stats.linregress(x, y)
    t = float(stats.t.ppf(0.975, len(x) - 2))
    return float(r.slope), float(r.slope - t * r.stderr), float(r.slope + t * r.stderr)


# ------------------------------------------------------------------ tabelas

def _validas(linhas, **filtro):
    return primaria._validas(linhas, **filtro)


def tabela_bonferroni(linhas):
    saida = []
    for metrica, _rotulo, _unidade in primaria.METRICAS:
        for n in primaria.niveis(linhas):
            a = [l[metrica] for l in _validas(linhas, backend="L-DVMM", N=n)]
            b = [l[metrica] for l in _validas(linhas, backend="L-QEMU", N=n)]
            if a and b:
                saida.append(bonferroni_diferenca(a, b, metrica, n))
    return saida


def tabela_sessoes(linhas):
    saida = []
    for metrica, _rotulo, _unidade, _casas, relativa in METRICAS_SESSAO:
        for sessao in ORDEM_SESSOES:
            for n in primaria.niveis(linhas):
                v = _validas(linhas, sessao_id=sessao, N=n)
                if not v:
                    continue
                saida.append({"metrica": metrica, "sessao_id": sessao,
                              "backend": v[0]["backend"], "N": n,
                              **primaria.resumo([l[metrica] for l in v],
                                                f"exploratoria|sessao|{metrica}|{sessao}|{n}")})
    return saida


def tabela_mesmo_backend(linhas):
    """Segunda sessão − primeira sessão do mesmo backend, com IC bootstrap."""
    saida = []
    for metrica, _rotulo, _unidade, _casas, relativa in METRICAS_SESSAO:
        for backend, s1, s2 in primaria.PARES_SESSAO:
            for n in primaria.niveis(linhas):
                a = [l[metrica] for l in _validas(linhas, sessao_id=s1, N=n)]
                b = [l[metrica] for l in _validas(linhas, sessao_id=s2, N=n)]
                if not a or not b:
                    continue
                rng = primaria._rng(f"exploratoria|mesmo_backend|{metrica}|{backend}|{n}")
                ba, bb = _reamostrar(a, rng), _reamostrar(b, rng)
                ma, mb = statistics.fmean(a), statistics.fmean(b)
                linha = {"metrica": metrica, "backend": backend, "N": n,
                         "sessao_a": s1, "media_a": ma, "sessao_b": s2, "media_b": mb,
                         "diferenca_b_menos_a": mb - ma}
                linha["ic_inf"], linha["ic_sup"] = _quantis(bb - ba, primaria.NIVEL_IC)
                if relativa and ma != 0 and np.all(ba != 0):
                    linha["dif_rel_pct"] = (mb - ma) / ma * 100
                    linha["rel_ic_inf"], linha["rel_ic_sup"] = _quantis(
                        (bb - ba) / ba * 100, primaria.NIVEL_IC)
                saida.append(linha)
    return saida


def tabela_abba(linhas):
    saida = []
    for metrica, _rotulo, _unidade, _casas, relativa in METRICAS_SESSAO:
        for n in primaria.niveis(linhas):
            por_sessao = {s: [l[metrica] for l in _validas(linhas, sessao_id=s, N=n)]
                          for s in ORDEM_SESSOES}
            if not all(por_sessao.values()):
                continue
            m = {s: statistics.fmean(v) for s, v in por_sessao.items()}
            est = estimativas_abba(m)
            ic = ic_abba(por_sessao, f"exploratoria|abba|{metrica}|{n}")
            unidade = sessao_como_unidade(m)
            linha = {"metrica": metrica, "N": n,
                     **{f"media_{NOME_CURTO[s]}": m[s] for s in ORDEM_SESSOES}}
            for chave in CHAVES_ABBA:
                linha[chave] = est[chave]
                linha[chave + "_ic_inf"], linha[chave + "_ic_sup"] = ic[chave]
                if relativa:
                    linha[chave + "_rel_pct"] = est[chave] / est["ref_" + chave] * 100
                    linha[chave + "_rel_ic_inf"], linha[chave + "_rel_ic_sup"] = ic[chave + "_rel"]
            linha["deriva_linear_por_posicao"] = est["deriva_linear_por_posicao"]
            if not relativa:
                for k in ("dif_rel_pct", "rel_ic_inf", "rel_ic_sup"):
                    unidade[k] = None
            linha.update({f"unidade_sessao_{k}": v for k, v in unidade.items()})
            saida.append(linha)
    return saida


def tabela_tendencia(linhas):
    saida = []
    for sessao in ORDEM_SESSOES:
        for n in primaria.niveis(linhas):
            v = sorted(_validas(linhas, sessao_id=sessao, N=n),
                       key=lambda l: l["ordem_na_sessao"])
            if len(v) < 3:
                continue
            y = [l["eps_agregado"] for l in v]
            media = statistics.fmean(y)
            hora = inclinacao([l["horas_desde_inicio_sessao"] for l in v], y)
            ordem = inclinacao([l["ordem_na_sessao"] for l in v], y)
            saida.append({
                "sessao_id": sessao, "backend": v[0]["backend"], "N": n, "n": len(v),
                "inicio_local": v[0]["inicio_carga_local"], "fim_local": v[-1]["inicio_carga_local"],
                "media": media,
                "inclinacao_eps_por_hora": hora[0], "hora_ic_inf": hora[1], "hora_ic_sup": hora[2],
                "inclinacao_pct_por_hora": hora[0] / media * 100,
                "pct_hora_ic_inf": hora[1] / media * 100, "pct_hora_ic_sup": hora[2] / media * 100,
                "inclinacao_eps_por_rodada": ordem[0], "rodada_ic_inf": ordem[1],
                "rodada_ic_sup": ordem[2]})
    return saida


def tabela_recuperacao(linhas):
    saida = []
    for sessao in ORDEM_SESSOES:
        for n in primaria.niveis(linhas):
            v = [l for l in _validas(linhas, sessao_id=sessao, N=n) if "rec_delta_final_mib" in l]
            if not v:
                continue
            final = [l["rec_delta_final_mib"] for l in v]
            seguinte = [l["ram_base_seguinte_menos_atual_mib"] for l in v
                        if "ram_base_seguinte_menos_atual_mib" in l]
            saida.append({
                "sessao_id": sessao, "backend": v[0]["backend"], "N": n, "n": len(v),
                "carga_delta_media_mib": statistics.fmean(l["ram_disp_media_delta_mib"] for l in v),
                "rec_delta_media_mib": statistics.fmean(l["rec_delta_media_mib"] for l in v),
                "rec_delta_final_media_mib": statistics.fmean(final),
                "rec_delta_final_min_mib": min(final),
                "rec_delta_final_max_mib": max(final),
                "n_seguinte": len(seguinte),
                "base_seguinte_menos_atual_mib": statistics.fmean(seguinte) if seguinte else None})
    return saida


def tabela_carryover(linhas):
    """Delta de RAM (vs. baseline da rodada) agrupado pelo N da rodada anterior."""
    saida = []
    for backend in primaria.BACKENDS:
        for n in primaria.niveis(linhas):
            for anterior in primaria.niveis(linhas):
                v = [l for l in _validas(linhas, backend=backend, N=n)
                     if l.get("N_anterior") == anterior]
                if v:
                    saida.append({
                        "backend": backend, "N": n, "N_anterior": anterior, "n": len(v),
                        "ram_delta_media_mib": statistics.fmean(
                            l["ram_disp_media_delta_mib"] for l in v),
                        "ram_baseline_rodada_media_mib": statistics.fmean(
                            l["ram_disp_media_baseline_mib"] for l in v)})
    return saida


METRICAS_RAM_SESSAO = (
    ("ram_disp_media_delta_sessao_mib", "RAM disponível média: janela − baseline de sessão"),
    ("ram_disp_min_delta_sessao_mib", "RAM disponível mínima: janela − mínima do baseline de sessão"),
)


def tabela_ram_sessao(linhas):
    """L-DVMM vs L-QEMU com o delta em relação ao baseline de SESSÃO (Holm nos 4 N)."""
    saida = []
    for metrica, rotulo in METRICAS_RAM_SESSAO:
        familia = []
        for n in primaria.niveis(linhas):
            a = [l[metrica] for l in _validas(linhas, backend="L-DVMM", N=n) if metrica in l]
            b = [l[metrica] for l in _validas(linhas, backend="L-QEMU", N=n) if metrica in l]
            if a and b:
                c = primaria.comparar(a, b, f"exploratoria|ram_sessao|{metrica}|{n}")
                for chave in ("dif_rel_pct", "rel_ic_inf", "rel_ic_sup"):
                    c.pop(chave)                 # referência perto de zero
                familia.append({"metrica": metrica, "descricao": rotulo, "N": n, **c})
        for linha, p in zip(familia, primaria.holm([f["welch_p"] for f in familia])):
            linha["welch_p_holm"] = p
        saida.extend(familia)
    return saida


METRICAS_RAM_N = (
    ("ram_disp_min_mib", "RAM disponível mínima absoluta (primária)"),
    ("ram_disp_media_delta_mib", "Delta da média vs. baseline da rodada (primária)"),
    ("ram_disp_media_delta_sessao_mib", "Delta da média vs. baseline de sessão"),
    ("ram_disp_min_delta_sessao_mib", "Delta da mínima vs. mínima do baseline de sessão"),
)


def tabela_ram_n1_n64(linhas, de=1, para=64):
    """Mudança da RAM de N = 1 para N = 64 dentro de cada backend, nas 4 medidas."""
    saida = []
    for metrica, rotulo in METRICAS_RAM_N:
        for backend in primaria.BACKENDS:
            a = [l[metrica] for l in _validas(linhas, backend=backend, N=para) if metrica in l]
            b = [l[metrica] for l in _validas(linhas, backend=backend, N=de) if metrica in l]
            if not a or not b:
                continue
            rng = primaria._rng(f"exploratoria|ram_n1_n64|{metrica}|{backend}")
            inf, sup = _quantis(_reamostrar(a, rng) - _reamostrar(b, rng), primaria.NIVEL_IC)
            saida.append({"metrica": metrica, "descricao": rotulo, "backend": backend,
                          "de_N": de, "para_N": para, "media_de": statistics.fmean(b),
                          "media_para": statistics.fmean(a),
                          "mudanca_mib": statistics.fmean(a) - statistics.fmean(b),
                          "ic_inf": inf, "ic_sup": sup})
    return saida


def tabela_rq4_variacao(linhas):
    """Razão EPS(N)/EPS(N=4) por backend, com IC bootstrap, e a diferença entre backends."""
    saida = []
    for n in primaria.niveis(linhas):
        if n <= N_REFERENCIA_RQ4:
            continue
        razoes = {}
        for backend in primaria.BACKENDS:
            num = np.asarray([l["eps_agregado"] for l in _validas(linhas, backend=backend, N=n)])
            den = np.asarray([l["eps_agregado"] for l in _validas(linhas, backend=backend,
                                                               N=N_REFERENCIA_RQ4)])
            if not len(num) or not len(den):
                continue
            rng = primaria._rng(f"exploratoria|rq4_variacao|{backend}|{n}")
            razoes[backend] = _reamostrar(num, rng) / _reamostrar(den, rng)
            r = float(num.mean() / den.mean())
            inf, sup = _quantis(razoes[backend], primaria.NIVEL_IC)
            saida.append({"backend": backend, "de_N": N_REFERENCIA_RQ4, "para_N": n,
                          "razao": r, "razao_ic_inf": inf, "razao_ic_sup": sup,
                          "variacao_pct": (r - 1) * 100, "variacao_ic_inf": (inf - 1) * 100,
                          "variacao_ic_sup": (sup - 1) * 100})
        if len(razoes) == 2:
            pontos = [s["variacao_pct"] for s in saida if s["para_N"] == n]
            inf, sup = _quantis((razoes["L-DVMM"] - razoes["L-QEMU"]) * 100, primaria.NIVEL_IC)
            saida.append({"backend": "L-DVMM − L-QEMU (p.p.)", "de_N": N_REFERENCIA_RQ4,
                          "para_N": n, "variacao_pct": pontos[0] - pontos[1],
                          "variacao_ic_inf": inf, "variacao_ic_sup": sup})
    return saida


def curvas_ram(linhas, raiz_dados, n=64):
    """Mediana, por sessão, do delta de RAM em cada segundo relativo à carga."""
    saida = []
    for sessao in ORDEM_SESSOES:
        v = _validas(linhas, sessao_id=sessao, N=n)
        if not v:
            continue
        por_segundo = {}
        for l in v:
            curva, _ = curva_ram(_pasta_rodada(raiz_dados, l))
            for c in curva:
                por_segundo.setdefault(math.ceil(c["t_s"] - 0.5), []).append(c["delta_mib"])
        for t in sorted(por_segundo):
            d = por_segundo[t]
            if len(d) < len(v) / 2:            # bordas com poucas rodadas
                continue
            saida.append({"sessao_id": sessao, "backend": v[0]["backend"], "N": n, "t_s": t,
                          "rodadas": len(d), "delta_mediana_mib": float(np.median(d)),
                          "delta_q1_mib": float(np.quantile(d, 0.25)),
                          "delta_q3_mib": float(np.quantile(d, 0.75))})
    return saida


# ------------------------------------------------------------------- saídas

def _n(v, casas=1):
    return primaria._n(v, casas)


def _ic(a, b, casas):
    return f"[{_n(a, casas)}; {_n(b, casas)}]"


def escrever_markdown(caminho, meta, bonf, sess, mesmo, abba, tend, rec, carry, ram_sessao,
                      rq4, ram_n):
    tab = primaria._tabela_md
    partes = [
        f"# Tabelas exploratórias da campanha Sysbench — {ROTULO}",
        "",
        f"Geradas por `scripts/analise_sysbench_exploratoria.py` no commit `{meta['commit']}` "
        f"(worktree limpa: {meta['worktree_limpa']}) em {meta['gerado_em_utc']}. "
        "Nada aqui substitui a análise primária (`tabelas.md`). Bootstrap percentil, "
        f"{meta['reamostragens']} reamostragens, semente {meta['semente_bootstrap']}.",
        "",
        f"## E1. EPS agregado: diferença relativa com IC de Bonferroni — {ROTULO}",
        "",
        "Mesmas reamostragens do IC 95% primário; Bonferroni = "
        f"{_n(NIVEL_BONFERRONI * 100, 2)}% (4 comparações).",
        "",
        tab(["N", "Dif. rel. (%)", "IC 95% sem correção", "IC 98,75% (Bonferroni)"],
            [[b["N"], _n(b["dif_rel_pct"], 2), _ic(b["rel_ic95_inf"], b["rel_ic95_sup"], 2),
              _ic(b["rel_ic_bonf_inf"], b["rel_ic_bonf_sup"], 2)]
             for b in bonf if b["metrica"] == "eps_agregado"]),
    ]
    for metrica, rotulo, unidade, casas, relativa in METRICAS_SESSAO:
        partes += ["", f"## E2. {rotulo} ({unidade}) por sessão — {ROTULO}", "",
                   tab(["N", *[f"{NOME_CURTO[s]} {'L-DVMM' if s in SESSOES_A else 'L-QEMU'}"
                               for s in ORDEM_SESSOES]],
                       [[n, *[next((f"{_n(r['media'], casas)} {_ic(r['ic_inf'], r['ic_sup'], casas)}"
                                    for r in sess if r["metrica"] == metrica
                                    and r["sessao_id"] == s and r["N"] == n), "n/a")
                              for s in ORDEM_SESSOES]]
                        for n in sorted({r["N"] for r in sess})])]
    partes += ["", f"## E3. Diferença entre as sessões do mesmo backend (2ª − 1ª) — {ROTULO}", "",
               tab(["Métrica", "Backend", "N", "1ª", "2ª", "2ª − 1ª [IC 95%]", "% [IC 95%]"],
                   [[m["metrica"], m["backend"], m["N"], _n(m["media_a"], 2), _n(m["media_b"], 2),
                     f"{_n(m['diferenca_b_menos_a'], 2)} {_ic(m['ic_inf'], m['ic_sup'], 2)}",
                     f"{_n(m['dif_rel_pct'], 2)} {_ic(m['rel_ic_inf'], m['rel_ic_sup'], 2)}"
                     if m.get("dif_rel_pct") is not None else "n/a"]
                    for m in mesmo])]
    for metrica, rotulo, unidade, casas, relativa in METRICAS_SESSAO:
        linhas = [a for a in abba if a["metrica"] == metrica]
        partes += ["", f"## E4. {rotulo}: L-DVMM − L-QEMU por estimativa de sessão — {ROTULO}", "",
                   "ABBA = média(S1, S4) − média(S2, S3); pares = posições vizinhas. "
                   "IC 95% bootstrap reamostrando rodadas dentro de cada sessão. "
                   "Última coluna: as 4 médias de sessão como observações (gl = 2).", "",
                   tab(["N", "ABBA [IC]", "ABBA % [IC]", "S1 − S2 [IC]", "S4 − S3 [IC]",
                        "Sessão como unidade [IC t, gl 2]", "Idem, %"],
                       [[a["N"], f"{_n(a['abba'], casas)} {_ic(a['abba_ic_inf'], a['abba_ic_sup'], casas)}",
                         f"{_n(a['abba_rel_pct'], 2)} {_ic(a['abba_rel_ic_inf'], a['abba_rel_ic_sup'], 2)}"
                         if relativa else "n/a",
                         f"{_n(a['par_S1_S2'], casas)} {_ic(a['par_S1_S2_ic_inf'], a['par_S1_S2_ic_sup'], casas)}",
                         f"{_n(a['par_S4_S3'], casas)} {_ic(a['par_S4_S3_ic_inf'], a['par_S4_S3_ic_sup'], casas)}",
                         f"{_n(a['unidade_sessao_diferenca'], casas)} "
                         f"{_ic(a['unidade_sessao_ic_inf'], a['unidade_sessao_ic_sup'], casas)}",
                         f"{_n(a['unidade_sessao_dif_rel_pct'], 2)} "
                         f"{_ic(a['unidade_sessao_rel_ic_inf'], a['unidade_sessao_rel_ic_sup'], 2)}"
                         if relativa else "n/a"]
                        for a in linhas])]
    partes += ["", f"## E5. Tendência do EPS agregado dentro da sessão — {ROTULO}", "",
               "Inclinação por mínimos quadrados contra as horas desde a 1ª rodada da sessão "
               "(IC 95% t, gl = n − 2), em % da média da sessão.", "",
               tab(["Sessão", "Backend", "N", "n", "Média", "%/hora [IC 95%]",
                    "EPS/rodada [IC 95%]"],
                   [[NOME_CURTO[t["sessao_id"]], t["backend"], t["N"], t["n"], _n(t["media"], 1),
                     f"{_n(t['inclinacao_pct_por_hora'], 2)} "
                     f"{_ic(t['pct_hora_ic_inf'], t['pct_hora_ic_sup'], 2)}",
                     f"{_n(t['inclinacao_eps_por_rodada'], 2)} "
                     f"{_ic(t['rodada_ic_inf'], t['rodada_ic_sup'], 2)}"] for t in tend])]
    partes += ["", f"## E6. RAM disponível na recuperação (delta vs. baseline da rodada, MiB) — {ROTULO}", "",
               f"Final = média dos últimos {JANELA_FINAL_RECUPERACAO_S} s da recuperação de 30 s. "
               "Última coluna: baseline da rodada seguinte − baseline desta rodada "
               "(a última rodada da sessão não tem seguinte).", "",
               tab(["Sessão", "Backend", "N", "n", "Carga (média)", "Recuperação (média)",
                    "Recuperação final: média [mín.; máx.]", "Baseline seguinte − atual"],
                   [[NOME_CURTO[r["sessao_id"]], r["backend"], r["N"], r["n"],
                     _n(r["carga_delta_media_mib"]), _n(r["rec_delta_media_mib"]),
                     f"{_n(r['rec_delta_final_media_mib'])} "
                     f"{_ic(r['rec_delta_final_min_mib'], r['rec_delta_final_max_mib'], 1)}",
                     _n(r["base_seguinte_menos_atual_mib"])]
                    for r in rec])]
    partes += ["", f"## E4b. Degrau entre as metades da campanha: média(S3, S4) − média(S1, S2) — {ROTULO}", "",
               "Cada backend tem uma sessão em cada metade (ABBA), então o degrau não entra "
               "na diferença entre backends. IC 95% bootstrap reamostrando dentro de cada sessão.", "",
               tab(["Métrica", "N", "Degrau [IC]", "Degrau % [IC]"],
                   [[a["metrica"], a["N"],
                     f"{_n(a['degrau_2a_metade'], 2)} "
                     f"{_ic(a['degrau_2a_metade_ic_inf'], a['degrau_2a_metade_ic_sup'], 2)}",
                     f"{_n(a['degrau_2a_metade_rel_pct'], 2)} "
                     f"{_ic(a['degrau_2a_metade_rel_ic_inf'], a['degrau_2a_metade_rel_ic_sup'], 2)}"
                     if a.get("degrau_2a_metade_rel_pct") is not None else "n/a"]
                    for a in abba if a["metrica"] in ("eps_agregado", "cpu_total_media_pct")])]
    partes += ["", f"## E6b. Carryover: delta de RAM (vs. baseline da rodada) pelo N da rodada anterior — {ROTULO}", "",
               "A 1ª rodada de cada sessão não tem anterior.", "",
               tab(["Backend", "N", "N anterior", "n", "Delta da média (MiB)",
                    "Baseline da rodada (MiB)"],
                   [[c["backend"], c["N"], c["N_anterior"], c["n"],
                     _n(c["ram_delta_media_mib"]), _n(c["ram_baseline_rodada_media_mib"])]
                    for c in carry])]
    partes += ["", f"## E6c. RAM com o baseline de SESSÃO (60 s) — L-DVMM − L-QEMU — {ROTULO}", "",
               "Holm sobre os 4 N de cada métrica. Sem diferença relativa (referência perto de zero).", "",
               tab(["Métrica", "N", "L-DVMM", "L-QEMU", "Diferença [IC 95%]", "Welch p (Holm)"],
                   [[r["metrica"], r["N"], _n(r["media_L-DVMM"]), _n(r["media_L-QEMU"]),
                     f"{_n(r['diferenca'])} {_ic(r['dif_ic_inf'], r['dif_ic_sup'], 1)}",
                     primaria._p(r["welch_p_holm"])] for r in ram_sessao])]
    partes += ["", f"## E6d. RAM: mudança de N = 1 para N = 64 dentro de cada backend (MiB) — {ROTULO}", "",
               "IC 95% bootstrap (reamostra rodadas em cada N).", "",
               tab(["Medida", "Backend", "N = 1", "N = 64", "Mudança [IC 95%]"],
                   [[r["descricao"], r["backend"], _n(r["media_de"]), _n(r["media_para"]),
                     f"{_n(r['mudanca_mib'])} {_ic(r['ic_inf'], r['ic_sup'], 1)}"]
                    for r in ram_n])]
    partes += ["", f"## E8. RQ4: variação do EPS agregado a partir de N = {N_REFERENCIA_RQ4} — {ROTULO}", "",
               "Razão de médias com IC 95% bootstrap (reamostra rodadas em cada N). "
               "A razão e a eficiência em relação ao N = 1 são primárias (`rq4_tendencia_N.csv`).", "",
               tab(["Backend", "De N", "Para N", "Razão [IC]", "Variação % [IC]"],
                   [[r["backend"], r["de_N"], r["para_N"],
                     f"{_n(r['razao'], 4)} {_ic(r['razao_ic_inf'], r['razao_ic_sup'], 4)}"
                     if r.get("razao") is not None else "—",
                     f"{_n(r['variacao_pct'], 2)} {_ic(r['variacao_ic_inf'], r['variacao_ic_sup'], 2)}"]
                    for r in rq4])]
    partes += ["", f"## E7. Modelo misto — {ROTULO}", "",
               ("statsmodels instalado: ver modelo_misto.txt." if meta["statsmodels"]
                else "statsmodels NÃO está instalado; o modelo misto não foi ajustado "
                     "(não instalado de propósito). A coluna \"sessão como unidade\" da E4 "
                     "é a alternativa simples.")]
    Path(caminho).write_text("\n".join(partes) + "\n", encoding="utf-8")


def figuras(saida, linhas, curvas):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["svg.hashsalt"] = "analise_sysbench_exploratoria"
    arquivos = []

    def salvar(fig, nome, nota, topo=1):
        fig.text(0.01, 0.01, nota, fontsize=7, color="#555555")
        fig.tight_layout(rect=(0, 0.04, 1, topo))
        primaria.salvar_figura(fig, Path(saida) / nome)
        plt.close(fig)
        arquivos.extend([f"{nome}.png", f"{nome}.svg"])

    def eixo(ax):
        ax.grid(True, color="#e5e5e5", linewidth=0.8)
        ax.set_axisbelow(True)
        for lado in ("top", "right"):
            ax.spines[lado].set_visible(False)

    def legenda_acima(fig, ax):
        # legenda da figura entre o título e os painéis, fora da área dos dados
        fig.legend(*ax.get_legend_handles_labels(), loc="upper center",
                   bbox_to_anchor=(0.5, 0.93), ncol=4, frameon=False, fontsize=8)

    def serie(ax, x, y, sessao, backend, reta=True):
        ax.plot(x, y, linestyle="none", marker=primaria.MARCADORES[backend], markersize=4,
                color=primaria.CORES[backend], alpha=0.85,
                markerfacecolor=primaria.CORES[backend] if LINHA[sessao] == "-" else "white",
                label=f"{NOME_CURTO[sessao]} {backend}")
        if reta and len(x) > 2:
            a, b = np.polyfit(x, y, 1)
            xs = np.array([min(x), max(x)])
            ax.plot(xs, a * xs + b, linestyle=LINHA[sessao], linewidth=2,
                    color=primaria.CORES[backend])

    # tendência pela ordem da rodada na sessão
    fig, eixos = plt.subplots(1, len(N_TENDENCIA), figsize=(10, 4.2), dpi=150)
    for ax, n in zip(eixos, N_TENDENCIA):
        for sessao in ORDEM_SESSOES:
            v = sorted(_validas(linhas, sessao_id=sessao, N=n), key=lambda l: l["ordem_na_sessao"])
            if v:
                serie(ax, [l["ordem_na_sessao"] for l in v], [l["eps_agregado"] for l in v],
                      sessao, v[0]["backend"])
        ax.set_title(f"N = {n}", fontsize=11)
        ax.set_xlabel("Ordem da rodada na sessão (1–60)")
        ax.set_ylabel("EPS agregado (eventos/s)")
        eixo(ax)
    legenda_acima(fig, eixos[0])
    fig.suptitle("EPS agregado pela ordem da rodada — exploratória (não pré-registrada)",
                 fontsize=11)
    salvar(fig, "fig_tendencia_ordem",
           "Pontos: rodadas válidas. Retas: mínimos quadrados por sessão "
           "(contínua = 1ª sessão do backend; tracejada = 2ª)", topo=0.88)

    # tendência pelo horário de relógio (eixo comum às 4 sessões)
    import matplotlib.dates as mdates
    fig, eixos = plt.subplots(1, len(N_TENDENCIA), figsize=(10, 4.2), dpi=150)
    for ax, n in zip(eixos, N_TENDENCIA):
        for sessao in ORDEM_SESSOES:
            v = sorted(_validas(linhas, sessao_id=sessao, N=n), key=lambda l: l["ordem_na_sessao"])
            if not v:
                continue
            x = [mdates.date2num(datetime.fromtimestamp(l["inicio_carga_epoch_ns"] / 1e9, FUSO)
                                 .replace(tzinfo=None)) for l in v]
            serie(ax, x, [l["eps_agregado"] for l in v], sessao, v[0]["backend"])
            ax.annotate(NOME_CURTO[sessao], (x[0], max(l["eps_agregado"] for l in v)),
                        xytext=(0, 6), textcoords="offset points", fontsize=8, color="#333333")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Hh"))
        ax.set_title(f"N = {n}", fontsize=11)
        ax.set_xlabel("Horário local do início da carga (06/12 → 07/12)")
        ax.set_ylabel("EPS agregado (eventos/s)")
        ax.margins(y=0.12)
        eixo(ax)
    legenda_acima(fig, eixos[0])
    fig.suptitle("EPS agregado pelo horário — exploratória (não pré-registrada)", fontsize=11)
    salvar(fig, "fig_tendencia_horario",
           "Pontos: rodadas válidas. Retas: mínimos quadrados por sessão. "
           "Sem medida de temperatura ou frequência (D22)", topo=0.88)

    # RAM ao longo de uma rodada N = 64
    if curvas:
        fig, ax = plt.subplots(figsize=(8, 4.4), dpi=150)
        for sessao in ORDEM_SESSOES:
            c = [x for x in curvas if x["sessao_id"] == sessao]
            if c:
                backend = c[0]["backend"]
                ax.plot([x["t_s"] for x in c], [x["delta_mediana_mib"] for x in c],
                        linestyle=LINHA[sessao], linewidth=2, color=primaria.CORES[backend],
                        label=f"{NOME_CURTO[sessao]} {backend}")
                if LINHA[sessao] == "-":       # as 2 sessões do backend quase coincidem
                    ax.annotate(backend, (c[-1]["t_s"], c[-1]["delta_mediana_mib"]),
                                xytext=(4, 0), textcoords="offset points", va="center",
                                fontsize=8, color="#333333")
        for x, texto in ((-23, "baseline"), (37, "carga (0–75 s)"), (93, "recuperação")):
            ax.annotate(texto, (x, 1), xycoords=("data", "axes fraction"), ha="center",
                        va="top", fontsize=8, color="#555555")
        for x in (0, 75, 78):
            ax.axvline(x, color="#bbbbbb", linewidth=1, linestyle=":")
        ax.axhline(0, color="#888888", linewidth=1)
        ax.set_xlim(right=122)
        ax.set_xlabel("Segundos desde o início da carga")
        ax.set_ylabel("RAM disponível − média do baseline (MiB)")
        ax.set_title("RAM disponível do host numa rodada N = 64 — exploratória "
                     "(não pré-registrada)", fontsize=10)
        eixo(ax)
        ax.legend(frameon=False, fontsize=8, loc="lower left")
        salvar(fig, "fig_ram_rodada_N64",
               "Mediana por segundo das 15 rodadas N = 64 de cada sessão. "
               "Containers criados ~10 s antes da carga; removidos antes da recuperação")
    return arquivos


def metadados(raiz_dados, sessoes):
    meta = primaria.metadados(raiz_dados, sessoes)
    meta["script"] = "scripts/analise_sysbench_exploratoria.py"
    meta["rotulo"] = ROTULO
    meta["nivel_bonferroni"] = NIVEL_BONFERRONI
    meta["fuso_horario"] = "-03:00"
    meta["statsmodels"] = importlib.util.find_spec("statsmodels") is not None
    return meta


def analisar(raiz_dados, saida, gerar_figuras=True):
    raiz_dados, saida = Path(raiz_dados), Path(saida)
    sessoes = primaria.descobrir_sessoes(raiz_dados)
    linhas = complementar(primaria.ler_rodadas(sessoes), raiz_dados)
    saida.mkdir(parents=True, exist_ok=True)
    meta = metadados(raiz_dados, sessoes)
    bonf = tabela_bonferroni(linhas)
    sess = tabela_sessoes(linhas)
    mesmo = tabela_mesmo_backend(linhas)
    abba = tabela_abba(linhas) if all(any(l["sessao_id"] == s for l in linhas)
                                      for s in ORDEM_SESSOES) else []
    tend = tabela_tendencia(linhas)
    rec = tabela_recuperacao(linhas)
    curvas = curvas_ram(linhas, raiz_dados)
    carry = tabela_carryover(linhas)
    ram_sessao = tabela_ram_sessao(linhas)
    rq4 = tabela_rq4_variacao(linhas)
    ram_n = tabela_ram_n1_n64(linhas)
    escritas = {"ram_carryover.csv": carry, "ram_baseline_sessao.csv": ram_sessao,
                "rq4_variacao_desde_N4.csv": rq4, "ram_variacao_N1_N64.csv": ram_n,"bonferroni_diferencas.csv": bonf, "sessoes_resumo.csv": sess,
                "sessoes_mesmo_backend.csv": mesmo, "abba_backend.csv": abba,
                "tendencia_inclinacoes.csv": tend, "ram_recuperacao.csv": rec,
                "ram_curva_N64.csv": curvas,
                "rodadas_tempo.csv": [
                    {k: l.get(k) for k in ("sessao_id", "backend", "rodada", "N", "ordem_na_sessao",
                                           "inicio_carga_local", "horas_desde_inicio_sessao",
                                           "eps_agregado", "ram_disp_media_delta_mib",
                                           "rec_delta_media_mib", "rec_delta_final_mib",
                                           "ram_base_seguinte_menos_atual_mib", "N_anterior",
                                           "ram_disp_media_delta_sessao_mib",
                                           "ram_disp_min_delta_sessao_mib")}
                    for l in linhas if l["valida"]]}
    for nome, tabela in escritas.items():
        primaria.escrever_csv(saida / nome, tabela)
    escrever_markdown(saida / "tabelas_exploratorias.md", meta, bonf, sess, mesmo, abba,
                      tend, rec, carry, ram_sessao, rq4, ram_n)
    meta["figuras"] = figuras(saida, linhas, curvas) if gerar_figuras else []
    meta["rodadas_validas"] = sum(l["valida"] for l in linhas)
    (saida / "metadados.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False)
                                          + "\n", encoding="utf-8")
    return meta, linhas


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dados", type=Path, default=RAIZ / "dados/oficial/testes_basicos")
    parser.add_argument("--saida", type=Path, default=RAIZ / "resultados/sysbench/exploratoria")
    parser.add_argument("--sem-figuras", action="store_true")
    args = parser.parse_args(argv)
    try:
        meta, _ = analisar(args.dados, args.saida, not args.sem_figuras)
    except (primaria.FalhaAnalise, primaria.verificador.FalhaVerificacao) as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    print(f"{meta['rodadas_validas']} rodadas válidas; saídas em {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
