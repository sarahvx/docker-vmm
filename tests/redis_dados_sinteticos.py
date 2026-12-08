"""Sessões Redis artificiais, com os arquivos brutos por par, para os testes do
verificador independente, das figuras e da análise exploratória.

Os valores são inventados para testar estrutura e cálculo; não são resultados.
"""

import csv
import json
from pathlib import Path

NIVEIS = (1, 4, 16, 32)
SESSOES = (("redis-sessao-1", "L-DVMM"), ("redis-sessao-2", "L-QEMU"),
           ("redis-sessao-3", "L-QEMU"), ("redis-sessao-4", "L-DVMM"))
BASE_GET_S_PAR = {1: 150000.0, 4: 58000.0, 16: 12000.0, 32: 5000.0}
FATOR_BACKEND = {"L-DVMM": 1.01, "L-QEMU": 1.0}
DURACAO_MS = 60000
EPOCH0_MS = 1_796_000_000_000
LINHAS_EVENTOS = (            # evento, segundos relativos ao início da medição
    ("baseline_rodada_inicio", -40), ("baseline_rodada_fim", -20),
    ("inicio_criacao_recursos", -17), ("fim_comando_liberar_aquecimento", -13),
    ("janela_carga_inicio", 0), ("janela_carga_fim", 61),
    ("recuperacao_inicio", 62), ("recuperacao_fim", 92),
)


def _json(caminho, objeto):
    Path(caminho).write_text(json.dumps(objeto), encoding="utf-8")


def tabela_percentis(total, p50=0.10, p99=0.20, maximo=0.30):
    """Tabela no formato do .txt do memtier (2 casas), com `total` operações."""
    linhas = ["       Value   Percentile   TotalCount 1/(1-Percentile)", ""]
    for valor, percentil, acumulada in ((0.02, 0.0, 1), (p50, 0.5, -(-total // 2)),
                                        (p99, 0.99, -(-total * 99 // 100)),
                                        (maximo, 1.0, total)):
        linhas.append(f"{valor:12.2f} {percentil:12.6f} {acumulada:12d} {'inf':>12}")
    linhas += [f"#[Mean    =        0.104, StdDeviation   =        0.040]",
               f"#[Max     =        {maximo:.3f}, Total count    =      {total}]"]
    return "\n".join(linhas) + "\n"


def _info(hits, calls):
    return (f"# Stats\nkeyspace_hits:{hits}\nkeyspace_misses:0\n"
            f"# Commandstats\ncmdstat_get:calls={calls},usec=1,usec_per_call=0.1\n")


def criar_par(pasta, i, taxa, inicio_ms, mono0_ns, oscilacao_ns=0):
    """Um par com `taxa` GET/s; hits = calls = ops do memtier (nada em voo)."""
    pasta.mkdir(parents=True)
    hits = int(round(taxa * DURACAO_MS / 1000))
    antes = 1_000_000 * i
    (pasta / "redis-entre-fases.txt").write_text(_info(antes, antes), encoding="utf-8")
    (pasta / "redis-depois-medicao.txt").write_text(_info(antes + hits, antes + hits),
                                                     encoding="utf-8")
    _json(pasta / "medicao.json", {"ALL STATS": {
        "Runtime": {"Total duration": DURACAO_MS},
        "Gets": {"Count": hits, "Ops/sec": round(hits * 1000 / DURACAO_MS, 2)}}})
    (pasta / "medicao-latencia_GET_command_run_1.txt").write_text(
        tabela_percentis(hits), encoding="utf-8")
    _json(pasta / "metricas.json", {"par": i, "fases": {"medicao": {
        "inicio_epoch_ms": inicio_ms, "duracao_real_ms": DURACAO_MS, "ops_get": hits,
        "p50_ms": 0.1, "p99_ms": 0.2, "get_bem_sucedidos_s": hits * 1000 / DURACAO_MS}}})
    offset = inicio_ms * 10**6 - mono0_ns
    for fase, ini, fim, extra in (("aquecimento", -13, -3, 0),
                                  ("medicao", 0, 60, oscilacao_ns if i == 1 else 0)):
        _json(pasta / f"{fase}-estado.json", {
            "inicio_monotonic_ns": mono0_ns + ini * 10**9,
            "inicio_epoch_ns": mono0_ns + ini * 10**9 + offset,
            "fim_monotonic_ns": mono0_ns + fim * 10**9,
            "fim_epoch_ns": mono0_ns + fim * 10**9 + offset + extra})
    return hits * 1000 / DURACAO_MS


def criar_rodada(pasta_sessao, bloco, posicao, n, backend, indice_sessao, n_anterior,
                 inicio_ms, valida=True, queda_kib=100_000.0):
    rodada = pasta_sessao / f"rodada_b{bloco:02d}_p{posicao:02d}_N{n}"
    rodada.mkdir()
    mono0 = 10**12 + (bloco * 10 + posicao) * 200 * 10**9
    fator = FATOR_BACKEND[backend] * (1 + 0.002 * bloco + 0.001 * indice_sessao
                                      + 0.0005 * posicao)
    total = sum(criar_par(rodada / f"par-{i}", i, BASE_GET_S_PAR[n] * fator, inicio_ms,
                          mono0, oscilacao_ns=0 if valida else 80 * 10**6)
                for i in range(1, n + 1))
    with (rodada / "eventos_host.csv").open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.writer(arquivo)
        escritor.writerow(["rodada", "evento", "epoch_ns", "monotonic_ns", "worker", "detalhe"])
        for evento, t in LINHAS_EVENTOS:
            escritor.writerow(["x", evento, mono0 + t * 10**9 + 1, mono0 + t * 10**9, "", ""])
    base_kib = 6_000_000 + 1000 * indice_sessao
    with (rodada / "host.csv").open("w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.writer(arquivo)
        escritor.writerow(["monotonic_ns", "tipo_amostra", "ram_disponivel_kib"])
        for t in range(-41, 93):
            ram = base_kib - (queda_kib if -17 <= t <= 61 else 0)
            escritor.writerow([mono0 + t * 10**9, "periodica", int(ram)])
    cpu = 16.0 if n == 1 else 32.5 + (0.3 if backend == "L-QEMU" else 0.0)
    resultado = {
        "rodada": rodada.name, "bloco": bloco, "posicao": posicao, "n": n, "valida": valida,
        "status": "valida" if valida else "invalida",
        "categorias_falha": [] if valida else ["falha_workload"],
        "janela_vm": {"dispersao_inicio_ms": 5 * n, "sobreposicao_ms": 59990},
        "metricas": {"throughput": {"get_s_redis_agregado": total} if valida else {},
                     "latencia": {"confiavel": False, "p99_ms_agregado": None}},
        "host": {"carga": {"cpu_pct": {"cpu_total_pct": {"media": cpu + 0.01 * bloco}},
                           "ram_disponivel_kib": {"minimo": base_kib - queda_kib}},
                 "baseline_rodada": {"cpu_pct": {"cpu_total_pct": {"media": 1.0}}}},
        "ram_host": {"ram_disponivel_media_kib_baseline": float(base_kib),
                     "queda_ram_kib_carga": queda_kib * (1 + 0.01 * bloco),
                     "ram_disponivel_min_kib_por_fase": {
                         "criacao": base_kib - queda_kib, "aquecimento": base_kib - queda_kib,
                         "recuperacao": base_kib - 5000},
                     "ram_disponivel_fim_recuperacao_kib": float(base_kib - 2000 * bloco),
                     "n_anterior": n_anterior},
    }
    if not valida:
        resultado["erro_validacao"] = "ValueError: oscilação do relógio"
    _json(rodada / "resultado_rodada.json", resultado)
    return rodada


def criar_campanha(raiz, blocos=3, invalida=("redis-sessao-2", 2, 4)):
    """4 sessões ABBA × `blocos` blocos × N = 1, 4, 16, 32; `invalida` = (sessão,
    bloco, N) de uma rodada inválida por oscilação do relógio."""
    raiz = Path(raiz)
    for indice, (sessao_id, backend) in enumerate(SESSOES, 1):
        pasta = raiz / f"2026120{indice}_000000_{indice:06d}"
        pasta.mkdir(parents=True)
        _json(pasta / "configuracao_sessao.json", {
            "categoria": "oficial", "backend_declarado": backend, "semente": 20270101 + indice,
            "sessao": {"sessao_id": sessao_id}})
        anterior, inicio = None, EPOCH0_MS + indice * 10**8
        for bloco in range(1, blocos + 1):
            ordem = NIVEIS if bloco % 2 else tuple(reversed(NIVEIS))
            for posicao, n in enumerate(ordem, 1):
                valida = (sessao_id, bloco, n) != tuple(invalida or ())
                criar_rodada(pasta, bloco, posicao, n, backend, indice, anterior, inicio,
                             valida=valida, queda_kib=(1000.0 * n * (4 if backend == "L-DVMM"
                                                                      else 1)))
                anterior, inicio = n, inicio + 150_000
    return raiz
