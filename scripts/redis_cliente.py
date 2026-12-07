"""Cliente temporário do piloto Redis, executado dentro do container."""

import argparse
import json
import re
import signal
import subprocess
import sys
import time
from pathlib import Path


DADOS = Path("/dados")
RESULTADOS = Path("/tmp/redis-resultados")
VERSAO_MEMTIER = "2.5.1"
FASES = (("aquecimento", 10), ("medicao", 60))
ESPERA_LIBERACAO_S = 90
PAR_MAXIMO = 64  # igual ao maior N de redis_prototipo.NIVEIS_N


def espera_liberacao_s(pares):
    """Prazo do cliente esperando a liberação de uma fase: 90 s + 1 s por par.

    Do 1º cliente pronto até a liberação do aquecimento, o driver ainda inicia os
    outros N-1 clientes, espera todos os pronto.json e lê o INFO de N servidores,
    tudo em série. Entre as fases: espera N estados, N INFO e a leitura de memória.
    """
    return ESPERA_LIBERACAO_S + pares


class FalhaCliente(RuntimeError):
    def __init__(self, mensagem, codigo=1):
        super().__init__(mensagem)
        self.codigo = codigo


def gravar_json(caminho, dados):
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporario.replace(caminho)


def publicar(sinais, resultados, nome, dados):
    gravar_json(resultados / nome, dados)
    gravar_json(sinais / nome, dados)


def consultar(comando):
    try:
        return subprocess.run(
            comando, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=5
        )
    except subprocess.TimeoutExpired as erro:
        raise FalhaCliente(f"Tempo esgotado ao executar {' '.join(comando)}", 124) from erro


def conferir_cliente(servidor):
    ping = consultar(["redis-cli", "-h", servidor, "PING"])
    if ping.returncode or ping.stdout.strip() != "PONG":
        raise FalhaCliente(f"PING em {servidor} falhou: {ping.stdout.strip()}")

    versao = consultar(["memtier_benchmark", "--version"])
    padrao = rf"^memtier_benchmark\s+(?:v=)?{re.escape(VERSAO_MEMTIER)}(?=\s|$)"
    linha = next((linha for linha in versao.stdout.splitlines() if re.match(padrao, linha)), None)
    if versao.returncode or linha is None:
        raise FalhaCliente(f"Esperado memtier_benchmark {VERSAO_MEMTIER}: {versao.stdout.strip()}")
    ajuda = consultar(["memtier_benchmark", "--help"])
    return {
        "versao_memtier": VERSAO_MEMTIER,
        "linha_versao_memtier": linha,
        "hdr_suportado": "--hdr-file-prefix" in ajuda.stdout,
    }


def aguardar_liberacao(caminho, espera_s=None):
    espera_s = ESPERA_LIBERACAO_S if espera_s is None else espera_s
    limite = time.monotonic_ns() + espera_s * 10**9
    while (restante := limite - time.monotonic_ns()) > 0:
        try:
            liberacao = json.loads(caminho.read_text(encoding="utf-8"))
        except FileNotFoundError:
            time.sleep(min(0.05, restante / 1e9))
            continue
        except ValueError as erro:
            raise FalhaCliente(f"{caminho.name}: JSON inválido") from erro
        alvo = liberacao.get("inicio_monotonic_ns") if isinstance(liberacao, dict) else None
        if type(alvo) is not int or not 0 < alvo <= limite:
            raise FalhaCliente(f"{caminho.name}: inicio_monotonic_ns inválido ou fora do prazo")
        while (atraso := alvo - time.monotonic_ns()) > 0:
            time.sleep(atraso / 1e9)
        return alvo
    raise FalhaCliente(f"Tempo esgotado aguardando {caminho.name}", 124)


def comando_memtier(servidor, duracao, json_saida, csv_falhas, prefixo_hdr):
    comando = [
        "memtier_benchmark", "--server", servidor, "--port", "6379", "--protocol", "redis",
        "--ratio", "0:1", "--key-pattern", "R:R", "--key-prefix", "piloto:",
        "--key-minimum", "1", "--key-maximum", "10000",
        "--threads", "1", "--clients", "16", "--pipeline", "1",
        "--print-percentiles", "50,95,99", "--test-time", str(duracao),
        "--json-out-file", str(json_saida), "--failed-keys-file", str(csv_falhas),
    ]
    if prefixo_hdr is not None:
        comando.extend(["--hdr-file-prefix", str(prefixo_hdr)])
    return comando


def executar_fase(servidor, fase, duracao, alvo, sinais, resultados, hdr_suportado):
    json_saida = resultados / f"{fase}.json"
    csv_falhas = resultados / f"{fase}-falhas.csv"
    prefixo_hdr = resultados / f"{fase}-latencia" if hdr_suportado else None
    comando = comando_memtier(servidor, duracao, json_saida, csv_falhas, prefixo_hdr)
    estado = {
        "alvo_monotonic_ns": alvo,
        "referencia_temporal": "invólucro do processo memtier, sem marcos internos",
        "codigo_memtier": None,
    }
    processo = None
    falha = None
    with (resultados / f"{fase}.log").open("xb") as log:
        estado["inicio_epoch_ns"] = time.time_ns()
        estado["inicio_monotonic_ns"] = time.monotonic_ns()
        try:
            processo = subprocess.Popen(comando, stdout=log, stderr=subprocess.STDOUT)
            # Sinal para o driver: o memtier desta fase já está rodando (o driver lê a
            # memória da VM no meio do aquecimento só depois que todos publicarem).
            publicar(sinais, resultados, f"{fase}-iniciado.json", {
                "codigo": 0, "fase": fase, "alvo_monotonic_ns": alvo,
                "inicio_monotonic_ns": estado["inicio_monotonic_ns"],
            })
            codigo = processo.wait(timeout=duracao + 30)
            estado["codigo_memtier"] = codigo
            if codigo:
                raise FalhaCliente(f"memtier encerrou com código {codigo}", codigo if codigo > 0 else 128 - codigo)
        except subprocess.TimeoutExpired:
            falha = FalhaCliente(f"Tempo esgotado em {fase}", 124)
        except (FalhaCliente, OSError) as erro:
            falha = erro
        finally:
            try:
                if processo is not None and processo.poll() is None:
                    processo.kill()
                    processo.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired) as erro:
                falha = FalhaCliente(f"{falha or fase}. Falha na limpeza do processo: {erro}")
            finally:
                estado["fim_monotonic_ns"] = time.monotonic_ns()
                estado["fim_epoch_ns"] = time.time_ns()

    if falha is None:
        try:
            relatorio = json.loads(json_saida.read_text(encoding="utf-8"))
            if not isinstance(relatorio, dict):
                raise ValueError("raiz do JSON não é um objeto")
            if not csv_falhas.is_file():
                raise ValueError("CSV de falhas não foi criado")
        except (OSError, ValueError) as erro:
            falha = FalhaCliente(f"Artefatos incompletos de {fase}: {erro}")
    estado["codigo"] = getattr(falha, "codigo", 1) if falha else 0
    if falha:
        estado["erro"] = str(falha)
    publicar(sinais, resultados, f"{fase}-estado.json", estado)
    if falha:
        raise falha


def executar_cliente(par, servidor, dados, resultados, pares=1):
    sinais = dados / f"par-{par}"
    etapa = "preparo"
    try:
        resultados.mkdir(parents=True, exist_ok=True)
        sinais.mkdir(parents=True, exist_ok=True)
        info_cliente = conferir_cliente(servidor)
        publicar(sinais, resultados, "pronto.json", {
            "par": par,
            "servidor": servidor,
            "pronto": True,
            "codigo": 0,
            "epoch_ns": time.time_ns(),
            "monotonic_ns": time.monotonic_ns(),
            **info_cliente,
        })
        for fase, duracao in FASES:
            etapa = fase
            alvo = aguardar_liberacao(dados / f"liberar-{fase}.json", espera_liberacao_s(pares))
            executar_fase(servidor, fase, duracao, alvo, sinais, resultados, info_cliente["hdr_suportado"])
        return 0
    except (FalhaCliente, OSError) as erro:
        codigo = getattr(erro, "codigo", 1)
        print(f"Par {par}, {etapa}: {erro}", file=sys.stderr, flush=True)
        try:
            gravar_json(resultados / "falha.json", {
                "par": par, "etapa": etapa, "codigo": codigo, "erro": str(erro),
            })
        except OSError as erro_arquivo:
            print(f"Falha ao registrar o diagnóstico: {erro_arquivo}", file=sys.stderr, flush=True)
        return codigo


def interromper(numero, _):
    for sinal in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sinal, signal.SIG_IGN)
    raise FalhaCliente(signal.Signals(numero).name, 128 + numero)


def main():
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument("--par", type=int, choices=range(1, PAR_MAXIMO + 1), required=True)
    argumentos.add_argument("--pares", type=int, choices=range(1, PAR_MAXIMO + 1), default=1)
    argumentos.add_argument("--servidor", required=True)
    args = argumentos.parse_args()
    for sinal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sinal, interromper)
    return executar_cliente(args.par, args.servidor, DADOS, RESULTADOS, args.pares)


if __name__ == "__main__":
    sys.exit(main())
