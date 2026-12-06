"""Aprova explicitamente uma proposta v1 para uso no gate de baseline."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

if __package__:
    from .baseline import (
        _validar_limiares, validar_codigo_calibracao,
        validar_identidade_calibracao,
    )
else:
    from baseline import (
        _validar_limiares, validar_codigo_calibracao,
        validar_identidade_calibracao,
    )


BACKENDS = ("L-DVMM", "L-QEMU")
RAIZ = Path(__file__).resolve().parent.parent


def _ler_proposta(caminho, backend, raiz):
    caminho = Path(caminho)
    propostas = (Path(raiz) / "config" / "propostas").resolve()
    try:
        caminho.resolve().relative_to(propostas)
    except ValueError as erro:
        raise ValueError("a proposta deve estar em config/propostas/") from erro

    conteudo = caminho.read_bytes()
    sha256 = hashlib.sha256(conteudo).hexdigest()
    sidecar = caminho.with_suffix(caminho.suffix + ".sha256")
    campos_hash = sidecar.read_text(encoding="ascii").split()
    if not campos_hash or not re.fullmatch(r"[0-9a-f]{64}", campos_hash[0]):
        raise ValueError("sidecar SHA-256 da proposta inválido ou ausente")
    if campos_hash[0] != sha256:
        raise ValueError("SHA-256 da proposta diverge do sidecar")

    try:
        proposta = json.loads(conteudo)
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise ValueError(f"proposta JSON inválida: {erro}") from erro
    if not isinstance(proposta, dict):
        raise ValueError("a proposta deve conter um objeto JSON")
    if proposta.get("tipo") != "proposta_nao_oficial":
        raise ValueError("o arquivo não é uma proposta não oficial")
    if proposta.get("backend") != backend:
        raise ValueError("backend da proposta diverge")
    if proposta.get("regra") != "v1" or proposta.get("k") != 8:
        raise ValueError("a aprovação exige regra v1 e exatamente K=8")
    for campo in (
        "identidade_codigo_coleta", "identidade_codigo_proposta",
    ):
        erro_identidade = validar_identidade_calibracao(
            proposta.get(campo)
        )
        if erro_identidade:
            raise ValueError(f"{campo}: {erro_identidade}")

    erro_codigo = validar_codigo_calibracao(
        proposta["identidade_codigo_coleta"], raiz
    )
    if erro_codigo:
        raise ValueError(f"aprovação recusada: {erro_codigo}")

    leave_one_out = proposta.get("leave_one_out")
    if (
        not isinstance(leave_one_out, dict)
        or leave_one_out.get("total") != 8
        or type(leave_one_out.get("reprovadas")) is not int
        or not isinstance(leave_one_out.get("resultados"), list)
        or len(leave_one_out["resultados"]) != 8
    ):
        raise ValueError("resultado leave-one-out incompleto")
    resultados = leave_one_out["resultados"]
    if any(
        not isinstance(resultado, dict)
        or not isinstance(resultado.get("reprovado"), bool)
        for resultado in resultados
    ):
        raise ValueError("resultado leave-one-out inválido")
    reprovadas = sum(
        resultado["reprovado"] is True for resultado in resultados
    )
    if leave_one_out["reprovadas"] != reprovadas or reprovadas != 0:
        raise ValueError("aprovação recusada: leave-one-out tem reprovações")

    erro_limiares = _validar_limiares(proposta.get("limiares_propostos"))
    if erro_limiares:
        raise ValueError(erro_limiares)
    return conteudo, sha256, proposta


def _identidade_git(raiz):
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=raiz, capture_output=True,
        text=True, timeout=10,
    )
    if head.returncode:
        raise RuntimeError(f"não foi possível ler o commit atual: {head.stderr.strip()}")
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=raiz, capture_output=True, text=True, timeout=10,
    )
    if status.returncode:
        raise RuntimeError(f"não foi possível verificar a worktree: {status.stderr.strip()}")
    if status.stdout.strip():
        raise RuntimeError("aprovação recusada: worktree suja")
    return head.stdout.strip()


def _arquivar_calibracao_existente(destino, backend, agora):
    sidecar = destino.with_suffix(destino.suffix + ".sha256")
    if not destino.is_file():
        raise FileNotFoundError(f"arquivo ativo de calibração ausente: {destino}")
    historico = destino.parent / "historico"
    historico.mkdir(parents=True, exist_ok=True)
    identificador = agora.strftime("%Y%m%dT%H%M%SZ")
    arquivo_historico = (
        historico
        / f"limiares_{backend}_{identificador}_substituido.json"
    )
    sidecar_historico = arquivo_historico.with_suffix(
        arquivo_historico.suffix + ".sha256"
    )
    if arquivo_historico.exists() or sidecar_historico.exists():
        raise FileExistsError(
            f"arquivo de histórico já existe: {arquivo_historico}"
        )

    if sidecar.exists():
        campos_hash = sidecar.read_text(encoding="ascii").split()
        sha_ativo = hashlib.sha256(destino.read_bytes()).hexdigest()
        if not campos_hash or campos_hash[0] != sha_ativo:
            raise ValueError("sidecar SHA-256 da calibração ativa diverge")

    shutil.move(str(destino), str(arquivo_historico))
    if sidecar.exists():
        shutil.move(str(sidecar), str(sidecar_historico))
    else:
        sha_historico = hashlib.sha256(
            arquivo_historico.read_bytes()
        ).hexdigest()
        with sidecar_historico.open("x", encoding="ascii") as arquivo:
            arquivo.write(f"{sha_historico}  {arquivo_historico.name}\n")
    return arquivo_historico


def aprovar_calibracao(
    caminho, backend, aprovador, *, raiz=None, agora=None, substituir=False
):
    raiz = Path(raiz) if raiz is not None else RAIZ
    if backend not in BACKENDS:
        raise ValueError(f"backend inválido: {backend}")
    if not isinstance(aprovador, str) or not aprovador.strip():
        raise ValueError("informe o nome do aprovador")

    conteudo, sha256, proposta = _ler_proposta(caminho, backend, raiz)
    commit = _identidade_git(raiz)
    instante = agora or datetime.now(timezone.utc)
    aprovado_em = instante.isoformat()
    documento = {
        **proposta,
        "proposta_original_json": conteudo.decode("utf-8"),
        "aprovacao": {
            "status": "aprovada",
            "aprovado_por": aprovador.strip(),
            "aprovado_em": aprovado_em,
            "sha256_proposta": sha256,
            "commit_codigo": commit,
            "worktree_limpa": True,
            "k": 8,
            "loo_reprovacoes": 0,
        },
    }

    destino = raiz / "config" / f"limiares_{backend}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        if not substituir:
            raise FileExistsError(
                f"calibração ativa já existe; use --substituir para arquivá-la: "
                f"{destino}"
            )
        _arquivar_calibracao_existente(destino, backend, instante)
    elif destino.with_suffix(destino.suffix + ".sha256").exists():
        raise FileExistsError(
            f"sidecar ativo sem arquivo de calibração: {destino}"
        )
    with destino.open("x", encoding="utf-8") as arquivo:
        json.dump(documento, arquivo, indent=2, ensure_ascii=False)
        arquivo.write("\n")
    return destino


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposta", type=Path)
    parser.add_argument("--backend", choices=BACKENDS, required=True)
    parser.add_argument("--aprovador", required=True)
    parser.add_argument(
        "--substituir",
        action="store_true",
        help="arquiva a calibração ativa antes de instalar a nova",
    )
    args = parser.parse_args(argv)
    try:
        destino = aprovar_calibracao(
            args.proposta, args.backend, args.aprovador,
            substituir=args.substituir,
        )
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as erro:
        parser.error(str(erro))
    print(f"Calibração aprovada e salva em: {destino}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
