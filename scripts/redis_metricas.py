"""Leitura das métricas JSON de uma execução GET do memtier 2.5.1."""

import json
import math


def _sem_chaves_duplicadas(pares):
    objeto = {}
    for chave, valor in pares:
        if chave in objeto:
            raise ValueError(f"Chave duplicada no JSON do memtier: {chave}")
        objeto[chave] = valor
    return objeto


def _constante_invalida(constante):
    raise ValueError(f"Constante inválida no JSON do memtier: {constante}")


def _objeto(pai, campo):
    valor = pai.get(campo)
    if not isinstance(valor, dict):
        raise ValueError(f"Objeto ausente ou inválido no JSON do memtier: {campo}")
    return valor


def _inteiro(pai, campo, minimo=0):
    valor = pai.get(campo)
    if type(valor) is not int or valor < minimo:
        raise ValueError(f"{campo} deve ser inteiro e maior ou igual a {minimo}")
    return valor


def _numero(pai, campo):
    valor = pai.get(campo)
    if (type(valor) not in (int, float) or valor < 0
            or (type(valor) is float and not math.isfinite(valor))):
        raise ValueError(f"{campo} deve ser numérico, finito e não negativo")
    return valor


def _percentil(latencias, percentil):
    chaves = (f"{percentil}.00", f"{percentil}.000")
    presentes = [chave for chave in chaves if chave in latencias]
    if not presentes:
        raise ValueError(f"{percentil} ausente; esperada uma chave entre {chaves}")
    if len(presentes) != 1:
        raise ValueError(f"{percentil} ambíguo; presentes as grafias {presentes}")
    return _numero(latencias, presentes[0])


def ler_memtier(texto, duracao_nominal_s):
    """Lê métricas da única execução GET em tempo fixo (formato 2).

    Gets.Count pode incluir respostas de erro do Redis. O chamador precisa
    verificar esses erros separadamente antes de confirmar GETs bem-sucedidos.
    Hits/sec e Misses/sec têm arredondamento e são preservados como taxas.
    """
    if type(duracao_nominal_s) is not int or duracao_nominal_s <= 0:
        raise ValueError("A duração nominal deve ser um inteiro positivo")

    try:
        dados = json.loads(
            texto,
            object_pairs_hook=_sem_chaves_duplicadas,
            parse_constant=_constante_invalida,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON do memtier inválido na linha {exc.lineno}") from exc
    if not isinstance(dados, dict):
        raise ValueError("O documento do memtier deve ser um objeto JSON")

    informacoes = _objeto(dados, "run information")
    if _inteiro(informacoes, "Format version") != 2:
        raise ValueError("Versão inesperada do formato JSON do memtier")
    if _inteiro(informacoes, "Seconds", minimo=1) != duracao_nominal_s:
        raise ValueError("A duração nominal do memtier diverge da duração solicitada")

    estatisticas = _objeto(dados, "ALL STATS")
    runtime = _objeto(estatisticas, "Runtime")
    if runtime.get("Time unit") != "MILLISECONDS":
        raise ValueError("A unidade de Runtime do memtier deve ser MILLISECONDS")
    if runtime.get("Interrupted") != "false":
        raise ValueError("Runtime indica interrupção ou está sem status reconhecido")
    inicio = _inteiro(runtime, "Start time", minimo=1)
    fim = _inteiro(runtime, "Finish time", minimo=1)
    duracao = _inteiro(runtime, "Total duration", minimo=1)
    if fim - inicio != duracao:
        raise ValueError("A duração interna diverge dos marcos Start time e Finish time")

    gets = _objeto(estatisticas, "Gets")
    totais = _objeto(estatisticas, "Totals")
    ops = _inteiro(gets, "Count", minimo=1)
    if _inteiro(totais, "Count") != ops:
        raise ValueError("O total de operações diverge do número de GETs")
    taxa = _numero(gets, "Ops/sec")
    if taxa == 0:
        raise ValueError("A taxa de operações GET deve ser positiva")

    latencias = _objeto(gets, "Percentile Latencies")
    p50 = _percentil(latencias, "p50")
    p95 = _percentil(latencias, "p95")
    p99 = _percentil(latencias, "p99")
    if not p50 <= p95 <= p99:
        raise ValueError("Percentis de latência GET em ordem inválida")

    return {
        "inicio_epoch_ms": inicio,
        "fim_epoch_ms": fim,
        "duracao_real_ms": duracao,
        "ops_get": ops,
        "ops_s": taxa,
        "hits_s": _numero(gets, "Hits/sec"),
        "misses_s": _numero(gets, "Misses/sec"),
        "erros_conexao": _inteiro(totais, "Connection Errors"),
        "p50_ms": p50,
        "p95_ms": p95,
        "p99_ms": p99,
    }
