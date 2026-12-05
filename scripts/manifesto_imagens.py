#!/usr/bin/env python3
"""Registra metadados de imagens e da engine Docker sem alterar recursos."""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


RAIZ = Path(__file__).resolve().parents[1]
TIMEOUT_S = 15
IMAGENS = (
    ("sysbench", "dockervmm-benchmark:1.0", True),
    ("redis", "redis:8.2.11-bookworm", False),
    ("memtier", "docker-vmm-memtier:2.5.1", False),
)
FORMATO_INSPECT = (
    "{{.Id}}|{{json .RepoDigests}}|{{.Created}}|"
    "{{json .RootFS.Layers}}|{{.Size}}"
)


def executar_docker(comando):
    try:
        resultado = subprocess.run(
            comando,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"estado": "expirado", "timeout_s": TIMEOUT_S}
    return {
        "estado": "ok" if resultado.returncode == 0 else "erro",
        "codigo_saida": resultado.returncode,
        "stdout": resultado.stdout.strip(),
        "stderr": resultado.stderr.strip(),
    }


def metadados_imagem(referencia):
    execucao = executar_docker([
        "docker", "image", "inspect", "--format", FORMATO_INSPECT, referencia
    ])
    if execucao["estado"] != "ok":
        stderr = execucao.get("stderr", "")
        nao_encontrada = (
            execucao["estado"] == "erro"
            and ("No such image" in stderr or "No such object" in stderr)
        )
        return {
            "estado": "nao_encontrada" if nao_encontrada else execucao["estado"],
            "erro": stderr or execucao["estado"],
        }

    partes = execucao["stdout"].split("|", 4)
    if len(partes) != 5:
        return {"estado": "erro_formato", "erro": "saída incompleta do docker image inspect"}
    try:
        repo_digests = json.loads(partes[1])
        camadas = json.loads(partes[3])
        tamanho = int(partes[4])
    except (json.JSONDecodeError, ValueError) as erro:
        return {"estado": "erro_formato", "erro": str(erro)}
    if not isinstance(repo_digests, list) or not isinstance(camadas, list):
        return {"estado": "erro_formato", "erro": "digests retornados em formato inválido"}
    return {
        "estado": "ok",
        "id": partes[0],
        "repo_digests": repo_digests,
        "created": partes[2],
        "numero_camadas": len(camadas),
        "digests_camadas": camadas,
        "tamanho_bytes": tamanho,
    }


def informacoes_engine():
    versao = executar_docker([
        "docker", "version", "--format", "{{.Server.Version}}"
    ])
    info = executar_docker([
        "docker", "info", "--format",
        "{{.KernelVersion}}|{{.NCPU}}|{{.MemTotal}}",
    ])
    if versao["estado"] == "ok" and not versao["stdout"]:
        versao = {"estado": "erro", "erro": "docker version não retornou versão do servidor"}
    if info["estado"] == "ok":
        partes = info["stdout"].split("|")
        try:
            if len(partes) != 3:
                raise ValueError("saída incompleta do docker info")
            info = {
                "estado": "ok",
                "kernel": partes[0],
                "ncpu": int(partes[1]),
                "memtotal_bytes": int(partes[2]),
            }
        except ValueError as erro:
            info = {"estado": "erro_formato", "erro": str(erro)}
    else:
        info = {
            "estado": info["estado"],
            "erro": info.get("stderr", info["estado"]),
            "timeout_s": info.get("timeout_s"),
        }
    if versao["estado"] != "ok":
        versao = {
            "estado": versao["estado"],
            "erro": versao.get("stderr", versao.get("erro", versao["estado"])),
            "timeout_s": versao.get("timeout_s"),
        }
    else:
        versao = {"estado": "ok", "versao_servidor": versao["stdout"]}
    return {"docker_version": versao, "docker_info": info}


def gerar_manifesto(raiz=RAIZ, saida=None):
    raiz = Path(raiz)
    caminho_dockerfile = raiz / "docker" / "Dockerfile"
    try:
        sha_dockerfile = hashlib.sha256(caminho_dockerfile.read_bytes()).hexdigest()
        dockerfile = {"caminho": "docker/Dockerfile", "sha256": sha_dockerfile}
    except OSError as erro:
        dockerfile = {"caminho": "docker/Dockerfile", "estado": "erro", "erro": str(erro)}

    imagens = {}
    obrigatorias_ok = True
    for nome, referencia, obrigatoria in IMAGENS:
        dados = metadados_imagem(referencia)
        imagens[nome] = {"referencia": referencia, **dados}
        if obrigatoria and dados["estado"] != "ok":
            obrigatorias_ok = False

    engine = informacoes_engine()
    manifesto = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "engine": engine,
        "imagens": imagens,
        "dockerfile_sysbench": dockerfile,
    }
    if saida is None:
        saida = raiz / "evidencias" / "manifesto_imagens_20261205.json"
    saida = Path(saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    conteudo = (json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    saida.write_bytes(conteudo)
    sha = hashlib.sha256(conteudo).hexdigest()

    sucesso = (
        obrigatorias_ok
        and all(item["estado"] == "ok" for item in engine.values())
        and dockerfile.get("estado", "ok") == "ok"
    )
    return sucesso, saida, sha, manifesto


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--saida",
        type=Path,
        default=RAIZ / "evidencias" / "manifesto_imagens_20261205.json",
    )
    args = parser.parse_args(argv)
    sucesso, caminho, sha, manifesto = gerar_manifesto(RAIZ, args.saida)
    print(f"Manifesto: {caminho}")
    print(f"SHA-256: {sha}")
    if not sucesso:
        print("ERRO: manifesto contém consulta obrigatória incompleta.", file=sys.stderr)
        return 1
    print(
        f"Engine: Docker Server {manifesto['engine']['docker_version'].get('versao_servidor', 'indisponível')}; "
        f"imagens registradas: {len(manifesto['imagens'])}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
