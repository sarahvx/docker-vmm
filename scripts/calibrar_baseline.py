"""Gera uma proposta local de limiares a partir de baselines sem carga."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

if __package__:
    from .baseline import identidade_calibracao, validar_identidade_calibracao
else:
    from baseline import identidade_calibracao, validar_identidade_calibracao


BACKENDS = ("L-DVMM", "L-QEMU")
QUANTIDADE_BASELINES = 8
FATOR_LIMITE_SUPERIOR = 1.25
FOLGA_CPU_PCT = 1.0
FOLGA_SWAP_PAGINAS = 100
FATOR_RAM_MINIMA = 0.90
METRICAS_CPU = (
    "cpu_total_media_pct",
    "cpu_total_desvio_pct",
    "cpu_logica_max_media_pct",
)
RAIZ = Path(__file__).resolve().parent.parent


def _numero(valor, campo, *, inteiro=False):
    tipos = (int,) if inteiro else (int, float)
    if (
        isinstance(valor, bool)
        or not isinstance(valor, tipos)
        or (isinstance(valor, float) and not math.isfinite(valor))
        or valor < 0
    ):
        raise ValueError(f"métrica ausente ou inválida: {campo}")
    return valor


def extrair_metricas(baseline, backend, nome="baseline"):
    if not isinstance(baseline, dict) or baseline.get("backend") != backend:
        raise ValueError(f"{nome}: backend ausente ou diferente de {backend}")
    if baseline.get("codigo_coletor") != 0:
        raise ValueError(f"{nome}: coletor não encerrou com código 0")
    if not isinstance(baseline.get("suficiencia"), dict) or (
        baseline["suficiencia"].get("estado") is not True
    ):
        raise ValueError(f"{nome}: baseline sem amostragem suficiente")

    resumo = baseline.get("resumo")
    if not isinstance(resumo, dict):
        raise ValueError(f"{nome}: resumo ausente")
    cpu = resumo.get("cpu_pct")
    if not isinstance(cpu, dict):
        raise ValueError(f"{nome}: métricas de CPU ausentes")
    total = cpu.get("cpu_total_pct")
    if not isinstance(total, dict):
        raise ValueError(f"{nome}: CPU total ausente")
    logicas = sorted(
        (
            campo for campo in cpu
            if campo.startswith("cpu") and campo.endswith("_pct")
            and campo != "cpu_total_pct"
        ),
        key=lambda campo: int(campo[3:-4]),
    )
    if not logicas:
        raise ValueError(f"{nome}: topologia lógica ausente")
    medias_logicas = [
        _numero(cpu[campo].get("media"), campo)
        for campo in logicas
        if isinstance(cpu.get(campo), dict)
    ]
    if len(medias_logicas) != len(logicas):
        raise ValueError(f"{nome}: média de CPU lógica ausente")

    memoria = resumo.get("ram_disponivel_kib")
    if not isinstance(memoria, dict):
        raise ValueError(f"{nome}: RAM disponível ausente")
    recursos = baseline.get("resource_saver")
    if recursos not in ("ativo", "inativo"):
        raise ValueError(f"{nome}: Resource Saver deve ser declarado")
    return {
        "cpu_total_media_pct": _numero(total.get("media"), "cpu_total_media_pct"),
        "cpu_total_desvio_pct": _numero(total.get("desvio_padrao"), "cpu_total_desvio_pct"),
        "cpu_logica_max_media_pct": max(medias_logicas),
        "ram_disponivel_min_kib": _numero(
            memoria.get("minimo"), "ram_disponivel_min_kib"
        ),
        "pswpin_total": _numero(
            resumo.get("pswpin_delta_paginas"), "pswpin_total", inteiro=True
        ),
        "pswpout_total": _numero(
            resumo.get("pswpout_delta_paginas"), "pswpout_total", inteiro=True
        ),
        "cpu_logicas": logicas,
        "resource_saver_esperado": recursos,
    }


def _calcular_limiares(amostras):
    maxima = {
        campo: max(amostra[campo] for amostra in amostras)
        for campo in METRICAS_CPU
    }
    return {
        "cpu_total_media_pct_max": (
            maxima["cpu_total_media_pct"] * FATOR_LIMITE_SUPERIOR + FOLGA_CPU_PCT
        ),
        "cpu_total_desvio_pct_max": (
            maxima["cpu_total_desvio_pct"] * FATOR_LIMITE_SUPERIOR + FOLGA_CPU_PCT
        ),
        "cpu_logica_mais_ocupada_media_pct_max": (
            maxima["cpu_logica_max_media_pct"] * FATOR_LIMITE_SUPERIOR
            + FOLGA_CPU_PCT
        ),
        "ram_disponivel_min_kib": (
            min(amostra["ram_disponivel_min_kib"] for amostra in amostras)
            * FATOR_RAM_MINIMA
        ),
        "pswpin_max_paginas": (
            max(amostra["pswpin_total"] for amostra in amostras)
            * FATOR_LIMITE_SUPERIOR + FOLGA_SWAP_PAGINAS
        ),
        "pswpout_max_paginas": (
            max(amostra["pswpout_total"] for amostra in amostras)
            * FATOR_LIMITE_SUPERIOR + FOLGA_SWAP_PAGINAS
        ),
        "cpu_logicas": amostras[0]["cpu_logicas"],
        "resource_saver_esperado": amostras[0]["resource_saver_esperado"],
    }


def _motivos_reprovacao(amostra, limiares):
    motivos = []
    comparacoes = (
        ("cpu_total_media_pct", "cpu_total_media_pct_max"),
        ("cpu_total_desvio_pct", "cpu_total_desvio_pct_max"),
        ("cpu_logica_max_media_pct", "cpu_logica_mais_ocupada_media_pct_max"),
        ("pswpin_total", "pswpin_max_paginas"),
        ("pswpout_total", "pswpout_max_paginas"),
    )
    for metrica, limite in comparacoes:
        if amostra[metrica] > limiares[limite]:
            motivos.append(metrica)
    if amostra["ram_disponivel_min_kib"] < limiares["ram_disponivel_min_kib"]:
        motivos.append("ram_disponivel_min_kib")
    if amostra["cpu_logicas"] != limiares["cpu_logicas"]:
        motivos.append("cpu_logicas")
    if amostra["resource_saver_esperado"] != limiares["resource_saver_esperado"]:
        motivos.append("resource_saver_esperado")
    return motivos


def gerar_proposta(baselines, backend, rastreabilidade=None):
    if backend not in BACKENDS:
        raise ValueError(f"backend inválido: {backend}")
    if len(baselines) != QUANTIDADE_BASELINES:
        raise ValueError(
            f"a regra v1 exige exatamente {QUANTIDADE_BASELINES} baselines"
        )

    identidades_coleta = [
        item.get("identidade_codigo") if isinstance(item, dict) else None
        for item in baselines
    ]
    for indice, identidade in enumerate(identidades_coleta, 1):
        erro_identidade = validar_identidade_calibracao(identidade)
        if erro_identidade:
            raise ValueError(
                f"baseline_{indice:02d}: identidade de código inválida: "
                f"{erro_identidade}"
            )
    if any(
        identidade != identidades_coleta[0]
        for identidade in identidades_coleta[1:]
    ):
        raise ValueError("identidade de código diverge entre os baselines")

    amostras = [
        extrair_metricas(item, backend, f"baseline_{indice:02d}")
        for indice, item in enumerate(baselines, 1)
    ]
    topologias = {tuple(amostra["cpu_logicas"]) for amostra in amostras}
    resource_savers = {amostra["resource_saver_esperado"] for amostra in amostras}
    if len(topologias) != 1:
        raise ValueError("topologia lógica diverge entre os baselines")
    if len(resource_savers) != 1:
        raise ValueError("Resource Saver diverge entre os baselines")

    limiares = _calcular_limiares(amostras)
    leave_one_out = []
    for indice, amostra in enumerate(amostras):
        treino = amostras[:indice] + amostras[indice + 1:]
        motivos = _motivos_reprovacao(amostra, _calcular_limiares(treino))
        leave_one_out.append({
            "baseline": indice + 1,
            "reprovado": bool(motivos),
            "motivos": motivos,
        })
    reprovadas = sum(item["reprovado"] for item in leave_one_out)

    proposta = {
        "tipo": "proposta_nao_oficial",
        "regra": "v1",
        "backend": backend,
        "k": len(amostras),
        "quantidade_baselines_exigida": QUANTIDADE_BASELINES,
        "identidade_codigo_coleta": identidades_coleta[0],
        "limiares_propostos": limiares,
        "regra_calculo": {
            "limites_superiores": "máximo observado × 1,25 + folga",
            "folga_cpu_pontos_percentuais": FOLGA_CPU_PCT,
            "folga_swap_paginas": FOLGA_SWAP_PAGINAS,
            "limite_inferior_ram": "mínimo observado × 0,90",
        },
        "leave_one_out": {
            "reprovadas": reprovadas,
            "total": len(amostras),
            "taxa_falsa_reprovacao": reprovadas / len(amostras),
            "resultados": leave_one_out,
        },
        "processos_top15": {
            "uso": "registrados nos baselines; não entram nos limiares nem no gate",
        },
    }
    if rastreabilidade is not None:
        metricas_rastreaveis = (
            *METRICAS_CPU,
            "ram_disponivel_min_kib",
            "pswpin_total",
            "pswpout_total",
        )
        proposta.update({
            "criado_em": datetime.now(timezone.utc).isoformat(),
            "id_coleta_k8": rastreabilidade["id_coleta_k8"],
            "boot_id": rastreabilidade["boot_id"],
            "preflight_sha256": rastreabilidade["preflight_sha256"],
            "baselines_sha256": rastreabilidade["baselines_sha256"],
            "metricas_por_baseline": [
                {
                    "baseline": indice,
                    **{
                        metrica: amostra[metrica]
                        for metrica in metricas_rastreaveis
                    },
                }
                for indice, amostra in enumerate(amostras, 1)
            ],
        })
    return proposta


def _sha256_valido(valor):
    return (
        isinstance(valor, str)
        and len(valor) == 64
        and all(caractere in "0123456789abcdef" for caractere in valor)
    )


def _validar_rastreabilidade_baselines(diretorio, caminhos, baselines):
    diretorio = Path(diretorio).resolve()
    caminho_preflight = diretorio / "preflight_ambiente.json"
    try:
        bytes_preflight = caminho_preflight.read_bytes()
    except OSError as erro:
        raise ValueError(f"pré-voo oficial ausente ou ilegível: {erro}") from erro
    try:
        preflight = json.loads(bytes_preflight)
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        raise ValueError(f"JSON do pré-voo inválido: {erro}") from erro
    if (
        not isinstance(preflight, dict)
        or preflight.get("modo") != "oficial"
        or preflight.get("status") != "PASS"
        or not isinstance(preflight.get("resource_saver"), dict)
        or preflight["resource_saver"].get("estado") != "inativo"
    ):
        raise ValueError("é necessário um preflight oficial PASS com Resource Saver inativo")
    preflight_sha256 = hashlib.sha256(bytes_preflight).hexdigest()

    for campo in ("id_coleta_k8", "boot_id"):
        valores = [item.get(campo) for item in baselines]
        if any(not isinstance(valor, str) or not valor.strip() for valor in valores):
            raise ValueError(f"{campo} ausente em um ou mais baselines")
        if len(set(valores)) != 1:
            raise ValueError(f"{campo} diverge entre os baselines")

    hashes_preflight = [item.get("preflight_sha256") for item in baselines]
    if any(not _sha256_valido(valor) for valor in hashes_preflight):
        raise ValueError("preflight_sha256 ausente ou inválido nos baselines")
    if len(set(hashes_preflight)) != 1 or hashes_preflight[0] != preflight_sha256:
        raise ValueError("preflight_sha256 diverge do preflight oficial PASS")

    digest_baselines = hashlib.sha256()
    for caminho_json, baseline in zip(caminhos, baselines):
        bruto_relativo = baseline.get("arquivos_brutos")
        if not isinstance(bruto_relativo, str) or not bruto_relativo.strip():
            raise ValueError(f"{caminho_json.name}: caminho dos brutos ausente")
        pasta_bruta = (diretorio / bruto_relativo).resolve()
        try:
            pasta_bruta.relative_to(diretorio)
        except ValueError as erro:
            raise ValueError(
                f"{caminho_json.name}: caminho dos brutos fora do K=8"
            ) from erro
        host_csv = pasta_bruta / "host.csv"
        try:
            bytes_host = host_csv.read_bytes()
            bytes_baseline = caminho_json.read_bytes()
        except OSError as erro:
            raise ValueError(
                f"{caminho_json.name}: host.csv ou baseline ilegível: {erro}"
            ) from erro
        host_sha256 = hashlib.sha256(bytes_host).hexdigest()
        declarado = baseline.get("host_csv_sha256")
        if not _sha256_valido(declarado) or declarado != host_sha256:
            raise ValueError(f"{caminho_json.name}: SHA-256 de host.csv diverge")
        for nome, conteudo in (
            (caminho_json.name, bytes_baseline),
            ((pasta_bruta / "host.csv").relative_to(diretorio).as_posix(), bytes_host),
        ):
            digest_baselines.update(nome.encode("utf-8"))
            digest_baselines.update(b"\0")
            digest_baselines.update(hashlib.sha256(conteudo).digest())

    return {
        "id_coleta_k8": baselines[0]["id_coleta_k8"],
        "boot_id": baselines[0]["boot_id"],
        "preflight_sha256": preflight_sha256,
        "baselines_sha256": digest_baselines.hexdigest(),
    }


def carregar_baselines(diretorio, backend):
    diretorio = Path(diretorio)
    caminhos = sorted(diretorio.glob("baseline_*.json"))
    if len(caminhos) != QUANTIDADE_BASELINES:
        raise ValueError(
            f"{diretorio}: encontrados {len(caminhos)} baselines; "
            f"a regra v1 exige exatamente {QUANTIDADE_BASELINES}"
        )
    baselines = []
    for caminho in caminhos:
        try:
            baselines.append(json.loads(caminho.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as erro:
            raise ValueError(f"{caminho}: não foi possível ler JSON: {erro}") from erro
    rastreabilidade = _validar_rastreabilidade_baselines(
        diretorio, caminhos, baselines
    )
    return gerar_proposta(baselines, backend, rastreabilidade)


def salvar_proposta(proposta, *, raiz=None, agora=None):
    if proposta.get("backend") not in BACKENDS:
        raise ValueError(f"backend inválido: {proposta.get('backend')}")
    for campo, exigir_worktree_limpa in (
        ("identidade_codigo_coleta", True),
        ("identidade_codigo_proposta", False),
    ):
        erro_identidade = validar_identidade_calibracao(
            proposta.get(campo),
            exigir_worktree_limpa=exigir_worktree_limpa,
        )
        if erro_identidade:
            raise ValueError(f"{campo}: {erro_identidade}")
    raiz = Path(raiz) if raiz is not None else RAIZ
    agora = agora or datetime.now(timezone.utc)
    identificador = agora.strftime("%Y%m%dT%H%M%SZ")
    destino = (
        raiz / "config" / "propostas"
        / f"limiares_{proposta['backend']}_{identificador}.json"
    )
    destino.parent.mkdir(parents=True, exist_ok=True)
    conteudo = json.dumps(proposta, indent=2, ensure_ascii=False) + "\n"
    with destino.open("x", encoding="utf-8") as arquivo:
        arquivo.write(conteudo)
    sha256 = hashlib.sha256(conteudo.encode("utf-8")).hexdigest()
    sidecar = destino.with_suffix(destino.suffix + ".sha256")
    with sidecar.open("x", encoding="ascii") as arquivo:
        arquivo.write(f"{sha256}  {destino.name}\n")
    return destino, sha256


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=BACKENDS, required=True)
    parser.add_argument("--diretorio", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        proposta = carregar_baselines(args.diretorio, args.backend)
        identidade_proposta = identidade_calibracao(RAIZ)
        erro_identidade = validar_identidade_calibracao(
            identidade_proposta, exigir_worktree_limpa=False
        )
        if erro_identidade:
            raise ValueError(
                f"identidade do código que gera a proposta inválida: {erro_identidade}"
            )
        proposta["identidade_codigo_proposta"] = identidade_proposta
        destino, sha256 = salvar_proposta(proposta)
    except (OSError, ValueError) as erro:
        parser.error(str(erro))
    print(f"Proposta de calibração salva em: {destino}")
    print(f"SHA-256: {sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
