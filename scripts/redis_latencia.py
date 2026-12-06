"""Latência agregada da rodada Redis a partir dos histogramas HDR dos pares.

[PROPOSTA] Percentis não podem ser somados nem tirados em média. O percentil
da rodada é calculado sobre a união das operações de todos os pares: os
histogramas de cada par (arquivos .hgrm gravados pelo memtier com
--hdr-file-prefix) são somados contagem a contagem e o percentil é lido da
distribuição somada. Cada par pesa pelo número de operações que fez.

Os arquivos .hgrm trazem a distribuição percentil impressa (colunas Value,
Percentile, TotalCount). A contagem de cada linha é atribuída ao valor da
linha, que é o limite superior do intervalo: o resultado é conservador (nunca
menor que o percentil exato da grade impressa). Para saber se a unidade e a
resolução estão certas, cada par é conferido contra os p50/p99 do JSON do
memtier (`conferir_par`). Se a conferência falhar, só a LATÊNCIA da rodada
fica inválida (confiavel = False, colunas de latência vazias no CSV); a rodada
e o throughput continuam válidos.

Conferência "dentro da resolução" [VERIFICADO no código do memtier 2.5.1]:
o JSON traz hdr_value_at_percentile(q)/1000 com 3 casas (run_stats.cpp:1301-1309)
e o .hgrm traz a grade impressa por hdr_percentiles_print com granularidade 10 e
escala 1000 (run_stats.cpp:775-779; run_stats_types.h:22-29). O valor exato do
percentil fica entre o valor da última linha da grade com acumulada abaixo da
posição pedida e o valor da primeira linha que a alcança. A posição usada pelo
HDR é round(q·total) e a usada aqui é ceil(q·total): as duas entram na faixa.
"""

import math
import re
from pathlib import Path

# Arredondamento de 3 casas (ms) do JSON e do .hgrm.
FOLGA_ARREDONDAMENTO_MS = 0.001

_LINHA = re.compile(r"^\s*([0-9.]+)\s+([0-9.]+)\s+([0-9]+)(?:\s+(\S+))?\s*$")


def ler_hgrm(texto):
    """Devolve [(valor, contagem_acumulada)] em ordem crescente."""
    linhas = []
    for bruta in texto.splitlines():
        if not bruta.strip() or bruta.lstrip().startswith(("#", "Value")):
            continue
        casamento = _LINHA.match(bruta)
        if not casamento:
            raise ValueError(f"Linha inesperada no .hgrm: {bruta.strip()[:60]}")
        valor, percentil, acumulada = casamento.group(1, 2, 3)
        valor, percentil, acumulada = float(valor), float(percentil), int(acumulada)
        if not (math.isfinite(valor) and 0 <= percentil <= 1):
            raise ValueError("Valor ou percentil inválido no .hgrm")
        if linhas and (valor < linhas[-1][0] or acumulada < linhas[-1][1]):
            raise ValueError(".hgrm fora de ordem")
        linhas.append((valor, acumulada))
    if not linhas or linhas[-1][1] <= 0:
        raise ValueError(".hgrm sem contagens")
    return linhas


def contagens(linhas):
    """Converte acumuladas em contagens por valor (limite superior)."""
    resultado, anterior = [], 0
    for valor, acumulada in linhas:
        if acumulada > anterior:
            resultado.append((valor, acumulada - anterior))
        anterior = acumulada
    return resultado


def somar(histogramas):
    """Soma histogramas no formato [(valor, contagem)]."""
    total = {}
    for histograma in histogramas:
        for valor, contagem in histograma:
            total[valor] = total.get(valor, 0) + contagem
    return sorted(total.items())


def percentil(histograma, q):
    """Menor valor cuja contagem acumulada alcança ceil(q * total)."""
    if not 0 < q <= 1:
        raise ValueError("q deve estar em (0, 1]")
    total = sum(contagem for _, contagem in histograma)
    if total <= 0:
        raise ValueError("histograma vazio")
    alvo = math.ceil(q * total)
    acumulada = 0
    for valor, contagem in histograma:
        acumulada += contagem
        if acumulada >= alvo:
            return valor
    return histograma[-1][0]


def escolher_arquivo(pasta_par, fase="medicao"):
    """Escolhe o .hgrm de GET da fase (nomes do memtier 2.5.1: run_stats.cpp:821 e 859)."""
    candidatos = sorted(Path(pasta_par).glob(f"{fase}-latencia*.hgrm"))
    for criterio in ("_GET_", "FULL_RUN"):
        escolhidos = [c for c in candidatos if criterio in c.name]
        if len(escolhidos) == 1:
            return escolhidos[0]
        if len(escolhidos) > 1:
            raise ValueError(f"Mais de um .hgrm com {criterio} em {pasta_par}")
    raise ValueError(f"Nenhum .hgrm de {fase} em {pasta_par}")


def faixa_resolucao(histograma, q):
    """(mínimo, máximo) possíveis para o percentil exato, dada a grade impressa."""
    total = sum(contagem for _, contagem in histograma)
    posicoes = (max(1, int(q * total + 0.5)), max(1, math.ceil(q * total)))
    menor_posicao, maior_posicao = min(posicoes), max(posicoes)
    minimo, acumulada = 0.0, 0
    for valor, contagem in histograma:
        if acumulada + contagem >= menor_posicao:
            break
        acumulada += contagem
        minimo = valor
    maximo, acumulada = histograma[-1][0], 0
    for valor, contagem in histograma:
        acumulada += contagem
        if acumulada >= maior_posicao:
            maximo = valor
            break
    return minimo, maximo


def conferir_par(histograma, p50_json, p99_json):
    """O p50/p99 do JSON do memtier precisa cair dentro da resolução do .hgrm."""
    conferencia = {}
    for nome, q, referencia in (("p50", 0.50, p50_json), ("p99", 0.99, p99_json)):
        minimo, maximo = faixa_resolucao(histograma, q)
        conferencia[nome] = {
            "hgrm_ms": percentil(histograma, q), "json_ms": referencia,
            "faixa_hgrm_ms": [minimo, maximo],
            "ok": (minimo - FOLGA_ARREDONDAMENTO_MS <= referencia
                   <= maximo + FOLGA_ARREDONDAMENTO_MS),
        }
    return conferencia


def _mediana(valores):
    ordenados = sorted(valores)
    meio = len(ordenados) // 2
    if len(ordenados) % 2:
        return ordenados[meio]
    return (ordenados[meio - 1] + ordenados[meio]) / 2


def latencia_rodada(pares):
    """pares: [{"par", "pasta", "p50_ms", "p99_ms", "ops_get"}] da fase de medição.

    Devolve o p50/p99 agregado (histogramas somados), a mediana e o máximo dos
    p99 por par (descritivos; o máximo é o "pior par") e a conferência.
    """
    resultado = {
        "metodo": "soma dos histogramas HDR dos pares; percentil da distribuição somada",
        "p99_ms_por_par": {str(p["par"]): p["p99_ms"] for p in pares},
        "p99_ms_mediana_pares": _mediana([p["p99_ms"] for p in pares]) if pares else None,
        "p99_ms_pior_par": max((p["p99_ms"] for p in pares), default=None),
        "p50_ms_agregado": None, "p99_ms_agregado": None,
        "confiavel": False, "conferencia_por_par": {}, "erros": [],
    }
    histogramas = []
    for par in pares:
        try:
            arquivo = escolher_arquivo(par["pasta"])
            histograma = contagens(ler_hgrm(arquivo.read_text(encoding="utf-8")))
        except (OSError, ValueError) as erro:
            resultado["erros"].append(f"par {par['par']}: {erro}")
            continue
        conferencia = conferir_par(histograma, par["p50_ms"], par["p99_ms"])
        conferencia["arquivo"] = arquivo.name
        conferencia["operacoes_hgrm"] = sum(c for _, c in histograma)
        resultado["conferencia_por_par"][str(par["par"])] = conferencia
        if not (conferencia["p50"]["ok"] and conferencia["p99"]["ok"]):
            resultado["erros"].append(f"par {par['par']}: .hgrm diverge do JSON do memtier")
        histogramas.append(histograma)
    if histogramas and len(histogramas) == len(pares):
        soma = somar(histogramas)
        resultado["p50_ms_agregado"] = percentil(soma, 0.50)
        resultado["p99_ms_agregado"] = percentil(soma, 0.99)
        resultado["operacoes_agregadas"] = sum(c for _, c in soma)
    resultado["confiavel"] = not resultado["erros"] and resultado["p99_ms_agregado"] is not None
    return resultado
