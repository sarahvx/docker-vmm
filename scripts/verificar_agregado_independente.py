#!/usr/bin/env python3
"""Recalcula o EPS agregado diretamente dos logs brutos dos workers."""

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path


JANELA = tuple(range(11, 71))
TOLERANCIA = 1e-6
RE_RODADA = re.compile(r"^bloco\d+_pos\d+_N(?P<n>\d+)$")
RE_RELATORIO = re.compile(
    r"^\[\s*(?P<segundo>\d+)s\s*\]\s+thds:\s*(?P<threads>\d+)"
    r"\s+eps:\s*(?P<eps>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
)


class FalhaVerificacao(ValueError):
    """Indica que os artefatos não satisfazem o contrato verificável."""


def ler_worker(caminho):
    eps_por_segundo = {}
    with caminho.open(encoding="utf-8", errors="replace") as arquivo:
        for numero_linha, linha in enumerate(arquivo, 1):
            correspondencia = RE_RELATORIO.match(linha)
            if not correspondencia:
                continue
            segundo = int(correspondencia["segundo"])
            if segundo not in JANELA:
                continue
            if segundo in eps_por_segundo:
                raise FalhaVerificacao(
                    f"{caminho}: índice {segundo} duplicado na janela"
                )
            if int(correspondencia["threads"]) != 1:
                raise FalhaVerificacao(
                    f"{caminho}:{numero_linha}: esperado thds=1 na janela"
                )
            eps = float(correspondencia["eps"])
            if not math.isfinite(eps):
                raise FalhaVerificacao(
                    f"{caminho}:{numero_linha}: EPS não finito"
                )
            eps_por_segundo[segundo] = eps

    ausentes = sorted(set(JANELA) - set(eps_por_segundo))
    if ausentes:
        raise FalhaVerificacao(
            f"{caminho}: índices ausentes na janela: {ausentes}"
        )
    return eps_por_segundo


def _ler_json(caminho):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as erro:
        raise FalhaVerificacao(f"não foi possível ler {caminho}: {erro}") from erro


def verificar_rodada(pasta):
    correspondencia = RE_RODADA.fullmatch(pasta.name)
    if not correspondencia:
        raise FalhaVerificacao(f"nome de rodada inválido: {pasta}")
    n = int(correspondencia["n"])
    esperados = [f"container_{indice:03d}.log" for indice in range(1, n + 1)]
    encontrados = sorted(caminho.name for caminho in pasta.glob("container_*.log"))
    if encontrados != esperados:
        raise FalhaVerificacao(
            f"{pasta}: esperados {n} logs brutos {esperados}, encontrados {encontrados}"
        )

    workers = [ler_worker(pasta / nome) for nome in esperados]
    soma_por_segundo = {
        segundo: sum(worker[segundo] for worker in workers)
        for segundo in JANELA
    }

    resultado = _ler_json(pasta / "resultado_rodada.json")
    if resultado.get("containers") != n or resultado.get("status") != "ok_tecnico":
        raise FalhaVerificacao(
            f"{pasta}: resultado da rodada não confirma N={n} com status ok_tecnico"
        )
    if resultado.get("valida") is False:
        raise FalhaVerificacao(f"{pasta}: resultado da rodada está marcado inválido")

    sincronizacao = _ler_json(pasta / "sincronizacao.json")
    if sincronizacao.get("status") != "ok_tecnico" or sincronizacao.get("janela") != [11, 70]:
        raise FalhaVerificacao(f"{pasta}: resumo do orquestrador não confirma a janela [11,70]")
    eps_registrado = sincronizacao.get("eps_agregado_medio_diagnostico")
    if not isinstance(eps_registrado, (int, float)) or not math.isfinite(eps_registrado):
        raise FalhaVerificacao(f"{pasta}: média agregada do orquestrador ausente ou inválida")

    caminho_csv = pasta / "throughput_janela.csv"
    try:
        with caminho_csv.open(newline="", encoding="utf-8") as arquivo:
            linhas = list(csv.DictReader(arquivo))
    except OSError as erro:
        raise FalhaVerificacao(f"não foi possível ler {caminho_csv}: {erro}") from erro
    if len(linhas) != len(JANELA):
        raise FalhaVerificacao(
            f"{caminho_csv}: esperadas {len(JANELA)} linhas, encontradas {len(linhas)}"
        )

    for segundo, linha in zip(JANELA, linhas):
        try:
            segundo_csv = int(linha["segundo"])
            agregado_csv = float(linha["eps_agregado"])
            containers_validos = int(linha["containers_validos"])
        except (KeyError, TypeError, ValueError) as erro:
            raise FalhaVerificacao(f"{caminho_csv}: linha inválida: {erro}") from erro
        if segundo_csv != segundo or containers_validos != n:
            raise FalhaVerificacao(
                f"{caminho_csv}: esperado índice {segundo} com {n} workers válidos"
            )
        if not math.isfinite(agregado_csv) or abs(
            agregado_csv - soma_por_segundo[segundo]
        ) > TOLERANCIA:
            raise FalhaVerificacao(
                f"{caminho_csv}: agregado divergente no índice {segundo}"
            )

    media_independente = round(sum(soma_por_segundo.values()) / len(JANELA), 3)
    diferenca = media_independente - float(eps_registrado)
    if abs(diferenca) > TOLERANCIA:
        raise FalhaVerificacao(
            f"{pasta}: média independente {media_independente} difere "
            f"do orquestrador {eps_registrado} por {diferenca}"
        )

    return {
        "rodada": pasta.name,
        "n_workers": n,
        "indices_por_worker": len(JANELA),
        "eps_independente": media_independente,
        "eps_orquestrador": float(eps_registrado),
        "diferenca": diferenca,
    }


def descobrir_rodadas(pasta_sessao):
    if not pasta_sessao.is_dir():
        raise FalhaVerificacao(f"sessão não encontrada: {pasta_sessao}")
    rodadas = sorted(
        caminho
        for caminho in pasta_sessao.iterdir()
        if caminho.is_dir() and RE_RODADA.fullmatch(caminho.name)
    )
    if not rodadas:
        raise FalhaVerificacao(f"nenhuma rodada encontrada em {pasta_sessao}")
    return rodadas


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessoes", nargs="+", type=Path, help="diretórios de sessão")
    args = parser.parse_args(argv)

    try:
        linhas = [
            verificar_rodada(rodada)
            for sessao in args.sessoes
            for rodada in descobrir_rodadas(sessao)
        ]
    except FalhaVerificacao as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1

    print("sessão | rodada | N workers | índices/worker | EPS independente | EPS orquestrador | diferença")
    for sessao, rodada in zip(
        (sessao for sessao in args.sessoes for _ in descobrir_rodadas(sessao)),
        linhas,
    ):
        print(
            f"{sessao.name} | {rodada['rodada']} | {rodada['n_workers']} | "
            f"{rodada['indices_por_worker']} únicos (11–70) | "
            f"{rodada['eps_independente']:.3f} | {rodada['eps_orquestrador']:.3f} | "
            f"{rodada['diferenca']:.6f}"
        )
    print(f"Verificadas {len(linhas)} rodadas; divergência máxima permitida: {TOLERANCIA:g}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
