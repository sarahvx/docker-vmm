#!/usr/bin/env python3
"""Mesmas imagens Redis nos dois backends: docker save, docker load e conferência.

Uso (da raiz do repositório):
    python3 -B -m scripts.redis_imagens salvar   --pasta ~/campanha_redis_imagens
    python3 -B -m scripts.redis_imagens carregar --manifesto ~/campanha_redis_imagens/manifesto_imagens_redis.json
    python3 -B -m scripts.redis_imagens conferir --manifesto ~/campanha_redis_imagens/manifesto_imagens_redis.json

`salvar` grava um único tar com as duas imagens, o SHA-256 do tar e, por
imagem, o ID, os RepoDigests, a lista de camadas (RootFS.Layers) e os rótulos.
`carregar` confere o SHA-256 do tar antes do `docker load`. `conferir` sai com
código 0 só se os IDs locais forem iguais aos do manifesto; se o ID mudar mas
as camadas forem as mesmas, informa "mesmo conteúdo, ID diferente" e sai com
código 1 (decisão da Sarah, não do programa).
"""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

CONTEXTO = "desktop-linux"
REFERENCIAS = {"redis": "redis:8.2.11-bookworm", "memtier": "docker-vmm-memtier:2.5.1"}
NOME_TAR = "imagens_redis.tar"
NOME_MANIFESTO = "manifesto_imagens_redis.json"


def docker(*argumentos, limite=600):
    resultado = subprocess.run(["docker", "--context", CONTEXTO, *argumentos],
                               capture_output=True, text=True, timeout=limite)
    if resultado.returncode:
        raise RuntimeError(f"docker {' '.join(argumentos[:2])}: {resultado.stderr.strip()}")
    return resultado.stdout


def sha256_arquivo(caminho):
    digest = hashlib.sha256()
    with Path(caminho).open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def inspecionar(referencia):
    imagem, = json.loads(docker("image", "inspect", "--", referencia, limite=60))
    return {
        "referencia": referencia, "id": imagem["Id"],
        "repo_digests": imagem.get("RepoDigests") or [],
        "plataforma": f"{imagem.get('Os')}/{imagem.get('Architecture')}",
        "camadas": (imagem.get("RootFS") or {}).get("Layers") or [],
        "rotulos": (imagem.get("Config") or {}).get("Labels") or {},
    }


def salvar(pasta):
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    manifesto, tar = pasta / NOME_MANIFESTO, pasta / NOME_TAR
    if manifesto.exists() or tar.exists():
        raise RuntimeError(f"{pasta} já tem manifesto ou tar; não sobrescrevo.")
    imagens = {nome: inspecionar(ref) for nome, ref in REFERENCIAS.items()}
    docker("image", "save", "--output", str(tar), *REFERENCIAS.values())
    dados = {
        "versao": 1, "criado_em": datetime.now(timezone.utc).isoformat(),
        "docker_server": docker("version", "--format", "{{.Server.Version}}", limite=30).strip(),
        "imagens": imagens, "tar": NOME_TAR, "tar_sha256": sha256_arquivo(tar),
    }
    manifesto.write_text(json.dumps(dados, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (pasta / (NOME_MANIFESTO + ".sha256")).write_text(
        f"{sha256_arquivo(manifesto)}  {NOME_MANIFESTO}\n", encoding="ascii")
    return dados


def ler_manifesto(caminho):
    caminho = Path(caminho)
    sidecar = caminho.with_name(caminho.name + ".sha256")
    esperado = sidecar.read_text(encoding="ascii").split()[0]
    if sha256_arquivo(caminho) != esperado:
        raise RuntimeError("SHA-256 do manifesto não confere com o .sha256")
    return json.loads(caminho.read_text(encoding="utf-8"))


def conferir(caminho):
    """Devolve (ok, linhas de relatório)."""
    dados = ler_manifesto(caminho)
    ok, linhas = True, []
    for nome, esperado in dados["imagens"].items():
        try:
            atual = inspecionar(esperado["referencia"])
        except RuntimeError as erro:
            ok = False
            linhas.append(f"{nome}: AUSENTE ({erro})")
            continue
        if atual["id"] == esperado["id"]:
            linhas.append(f"{nome}: OK {atual['id']}")
        elif atual["camadas"] == esperado["camadas"]:
            ok = False
            linhas.append(f"{nome}: mesmo conteúdo, ID diferente ({atual['id']} != {esperado['id']})")
        else:
            ok = False
            linhas.append(f"{nome}: DIFERENTE ({atual['id']} != {esperado['id']})")
    return ok, linhas


def carregar(caminho):
    caminho = Path(caminho)
    dados = ler_manifesto(caminho)
    tar = caminho.parent / dados["tar"]
    if sha256_arquivo(tar) != dados["tar_sha256"]:
        raise RuntimeError("SHA-256 do tar não confere com o manifesto; não carrego.")
    docker("image", "load", "--input", str(tar))
    return conferir(caminho)


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("salvar").add_argument("--pasta", type=Path, required=True)
    for nome in ("carregar", "conferir"):
        sub.add_parser(nome).add_argument("--manifesto", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.comando == "salvar":
            dados = salvar(args.pasta)
            for nome, imagem in dados["imagens"].items():
                print(f"{nome}: {imagem['referencia']} {imagem['id']}")
            print(f"tar SHA-256: {dados['tar_sha256']}")
            print(f"Manifesto salvo em: {args.pasta / NOME_MANIFESTO}")
            return 0
        ok, linhas = (carregar if args.comando == "carregar" else conferir)(args.manifesto)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    print("\n".join(linhas))
    print("Imagens conferem com o manifesto." if ok else "Imagens NÃO conferem com o manifesto.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(principal())
