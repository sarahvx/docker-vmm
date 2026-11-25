#!/usr/bin/env python3
"""Teste BASICO do Sysbench com Docker Desktop (Linux) - versao 0.2.

Execute dentro de ~/docker-vmm/scripts:
    python3 orchestrator.py

Novidade da v0.2: o programa confere QUAL backend esta ligado (Docker VMM ou
QEMU) e PARA se nao for o declarado em AMBIENTE. Se algum container falhar,
o programa termina com codigo de saida 1.

Este programa NAO sincroniza o inicio dos containers e NAO monitora CPU/RAM.
Seus resultados servem apenas para validar a automacao, NAO para o artigo.
"""

import csv
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

VERSAO = "0.2"


# ====== CONFIGURACOES: ALTERE SOMENTE ESTA PARTE ======
AMBIENTE = "L-DVMM"        # "L-DVMM" (Linux + Docker VMM) ou "L-QEMU" (Linux + QEMU)
IMAGEM = "dockervmm-benchmark:1.0"
NIVEIS = [1]               # Depois do primeiro teste: [1, 2, 4]
REPETICOES = 1             # Por enquanto, apenas testes curtos
DURACAO = 15              # Segundos de Sysbench por container
THREADS = 1               # Threads dentro de cada container
LIMITE_PRIMOS = 10000
# ======================================================

# Configuracao de referencia validada nos 4 ambientes (nao mude sem avisar o grupo).
VCPUS_ESPERADAS = 4
MEMORIA_QEMU_MIB = 4084    # valor do "-m" do processo QEMU
AMBIENTES_VALIDOS = ("L-DVMM", "L-QEMU")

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


def listar_processos_kvm(pasta_proc=Path("/proc")):
    """Lista os processos que estao usando KVM agora (mesma ideia do quem_usa_kvm.sh).

    Le /proc/<pid>/fd e conta os descritores que apontam para /dev/kvm ou
    anon_inode:kvm*. So enxerga processos do proprio usuario, o que basta aqui,
    porque o Docker Desktop roda como o usuario. (pasta_proc existe so para teste.)
    """
    achados = []
    for pasta in Path(pasta_proc).iterdir():
        if not pasta.name.isdigit():
            continue
        try:
            descritores = list((pasta / "fd").iterdir())
        except OSError:                      # sem permissao ou processo ja encerrou
            continue
        usos_kvm = 0
        for descritor in descritores:
            try:
                alvo = os.readlink(descritor)
            except OSError:
                continue
            if alvo == "/dev/kvm" or alvo.startswith("anon_inode:kvm"):
                usos_kvm += 1
        if usos_kvm:
            try:
                comando = (pasta / "cmdline").read_bytes().replace(
                    b"\0", b" ").decode("utf-8", "replace").strip()
            except OSError:
                comando = ""
            achados.append({"pid": int(pasta.name), "fds_kvm": usos_kvm,
                            "comando": comando[:300]})
    return achados


def avaliar_backend(processos_kvm, ambiente):
    """Decide se o backend ligado e o declarado. Nao usa o docker: so a lista recebida.

    Devolve (ok, mensagem). Regras:
      L-QEMU : existe processo qemu-system usando KVM, com -smp 4 e -m 4084.
      L-DVMM : NAO existe QEMU usando KVM, e existe algum processo do
               Docker Desktop usando KVM (hoje: com.docker.sailor).
    """
    qemu = [p for p in processos_kvm if "qemu-system" in p["comando"]]
    docker_desktop = [p for p in processos_kvm if "docker-desktop" in p["comando"]]

    if ambiente == "L-QEMU":
        if not qemu:
            return False, ("Declarado L-QEMU, mas nenhum processo qemu-system "
                           "esta usando KVM. O backend ligado deve ser outro.")
        comando = qemu[0]["comando"]
        smp = re.search(r"-smp\s+(\d+)", comando)
        mem = re.search(r"(?:^|\s)-m\s+(\d+)", comando)
        if not smp or int(smp.group(1)) != VCPUS_ESPERADAS:
            return False, f"QEMU sem '-smp {VCPUS_ESPERADAS}' (achei: {smp.group(0) if smp else 'nada'})."
        if not mem or int(mem.group(1)) != MEMORIA_QEMU_MIB:
            return False, f"QEMU sem '-m {MEMORIA_QEMU_MIB}' (achei: {mem.group(0) if mem else 'nada'})."
        return True, (f"QEMU confirmado (pid {qemu[0]['pid']}, -smp {smp.group(1)}, "
                      f"-m {mem.group(1)}).")

    if ambiente == "L-DVMM":
        if qemu:
            return False, (f"Declarado L-DVMM, mas ha QEMU usando KVM (pid {qemu[0]['pid']}). "
                           "O backend ligado e o QEMU.")
        if not docker_desktop:
            return False, ("Declarado L-DVMM, mas nenhum processo do Docker Desktop "
                           "esta usando KVM (VM parada? Resource Saver ligado?).")
        return True, (f"Docker VMM confirmado (sem QEMU; pid {docker_desktop[0]['pid']} "
                      f"usando KVM com {docker_desktop[0]['fds_kvm']} descritores).")

    return False, f"AMBIENTE desconhecido: {ambiente!r}. Use um de {AMBIENTES_VALIDOS}."


def conferir_ambiente():
    """Impede um teste acidental em outro backend, contexto ou sem imagem local."""
    if AMBIENTE not in AMBIENTES_VALIDOS:
        raise RuntimeError(f"AMBIENTE {AMBIENTE!r} invalido. Use um de {AMBIENTES_VALIDOS}.")
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Esta versao so sabe conferir o backend no Linux.")

    contexto = executar_docker("context", "show").stdout.strip()
    if contexto != "desktop-linux":
        raise RuntimeError(f"Contexto atual: {contexto!r}; esperado: 'desktop-linux'")

    info = json.loads(executar_docker("info", "--format", "{{json .}}").stdout)
    if info.get("OperatingSystem") != "Docker Desktop":
        raise RuntimeError(f"Esperado 'Docker Desktop', mas o docker diz: "
                           f"{info.get('OperatingSystem')!r} (Docker Engine nativo?).")
    if info.get("NCPU") != VCPUS_ESPERADAS or info.get("OSType") != "linux":
        raise RuntimeError(f"Esperada uma VM Docker Linux com {VCPUS_ESPERADAS} CPUs.")

    imagem_id = executar_docker("image", "inspect", "--format", "{{.Id}}",
                                 IMAGEM).stdout.strip()

    # O docker ja respondeu, entao a VM esta acordada: agora vemos quem a roda.
    processos_kvm = listar_processos_kvm()
    backend_ok, backend_mensagem = avaliar_backend(processos_kvm, AMBIENTE)
    if not backend_ok:
        raise RuntimeError(backend_mensagem)
    print(f"Backend: {backend_mensagem}", flush=True)

    return {"contexto": contexto, "sistema_docker": info.get("OperatingSystem"),
            "kernel_vm": info.get("KernelVersion"), "cpus_vm": info["NCPU"],
            "memoria_vm_bytes": info.get("MemTotal"), "imagem_id": imagem_id,
            "backend_declarado": AMBIENTE, "backend_conferido": backend_mensagem,
            "processos_kvm": processos_kvm}


def testar_rodada(n, repeticao, pasta, escritor):
    """Inicia N containers, espera cada um, salva logs e remove somente os criados.

    Devolve quantos containers falharam (0 = todos ok_tecnico).
    """
    id_rodada = f"N{n}_rep{repeticao}"
    pasta_rodada = pasta / id_rodada
    pasta_rodada.mkdir()
    criados = []
    falhas = 0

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
                falhas += 1
                (pasta_rodada / f"erro_{indice:03d}.txt").write_text(
                    f"docker wait: {espera.stderr}\ndocker logs: {logs.stderr}\n",
                    encoding="utf-8")
            print(f"  Container {indice}: {'OK' if sucesso else 'FALHA'}; "
                  f"log: {arquivo.name}", flush=True)
    finally:
        # NUNCA remove containers de outras execucoes nem de outros projetos.
        for _, container_id in criados:
            executar_docker("rm", "-f", container_id, verificar=False)
    return falhas


def main():
    """Roda todas as rodadas. Devolve o total de containers com falha."""
    # Guardas propositalmente conservadoras: esta nao e a campanha final.
    if (not NIVEIS or min(NIVEIS) < 1 or max(NIVEIS) > 4 or
            not 1 <= REPETICOES <= 3 or not 1 <= DURACAO <= 120):
        raise ValueError("Teste basico: N entre 1 e 4, 1 a 3 repeticoes, 1 a 120 s.")

    pasta = RAIZ / "dados" / "testes_basicos" / (
        datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6])
    pasta.mkdir(parents=True)
    parametros = {"versao_orquestrador": VERSAO, "ambiente_declarado": AMBIENTE,
                  "imagem": IMAGEM, "niveis": NIVEIS, "repeticoes": REPETICOES,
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
        json.dumps(parametros, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_falhas = 0
    with (pasta / "resultados.csv").open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUNAS)
        escritor.writeheader()
        for n in NIVEIS:
            for repeticao in range(1, REPETICOES + 1):
                print(f"Rodada N={n}, repeticao={repeticao}", flush=True)
                total_falhas += testar_rodada(n, repeticao, pasta, escritor)
                f.flush()
    print(f"\nTeste funcional encerrado. Arquivos em: {pasta}")
    if total_falhas:
        print(f"ATENCAO: {total_falhas} container(s) com FALHA. "
              "Veja a coluna 'status' do resultados.csv e os arquivos erro_*.txt.")
    print("ATENCAO: dados SEM sincronizacao ou monitoramento, fora do artigo.")
    return total_falhas


def principal():
    """Chama main() e traduz o resultado em codigo de saida (0 = tudo ok, 1 = problema)."""
    try:
        falhas_totais = main()
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as erro:
        print(f"ERRO: {erro}")
        return 1
    return 1 if falhas_totais else 0


if __name__ == "__main__":
    raise SystemExit(principal())