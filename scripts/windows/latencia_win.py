"""Latência agregada da rodada Redis no kit Windows, lida da tabela .txt.

Defeito herdado do Linux (RELATORIO_REDIS.md, seções 7.6 e 8.4):
`redis_latencia.escolher_arquivo` escolhe `medicao-latencia_GET_command_run_1.hgrm`,
que no memtier 2.5.1 é um log de intervalos do HdrHistogram (histogramas
compactados, começando por "StartTimestamp",...), e não a tabela de percentis.
O parser para na primeira linha e a latência sai `confiavel = False` em toda
rodada. A tabela de percentis está em `medicao-latencia_GET_command_run_1.txt`.

Correção SÓ no kit Windows (scripts/redis_latencia.py não é alterado):
- arquivo: a tabela `.txt` de GET da medição, por nome exato;
- funções: as existentes de redis_latencia (ler_hgrm, contagens, somar,
  percentil, faixa_resolucao), como no recálculo exploratório do Linux
  (scripts/analise_redis_exploratoria.py, latencia_txt);
- conferências mantidas: p50/p99 de cada par contra o JSON do memtier e total
  de operações da tabela igual ao ops_get do par;
- folga da conferência: 0,0055 ms (a do recálculo do Linux): o .txt imprime 2
  casas e o JSON 3; a folga cobre meia unidade de cada arredondamento;
- saída no mesmo formato de redis_latencia.latencia_rodada (as colunas do
  rodadas.csv continuam as mesmas). Nenhuma exceção sai daqui.
"""
import json
from pathlib import Path

from scripts import redis_latencia as lat

ARQUIVO_TXT = "medicao-latencia_GET_command_run_1.txt"
FOLGA_TXT_MS = 0.005 + 0.0005
METODO = ("soma dos histogramas dos pares lidos da tabela de percentis .txt do memtier "
          f"({ARQUIVO_TXT}); percentil da distribuição somada")


def conferir_par_txt(histograma, p50_json, p99_json, folga=FOLGA_TXT_MS):
    """Como redis_latencia.conferir_par, com a folga do .txt (2 casas)."""
    conferencia = {}
    for nome, q, ref in (("p50", 0.50, p50_json), ("p99", 0.99, p99_json)):
        minimo, maximo = lat.faixa_resolucao(histograma, q)
        valido = (not isinstance(ref, bool) and isinstance(ref, (int, float))
                  and ref == ref and abs(ref) != float("inf"))
        conferencia[nome] = {
            "txt_ms": lat.percentil(histograma, q), "json_ms": ref if valido else None,
            "faixa_txt_ms": [minimo, maximo],
            "ok": bool(valido and minimo - folga <= ref <= maximo + folga)}
    return conferencia


def latencia_rodada_txt(pares):
    """pares: [{"par", "pasta", "p50_ms", "p99_ms", "ops_get"}] da fase de medição."""
    p99s = [p["p99_ms"] for p in pares]
    resultado = {
        "metodo": METODO, "arquivo": ARQUIVO_TXT, "folga_conferencia_ms": FOLGA_TXT_MS,
        "p99_ms_por_par": {str(p["par"]): p["p99_ms"] for p in pares},
        "p99_ms_mediana_pares": lat._mediana(p99s) if pares else None,
        "p99_ms_pior_par": max(p99s, default=None),
        "p50_ms_agregado": None, "p99_ms_agregado": None,
        "confiavel": False, "conferencia_por_par": {}, "erros": [],
    }
    histogramas = []
    for par in pares:
        arquivo = Path(par["pasta"]) / ARQUIVO_TXT
        try:
            histograma = lat.contagens(lat.ler_hgrm(arquivo.read_text(encoding="utf-8")))
            conferencia = conferir_par_txt(histograma, par.get("p50_ms"), par.get("p99_ms"))
        except (OSError, ValueError, TypeError, ArithmeticError) as erro:
            resultado["erros"].append(f"par {par['par']}: {type(erro).__name__}: {erro}")
            continue
        conferencia["arquivo"] = arquivo.name
        conferencia["operacoes_txt"] = sum(c for _, c in histograma)
        conferencia["ops_get"] = par.get("ops_get")
        resultado["conferencia_por_par"][str(par["par"])] = conferencia
        if not (conferencia["p50"]["ok"] and conferencia["p99"]["ok"]):
            resultado["erros"].append(f"par {par['par']}: .txt diverge do JSON do memtier")
        if conferencia["operacoes_txt"] != par.get("ops_get"):
            resultado["erros"].append(
                f"par {par['par']}: .txt com {conferencia['operacoes_txt']} operações, "
                f"memtier com {par.get('ops_get')}")
        histogramas.append(histograma)
    if histogramas and len(histogramas) == len(pares):
        soma = lat.somar(histogramas)
        resultado["p50_ms_agregado"] = lat.percentil(soma, 0.50)
        resultado["p99_ms_agregado"] = lat.percentil(soma, 0.99)
        resultado["operacoes_agregadas"] = sum(c for _, c in soma)
    resultado["confiavel"] = not resultado["erros"] and resultado["p99_ms_agregado"] is not None
    return resultado


def pares_da_pasta(pasta_rodada, n):
    """Lê par-1..par-N/metricas.json, como redis_sessao.metricas_rodada."""
    pares = []
    for i in range(1, n + 1):
        pasta = Path(pasta_rodada) / f"par-{i}"
        medicao = json.loads((pasta / "metricas.json").read_text(encoding="utf-8"))["fases"]["medicao"]
        pares.append({"par": i, "pasta": pasta, "p50_ms": medicao["p50_ms"],
                      "p99_ms": medicao["p99_ms"], "ops_get": medicao["ops_get"]})
    return pares


def metricas_rodada_win(rodada, metricas_linux):
    """Métricas do Linux com a latência trocada pela leitura do .txt."""
    pares = [{"par": p.numero, "pasta": rodada.pasta_par(p), **{
        k: v for k, v in json.loads((rodada.pasta_par(p) / "metricas.json").read_text(
            encoding="utf-8"))["fases"]["medicao"].items()
        if k in ("p50_ms", "p99_ms", "ops_get")}} for p in rodada.pares]
    metricas = dict(metricas_linux)
    metricas["latencia"] = latencia_rodada_txt(pares)
    return metricas
