#!/usr/bin/env python3
"""Sorteia e registra a sequência de sessões ABBA ou BAAB."""

import argparse
import hashlib
import json
import random
from pathlib import Path


def sortear(semente):
    if isinstance(semente, bool) or not isinstance(semente, int) or semente < 0:
        raise ValueError("A semente deve ser um inteiro não negativo.")
    sequencias = ("ABBA", "BAAB")
    return {
        "versao": 1,
        "semente": semente,
        "opcoes": list(sequencias),
        "sequencia": random.Random(semente).choice(sequencias),
    }


def gravar_sorteio(sorteio, destino):
    destino = Path(destino)
    conteudo = json.dumps(sorteio, indent=2, ensure_ascii=False) + "\n"
    destino.write_text(conteudo, encoding="utf-8")
    sha256 = hashlib.sha256(destino.read_bytes()).hexdigest()
    destino.with_suffix(destino.suffix + ".sha256").write_text(
        f"{sha256}  {destino.name}\n", encoding="ascii"
    )
    return sha256


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semente", type=int, required=True)
    parser.add_argument("--saida", type=Path)
    args = parser.parse_args(argv)
    try:
        sorteio = sortear(args.semente)
        destino = args.saida or Path(f"sequencia_sessoes_{args.semente}.json")
        sha256 = gravar_sorteio(sorteio, destino)
    except (OSError, ValueError) as erro:
        parser.error(str(erro))
    print(json.dumps(sorteio, indent=2, ensure_ascii=False))
    print(f"Sorteio salvo em: {destino}")
    print(f"SHA-256: {sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
