#!/usr/bin/env python3
"""Redis: GET/s e RAM do host sem a 1ª rodada de cada sessão (exploratória, não pré-registrada).

A 1ª rodada de cada sessão encontra a VM com memória ainda não alocada no host,
e 3 das 4 sessões começaram com N=32. Este script repete, para os 4 níveis de N,
a comparação L-DVMM − L-QEMU do GET/s agregado, da queda de RAM disponível na
medição e da RAM disponível mínima na medição, com todas as rodadas válidas e
sem a 1ª rodada de cada sessão.

Não altera `scripts/analise_redis.py` (congelado) nem as saídas dele. Reutiliza
a leitura das rodadas e o bootstrap com semente fixa daquele script, e a
comparação (IC 95% bootstrap + Welch, Holm em cada família de 4 N) de
`scripts/analise_redis_exploratoria.py`. Os rótulos do bootstrap são os mesmos
das tabelas já publicadas quando o recorte coincide:
- GET/s, todas as válidas: `comparacao_primaria|N` (= `comparacoes_primarias.csv`);
- GET/s, sem a 1ª rodada: `exploratoria|sensibilidade|sem_1a_rodada_da_sessao|N`
  (= `exploratoria/sensibilidade_get.csv`);
- RAM, todas as válidas: `exploratoria|rq3_comp|<métrica>|N` (= `exploratoria/rq3_comparacoes.csv`).

Saídas em `resultados/redis/exploratoria/`:
- `sem_primeira_rodada.csv`: uma linha por métrica × recorte × N;
- `sem_primeira_rodada_excluidas.csv`: as rodadas retiradas no recorte.
"""

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analise_redis as primaria  # noqa: E402
import analise_redis_exploratoria as exploratoria  # noqa: E402

KIB = 1024.0
METRICAS = (  # (coluna, unidade, diferença relativa?)
    ("get_s_redis_agregado", "GET/s", True),
    ("queda_ram_mib", "MiB", False),
    ("ram_min_carga_mib", "MiB", False),
)
RECORTES = ("todas_validas", "sem_1a_rodada_da_sessao")
ARQUIVO = "sem_primeira_rodada.csv"
ARQUIVO_EXCLUIDAS = "sem_primeira_rodada_excluidas.csv"


def preparar(linhas):
    """Marca a 1ª rodada de cada sessão e converte a RAM de KiB para MiB."""
    for linha in linhas:
        linha["primeira_da_sessao"] = linha["n_anterior"] is None
        for origem, destino in (("queda_ram_kib_carga", "queda_ram_mib"),
                                ("ram_disponivel_min_kib_carga", "ram_min_carga_mib")):
            valor = linha[origem]
            linha[destino] = valor / KIB if valor is not None else None
    return linhas


def _rotulo(metrica, recorte, n):
    if metrica == "get_s_redis_agregado":
        return (f"comparacao_primaria|{n}" if recorte == "todas_validas"
                else f"exploratoria|sensibilidade|{recorte}|{n}")
    if recorte == "todas_validas":
        return f"exploratoria|rq3_comp|{metrica}|{n}"
    return f"exploratoria|sem_primeira_rodada|{metrica}|{n}"


def _valores(linhas, metrica, backend, n, recorte):
    return [l[metrica] for l in linhas
            if l["valida"] and l["backend"] == backend and l["N"] == n
            and l.get(metrica) is not None
            and not (recorte == "sem_1a_rodada_da_sessao" and l["primeira_da_sessao"])]


def tabela(linhas):
    saida = []
    for metrica, unidade, relativa in METRICAS:
        for recorte in RECORTES:
            bloco = []
            for n in primaria.NIVEIS_OFICIAIS:
                x = _valores(linhas, metrica, "L-DVMM", n, recorte)
                y = _valores(linhas, metrica, "L-QEMU", n, recorte)
                registro = {"metrica": metrica, "unidade": unidade, "recorte": recorte, "N": n}
                for backend, v in (("L-DVMM", x), ("L-QEMU", y)):
                    registro[f"mediana_{backend}"] = statistics.median(v)
                    registro[f"dp_{backend}"] = statistics.stdev(v)
                registro.update(exploratoria.comparar(x, y, _rotulo(metrica, recorte, n),
                                                      relativa=relativa))
                bloco.append(registro)
            saida += exploratoria.holm_em(bloco)
    return saida


def excluidas(linhas):
    return [{"sessao_id": l["sessao_id"], "rodada": l["rodada"], "backend": l["backend"],
             "N": l["N"], "get_s_redis_agregado": l["get_s_redis_agregado"],
             "queda_ram_mib": l["queda_ram_mib"], "ram_min_carga_mib": l["ram_min_carga_mib"]}
            for l in linhas if l["valida"] and l["primeira_da_sessao"]]


def analisar(raiz_dados, saida):
    sessoes = primaria.descobrir_sessoes(Path(raiz_dados))
    linhas = preparar(primaria.ler_rodadas(sessoes))
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    resultado = tabela(linhas)
    retiradas = excluidas(linhas)
    primaria._csv(saida / ARQUIVO, resultado)
    primaria._csv(saida / ARQUIVO_EXCLUIDAS, retiradas)
    return resultado, retiradas


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dados", type=Path, default=primaria.RAIZ / "dados/oficial/redis")
    parser.add_argument("--saida", type=Path,
                        default=primaria.RAIZ / "resultados/redis/exploratoria")
    args = parser.parse_args(argv)
    try:
        resultado, retiradas = analisar(args.dados, args.saida)
    except primaria.FalhaAnalise as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    print(f"{len(resultado)} linhas; {len(retiradas)} rodadas retiradas no recorte; "
          f"saídas em {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
