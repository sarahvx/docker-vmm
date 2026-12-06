"""Compara um baseline antigo com limites, sem aprovar nem gravar calibrações."""

import argparse
import json
import math
from pathlib import Path


METRICAS = (
    ("cpu_total_media_pct", "cpu_total_media_pct_max", "upper"),
    ("cpu_total_desvio_pct", "cpu_total_desvio_pct_max", "upper"),
    (
        "cpu_logica_max_media_pct",
        "cpu_logica_mais_ocupada_media_pct_max",
        "upper",
    ),
    ("ram_disponivel_min_kib", "ram_disponivel_min_kib", "lower"),
    ("pswpin_total", "pswpin_max_paginas", "upper"),
    ("pswpout_total", "pswpout_max_paginas", "upper"),
)

def _numero(valor):
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and (not isinstance(valor, float) or math.isfinite(valor))
    )


def _ler_json(caminho, rotulo):
    try:
        documento = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as erro:
        raise ValueError(f"{rotulo}: não foi possível ler JSON: {erro}") from erro
    if not isinstance(documento, dict):
        raise ValueError(f"{rotulo}: o JSON deve conter um objeto")
    return documento


def _limites_proposta(proposta):
    limites = proposta.get("limiares_propostos")
    if isinstance(limites, dict):
        return limites

    metricas = proposta.get("metrics")
    if isinstance(metricas, list):
        limites = {}
        for item in metricas:
            if not isinstance(item, dict):
                continue
            nome = item.get("metrica")
            valor = item.get("limite_reconstruido")
            if isinstance(nome, str) and _numero(valor):
                limites[nome] = valor
        aliases = {
            "cpu_total_media_pct": "cpu_total_media_pct_max",
            "cpu_total_desvio_pct": "cpu_total_desvio_pct_max",
            "cpu_logica_max_media_pct":
                "cpu_logica_mais_ocupada_media_pct_max",
            "ram_disponivel_min_kib": "ram_disponivel_min_kib",
            "pswpin_total": "pswpin_max_paginas",
            "pswpout_total": "pswpout_max_paginas",
        }
        return {
            destino: limites[origem]
            for origem, destino in aliases.items()
            if origem in limites
        }
    return {}


def _metricas_baseline(baseline):
    resumo = baseline.get("resumo")
    if not isinstance(resumo, dict):
        resumo = baseline
    cpu = resumo.get("cpu_pct")
    if not isinstance(cpu, dict):
        cpu = {}
    total = cpu.get("cpu_total_pct")
    if not isinstance(total, dict):
        total = {}
    logicas = [
        dados.get("media")
        for nome, dados in cpu.items()
        if nome.startswith("cpu")
        and nome.endswith("_pct")
        and nome != "cpu_total_pct"
        and isinstance(dados, dict)
        and _numero(dados.get("media"))
    ]
    ram = resumo.get("ram_disponivel_kib")
    if not isinstance(ram, dict):
        ram = {}
    return {
        "cpu_total_media_pct": total.get("media"),
        "cpu_total_desvio_pct": total.get("desvio_padrao"),
        "cpu_logica_max_media_pct": max(logicas) if logicas else None,
        "ram_disponivel_min_kib": ram.get("minimo"),
        "pswpin_total": resumo.get("pswpin_delta_paginas"),
        "pswpout_total": resumo.get("pswpout_delta_paginas"),
    }


def comparar(proposta, baseline):
    limites = _limites_proposta(proposta)
    valores = _metricas_baseline(baseline)
    linhas = []
    for metrica, chave_limite, direcao in METRICAS:
        observado = valores.get(metrica)
        limite = limites.get(chave_limite)
        if not _numero(observado) or not _numero(limite):
            veredito = "INDETERMINADO"
        elif (
            (direcao == "upper" and observado <= limite)
            or (direcao == "lower" and observado >= limite)
        ):
            veredito = "PASS"
        else:
            veredito = "FAIL"
        linhas.append({
            "metrica": metrica,
            "observado": observado,
            "limite": limite,
            "veredito": veredito,
        })
    return linhas


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposta", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument(
        "--rotulo",
        default="retrospectiva; indicativo, não aprovável",
    )
    args = parser.parse_args(argv)
    try:
        proposta = _ler_json(args.proposta, "proposta")
        baseline = _ler_json(args.baseline, "baseline")
        linhas = comparar(proposta, baseline)
    except ValueError as erro:
        parser.error(str(erro))

    print(f"Rótulo: {args.rotulo}")
    print("Checagem somente leitura; não aprova calibração.")
    if "resource_saver" not in baseline:
        print("Resource Saver ausente no baseline; não inferido.")
    if "identidade_codigo" not in baseline:
        print("Identidade de código ausente no baseline; não inferida.")
    print("Métrica | observado | limite | veredito")
    for linha in linhas:
        print(
            f"{linha['metrica']} | {linha['observado']} | "
            f"{linha['limite']} | {linha['veredito']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
