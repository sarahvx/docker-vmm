#!/usr/bin/env python3
"""Faz pré-voo somente leitura do host, sem consultar Docker nem usar sudo."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .orchestrator import capturar_ambiente_host
else:
    from orchestrator import capturar_ambiente_host


def _check(nome, estado, valor=None, motivo=None):
    return {
        "item": nome,
        "status": estado,
        "valor": valor,
        "motivo": motivo,
    }


def _linha_free(ambiente, prefixo, indice):
    item = ambiente.get("free_k", {})
    if item.get("estado") != "ok":
        return None
    for linha in item.get("valor") or []:
        campos = linha.split()
        if campos and campos[0].rstrip(":.") == prefixo and len(campos) > indice:
            try:
                return int(campos[indice])
            except ValueError:
                return None
    return None


def _registrar_indisponivel(item):
    if item.get("estado") == "ok":
        return item
    return {
        "estado": "indisponivel",
        "comando": item.get("comando"),
        "motivo": item.get("erro") or item.get("stderr") or item.get("estado"),
    }


def avaliar_preflight(ambiente, modo, resource_saver="desconhecido"):
    if modo not in ("oficial", "piloto"):
        raise ValueError("modo deve ser 'oficial' ou 'piloto'")
    if resource_saver not in ("ativo", "inativo", "desconhecido"):
        raise ValueError("resource_saver deve ser ativo, inativo ou desconhecido")

    processos_item = ambiente.get("processos_hipervisores", {})
    processos = (
        processos_item.get("valor", {}).get("processos", [])
        if processos_item.get("estado") == "ok" else None
    )
    checks = []
    if resource_saver == "inativo":
        checks.append(_check("resource_saver", "PASS", resource_saver))
    else:
        checks.append(_check(
            "resource_saver",
            "FAIL" if modo == "oficial" else "WARN",
            resource_saver,
            "o modo oficial exige Resource Saver inativo",
        ))
    if processos is None:
        checks.append(_check(
            "virtualbox_usuario", "indisponivel",
            motivo=processos_item.get("erro") or processos_item.get("estado"),
        ))
        checks.append(_check(
            "aplicativos_pesados", "indisponivel",
            motivo=processos_item.get("erro") or processos_item.get("estado"),
        ))
    else:
        virtualbox = ambiente.get("hipervisor_concorrente_detectado")
        if virtualbox is True:
            checks.append(_check(
                "virtualbox_usuario", "FAIL",
                [p for p in processos if p.get("virtualbox_usuario")],
            ))
        elif virtualbox is False:
            checks.append(_check("virtualbox_usuario", "PASS", []))
        else:
            checks.append(_check("virtualbox_usuario", "indisponivel"))

        pesados = [p for p in processos if p.get("aplicativo_pesado")]
        if pesados:
            checks.append(_check(
                "aplicativos_pesados",
                "WARN" if modo == "piloto" else "FAIL",
                pesados,
            ))
        else:
            checks.append(_check("aplicativos_pesados", "PASS", []))

    modulos_item = ambiente.get("modulos_kvm_vbox", {})
    if modulos_item.get("estado") != "ok":
        checks.append(_check(
            "modulo_vbox", "indisponivel",
            motivo=modulos_item.get("erro") or modulos_item.get("estado"),
        ))
    else:
        linhas = modulos_item.get("valor", {}).get("linhas_kvm_vbox", [])
        vbox = [linha for linha in linhas if "vbox" in linha.casefold()]
        checks.append(_check("modulo_vbox", "WARN" if vbox else "PASS", vbox))

    alimentacao = (
        ambiente.get("energia_sysfs", {}).get("alimentacao_ac", {})
    )
    if alimentacao.get("estado") != "ok":
        checks.append(_check(
            "alimentacao_ac", "indisponivel",
            motivo=alimentacao.get("erro"),
        ))
    elif alimentacao.get("valor") is True:
        checks.append(_check("alimentacao_ac", "PASS", alimentacao))
    else:
        checks.append(_check(
            "alimentacao_ac", "FAIL" if modo == "oficial" else "WARN",
            alimentacao,
            "host operando na bateria",
        ))

    ram_disponivel = _linha_free(ambiente, "Mem", 6)
    swap_usada = _linha_free(ambiente, "Swap", 2)
    uptime_item = ambiente.get("uptime_inicio", {})
    leituras = {
        "ram_disponivel_kib": ram_disponivel,
        "swap_usada_kib": swap_usada,
        "uptime_inicio": (
            uptime_item.get("valor")
            if uptime_item.get("estado") == "ok" else "indisponivel"
        ),
        "energia_sysfs": ambiente.get("energia_sysfs", {}),
        "powerprofilesctl_get": _registrar_indisponivel(
            ambiente.get("powerprofilesctl_get", {})
        ),
        "systemd_inhibitors": _registrar_indisponivel(
            ambiente.get("systemd_inhibitors", {})
        ),
    }
    for nome, valor in (
        ("ram_disponivel_kib", ram_disponivel),
        ("swap_usada_kib", swap_usada),
    ):
        checks.append(_check(
            nome, "PASS" if valor is not None else "indisponivel", valor
        ))
    checks.append(_check(
        "uptime_inicio",
        "PASS" if uptime_item.get("estado") == "ok" else "indisponivel",
        leituras["uptime_inicio"],
    ))

    status = "FAIL" if any(item["status"] == "FAIL" for item in checks) else "PASS"
    return {
        "horario_utc": datetime.now(timezone.utc).isoformat(),
        "modo": modo,
        "resource_saver": {
            "estado": resource_saver,
            "origem": "declaracao_operador",
        },
        "status": status,
        "checks": checks,
        "leituras": leituras,
        "ambiente": ambiente,
    }


def principal(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modo", choices=("oficial", "piloto"), required=True)
    parser.add_argument(
        "--resource-saver",
        choices=("ativo", "inativo", "desconhecido"),
        default="desconhecido",
    )
    parser.add_argument("--saida", type=Path)
    args = parser.parse_args(argv)
    destino = args.saida or Path(
        f"preflight_ambiente_{args.modo}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    try:
        relatorio = avaliar_preflight(
            capturar_ambiente_host(), args.modo, args.resource_saver
        )
        destino.write_text(
            json.dumps(relatorio, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError) as erro:
        parser.error(str(erro))
    for check in relatorio["checks"]:
        print(f"{check['status']}: {check['item']}")
    print(f"Resultado: {relatorio['status']}")
    print(f"Relatório salvo em: {destino}")
    return 1 if relatorio["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(principal())
