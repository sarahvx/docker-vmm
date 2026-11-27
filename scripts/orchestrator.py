#!/usr/bin/env python3
"""Teste BASICO do Sysbench com Docker Desktop (Linux) - versao 0.3.

Execute dentro de ~/docker-vmm/scripts:
    python3 orchestrator.py

v0.2: confere QUAL backend esta ligado (Docker VMM ou QEMU) e PARA se nao for
      o declarado em AMBIENTE. Se algum container falhar, sai com codigo 1.
v0.3: INICIO SINCRONIZADO. Os N containers sao criados e ficam esperando numa
      "porta trancada"; quando todos chegaram, a porta abre para todos ao mesmo
      tempo. Cada container anota a hora em que comecou (T_START), e o programa
      mostra a diferenca entre o primeiro e o ultimo inicio.

Como funciona a porta (barreira):
  - Um container "guarda" tranca o arquivo /sync/lock (flock -x) e fica parado.
  - Cada container de teste avisa "cheguei" (cria /sync/ready/<id>) e tenta
    pegar o mesmo arquivo (flock -s): como esta trancado, ele espera sem gastar CPU.
  - Quando todos chegaram, o programa mata o guarda (docker kill). A trava some
    e o sistema acorda todos os containers juntos.

Este programa NAO monitora CPU/RAM do notebook.
Seus resultados servem apenas para validar a automacao, NAO para o artigo.
"""

import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

VERSAO = "0.3"


# ====== CONFIGURACOES: ALTERE SOMENTE ESTA PARTE ======
AMBIENTE = "L-DVMM"        # "L-DVMM" (Linux + Docker VMM) ou "L-QEMU" (Linux + QEMU)
IMAGEM = "dockervmm-benchmark:1.0"
NIVEIS = [2, 4]               # Depois do primeiro teste: [1, 2, 4]
REPETICOES = 3           # Por enquanto, apenas testes curtos
DURACAO = 15              # Segundos de Sysbench por container
THREADS = 1               # Threads dentro de cada container
LIMITE_PRIMOS = 10000
# ======================================================

# Configuracao de referencia validada nos 4 ambientes (nao mude sem avisar o grupo).
VCPUS_ESPERADAS = 4
MEMORIA_QEMU_MIB = 4084    # valor do "-m" do processo QEMU
AMBIENTES_VALIDOS = ("L-DVMM", "L-QEMU")

# Tempos de espera da barreira (segundos). Se estourar, o programa para com erro claro.
LIMITE_GUARDA_S = 30       # esperar o guarda trancar a porta
LIMITE_PRONTOS_BASE_S = 60  # esperar os containers chegarem (soma 2 s por container)
# Programas que a imagem precisa ter para a barreira funcionar.
FERRAMENTAS_IMAGEM = ("flock", "sysbench", "date", "sleep", "touch", "ls", "wc", "test")

RAIZ = Path(__file__).resolve().parent.parent
COLUNAS = ["rodada", "containers_na_rodada", "repeticao", "container",
           "status", "codigo_saida", "eventos_por_segundo_diagnostico",
           "total_eventos", "tempo_sysbench_s", "quantidade_relatorios",
           "t_inicio_vm_epoch"]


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
        # Hora (segundos desde 1970, relogio da VM) em que o container comecou.
        "t_inicio_vm_epoch": numero(r"^T_START\s+(\d+\.\d+)", float),
    }


def esperar_ate(condicao, limite_s, descricao, intervalo_s=0.5):
    """Repete condicao() ate dar verdadeiro. Se passar de limite_s, para com erro."""
    fim = time.monotonic() + limite_s
    while True:
        if condicao():
            return
        if time.monotonic() >= fim:
            raise RuntimeError(f"Tempo esgotado ({limite_s} s) esperando {descricao}.")
        time.sleep(intervalo_s)


def script_do_container():
    """Texto que cada container de teste executa (numa unica linha de shell).

    1) cria /sync/ready/<id>  -> "cheguei na porta"
    2) flock -s /sync/lock    -> espera a porta abrir (sem gastar CPU)
    3) anota T_START          -> hora em que realmente comecou
    4) exec sysbench          -> o Sysbench passa a ser o proprio processo do container
    """
    sysbench = (f"exec sysbench cpu --threads={THREADS} --cpu-max-prime={LIMITE_PRIMOS} "
                f"--time={DURACAO} --events=0 --report-interval=1 run")
    return ("mkdir -p /sync/ready && : > /sync/ready/$CID && "
            "flock -s /sync/lock true && echo T_START $(date +%s.%N) && " + sysbench)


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

    # A barreira precisa de alguns programas dentro da imagem (principalmente o flock).
    faltando = executar_docker(
        "run", "--rm", "--network", "none", "--entrypoint", "sh", IMAGEM, "-c",
        "for b in " + " ".join(FERRAMENTAS_IMAGEM) +
        "; do command -v $b >/dev/null || echo FALTA:$b; done", limite=120).stdout.split()
    if faltando:
        raise RuntimeError("A imagem nao tem programas necessarios para a barreira: "
                           + ", ".join(item.replace("FALTA:", "") for item in faltando))

    # O docker ja respondeu, entao a VM esta acordada: agora vemos quem a roda.
    processos_kvm = listar_processos_kvm()
    backend_ok, backend_mensagem = avaliar_backend(processos_kvm, AMBIENTE)
    if not backend_ok:
        raise RuntimeError(backend_mensagem)
    print(f"Backend: {backend_mensagem}", flush=True)

    return {"contexto": contexto, "sistema_docker": info.get("OperatingSystem"),
            "kernel_vm": info.get("KernelVersion"), "cpus_vm": info["NCPU"],
            "memoria_vm_bytes": info.get("MemTotal"), "imagem_id": imagem_id,
            "ferramentas_na_imagem": "ok: " + " ".join(FERRAMENTAS_IMAGEM),
            "backend_declarado": AMBIENTE, "backend_conferido": backend_mensagem,
            "processos_kvm": processos_kvm}


def salvar_logs_de_diagnostico(criados, pasta_rodada):
    """Se a barreira falhar, guarda o log de cada container para ver o que houve."""
    for indice, container_id in criados:
        logs = executar_docker("logs", container_id, verificar=False)
        (pasta_rodada / f"erro_barreira_{indice:03d}.log").write_text(
            logs.stdout + logs.stderr, encoding="utf-8")


def testar_rodada(n, repeticao, pasta, escritor):
    """Cria N containers, segura todos na barreira, solta juntos, salva logs e limpa.

    Remove SO o que esta rodada criou (containers, guarda e volume).
    Devolve quantos containers falharam (0 = todos ok_tecnico).
    """
    id_rodada = f"N{n}_rep{repeticao}"
    pasta_rodada = pasta / id_rodada
    pasta_rodada.mkdir()

    uid = uuid4().hex[:8]                       # identifica SO esta rodada
    rotulo = f"dvmm.rodada={uid}"
    volume = f"dvmm_basico_sync_{uid}"          # pasta compartilhada /sync (dentro da VM)
    nome_guarda = f"dvmm_basico_guarda_{uid}"   # container que tranca a porta
    criados = []                                # (indice, container_id) dos containers de teste
    guarda_criado = False
    volume_criado = False
    falhas = 0

    try:
        executar_docker("volume", "create", "--label", rotulo, volume)
        volume_criado = True

        # 1) O guarda tranca /sync/lock e avisa criando /sync/locked.
        executar_docker("run", "-d", "--name", nome_guarda, "--label", rotulo,
                        "--network", "none", "-v", f"{volume}:/sync",
                        "--entrypoint", "flock", IMAGEM, "-F", "-x", "/sync/lock",
                        "sh", "-c", "touch /sync/locked; exec sleep 86400", limite=120)
        guarda_criado = True
        esperar_ate(lambda: executar_docker(
            "exec", nome_guarda, "test", "-e", "/sync/locked",
            verificar=False).returncode == 0,
            LIMITE_GUARDA_S, "o guarda trancar a porta")

        # 2) Cria os N containers de teste. Eles param na porta e esperam.
        for indice in range(1, n + 1):
            nome = f"dvmm_basico_{uuid4().hex[:12]}"
            container_id = executar_docker(
                "run", "-d", "--name", nome, "--label", rotulo, "--network", "none",
                "-e", f"CID=c{indice:03d}", "-v", f"{volume}:/sync",
                "--entrypoint", "sh", IMAGEM, "-c", script_do_container(),
                limite=120).stdout.strip()
            criados.append((indice, container_id))
            print(f"  Container {indice}/{n} criado: {container_id[:12]}", flush=True)

        # 3) Espera TODOS chegarem na porta (ou algum morrer, ou estourar o tempo).
        def todos_na_porta():
            morreu = executar_docker("ps", "-a", "-q", "--filter", f"label={rotulo}",
                                     "--filter", "status=exited", verificar=False)
            if morreu.stdout.split():
                raise RuntimeError("Um container terminou ANTES da barreira abrir "
                                   "(veja os arquivos erro_barreira_*.log na pasta da rodada).")
            prontos = executar_docker("exec", nome_guarda, "sh", "-c",
                                      "ls /sync/ready 2>/dev/null | wc -l", verificar=False)
            return prontos.returncode == 0 and prontos.stdout.strip() == str(n)

        try:
            esperar_ate(todos_na_porta, LIMITE_PRONTOS_BASE_S + 2 * n,
                        f"os {n} container(s) chegarem na barreira")
        except RuntimeError:
            salvar_logs_de_diagnostico(criados, pasta_rodada)
            raise
        print(f"  Todos os {n} na barreira. Soltando...", flush=True)

        # 4) Mata o guarda: a trava some e todos acordam juntos.
        t_antes = time.time()
        executar_docker("kill", nome_guarda)
        t_depois = time.time()

        inicios = []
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
                       valores["eventos_por_segundo_diagnostico"] is not None and
                       valores["t_inicio_vm_epoch"] is not None)
            if valores["t_inicio_vm_epoch"] is not None:
                inicios.append(valores["t_inicio_vm_epoch"])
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

        # 5) Mede quao juntos eles comecaram (todos usam o MESMO relogio, o da VM).
        diferenca_ms = (max(inicios) - min(inicios)) * 1000 if inicios else None
        resumo = {"rodada": id_rodada, "containers": n,
                  "soltura_antes_epoch_host": t_antes, "soltura_depois_epoch_host": t_depois,
                  "docker_kill_ms": round((t_depois - t_antes) * 1000, 1),
                  "inicios_vm_epoch": inicios,
                  "diferenca_primeiro_ultimo_inicio_ms":
                      None if diferenca_ms is None else round(diferenca_ms, 1)}
        (pasta_rodada / "sincronizacao.json").write_text(
            json.dumps(resumo, indent=2) + "\n", encoding="utf-8")
        if diferenca_ms is None:
            print("  Sincronizacao: nao foi possivel medir (nenhum T_START nos logs).")
        else:
            print(f"  Sincronizacao: primeiro e ultimo comecaram com {diferenca_ms:.0f} ms "
                  f"de diferenca (docker kill levou {1000 * (t_depois - t_antes):.0f} ms).",
                  flush=True)
    finally:
        # NUNCA remove containers de outras execucoes nem de outros projetos.
        for _, container_id in criados:
            executar_docker("rm", "-f", container_id, verificar=False)
        if guarda_criado:
            executar_docker("rm", "-f", nome_guarda, verificar=False)
        if volume_criado:
            executar_docker("volume", "rm", "-f", volume, verificar=False)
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
                  "sincronizacao": "barreira com flock: guarda tranca, containers esperam, docker kill solta",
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
    print("ATENCAO: dados SEM monitoramento do notebook, fora do artigo.")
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