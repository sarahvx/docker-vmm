#!/usr/bin/env python3
"""Verificador independente do GET/s agregado das rodadas Redis.

Recalcula, só a partir dos arquivos brutos de cada par, a métrica primária
gravada pelo driver em `resultado_rodada.json` e confere os critérios de
contadores da seção 5 do protocolo. Não importa nenhum módulo do driver.

Por par (fase de medição):
- GET bem-sucedidos = keyspace_hits(redis-depois-medicao.txt)
                      − keyspace_hits(redis-entre-fases.txt);
- chamadas GET      = delta de cmdstat_get:calls entre os mesmos arquivos;
- misses            = delta de keyspace_misses;
- operações memtier = "ALL STATS" → "Gets" → "Count" de medicao.json;
- duração (ms)      = "ALL STATS" → "Runtime" → "Total duration" de medicao.json;
- taxa              = GET bem-sucedidos × 1000 / duração.

GET/s agregado = soma das taxas dos N pares. A rodada passa quando o valor
recalculado coincide com o gravado (diferença relativa ≤ 1e-9), quando
chamadas = hits > 0, misses = 0 e 0 ≤ hits − operações memtier ≤ 16 em todos
os pares. Também se registra a soma de Ops/sec do memtier (conferência).

Só lê dados; grava um CSV por rodada e imprime o resumo. Código 0 = todas as
rodadas válidas passaram.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TOLERANCIA_RELATIVA = 1e-9
EM_VOO_MAXIMO = 16          # 16 conexões, pipeline 1
_INFO = re.compile(r"^(keyspace_hits|keyspace_misses):(\d+)\s*$")
_CMD_GET = re.compile(r"^cmdstat_get:calls=(\d+),")


def contadores_info(caminho):
    """keyspace_hits, keyspace_misses e cmdstat_get:calls de um INFO do Redis."""
    valores = {}
    for linha in Path(caminho).read_text(encoding="utf-8").splitlines():
        casamento = _INFO.match(linha)
        if casamento:
            valores[casamento.group(1)] = int(casamento.group(2))
            continue
        casamento = _CMD_GET.match(linha)
        if casamento:
            valores["get_calls"] = int(casamento.group(1))
    valores.setdefault("get_calls", 0)       # sem GET ainda: a linha não aparece
    for chave in ("keyspace_hits", "keyspace_misses"):
        if chave not in valores:
            raise ValueError(f"{caminho}: {chave} ausente")
    return valores


def verificar_par(pasta_par):
    antes = contadores_info(pasta_par / "redis-entre-fases.txt")
    depois = contadores_info(pasta_par / "redis-depois-medicao.txt")
    memtier = json.loads((pasta_par / "medicao.json").read_text(encoding="utf-8"))
    total = memtier["ALL STATS"]
    duracao_ms = total["Runtime"]["Total duration"]
    ops = total["Gets"]["Count"]
    hits = depois["keyspace_hits"] - antes["keyspace_hits"]
    calls = depois["get_calls"] - antes["get_calls"]
    misses = depois["keyspace_misses"] - antes["keyspace_misses"]
    problemas = []
    if not (isinstance(duracao_ms, (int, float)) and duracao_ms > 0):
        problemas.append("duração inválida")
    if calls != hits or hits <= 0:
        problemas.append(f"calls {calls} != hits {hits}")
    if misses != 0:
        problemas.append(f"misses {misses}")
    if not 0 <= hits - ops <= EM_VOO_MAXIMO:
        problemas.append(f"hits − ops = {hits - ops}")
    return {
        "taxa": hits * 1000 / duracao_ms if duracao_ms else float("nan"),
        "ops_s_memtier": float(total["Gets"]["Ops/sec"]),
        "em_voo": hits - ops,
        "duracao_ms": duracao_ms,
        "problemas": problemas,
    }


def verificar_rodada(pasta):
    resultado = json.loads((pasta / "resultado_rodada.json").read_text(encoding="utf-8"))
    n = resultado["n"]
    pares = [pasta / f"par-{i}" for i in range(1, n + 1)]
    registro = {"sessao": pasta.parent.name, "rodada": pasta.name, "N": n,
                "valida_driver": resultado.get("valida") is True}
    gravado = ((resultado.get("metricas") or {}).get("throughput") or {}).get(
        "get_s_redis_agregado")
    registro["get_s_gravado"] = gravado
    try:
        por_par = [verificar_par(p) for p in pares]
    except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError) as erro:
        registro.update(get_s_recalculado=None, dif_relativa=None, ops_s_memtier=None,
                        dif_memtier_pct=None, em_voo_max=None, duracao_min_ms=None,
                        duracao_max_ms=None, problemas=f"leitura: {erro}", passou=False)
        return registro
    recalculado = sum(p["taxa"] for p in por_par)
    ops_s = sum(p["ops_s_memtier"] for p in por_par)
    problemas = [f"par {i}: {x}" for i, p in enumerate(por_par, 1) for x in p["problemas"]]
    dif = (None if gravado is None
           else abs(recalculado - gravado) / max(abs(gravado), 1e-300))
    if gravado is None:
        problemas.append("GET/s gravado ausente")
    elif dif > TOLERANCIA_RELATIVA:
        problemas.append(f"diferença relativa {dif:.3g}")
    registro.update(
        get_s_recalculado=recalculado, dif_relativa=dif, ops_s_memtier=ops_s,
        dif_memtier_pct=(ops_s - recalculado) / recalculado * 100,
        em_voo_max=max(p["em_voo"] for p in por_par),
        duracao_min_ms=min(p["duracao_ms"] for p in por_par),
        duracao_max_ms=max(p["duracao_ms"] for p in por_par),
        problemas="; ".join(problemas), passou=not problemas)
    return registro


def verificar(raiz_dados):
    registros = []
    for sessao in sorted(Path(raiz_dados).glob("*/configuracao_sessao.json")):
        for pasta in sorted(sessao.parent.glob("rodada_*/")):
            if (pasta / "resultado_rodada.json").exists():
                registros.append(verificar_rodada(pasta))
    return registros


def escrever_csv(caminho, registros):
    campos = list(registros[0])
    with Path(caminho).open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos, lineterminator="\n")
        escritor.writeheader()
        for r in registros:
            escritor.writerow({k: (f"{v:.10g}" if isinstance(v, float) else v)
                               for k, v in r.items()})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dados", type=Path, default=RAIZ / "dados/oficial/redis")
    parser.add_argument("--saida", type=Path,
                        default=RAIZ / "resultados/redis/verificacao_independente.csv")
    args = parser.parse_args(argv)
    registros = verificar(args.dados)
    if not registros:
        print(f"ERRO: nenhuma rodada em {args.dados}", file=sys.stderr)
        return 1
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    escrever_csv(args.saida, registros)
    validas = [r for r in registros if r["valida_driver"]]
    falhas = [r for r in validas if not r["passou"]]
    difs = [r["dif_relativa"] for r in validas if r["dif_relativa"] is not None]
    memtier = [abs(r["dif_memtier_pct"]) for r in validas if r["dif_memtier_pct"] is not None]
    print(f"rodadas: {len(registros)}; válidas pelo driver: {len(validas)}; "
          f"verificador OK: {len(validas) - len(falhas)}/{len(validas)}")
    if difs:
        print(f"maior diferença relativa recalculado × gravado: {max(difs):.3g}")
    if memtier:
        print(f"maior |Ops/sec memtier − GET/s Redis|: {max(memtier):.4f} %")
    for r in falhas:
        print(f"FALHOU {r['sessao']}/{r['rodada']}: {r['problemas']}")
    return 0 if not falhas else 2


if __name__ == "__main__":
    raise SystemExit(main())
