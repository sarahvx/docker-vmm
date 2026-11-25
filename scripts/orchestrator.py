#!/usr/bin/env python3
"""Teste BASICO do Sysbench com Docker Desktop (Linux).

Execute dentro de ~/docker-vmm/scripts:
    python3 orchestrator.py

Este programa NAO sincroniza o inicio dos containers e NAO monitora CPU/RAM.
Seus resultados servem apenas para validar a automacao, NAO para o artigo.
"""

import csv
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


# ====== CONFIGURACOES: ALTERE SOMENTE ESTA PARTE ======
IMAGEM = "dockervmm-benchmark:1.0"
NIVEIS = [1, 2, 4]               # Depois do primeiro teste: [1, 2, 4]
REPETICOES = 1             # Por enquanto, apenas testes curtos
DURACAO = 15              # Segundos de Sysbench por container
THREADS = 1               # Threads dentro de cada container
LIMITE_PRIMOS = 10000
# ======================================================

RAIZ = Path(__file__).resolve().parent.parent
COLUNAS = ["rodada", "containers_na_rodada", "repeticao", "container",
           "status", "codigo_saida", "eventos_por_segundo_diagnostico",
           "total_eventos", "tempo_sysbench_s", "quantidade_relatorios"]


def executar_docker(*argumentos, limite=60, verificar=True):
    """Executa um comando docker e devolve o resultado, incluindo erros."""
    resultado = subprocess.run(["docker", *argumentos], capture_output=True,
                               text=True, timeout=limite)
    if verificar and resultado.returncode != 0:
        raise RuntimeError(resultado.stderr.strip() or "Docker retornou erro")
    return resultado


def extrair_resultados(saida):
    """Extrai apenas diagnosticos, SEM calcular uma medida cientifica."""
    def numero(padrao, conversor):
        encontrado = re.search(padrao, saida, re.MULTILINE)
        return conversor(encontrado.group(1)) if encontrado else None

    return {
        "eventos_por_segundo_diagnostico": numero(
            r"^\s*events per second:\s*([\d.]+)", float),
        "total_eventos": numero(r"total number of events:\s*(\d+)", int),
        "tempo_sysbench_s": numero(r"total time:\s*([\d.]+)s", float),
        "quantidade_relatorios": len(re.findall(
            r"^\[\s*\d+s\s*\]", saida, re.MULTILINE)),
    }


def conferir_ambiente():
    """Impede um teste acidental em outro contexto ou sem imagem local."""
    contexto = executar_docker("context", "show").stdout.strip()
    if contexto != "desktop-linux":
        raise RuntimeError(f"Contexto atual: {contexto!r}; esperado: 'desktop-linux'")

    info = json.loads(executar_docker("info", "--format", "{{json .}}").stdout)
    if info.get("NCPU") != 4 or info.get("OSType") != "linux":
        raise RuntimeError("Esperada uma VM Docker Linux com 4 CPUs.")

    imagem_id = executar_docker("image", "inspect", "--format", "{{.Id}}",
                                 IMAGEM).stdout.strip()
    return {"contexto": contexto, "cpus_vm": info["NCPU"],
            "memoria_vm_bytes": info.get("MemTotal"), "imagem_id": imagem_id}


def testar_rodada(n, repeticao, pasta, escritor):
    """Inicia N containers, espera cada um, salva logs e remove somente os criados."""
    id_rodada = f"N{n}_rep{repeticao}"
    pasta_rodada = pasta / id_rodada
    pasta_rodada.mkdir()
    criados = []

    try:
        # Inicios proximos, mas NAO sincronizados: isto e apenas um teste funcional.
        for indice in range(1, n + 1):
            nome = f"dvmm_basico_{uuid4().hex[:12]}"
            argumentos = ["run", "-d", "--name", nome, "--network", "none",
                          IMAGEM, "cpu", f"--threads={THREADS}",
                          f"--cpu-max-prime={LIMITE_PRIMOS}",
                          f"--time={DURACAO}", "--events=0",
                          "--report-interval=1", "run"]
            container_id = executar_docker(*argumentos, limite=120).stdout.strip()
            criados.append((indice, container_id))
            print(f"  Container {indice}/{n} criado: {container_id[:12]}", flush=True)

        for indice, container_id in criados:
            # docker wait devolve o codigo de saida do processo dentro do container.
            espera = executar_docker("wait", container_id,
                                     limite=DURACAO + 120, verificar=False)
            logs = executar_docker("logs", container_id, verificar=False)
            arquivo = pasta_rodada / f"container_{indice:03d}.log"
            arquivo.write_text(logs.stdout + logs.stderr, encoding="utf-8")

            codigo = None
            if espera.returncode == 0:
                try:
                    codigo = int(espera.stdout.strip())
                except ValueError:
                    pass

            valores = extrair_resultados(logs.stdout)
            sucesso = (codigo == 0 and logs.returncode == 0 and
                       valores["eventos_por_segundo_diagnostico"] is not None)
            escritor.writerow({
                "rodada": id_rodada, "containers_na_rodada": n,
                "repeticao": repeticao, "container": indice,
                "status": "ok_tecnico" if sucesso else "falha",
                "codigo_saida": codigo, **valores,
            })
            if not sucesso:
                (pasta_rodada / f"erro_{indice:03d}.txt").write_text(
                    f"docker wait: {espera.stderr}\ndocker logs: {logs.stderr}\n",
                    encoding="utf-8")
            print(f"  Container {indice}: {'OK' if sucesso else 'FALHA'}; "
                  f"log: {arquivo.name}", flush=True)
    finally:
        # NUNCA remove containers de outras execucoes nem de outros projetos.
        for _, container_id in criados:
            executar_docker("rm", "-f", container_id, verificar=False)


def main():
    # Guardas propositalmente conservadoras: esta nao e a campanha final.
    if (not NIVEIS or min(NIVEIS) < 1 or max(NIVEIS) > 4 or
            not 1 <= REPETICOES <= 3 or not 1 <= DURACAO <= 120):
        raise ValueError("Teste basico: N entre 1 e 4, 1 a 3 repeticoes, 1 a 120 s.")

    pasta = RAIZ / "dados" / "testes_basicos" / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6])
    pasta.mkdir(parents=True)
    parametros = {"imagem": IMAGEM, "niveis": NIVEIS, "repeticoes": REPETICOES,
                  "duracao_s": DURACAO, "threads": THREADS,
                  "limite_primos": LIMITE_PRIMOS,
                  "data_utc": datetime.now(timezone.utc).isoformat(),
                  "uso": "APENAS_TESTE_FUNCIONAL_NAO_PUBLICAR_COMO_RESULTADO"}
    try:
        parametros["ambiente"] = conferir_ambiente()
    except Exception as erro:
        (pasta / "erro_preflight.txt").write_text(str(erro), encoding="utf-8")
        raise
    (pasta / "configuracao_usada.json").write_text(
        json.dumps(parametros, indent=2, ensure_ascii=False), encoding="utf-8")

    with (pasta / "resultados.csv").open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUNAS)
        escritor.writeheader()
        for n in NIVEIS:
            for repeticao in range(1, REPETICOES + 1):
                print(f"Rodada N={n}, repeticao={repeticao}", flush=True)
                testar_rodada(n, repeticao, pasta, escritor)
                f.flush()
    print(f"\nTeste funcional encerrado. Arquivos em: {pasta}")
    print("ATENCAO: dados SEM sincronizacao ou monitoramento, fora do artigo.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as erro:
        print(f"ERRO: {erro}")
        raise SystemExit(1)
