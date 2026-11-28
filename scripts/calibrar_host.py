"""Calibração diagnóstica sem Docker. Execute da raiz com python3 -B -m scripts.calibrar_host."""

import json
import mmap
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from .host_monitor import ColetorHost, configuracao_host, ler_contadores, ler_opcional


PROC = Path("/proc")
CPU_S = 16
REPOUSO_S = 6
RAM_S = 10
RAM_MIB = 128
MEMORIA_MINIMA_KIB = 2 * 1024 * 1024
FASES_CPU = (("p1", 2, "P"), ("e1", 4, "E"), ("e2", 4, "E"), ("p2", 2, "P"))


def instante():
    return time.time_ns(), time.monotonic_ns()


def carga_cpu():
    inicio = instante()
    cpu_inicio = time.process_time_ns()
    limite = inicio[1] + CPU_S * 10**9
    while time.monotonic_ns() < limite:
        pass
    cpu_ns = time.process_time_ns() - cpu_inicio
    return [("inicio", inicio, {}), ("fim", instante(), {"cpu_ns": cpu_ns})]


def rss_kib():
    for linha in (PROC / "self/smaps_rollup").read_text().splitlines():
        if linha.startswith("Rss:"):
            return int(linha.split()[1])
    raise RuntimeError("RSS ausente em /proc/self/smaps_rollup")


def carga_ram():
    _, memoria, _ = ler_contadores(PROC)
    if memoria["MemAvailable"] < MEMORIA_MINIMA_KIB:
        raise RuntimeError("RAM disponível caiu antes da alocação")
    antes = rss_kib()
    tamanho = RAM_MIB * 1024**2
    inicio = instante()
    with mmap.mmap(-1, tamanho, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS) as memoria:
        for posicao in range(0, tamanho, mmap.PAGESIZE):
            memoria[posicao] = 1
        residente = rss_kib()
        materializada = instante()
        time.sleep(RAM_S)
        rss_final = rss_kib()
    return [
        ("inicio", inicio, {"rss_kib": antes}),
        ("materializada", materializada, {"rss_kib": residente}),
        ("liberada", instante(), {
            "rss_antes_liberar_kib": rss_final,
            "rss_kib": rss_kib(),
            "aumento_rss_kib": residente - antes,
            "rss_confirmado": min(residente, rss_final) - antes >= RAM_MIB * 1024,
        }),
    ]


def energia():
    fontes = Path("/sys/class/power_supply")
    rede = {p.name: ler_opcional(p / "online") for p in sorted(fontes.glob("*"))
            if ler_opcional(p / "type") == "Mains"}
    perfil = None
    try:
        leitura = subprocess.run(
            ["powerprofilesctl", "get"], text=True, capture_output=True, timeout=3,
        )
        if leitura.returncode == 0:
            perfil = leitura.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"fontes_ac_online": rede, "perfil": perfil}


def encerrar(processo):
    if processo.poll() is None:
        processo.terminate()
    try:
        processo.wait(timeout=3)
    except subprocess.TimeoutExpired:
        processo.kill()
        processo.wait(timeout=3)


def repouso(coletor, fase):
    coletor.registrar(f"{fase}_inicio")
    time.sleep(REPOUSO_S)
    coletor.registrar(f"{fase}_fim")


def executar_carga(coletor, fase, modo, cpu=None):
    prefixo = ["taskset", "-c", str(cpu)] if cpu is not None else []
    comando = [*prefixo, sys.executable, "-B", "-m", "scripts.calibrar_host", modo]
    worker = "" if cpu is None else cpu
    coletor.registrar(f"{fase}_lancada", worker=worker)
    print(f"Fase {fase}", flush=True)
    with subprocess.Popen(comando, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True) as processo:
        try:
            saida, erro = processo.communicate(timeout=CPU_S + RAM_S)
            if processo.returncode != 0:
                raise RuntimeError(f"{fase} falhou ({processo.returncode}): {erro.strip()}")
        finally:
            encerrar(processo)
    eventos = json.loads(saida)
    for evento, timestamp, detalhes in eventos:
        coletor.registrar(f"{fase}_{evento}", worker=worker, timestamp=timestamp,
                          detalhe=json.dumps(detalhes))
    return eventos[-1][2]


def calibrar(pasta, estado):
    coletor = ColetorHost(pasta, "calibracao_host")
    referencia = None
    with (pasta / "mpstat.txt").open("w", encoding="utf-8") as saida:
        try:
            coletor.iniciar()
            coletor.registrar("mpstat_inicio")
            referencia = subprocess.Popen(
                ["stdbuf", "-oL", "mpstat", "-P", "ALL", "1", "150"],
                stdout=saida, stderr=subprocess.STDOUT, start_new_session=True,
                env={**os.environ, "LC_ALL": "C", "S_TIME_FORMAT": "ISO", "TZ": "UTC"},
            )
            repouso(coletor, "repouso_inicial")
            for fase, cpu, _ in FASES_CPU:
                executar_carga(coletor, fase, "--carga-cpu", cpu)
                if fase != FASES_CPU[-1][0]:
                    repouso(coletor, f"recuperacao_{fase}")
            _, _, swap_antes = ler_contadores(PROC)
            repouso(coletor, "recuperacao_antes_ram")
            _, memoria, swap_depois = ler_contadores(PROC)
            estado["pre_checagem_ram"] = {
                "disponivel_kib": memoria["MemAvailable"],
                "swapin_paginas_na_recuperacao": swap_depois["pswpin"] - swap_antes["pswpin"],
                "swapout_paginas_na_recuperacao": swap_depois["pswpout"] - swap_antes["pswpout"],
            }
            if memoria["MemAvailable"] < MEMORIA_MINIMA_KIB or swap_depois != swap_antes:
                estado["ram"] = "adiada por baixa disponibilidade de RAM ou atividade de swap"
                coletor.registrar("ram_adiada", detalhe=estado["ram"])
            else:
                estado["ram"] = executar_carga(coletor, "ram", "--carga-ram")
            repouso(coletor, "repouso_final")
            if referencia.poll() is not None:
                raise RuntimeError("mpstat terminou antes do fim da coleta. Consulte mpstat.txt.")
        finally:
            try:
                estado["codigo_coletor"] = coletor.parar()
            finally:
                if referencia is not None:
                    encerrar(referencia)


class Interrupcao(KeyboardInterrupt):
    pass


def interromper(numero, _):
    # Um segundo sinal não deve interromper a limpeza já em curso.
    for sinal in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sinal, signal.SIG_IGN)
    raise Interrupcao(numero)


def main():
    for ferramenta in ("taskset", "mpstat", "stdbuf"):
        if shutil.which(ferramenta) is None:
            raise SystemExit(f"Ferramenta indisponível: {ferramenta}")
    host = configuracao_host()
    for _, cpu, tipo in FASES_CPU:
        topologia = host["topologia_cpu"].get(f"cpu{cpu}", {})
        if cpu not in host["cpu_afinidade_orquestrador"] or topologia.get("tipo") != tipo:
            raise SystemExit(f"CPU {cpu} indisponível ou fora do grupo {tipo}")

    base = Path(__file__).resolve().parents[1] / "dados/calibracao_host"
    base.mkdir(parents=True, exist_ok=True)
    pasta = Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d_%H%M%S_"), dir=base))
    print("Arquivos da calibração em", pasta, flush=True)
    configuracao = {
        "uso": "diagnostico_sem_docker",
        "host": host,
        "kernel": os.uname().release,
        "energia_inicio": energia(),
        "fases_cpu": FASES_CPU,
        "cpu_s": CPU_S,
        "repouso_s": REPOUSO_S,
        "ram_mib": RAM_MIB,
        "ram_s": RAM_S,
        "memoria_minima_kib": MEMORIA_MINIMA_KIB,
    }
    (pasta / "configuracao_usada.json").write_text(
        json.dumps(configuracao, indent=2) + "\n", encoding="utf-8")
    estado = {"ram": "pendente", "codigo": 1}
    for sinal in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sinal, interromper)
    try:
        calibrar(pasta, estado)
        if estado["codigo_coletor"] != 0:
            raise RuntimeError("Coleta do host incompleta. Consulte estado_coletor.json.")
        if not isinstance(estado["ram"], dict) or not estado["ram"]["rss_confirmado"]:
            raise RuntimeError("Verificação de RAM pendente. Consulte estado_calibracao.json.")
        estado["codigo"] = 0
    except Interrupcao as erro:
        estado["codigo"] = 128 + erro.args[0]
        estado["motivo"] = signal.Signals(erro.args[0]).name
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as erro:
        estado["motivo"] = str(erro)
        print(f"Calibração incompleta. {erro}", file=sys.stderr)
    finally:
        estado["energia_fim"] = energia()
        (pasta / "estado_calibracao.json").write_text(
            json.dumps(estado, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return estado["codigo"]


if __name__ == "__main__":
    if sys.argv[1:] == ["--carga-cpu"]:
        print(json.dumps(carga_cpu()), flush=True)
    elif sys.argv[1:] == ["--carga-ram"]:
        print(json.dumps(carga_ram()), flush=True)
    elif not sys.argv[1:]:
        raise SystemExit(main())
    else:
        raise SystemExit("Execute python3 -B -m scripts.calibrar_host")
