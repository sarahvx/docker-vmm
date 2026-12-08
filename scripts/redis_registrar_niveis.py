#!/usr/bin/env python3
"""Registra os níveis de N (pares) da campanha Redis, escolhidos pela Sarah.

Uso: python3 -B -m scripts.redis_registrar_niveis --niveis 1 4 16 64 \
         --origem "piloto de capacidade de DD/MM, resumo <arquivo>"
Grava protocolo/redis/niveis_redis.json e o sidecar .sha256 (para comitar).
"""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .redis_prototipo import NIVEIS_N

DESTINO = Path(__file__).resolve().parent.parent / "protocolo" / "redis" / "niveis_redis.json"


def registrar(niveis, origem, destino=DESTINO):
    if not niveis or len(set(niveis)) != len(niveis) or any(n not in NIVEIS_N for n in niveis):
        raise ValueError(f"níveis devem ser únicos e estar em {NIVEIS_N}")
    if not origem.strip():
        raise ValueError("informe a origem da decisão")
    destino = Path(destino)
    if destino.exists():
        raise ValueError(f"{destino} já existe; mudar os níveis é desvio declarado, não sobrescrevo")
    dados = {"versao": 1, "niveis": sorted(niveis), "origem": origem,
             "registrado_em": datetime.now(timezone.utc).isoformat()}
    destino.write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sha256 = hashlib.sha256(destino.read_bytes()).hexdigest()
    destino.with_name(destino.name + ".sha256").write_text(f"{sha256}  {destino.name}\n",
                                                          encoding="ascii")
    return dados, sha256


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--niveis", type=int, nargs="+", required=True)
    parser.add_argument("--origem", required=True)
    parser.add_argument("--saida", type=Path, default=DESTINO)
    args = parser.parse_args(argv)
    try:
        dados, sha256 = registrar(args.niveis, args.origem, args.saida)
    except (OSError, ValueError) as erro:
        parser.error(str(erro))
    print(json.dumps(dados, indent=2, ensure_ascii=False))
    print(f"Níveis salvos em: {args.saida}\nSHA-256: {sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
