#!/usr/bin/env python3
"""Análise reprodutível da campanha Redis; lê dados oficiais sem alterá-los."""

import argparse
import csv
import hashlib
import json
import math
import platform
import statistics
import sys
import zlib
from pathlib import Path

import numpy as np
import scipy
from scipy import stats


RAIZ = Path(__file__).resolve().parent.parent
BACKENDS = ("L-DVMM", "L-QEMU")
NIVEIS_OFICIAIS = (1, 4, 16, 32)
SEMENTE_BOOTSTRAP = 20270101
REAMOSTRAGENS = 10_000
NIVEL_IC = 0.95
METRICAS = (
    ("get_s_redis_agregado", "GET/s agregado (primária)", "GET/s"),
    ("get_s_redis_por_par", "GET/s por par", "GET/s por par"),
    ("p99_ms_agregado", "p99 agregado", "ms"),
    ("cpu_total_media_pct_carga", "CPU total média na carga", "%"),
    ("cpu_total_delta_pp", "CPU total: carga menos baseline", "p.p."),
    ("ram_disponivel_media_kib_baseline", "RAM disponível média no baseline", "KiB"),
    ("queda_ram_kib_carga", "Queda de RAM disponível durante a carga", "KiB"),
    ("ram_disponivel_min_kib_criacao", "RAM disponível mínima na criação", "KiB"),
    ("ram_disponivel_min_kib_aquecimento", "RAM disponível mínima no aquecimento", "KiB"),
    ("ram_disponivel_min_kib_carga", "RAM disponível mínima na carga", "KiB"),
    ("ram_disponivel_min_kib_recuperacao", "RAM disponível mínima na recuperação", "KiB"),
    ("ram_disponivel_fim_recuperacao_kib", "RAM disponível no fim da recuperação", "KiB"),
)


class FalhaAnalise(RuntimeError):
    """Os dados não têm a estrutura esperada para a análise."""


def _ler_json(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as erro:
        raise FalhaAnalise(f"{caminho}: não foi possível ler JSON: {erro}") from erro


def _valor(objeto, *caminho):
    atual = objeto
    for chave in caminho:
        if not isinstance(atual, dict):
            return None
        atual = atual.get(chave)
    return atual


def descobrir_sessoes(raiz_dados):
    sessoes = []
    for configuracao in sorted(Path(raiz_dados).glob("*/configuracao_sessao.json")):
        config = _ler_json(configuracao)
        if config.get("categoria") != "oficial":
            continue
        backend = config.get("backend_declarado")
        if backend not in BACKENDS:
            raise FalhaAnalise(f"{configuracao}: backend ausente ou inválido: {backend!r}")
        sessao = config.get("sessao") or {}
        sessoes.append({
            "pasta": configuracao.parent,
            "sessao_id": sessao.get("sessao_id") or configuracao.parent.name,
            "backend": backend,
            "semente": config.get("semente"),
        })
    if not sessoes:
        raise FalhaAnalise(f"nenhuma sessão oficial em {raiz_dados}")
    return sessoes


def _numero(valor, arquivo, campo, obrigatorio=False):
    if valor is None or valor == "":
        if obrigatorio:
            raise FalhaAnalise(f"{arquivo}: campo obrigatório ausente: {campo}")
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError) as erro:
        raise FalhaAnalise(f"{arquivo}: valor não numérico em {campo}: {valor!r}") from erro
    if not math.isfinite(numero):
        raise FalhaAnalise(f"{arquivo}: valor não finito em {campo}: {valor!r}")
    return numero


def ler_rodadas(sessoes):
    linhas = []
    for sessao in sessoes:
        for arquivo in sorted(sessao["pasta"].glob("rodada_*/resultado_rodada.json")):
            resultado = _ler_json(arquivo)
            n = resultado.get("n")
            if isinstance(n, bool) or not isinstance(n, int) or n not in NIVEIS_OFICIAIS:
                raise FalhaAnalise(f"{arquivo}: N ausente ou não oficial: {n!r}")
            metricas = resultado.get("metricas") or {}
            throughput = metricas.get("throughput") or {}
            latencia = metricas.get("latencia") or {}
            host = resultado.get("host") or {}
            carga = host.get("carga") or {}
            baseline = host.get("baseline_rodada") or {}
            ram = resultado.get("ram_host") or {}
            ram_fases = ram.get("ram_disponivel_min_kib_por_fase") or {}
            valida = resultado.get("valida") is True
            primario = _numero(
                throughput.get("get_s_redis_agregado"), arquivo,
                "metricas.throughput.get_s_redis_agregado", obrigatorio=valida,
            )
            get_s_par = primario / n if primario is not None else None
            cpu_carga = _numero(
                _valor(carga, "cpu_pct", "cpu_total_pct", "media"), arquivo,
                "host.carga.cpu_pct.cpu_total_pct.media",
            )
            cpu_base = _numero(
                _valor(baseline, "cpu_pct", "cpu_total_pct", "media"), arquivo,
                "host.baseline_rodada.cpu_pct.cpu_total_pct.media",
            )
            p99 = _numero(latencia.get("p99_ms_agregado"), arquivo,
                          "metricas.latencia.p99_ms_agregado")
            confiavel = latencia.get("confiavel") is True
            linha = {
                "sessao_id": sessao["sessao_id"],
                "backend": sessao["backend"],
                "semente_sessao": sessao["semente"],
                "rodada": resultado.get("rodada", arquivo.parent.name),
                "bloco": resultado.get("bloco"),
                "posicao": resultado.get("posicao"),
                "N": n,
                "valida": valida,
                "status": resultado.get("status"),
                "categorias_falha": ";".join(resultado.get("categorias_falha") or []),
                "get_s_redis_agregado": primario,
                "get_s_redis_por_par": get_s_par,
                "latencia_confiavel": confiavel,
                "p99_ms_agregado": p99 if confiavel else None,
                "dispersao_inicio_ms": _numero(
                    _valor(resultado, "janela_vm", "dispersao_inicio_ms"), arquivo,
                    "janela_vm.dispersao_inicio_ms",
                ),
                "sobreposicao_ms": _numero(
                    _valor(resultado, "janela_vm", "sobreposicao_ms"), arquivo,
                    "janela_vm.sobreposicao_ms",
                ),
                "cpu_total_media_pct_carga": cpu_carga,
                "cpu_total_delta_pp": (cpu_carga - cpu_base
                                       if cpu_carga is not None and cpu_base is not None else None),
                "ram_disponivel_media_kib_baseline": _numero(
                    ram.get("ram_disponivel_media_kib_baseline"), arquivo,
                    "ram_host.ram_disponivel_media_kib_baseline",
                ),
                "queda_ram_kib_carga": _numero(
                    ram.get("queda_ram_kib_carga"), arquivo, "ram_host.queda_ram_kib_carga",
                ),
                "ram_disponivel_min_kib_criacao": _numero(
                    ram_fases.get("criacao"), arquivo,
                    "ram_host.ram_disponivel_min_kib_por_fase.criacao",
                ),
                "ram_disponivel_min_kib_aquecimento": _numero(
                    ram_fases.get("aquecimento"), arquivo,
                    "ram_host.ram_disponivel_min_kib_por_fase.aquecimento",
                ),
                "ram_disponivel_min_kib_carga": _numero(
                    _valor(host, "carga", "ram_disponivel_kib", "minimo"), arquivo,
                    "host.carga.ram_disponivel_kib.minimo",
                ),
                "ram_disponivel_min_kib_recuperacao": _numero(
                    ram_fases.get("recuperacao"), arquivo,
                    "ram_host.ram_disponivel_min_kib_por_fase.recuperacao",
                ),
                "ram_disponivel_fim_recuperacao_kib": _numero(
                    ram.get("ram_disponivel_fim_recuperacao_kib"), arquivo,
                    "ram_host.ram_disponivel_fim_recuperacao_kib",
                ),
                "n_anterior": ram.get("n_anterior"),
            }
            linhas.append(linha)
    if not linhas:
        raise FalhaAnalise("as sessões oficiais não contêm resultados de rodadas")
    return linhas


def _rng(rotulo):
    return np.random.default_rng([SEMENTE_BOOTSTRAP, zlib.crc32(rotulo.encode("utf-8"))])


def _ic(valores):
    alpha = (1.0 - NIVEL_IC) / 2.0
    return tuple(float(x) for x in np.quantile(valores, (alpha, 1.0 - alpha)))


def ic_bootstrap_media(valores, rotulo):
    dados = np.asarray(valores, dtype=float)
    if not len(dados):
        return None, None
    amostras = _rng(rotulo).choice(dados, (REAMOSTRAGENS, len(dados)), replace=True)
    return _ic(amostras.mean(axis=1))


def resumo(valores, rotulo):
    dados = [float(v) for v in valores if v is not None and math.isfinite(float(v))]
    if not dados:
        return {"n": 0, "media": None, "dp": None, "mediana": None,
                "ic95_inf": None, "ic95_sup": None}
    inferior, superior = ic_bootstrap_media(dados, rotulo)
    return {
        "n": len(dados),
        "media": statistics.fmean(dados),
        "dp": statistics.stdev(dados) if len(dados) > 1 else 0.0,
        "mediana": statistics.median(dados),
        "ic95_inf": inferior,
        "ic95_sup": superior,
    }


def holm(p_valores):
    indices = [i for i, p in enumerate(p_valores) if p is not None]
    ajustados = list(p_valores)
    maior = 0.0
    for posicao, indice in enumerate(sorted(indices, key=lambda i: p_valores[i])):
        maior = max(maior, min(1.0, (len(indices) - posicao) * p_valores[indice]))
        ajustados[indice] = maior
    return ajustados


def _valores(linhas, metrica, backend=None, n=None, sessao=None):
    return [
        linha[metrica] for linha in linhas
        if linha["valida"]
        and (backend is None or linha["backend"] == backend)
        and (n is None or linha["N"] == n)
        and (sessao is None or linha["sessao_id"] == sessao)
        and linha.get(metrica) is not None
    ]


def tabela_contagem(linhas):
    return [{
        "backend": backend, "N": n,
        "tentativas": sum(l["backend"] == backend and l["N"] == n for l in linhas),
        "validas": sum(l["backend"] == backend and l["N"] == n and l["valida"]
                       for l in linhas),
        "invalidas": sum(l["backend"] == backend and l["N"] == n and not l["valida"]
                         for l in linhas),
    } for backend in BACKENDS for n in NIVEIS_OFICIAIS]


def tabela_resumo(linhas):
    saida = []
    for metrica, descricao, unidade in METRICAS:
        for backend in BACKENDS:
            for n in NIVEIS_OFICIAIS:
                saida.append({
                    "metrica": metrica, "descricao": descricao, "unidade": unidade,
                    "backend": backend, "N": n,
                    **resumo(_valores(linhas, metrica, backend, n),
                             f"resumo|{metrica}|{backend}|{n}"),
                })
    return saida


def tabela_comparacoes_primarias(linhas):
    registros = []
    for n in NIVEIS_OFICIAIS:
        dvmm = _valores(linhas, "get_s_redis_agregado", "L-DVMM", n)
        qemu = _valores(linhas, "get_s_redis_agregado", "L-QEMU", n)
        if not dvmm or not qemu:
            registros.append({
                "N": n, "n_L-DVMM": len(dvmm), "n_L-QEMU": len(qemu),
                "diferenca_media": None, "welch_t": None, "welch_gl": None,
                "welch_p": None, "mann_whitney_u": None, "mann_whitney_p": None,
            })
            continue
        x, y = np.asarray(dvmm), np.asarray(qemu)
        rng = _rng(f"comparacao_primaria|{n}")
        x_boot = rng.choice(x, (REAMOSTRAGENS, len(x)), replace=True).mean(axis=1)
        y_boot = rng.choice(y, (REAMOSTRAGENS, len(y)), replace=True).mean(axis=1)
        dif_inf, dif_sup = _ic(x_boot - y_boot)
        welch = None
        gl = None
        if len(x) > 1 and len(y) > 1:
            va, vb = x.var(ddof=1) / len(x), y.var(ddof=1) / len(y)
            denom = va**2 / (len(x) - 1) + vb**2 / (len(y) - 1)
            if va + vb > 0:
                welch = stats.ttest_ind(x, y, equal_var=False)
                gl = (va + vb)**2 / denom if denom > 0 else None
        mw = stats.mannwhitneyu(x, y, alternative="two-sided")
        registros.append({
            "N": n, "n_L-DVMM": len(x), "n_L-QEMU": len(y),
            "diferenca_media": float(x.mean() - y.mean()),
            "diferenca_ic95_inf": dif_inf, "diferenca_ic95_sup": dif_sup,
            "welch_t": float(welch.statistic) if welch is not None else None,
            "welch_gl": float(gl) if gl is not None else None,
            "welch_p": float(welch.pvalue) if welch is not None else None,
            "mann_whitney_u": float(mw.statistic),
            "mann_whitney_p": float(mw.pvalue),
        })
    for chave, destino in (("welch_p", "welch_p_holm"),
                           ("mann_whitney_p", "mann_whitney_p_holm")):
        for registro, ajustado in zip(registros, holm([r[chave] for r in registros])):
            registro[destino] = ajustado
    return registros


def tabela_escalabilidade(linhas):
    saida = []
    for backend in BACKENDS:
        base = _valores(linhas, "get_s_redis_agregado", backend, 1)
        if not base:
            continue
        for n in NIVEIS_OFICIAIS:
            atual = _valores(linhas, "get_s_redis_agregado", backend, n)
            por_par = _valores(linhas, "get_s_redis_por_par", backend, n)
            if not atual:
                continue
            rng = _rng(f"escalabilidade|{backend}|{n}")
            base_a = rng.choice(base, (REAMOSTRAGENS, len(base)), replace=True).mean(axis=1)
            atual_a = rng.choice(atual, (REAMOSTRAGENS, len(atual)), replace=True).mean(axis=1)
            inf, sup = _ic(atual_a / base_a)
            saida.append({
                "backend": backend, "N": n, "n_rodadas": len(atual),
                "escala_get_s_vs_N1": float(statistics.fmean(atual) /
                                            statistics.fmean(base)),
                "escala_ic95_inf": inf, "escala_ic95_sup": sup,
                "get_s_por_par_media": statistics.fmean(por_par) if por_par else None,
            })
    return saida


def tabela_sessoes(linhas):
    saida = []
    for sessao_id, backend in sorted({(l["sessao_id"], l["backend"]) for l in linhas}):
        for n in NIVEIS_OFICIAIS:
            valores = _valores(linhas, "get_s_redis_agregado", backend, n, sessao_id)
            saida.append({
                "sessao_id": sessao_id, "backend": backend, "N": n,
                "n_rodadas_validas": len(valores),
                "media_get_s_agregado": statistics.fmean(valores) if valores else None,
            })
    return saida


def _csv(caminho, linhas):
    campos = []
    for linha in linhas:
        for chave in linha:
            if chave not in campos:
                campos.append(chave)
    if not campos:
        campos = ["sem_dados"]
    with caminho.open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos, lineterminator="\n")
        escritor.writeheader()
        for linha in linhas:
            escritor.writerow({
                chave: (f"{valor:.10g}" if isinstance(valor, float) else valor)
                for chave, valor in linha.items()
            })


def _hashes_entrada(sessoes):
    hashes = {}
    for sessao in sessoes:
        for caminho in sorted(sessao["pasta"].glob("**/*.json")):
            relativo = f"{sessao['pasta'].name}/{caminho.relative_to(sessao['pasta'])}"
            hashes[relativo] = hashlib.sha256(caminho.read_bytes()).hexdigest()
    return hashes


def analisar(raiz_dados, saida):
    raiz_dados, saida = Path(raiz_dados), Path(saida)
    sessoes = descobrir_sessoes(raiz_dados)
    linhas = ler_rodadas(sessoes)
    saida.mkdir(parents=True, exist_ok=True)
    saidas = {
        "rodadas.csv": linhas,
        "contagem.csv": tabela_contagem(linhas),
        "resumo_backend_N.csv": tabela_resumo(linhas),
        "comparacoes_primarias.csv": tabela_comparacoes_primarias(linhas),
        "escalabilidade.csv": tabela_escalabilidade(linhas),
        "sessoes.csv": tabela_sessoes(linhas),
    }
    for nome, registros in saidas.items():
        _csv(saida / nome, registros)
    metadados = {
        "analise": "Redis",
        "reamostragens": REAMOSTRAGENS,
        "nivel_ic": NIVEL_IC,
        "semente_bootstrap": SEMENTE_BOOTSTRAP,
        "niveis_oficiais": list(NIVEIS_OFICIAIS),
        "backends": list(BACKENDS),
        "rodadas": len(linhas),
        "rodadas_validas": sum(l["valida"] for l in linhas),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "arquivos_entrada_sha256": _hashes_entrada(sessoes),
    }
    (saida / "metadados.json").write_text(
        json.dumps(metadados, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return metadados, linhas


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dados", type=Path, default=RAIZ / "dados/oficial/redis")
    parser.add_argument("--saida", type=Path, default=RAIZ / "resultados/redis")
    args = parser.parse_args(argv)
    try:
        metadados, _ = analisar(args.dados, args.saida)
    except FalhaAnalise as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    print(f"{metadados['rodadas']} rodadas lidas "
          f"({metadados['rodadas_validas']} válidas); saídas em {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
