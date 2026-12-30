"""Recálculo SOMENTE LEITURA da latência de pilotos Redis já feitos (tabela .txt).

Para pilotos feitos com o kit até 76ab5f5, em que a latência saiu
`confiavel = False` em todas as rodadas por ler o .hgrm (log compactado do
memtier). Recalcula p50/p99 agregados com latencia_win.latencia_rodada_txt,
com as mesmas conferências (JSON do memtier e ops_get).

Não altera nada na pasta do piloto: lê `resultado_rodada.json` e
`par-*/metricas.json` + `par-*/medicao-latencia_GET_command_run_1.txt`, e grava
numa pasta NOVA, ao lado da do piloto (`<pasta>_RECALCULO_LATENCIA_TXT_<data>`):
`latencia_recalculada.json`, `latencia_recalculada.csv`, `entradas_sha256.txt`
(SHA-256 de cada arquivo lido) e `SHA256SUMS`. Recusa se a pasta de saída já
existir ou ficar dentro do repositório.

Uso: python -B -m scripts.windows.recalcular_latencia_win <pasta PILOTO_redis_...> [--saida <pasta>]
"""
import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

from scripts.windows import latencia_win

RAIZ = Path(__file__).resolve().parents[2]
COLUNAS = ("rodada", "n", "valida_original", "latencia_confiavel_original",
           "p50_ms_agregado", "p99_ms_agregado", "p99_ms_mediana_pares", "p99_ms_pior_par",
           "operacoes_agregadas", "confiavel", "erros")


def _sha(caminho):
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def recalcular(pasta_piloto):
    """Devolve (linhas, entradas_lidas). Só lê."""
    pasta_piloto = Path(pasta_piloto)
    linhas, lidos = [], []
    for pasta in sorted(pasta_piloto.glob("piloto_pos*_N*")):
        arquivo = pasta / "resultado_rodada.json"
        if not arquivo.is_file():
            continue
        lidos.append(arquivo)
        r = json.loads(arquivo.read_text(encoding="utf-8"))
        original = ((r.get("metricas") or {}).get("latencia") or {})
        linha = {"rodada": r.get("rodada", pasta.name), "n": r.get("n"),
                 "valida_original": r.get("valida"),
                 "latencia_confiavel_original": original.get("confiavel")}
        if not r.get("valida"):
            linhas.append({**linha, "confiavel": False,
                           "erros": "rodada inválida no piloto: latência não recalculada"})
            continue
        try:
            pares = latencia_win.pares_da_pasta(pasta, int(r["n"]))
        except (OSError, ValueError, KeyError, TypeError) as erro:
            linhas.append({**linha, "confiavel": False,
                           "erros": f"{type(erro).__name__}: {erro}"})
            continue
        for p in pares:
            for nome in ("metricas.json", latencia_win.ARQUIVO_TXT):
                if (p["pasta"] / nome).is_file():
                    lidos.append(p["pasta"] / nome)
        lat = latencia_win.latencia_rodada_txt(pares)
        linhas.append({**linha, **{k: lat.get(k) for k in COLUNAS if k in lat},
                       "erros": "; ".join(lat["erros"]), "detalhe": lat})
    return linhas, lidos


def validar_saida(saida):
    saida = Path(saida).resolve()
    if saida == RAIZ or RAIZ in saida.parents:
        raise ValueError(f"Saída dentro do repositório: {saida}")
    if saida.exists():
        raise ValueError(f"Saída já existe (não sobrescreve): {saida}")
    return saida


def principal(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pasta_piloto", type=Path)
    ap.add_argument("--saida", type=Path)
    args = ap.parse_args(argv)
    piloto = args.pasta_piloto.resolve()
    if not (piloto / "sessao_piloto.json").is_file():
        print(f"FALHA: {piloto} não é uma pasta de piloto (sem sessao_piloto.json)",
              file=sys.stderr)
        return 2
    saida = validar_saida(args.saida or piloto.parent / (
        f"{piloto.name}_RECALCULO_LATENCIA_TXT_{datetime.now():%Y%m%d_%H%M%S}"))
    linhas, lidos = recalcular(piloto)
    saida.mkdir(parents=True)
    meta = {"pasta_piloto": str(piloto), "gerado_local": datetime.now().isoformat(timespec="seconds"),
            "metodo": latencia_win.METODO, "folga_conferencia_ms": latencia_win.FOLGA_TXT_MS,
            "nao_oficial": "recálculo exploratório de piloto; originais não alterados",
            "rodadas": linhas}
    (saida / "latencia_recalculada.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    with (saida / "latencia_recalculada.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS, extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)
    (saida / "entradas_sha256.txt").write_text(
        "".join(f"{_sha(c)}  {c.relative_to(piloto).as_posix()}\n" for c in lidos),
        encoding="utf-8")
    (saida / "SHA256SUMS").write_text(
        "".join(f"{_sha(c)}  {c.name}\n" for c in sorted(saida.iterdir())
                if c.name != "SHA256SUMS"), encoding="utf-8")
    for linha in linhas:
        print(f"  {linha['rodada']}: p99 agregado = {linha.get('p99_ms_agregado')} ms "
              f"(confiável: {linha.get('confiavel')}) {linha.get('erros') or ''}")
    print(f"Saída: {saida}")
    return 0 if all(l.get("confiavel") for l in linhas if l.get("valida_original")) else 1


if __name__ == "__main__":
    raise SystemExit(principal())
