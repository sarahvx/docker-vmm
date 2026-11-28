"""Coleta diagnóstica do host Linux em processo separado.

O CSV usa ns para relógios, segundos para o intervalo entre leituras e
KiB para os valores de meminfo. As taxas de swap são deltas de páginas
vezes o tamanho da página, divididos pelo intervalo monotônico real.
O tempo de CPU do coletor é cumulativo e a duração de escrita inclui
o flush. Esses sinais permitem investigar overhead em testes posteriores.
O tipo de amostra distingue a referência inicial, a cadência periódica e
a leitura final. Os alertas de qualidade são independentes do código de saída.
"""
import csv
import hashlib
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

INTERVALO_S = 1.0
PRE_RODADA_S = 3.0
# Duas cadências nominais sinalizam uma possível lacuna para revisão.
# O alerta não decide a aceitação científica da rodada.
FATOR_ALERTA_INTERVALO = 2
MEMORIA = ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")
SWAP = ("pswpin", "pswpout")
CAMPOS_EVENTO = ("rodada", "evento", "epoch_ns", "monotonic_ns", "worker", "detalhe")
# guest e guest_nice já fazem parte de user e nice no /proc/stat.
CAMPOS_CPU_UTILIZACAO = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
CAMPOS_CPU = (*CAMPOS_CPU_UTILIZACAO, "guest", "guest_nice")


def ler_contadores(proc):
    cpu = {}
    for linha in (proc / "stat").read_text().splitlines():
        campos = linha.split()
        if campos and re.fullmatch(r"cpu\d*", campos[0]):
            valores = tuple(map(int, campos[1:1 + len(CAMPOS_CPU)]))
            if len(valores) < 4:
                raise ValueError(f"Contadores CPU incompletos em {campos[0]}")
            cpu[campos[0]] = valores
    if "cpu" not in cpu or len(cpu) < 2:
        raise ValueError("Faltam contadores de CPU em /proc/stat")

    mem = {}
    for linha in (proc / "meminfo").read_text().splitlines():
        chave, _, texto = linha.partition(":")
        if chave in MEMORIA:
            valor, unidade = texto.split()
            if unidade != "kB":
                raise ValueError(f"Unidade inesperada em meminfo: {chave}")
            mem[chave] = int(valor)
    swap = {}
    for linha in (proc / "vmstat").read_text().splitlines():
        chave, _, valor = linha.partition(" ")
        if chave in SWAP:
            swap[chave] = int(valor)
    for chave in (*MEMORIA, *SWAP):
        if chave not in mem and chave not in swap:
            raise ValueError(f"Contador obrigatório ausente: {chave}")
    return cpu, mem, swap


def calcular_metricas(antes, depois, intervalo, pagina_bytes):
    """O equivalente em CPUs usa o total online, na mesma escala do CPU global."""
    cpu, mem, swap = depois
    logicas = sorted((c for c in cpu if c != "cpu"), key=lambda c: int(c[3:]))
    dados = {
        "cpus_logicas_online": len(logicas),
        "ram_total_kib": mem["MemTotal"],
        "ram_disponivel_kib": mem["MemAvailable"],
        "ram_usada_kib": mem["MemTotal"] - mem["MemAvailable"],
        "swap_total_kib": mem["SwapTotal"],
        "swap_livre_kib": mem["SwapFree"],
        "swap_usada_kib": mem["SwapTotal"] - mem["SwapFree"],
    }

    anomalias = []
    quantidade_campos = len(CAMPOS_CPU_UTILIZACAO)
    for chave in ("cpu", *logicas):
        porcentagem = None
        if antes is not None:
            anteriores = antes[0][chave][:quantidade_campos]
            atuais = cpu[chave][:quantidade_campos]
            deltas = [b - a for a, b in zip(anteriores, atuais)]
            total = sum(deltas)
            if len(anteriores) != len(atuais) or min(deltas) < 0 or not total:
                anomalias.append(chave)
            else:
                ocioso = sum(deltas[3:5])  # idle e iowait
                porcentagem = 100 * (total - ocioso) / total
        dados["cpu_total_pct" if chave == "cpu" else f"{chave}_pct"] = porcentagem

    total_pct = dados["cpu_total_pct"]
    dados["cpu_logicas_equivalentes"] = None if total_pct is None else total_pct * len(logicas) / 100
    for contador, direcao in zip(SWAP, ("in", "out")):
        valor = swap[contador]
        delta = None if antes is None else valor - antes[2][contador]
        if delta is not None and delta < 0:
            anomalias.append(contador)
            delta = None
        dados[f"{contador}_paginas"] = valor
        dados[f"{contador}_delta_paginas"] = delta
        dados[f"swap_{direcao}_bytes_s"] = (
            delta * pagina_bytes / intervalo if delta is not None and intervalo > 0 else None
        )
    dados["deltas_invalidos"] = ",".join(anomalias)
    return dados


def ler_opcional(caminho):
    try:
        return caminho.read_text().strip()
    except OSError:
        return None


def lista_cpus(texto):
    cpus = set()
    for grupo in texto.split(",") if texto else []:
        inicio, _, fim = grupo.partition("-")
        cpus.update(range(int(inicio), int(fim or inicio) + 1))
    return cpus


def ler_topologia(cpus, sysfs=Path("/sys")):
    """Usa as máscaras das PMUs híbridas Intel como evidência de tipo."""
    dispositivos = sysfs / "bus/event_source/devices"
    tipos = {tipo: lista_cpus(ler_opcional(dispositivos / pmu / "cpus"))
             for tipo, pmu in (("P", "cpu_core"), ("E", "cpu_atom"))}
    mapa = {}
    for cpu in cpus:
        topologia = sysfs / "devices/system/cpu" / cpu / "topology"
        dados = {chave: ler_opcional(topologia / chave)
                 for chave in ("physical_package_id", "core_id", "thread_siblings_list", "core_type")}
        candidatos = [tipo for tipo, ids in tipos.items() if int(cpu[3:]) in ids]
        dados["tipo"] = candidatos[0] if len(candidatos) == 1 else "desconhecido"
        dados["evidencia_tipo"] = {"P": "PMU cpu_core/cpus", "E": "PMU cpu_atom/cpus"}.get(dados["tipo"])
        mapa[cpu] = dados
    return mapa


def configuracao_host(proc=Path("/proc")):
    cpu, _, _ = ler_contadores(proc)
    logicas = [nome for nome in cpu if nome != "cpu"]
    return {
        "intervalo_nominal_s": INTERVALO_S,
        "pre_rodada_s": PRE_RODADA_S,
        "pagina_bytes": os.sysconf("SC_PAGE_SIZE"),
        "sc_clk_tck": os.sysconf("SC_CLK_TCK"),
        "boot_id": ler_opcional(proc / "sys/kernel/random/boot_id"),
        "coletor_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "cpu_ocioso": ["idle", "iowait"],
        "cpu_online": logicas,
        "cpu_afinidade_orquestrador": sorted(os.sched_getaffinity(0)),
        "topologia_cpu": ler_topologia(logicas),
        "uso": "diagnostico_host_sem_alinhamento_com_relogio_vm",
    }


def registrar_evento(pasta, rodada, evento, worker="", detalhe="", timestamp=None):
    epoch, mono = timestamp if timestamp is not None else (time.time_ns(), time.monotonic_ns())
    with (pasta / "eventos_host.csv").open("a", newline="", encoding="utf-8") as arquivo:
        csv.writer(arquivo).writerow((rodada, evento, epoch, mono, worker, detalhe))


def diagnosticar_amostra(linha, intervalo_nominal_s):
    """Sinaliza valores inválidos e lacunas para auditoria da série."""
    intervalo_real = linha["intervalo_s"]
    invalidos = []
    if linha["deltas_invalidos"]:
        invalidos.append("deltas_invalidos")
    if intervalo_real is not None and intervalo_real <= 0:
        invalidos.append("intervalo_nao_positivo")
    if not 0 <= linha["ram_disponivel_kib"] <= linha["ram_total_kib"]:
        invalidos.append("ram_inconsistente")
    if not 0 <= linha["swap_livre_kib"] <= linha["swap_total_kib"]:
        invalidos.append("swap_inconsistente")
    intervalo_longo = (
        intervalo_real is not None and intervalo_real >= FATOR_ALERTA_INTERVALO * intervalo_nominal_s
    )
    return {
        "amostra_com_valores_invalidos": bool(invalidos),
        "motivos_invalidade": ",".join(invalidos),
        "intervalo_longo": intervalo_longo,
        "possivel_lacuna": intervalo_longo or linha["prazos_periodicos_pulados"] > 0,
    }


class ColetorHost:
    """O pipe tem um único escritor. EOF sem comando indica perda do responsável."""
    def __init__(self, pasta, rodada, *, proc=Path("/proc"), intervalo=INTERVALO_S):
        self.pasta = pasta
        self.rodada = rodada
        self.proc = proc
        self.intervalo = intervalo
        self.processo = None

    def iniciar(self):
        with (self.pasta / "eventos_host.csv").open("x", newline="", encoding="utf-8") as arquivo:
            csv.writer(arquivo).writerow(CAMPOS_EVENTO)
        self.processo = subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).resolve()), str(self.pasta),
             self.rodada, str(self.proc), str(self.intervalo)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True,
        )
        with self.processo.stdout as canal:
            pronto, _, _ = select.select([canal], [], [], 10)
            if not pronto or canal.readline() != b"pronto\n":
                raise RuntimeError("Coletor do host indisponível. Consulte eventos_host.csv.")

    def registrar(self, evento, worker="", detalhe="", timestamp=None):
        registrar_evento(self.pasta, self.rodada, evento, worker, detalhe, timestamp)

    def parar(self):
        processo = self.processo
        if processo is None:
            return 0
        canal = processo.stdin
        if not canal.closed:
            with canal:
                if processo.poll() is None:
                    try:
                        canal.write(b"1")
                        canal.flush()
                    except BrokenPipeError:
                        pass
        try:
            return processo.wait(timeout=5)
        except subprocess.TimeoutExpired:
            processo.terminate()
            try:
                return processo.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo.kill()
                return processo.wait(timeout=5)


class EncerrarColetor(Exception):
    pass


def coletar(pasta, rodada, proc, intervalo):
    """Amostra em prazos monotônicos, pulando prazos perdidos sem gerar rajadas."""
    def interromper(numero, _):
        raise EncerrarColetor(signal.Signals(numero).name)

    signal.signal(signal.SIGTERM, interromper)
    signal.signal(signal.SIGINT, interromper)
    codigo, motivo = 0, "solicitado"
    amostras = 0
    qualidade = {
        "intervalo_nominal_s": intervalo,
        "limiar_alerta_intervalo_s": FATOR_ALERTA_INTERVALO * intervalo,
        "amostras_com_valores_invalidos": 0,
        "intervalos_longos": 0,
        "intervalos_com_possivel_lacuna": 0,
        "prazos_periodicos_pulados": 0,
        "maior_intervalo_s": None,
        "amostra_final_gravada": False,
    }
    escrita_ns = 0
    cpu_inicio = time.process_time_ns()
    pagina = os.sysconf("SC_PAGE_SIZE")
    anterior = None
    mono_anterior = None
    prazos_pulados = 0
    fim = False
    registrar_evento(pasta, rodada, "inicio_coleta")
    try:
        with (pasta / "host.csv").open("x", newline="", encoding="utf-8") as arquivo:
            prazo = time.monotonic()
            while True:
                mono = time.monotonic_ns()
                epoch = time.time_ns()
                atual = ler_contadores(proc)
                leitura_ns = time.monotonic_ns() - mono
                delta = None if mono_anterior is None else (mono - mono_anterior) / 1e9
                if anterior is not None and atual[0].keys() != anterior[0].keys():
                    raise ValueError("Conjunto de CPUs online mudou durante a rodada")
                tipo = "final" if fim else "inicial" if anterior is None else "periodica"
                linha = {"rodada": rodada, "epoch_ns": epoch, "monotonic_ns": mono,
                         "intervalo_s": delta, "leitura_proc_ns": leitura_ns,
                         "cpu_coletor_ns": time.process_time_ns() - cpu_inicio,
                         "tipo_amostra": tipo, "prazos_periodicos_pulados": prazos_pulados}
                linha.update(calcular_metricas(anterior, atual, delta, pagina))
                diagnostico = diagnosticar_amostra(linha, intervalo)
                linha.update(diagnostico)
                linha["contadores_cpu_ticks"] = json.dumps(
                    {nome: dict(zip(CAMPOS_CPU, valores)) for nome, valores in atual[0].items()},
                    separators=(",", ":"),
                )
                inicio_escrita = time.monotonic_ns()
                if amostras == 0:
                    escritor = csv.DictWriter(arquivo, fieldnames=list(linha))
                    escritor.writeheader()
                escritor.writerow(linha)
                arquivo.flush()
                escrita_ns += time.monotonic_ns() - inicio_escrita
                amostras += 1
                qualidade["amostras_com_valores_invalidos"] += diagnostico["amostra_com_valores_invalidos"]
                qualidade["intervalos_longos"] += diagnostico["intervalo_longo"]
                qualidade["intervalos_com_possivel_lacuna"] += diagnostico["possivel_lacuna"]
                if delta is not None:
                    maior = qualidade["maior_intervalo_s"]
                    qualidade["maior_intervalo_s"] = delta if maior is None else max(maior, delta)
                if amostras == 1:
                    print("pronto", flush=True)
                if fim:
                    qualidade["amostra_final_gravada"] = True
                    break
                anterior, mono_anterior = atual, mono
                agora = time.monotonic()
                prazo += intervalo
                prazos_pulados = 0
                if prazo < agora:
                    prazos_pulados = int((agora - prazo) / intervalo) + 1
                    prazo += prazos_pulados * intervalo
                    qualidade["prazos_periodicos_pulados"] += prazos_pulados
                canal, _, _ = select.select([sys.stdin], [], [], prazo - agora)
                if canal:
                    if os.read(sys.stdin.fileno(), 1) != b"1":
                        codigo, motivo = 1, "responsavel_encerrado"
                        break
                    fim = True  # Inclui uma última leitura após o pedido de parada.
    except EncerrarColetor as erro:
        motivo = str(erro)
        codigo = 128 + signal.Signals[motivo].value
    except (OSError, ValueError) as erro:
        codigo, motivo = 1, f"{type(erro).__name__}: {erro}"
    finally:
        resumo = {"codigo": codigo, "motivo": motivo, "amostras": amostras,
                  "cpu_coletor_ns": time.process_time_ns() - cpu_inicio,
                  "escrita_csv_ns": escrita_ns, "qualidade_dados": qualidade}
        (pasta / "estado_coletor.json").write_text(json.dumps(resumo, indent=2) + "\n", encoding="utf-8")
        registrar_evento(pasta, rodada, "fim_coleta", detalhe=motivo)
    return codigo


if __name__ == "__main__":
    _, pasta, rodada, proc, intervalo = sys.argv
    raise SystemExit(coletar(Path(pasta), rodada, Path(proc), float(intervalo)))
