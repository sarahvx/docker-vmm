"""Kit mínimo de PILOTOS DE CAPACIDADE do Sysbench no Windows (W-DVMM × W-WSL2).

PILOTO: não é dado oficial, não exige protocolo congelado nem gate de baseline.
Uma rodada por N (padrão 1, 4, 16, 64), em ordem crescente, num único backend
por execução. A saída vai para %USERPROFILE%\\evidencias_windows\\pilotos\\PILOTO_* (fora do
repositório e de resultados/; --destino dentro de resultados/ ou dados/ é recusado).

Reaproveita, sem alterar, as funções do Linux:
- scripts/orchestrator.py: IMAGEM, DURACAO, AQUECIMENTO, FIM_JANELA, COLUNAS,
  FERRAMENTAS_IMAGEM, executar_docker, script_do_container (mesma barreira
  com flock), esperar_ate, extrair_resultados, limpar_rodada, salvar_json,
  gerar_sha256sums.
- scripts/baseline.py: avaliar_suficiencia e os auxiliares de janela (lendo o
  host.csv do coletor Windows; o resumo troca pswpin/pswpout pelo pagefile, W4).

Freios (param a escalada de N; nada é repetido automaticamente):
- antes de cada rodada: RAM disponível do Windows ≥ --ram-host-minima-mib;
- com os N containers parados na barreira, ANTES de soltar: MemAvailable da
  VM ≥ --ram-vm-minima-pct % de MemTotal (lido de /proc/meminfo pelo guarda);
- durante a carga: se a RAM disponível do Windows cair abaixo de
  --ram-host-parada-mib, os containers são mortos e a rodada vira freio.

Parada segura (W14): um único Ctrl+C (ou CTRL_BREAK) interrompe a rodada,
limpa os recursos desta rodada, grava o resumo e não inicia o N seguinte.
Ctrl+C repetidos durante a limpeza são ignorados (só avisam).

Uso, na raiz do repositório, no PowerShell:
  $env:PYTHONUTF8 = "1"
  .\\.venv\\Scripts\\python -B -m scripts.windows.piloto_sysbench_win --backend W-WSL2
"""
import argparse
import csv
import json
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from scripts import orchestrator as o
from scripts.baseline import (
    DURACAO_BASELINE_RODADA_S,
    DURACAO_RECUPERACAO_S,
    avaliar_suficiencia,
)
from scripts.host_monitor import PRE_RODADA_S
from scripts.windows import backend_win, codigos_saida_win, energia_win, processos_win
from scripts.windows.coletor_win import ColetorWin, capturar_janela_win

RAIZ = Path(__file__).resolve().parents[2]
DESTINO_PADRAO = Path.home() / "evidencias_windows" / "pilotos"  # fora do repositório
PASTAS_PROIBIDAS = ("resultados", "dados")
NIVEIS_PADRAO = (1, 4, 16, 64)
IMAGEM_ID_LINUX = "sha256:398307c0d1278fa1f03cc20413190a10cc5039f6d9a50f0ab0883b8255b285f5"
RAM_HOST_MINIMA_MIB = 2048   # mesmo piso do calibrar_host.py do Linux (2 GiB)
RAM_HOST_PARADA_MIB = 1024
RAM_VM_MINIMA_PCT = 10.0
INTERVALO_VIGIA_S = 2.0
AVISO_PILOTO = ("PILOTO DE CAPACIDADE: NÃO É DADO OFICIAL. Sem protocolo congelado, "
                "sem gate de baseline. Serve só para escolher os níveis de N (W7).\n")


class FreioMemoria(RuntimeError):
    pass


# ------------------------------------------------------------ leituras injetáveis

def ram_host_disponivel_mib():
    import psutil

    return psutil.virtual_memory().available / 2**20


def parsear_meminfo(texto):
    valores = {}
    for linha in texto.splitlines():
        partes = linha.replace(":", " ").split()
        if len(partes) >= 2 and partes[1].isdigit():
            valores[partes[0]] = int(partes[1])
    return valores


def memoria_vm(nome_guarda):
    """MemTotal/MemAvailable da VM, lidos de dentro do guarda (mesmo kernel)."""
    r = o.executar_docker("exec", nome_guarda, "cat", "/proc/meminfo", limite=20, verificar=False)
    valores = parsear_meminfo(r.stdout) if r.returncode == 0 else {}
    if "MemTotal" not in valores or "MemAvailable" not in valores:
        return None
    return {"mem_total_kib": valores["MemTotal"], "mem_disponivel_kib": valores["MemAvailable"],
            "pct_disponivel": 100 * valores["MemAvailable"] / valores["MemTotal"]}


# ------------------------------------------------------------ parada segura

class ParadaSegura:
    """1º sinal: KeyboardInterrupt. Seguintes: só aviso, para não quebrar a limpeza."""

    def __init__(self):
        self.pedida = False
        self.anteriores = {}

    def _tratar(self, numero, _):
        if self.pedida:
            print("  Parada já pedida; aguardando a limpeza terminar.", flush=True)
            return
        self.pedida = True
        raise KeyboardInterrupt(f"sinal {numero}")

    def instalar(self):
        for nome in ("SIGINT", "SIGBREAK"):
            if hasattr(signal, nome):
                numero = getattr(signal, nome)
                self.anteriores[numero] = signal.signal(numero, self._tratar)

    def restaurar(self):
        for numero, anterior in self.anteriores.items():
            signal.signal(numero, anterior)


def manter_acordado(ligar):
    """SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) só no Windows."""
    if sys.platform != "win32":
        return None
    import ctypes

    flags = 0x80000000 | (0x00000001 if ligar else 0)
    return ctypes.windll.kernel32.SetThreadExecutionState(flags)


# ------------------------------------------------------------ vigia de RAM do host

class VigiaRamHost(threading.Thread):
    def __init__(self, ler_ram, limite_mib, ao_disparar, intervalo=None):
        super().__init__(daemon=True)
        self.ler_ram, self.limite, self.ao_disparar = ler_ram, limite_mib, ao_disparar
        self.intervalo = INTERVALO_VIGIA_S if intervalo is None else intervalo
        self.parar = threading.Event()
        self.disparou = None
        self.minimo_mib = None

    def run(self):
        while not self.parar.is_set():
            try:
                valor = self.ler_ram()
            except Exception:
                valor = None
            if valor is not None:
                self.minimo_mib = valor if self.minimo_mib is None else min(self.minimo_mib, valor)
                if valor < self.limite:
                    self.disparou = valor
                    self.ao_disparar()
                    return
            self.parar.wait(self.intervalo)


# ------------------------------------------------------------ uma rodada piloto

def rodada_piloto(n, ordem, pasta, *, ler_ram_host, ram_host_parada_mib, ram_vm_minima_pct,
                  fabrica_coletor=ColetorWin, fotografar_processos=processos_win.foto_processos):
    id_rodada = f"piloto_pos{ordem:02d}_N{n}"
    fotos = {}
    pasta_rodada = Path(pasta) / id_rodada
    pasta_rodada.mkdir()
    uid = uuid4().hex[:8]
    rotulo = f"dvmm.rodada={uid}"
    volume = f"dvmm_piloto_sync_{uid}"
    nome_guarda = f"dvmm_piloto_guarda_{uid}"
    criados = []
    coletor = fabrica_coletor(pasta_rodada, id_rodada)
    coletor_iniciado = carga_iniciada = janela_completa = limpeza_ok = False
    vigia = None
    resultado = {"rodada": id_rodada, "categoria": "piloto", "containers": n,
                 "posicao": ordem, "status": "em_andamento", "valida": False,
                 "memoria_vm_antes_soltura": None, "freio": None, "baseline_host": {}}
    interrompida = False
    try:
        o.verificar_saude_docker()
        coletor.iniciar()
        coletor_iniciado = True
        resultado["baseline_host"]["baseline_rodada"] = capturar_janela_win(
            coletor, pasta_rodada, "baseline_rodada", DURACAO_BASELINE_RODADA_S)
        time.sleep(PRE_RODADA_S)
        coletor.registrar("inicio_criacao_recursos", detalhe=f"{rotulo} {nome_guarda} {volume}")
        o.executar_docker("volume", "create", "--label", rotulo, volume)
        o.executar_docker("run", "-d", "--name", nome_guarda, "--label", rotulo,
                          "--network", "none", "-v", f"{volume}:/sync",
                          "--entrypoint", "flock", o.IMAGEM, "-F", "-x", "/sync/lock",
                          "sh", "-c", "touch /sync/locked; exec sleep 86400", limite=120)
        o.esperar_ate(lambda: o.executar_docker(
            "exec", nome_guarda, "test", "-e", "/sync/locked", verificar=False).returncode == 0,
            o.LIMITE_GUARDA_S, "o guarda trancar a porta")
        for indice in range(1, n + 1):
            cid = o.executar_docker(
                "run", "-d", "--name", f"dvmm_piloto_{uuid4().hex[:12]}", "--label", rotulo,
                "--network", "none", "-e", f"CID=c{indice:03d}", "-v", f"{volume}:/sync",
                "--entrypoint", "sh", o.IMAGEM, "-c", o.script_do_container(),
                limite=120).stdout.strip()
            criados.append((indice, cid))
        print(f"  {n} containers criados; esperando a barreira.", flush=True)

        def todos_na_porta():
            morreu = o.executar_docker("ps", "-a", "-q", "--filter", f"label={rotulo}",
                                       "--filter", "status=exited", verificar=False)
            if morreu.stdout.split():
                raise o.FalhaWorkloadRodada("Um container encerrou antes da liberação")
            prontos = o.executar_docker("exec", nome_guarda, "sh", "-c",
                                        "ls /sync/ready 2>/dev/null | wc -l", verificar=False)
            return prontos.returncode == 0 and prontos.stdout.strip() == str(n)

        o.esperar_ate(todos_na_porta, o.LIMITE_PRONTOS_BASE_S + 2 * n,
                      f"os {n} containers chegarem na barreira")
        coletor.registrar("barreira_prontos", detalhe=json.dumps({"n_prontos": n}))

        mem = memoria_vm(nome_guarda)
        resultado["memoria_vm_antes_soltura"] = mem
        if mem is None:
            raise FreioMemoria("não foi possível ler /proc/meminfo da VM antes da soltura")
        if mem["pct_disponivel"] < ram_vm_minima_pct:
            raise FreioMemoria(f"VM com {mem['pct_disponivel']:.1f}% de MemAvailable "
                               f"(< {ram_vm_minima_pct}%) com {n} containers na barreira")

        def matar_carga():
            coletor.registrar("freio_ram_host")
            o.executar_docker("kill", *(cid for _, cid in criados), limite=60, verificar=False)

        vigia = VigiaRamHost(ler_ram_host, ram_host_parada_mib, matar_carga)
        carga_iniciada = True
        fotos["inicio"] = processos_win.fotografar(fotografar_processos)
        coletor.registrar("janela_carga_inicio")
        antes = (time.time_ns(), time.monotonic_ns())
        liberacao = o.executar_docker("kill", nome_guarda, verificar=False)
        depois = (time.time_ns(), time.monotonic_ns())
        coletor.registrar("barreira_liberada", timestamp=depois,
                          detalhe=f"codigo={liberacao.returncode}")
        if liberacao.returncode != 0:
            raise o.FalhaDocker(liberacao.stderr.strip() or "docker kill do guarda falhou")
        vigia.start()
        print(f"  Barreira liberada; carga de {o.DURACAO} s.", flush=True)

        codigos = {}
        for indice, cid in criados:
            espera = o.executar_docker("wait", cid, limite=o.DURACAO + 120, verificar=False)
            try:
                codigos[indice] = int(espera.stdout.strip()) if espera.returncode == 0 else None
            except ValueError:
                codigos[indice] = None
        coletor.registrar("janela_carga_fim")
        fotos["fim"] = processos_win.fotografar(fotografar_processos)
        vigia.parar.set()
        vigia.join(5)
        if vigia.disparou is not None:
            raise FreioMemoria(f"RAM disponível do Windows caiu para {vigia.disparou:.0f} MiB "
                               f"(< {ram_host_parada_mib} MiB) durante a carga")

        parsed, inicios, detalhes_falha = [], [], []
        with (pasta_rodada / "containers.csv").open("w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(f, fieldnames=o.COLUNAS, extrasaction="ignore")
            escritor.writeheader()
            for indice, cid in criados:
                logs = o.executar_docker("logs", cid, verificar=False)
                (pasta_rodada / f"container_{indice:03d}.log").write_text(
                    logs.stdout + logs.stderr, encoding="utf-8")
                dados = o.extrair_resultados(logs.stdout)
                ok = (codigos[indice] == 0 and logs.returncode == 0 and dados["janela_valida"]
                      and dados["t_inicio_vm_epoch"] is not None)
                if dados["t_inicio_vm_epoch"] is not None:
                    inicios.append(dados["t_inicio_vm_epoch"])
                parsed.append(dados if ok else None)
                if not ok:
                    detalhes_falha.append({
                        "container": indice, "codigo_saida": codigos[indice],
                        "docker_logs_codigo": logs.returncode,
                        "relatorios_janela": dados["relatorios_janela"],
                        "janela_valida": dados["janela_valida"],
                        "t_start_presente": dados["t_inicio_vm_epoch"] is not None,
                        "intervalos_ausentes": dados["intervalos_ausentes"],
                        "intervalos_duplicados": dados["intervalos_duplicados"],
                        "threads_incorretas": dados["threads_incorretas"]})
                escritor.writerow({**dados, "rodada": id_rodada, "containers_na_rodada": n,
                                   "repeticao": 1, "bloco": 1, "posicao_no_bloco": ordem,
                                   "container": indice, "codigo_saida": codigos[indice],
                                   "status": "ok_tecnico" if ok else "incompleto",
                                   "categoria_falha": None if ok else "falha_workload"})
        janela_completa = len(parsed) == n and all(p is not None for p in parsed)
        agregado = []
        with (pasta_rodada / "throughput_janela.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["segundo", "eps_agregado", "containers_validos"])
            for t in range(o.AQUECIMENTO + 1, o.FIM_JANELA + 1):
                if janela_completa:
                    soma = sum(p["eps_por_segundo"][t] for p in parsed)
                    agregado.append(soma)
                    w.writerow([t, round(soma, 3), n])
                else:
                    w.writerow([t, "", sum(p is not None for p in parsed)])
        resultado["eps_agregado_medio_diagnostico"] = (
            round(sum(agregado) / len(agregado), 3) if agregado else None)
        resultado["diferenca_primeiro_ultimo_inicio_ms"] = (
            round((max(inicios) - min(inicios)) * 1000, 3) if len(inicios) == n else None)
        resultado["containers_validos"] = sum(p is not None for p in parsed)
        resultado["status"] = "ok_tecnico" if janela_completa else "falha_workload"
        if not janela_completa:
            resultado["motivo_falha_workload"] = {
                "resumo": f"{len(detalhes_falha)} de {n} container(es) sem a janela "
                          f"{o.AQUECIMENTO + 1}..{o.FIM_JANELA} completa",
                "containers": detalhes_falha}
    except FreioMemoria as erro:
        resultado["status"] = "freio_memoria"
        resultado["freio"] = str(erro)
    except KeyboardInterrupt as erro:
        interrompida = True
        resultado["status"] = "interrompida"
        resultado["motivo"] = str(erro) or "Ctrl+C"
    except Exception as erro:
        capacidade = isinstance(erro, o.FalhaWorkloadRodada) or (
            isinstance(erro, RuntimeError) and "barreira" in str(erro))
        resultado["status"] = "falha_workload" if capacidade else "falha_infraestrutura"
        if capacidade:
            resultado["motivo_falha_workload"] = {"resumo": f"{type(erro).__name__}: {erro}"}
        resultado["erro"] = f"{type(erro).__name__}: {erro}"
    finally:
        if vigia is not None:
            vigia.parar.set()
            resultado["ram_host_minima_durante_carga_mib"] = vigia.minimo_mib
        try:
            limpeza_ok = o.limpar_rodada(criados, nome_guarda, volume, rotulo, pasta_rodada)
        except Exception as erro:
            resultado["erro_limpeza"] = f"{type(erro).__name__}: {erro}"
        resultado["limpeza_confirmada"] = limpeza_ok
        if fotos:
            comparacao = processos_win.comparar(
                fotos.get("inicio"), fotos.get("fim"),
                pids_coletor=[getattr(getattr(coletor, "processo", None), "pid", None)])
            resultado["cpu_processos"] = processos_win.resumo_curto(comparacao)
            o.salvar_json(pasta_rodada / "cpu_processos.json",
                          {"comparacao": comparacao, "leituras": fotos})
        if coletor_iniciado:
            if carga_iniciada and limpeza_ok and not interrompida:
                try:
                    resultado["baseline_host"]["recuperacao"] = capturar_janela_win(
                        coletor, pasta_rodada, "recuperacao", DURACAO_RECUPERACAO_S)
                except KeyboardInterrupt:
                    interrompida = True
                    resultado["status"] = "interrompida"
            codigo = coletor.parar()
            resultado["codigo_coletor"] = codigo
            resultado["suficiencia_amostral_host"] = avaliar_suficiencia(
                pasta_rodada, "janela_carga_inicio", "janela_carga_fim",
                duracao_s=o.DURACAO) if carga_iniciada else None
        resultado["valida"] = (resultado["status"] == "ok_tecnico" and limpeza_ok
                               and resultado.get("codigo_coletor") == 0)
        # Amostragem do host insuficiente invalida (APROVADO, DECISOES 13.1).
        suficiencia = resultado.get("suficiencia_amostral_host") or {}
        if resultado["valida"] and suficiencia.get("estado") is not True:
            resultado["valida"] = False
            resultado["status"] = "invalida_amostragem_host"
            resultado["motivo_invalidade"] = "amostragem do host insuficiente: " + "; ".join(
                map(str, suficiencia.get("motivos") or ["não avaliada"]))
        o.salvar_json(pasta_rodada / "resultado_rodada.json", resultado)
    if interrompida:
        raise KeyboardInterrupt("parada segura")
    return resultado


# ------------------------------------------------------------ sessão piloto

def validar_destino(destino):
    destino = Path(destino).resolve()
    for nome in PASTAS_PROIBIDAS:
        proibida = (RAIZ / nome).resolve()
        if destino == proibida or proibida in destino.parents:
            raise ValueError(f"Pilotos não podem ser gravados dentro de {nome}/")
    return destino


def conferir_imagem():
    r = o.executar_docker("image", "inspect", "--format", "{{.Id}}", o.IMAGEM,
                          limite=30, verificar=False)
    imagem_id = r.stdout.strip() if r.returncode == 0 else None
    faltando = None
    if imagem_id:
        faltando = o.executar_docker(
            "run", "--rm", "--network", "none", "--entrypoint", "sh", o.IMAGEM, "-c",
            "for b in " + " ".join(o.FERRAMENTAS_IMAGEM)
            + "; do command -v $b >/dev/null || echo FALTA:$b; done",
            limite=120, verificar=False).stdout.split()
    return {"imagem": o.IMAGEM, "imagem_id": imagem_id,
            "igual_ao_linux": imagem_id == IMAGEM_ID_LINUX, "id_linux": IMAGEM_ID_LINUX,
            "ferramentas_faltando": faltando}


def aplicar_cpu_externa(r, pasta):
    """Interferência externa (DECISOES_WINDOWS.md, 13.2): CPU externa > L invalida.

    Só avalia rodadas que chegaram à janela de carga (têm leitura de processos ou
    estavam válidas até aqui). Grava o motivo e regrava resultado_rodada.json.
    """
    if not r.get("valida") and "cpu_processos" not in r:
        return None
    a = processos_win.avaliar_cpu_externa(r.get("cpu_processos"))
    r["interferencia_externa"] = a
    if not a["valida"] and r.get("valida"):
        r["valida"] = False
        r["status"] = ("invalida_interferencia_externa" if a["estado"] == "interferencia_externa"
                       else "nao_validada_cpu_externa")
        r["motivo_invalidade"] = a["motivo"]
    o.salvar_json(Path(pasta) / r["rodada"] / "resultado_rodada.json", r)
    if not a["valida"]:
        print(f"  {a['motivo']}", flush=True)
    return a


def aplicar_espera(r, pasta, inicio_utc, fim_utc, espera):
    """Consulta Kernel-Power 42/107/506/507 e invalida a rodada se houve espera.

    Consulta com erro também deixa a rodada sem validação. Grava espera_windows.json
    e regrava resultado_rodada.json.
    """
    try:
        e = espera(inicio_utc, fim_utc)
    except Exception as erro:
        e = {"estado": "erro_consulta", "valida": False, "eventos": [],
             "motivo": f"{type(erro).__name__}: {erro}"}
    r["espera_windows"] = e
    if not e.get("valida"):
        if r.get("valida"):
            r["status"] = ("invalida_espera_windows" if e.get("estado") == "espera_durante_rodada"
                           else "nao_validada_consulta_espera")
        r["valida"] = False
    pasta_rodada = Path(pasta) / r["rodada"]
    o.salvar_json(pasta_rodada / "espera_windows.json", e)
    o.salvar_json(pasta_rodada / "resultado_rodada.json", r)
    return e


def executar_piloto(args, *, coletar=backend_win.coletar_evidencias,
                    ler_ram_host=ram_host_disponivel_mib, fabrica_coletor=ColetorWin,
                    agora=datetime.now, energia=energia_win.conferir_energia,
                    espera=energia_win.avaliar_espera_rodada,
                    fotografar_processos=processos_win.foto_processos,
                    limpeza=processos_win.checar_notebook_limpo):
    destino = validar_destino(args.destino)
    pasta = destino / f"PILOTO_sysbench_{args.backend}_{agora():%Y%m%d_%H%M%S}"
    pasta.mkdir(parents=True)
    (pasta / "PILOTO_NAO_OFICIAL.txt").write_text(AVISO_PILOTO, encoding="utf-8")
    sessao = {"categoria": "piloto", "benchmark": "sysbench", "backend": args.backend,
              "niveis": args.niveis, "inicio_local": agora().isoformat(timespec="seconds"),
              "python": sys.version, "plataforma": sys.platform, "rodadas": [],
              "parada": None}
    print(AVISO_PILOTO.strip(), flush=True)

    evid = coletar()
    o.salvar_json(pasta / "backend_inicio_evidencias.json", evid)
    conf = backend_win.conferir_backend(args.backend, evid,
                                        aceitar_inconclusivo=args.aceitar_backend_inconclusivo)
    sessao["backend_inicio"] = conf
    sessao["settings_store_sha256"] = backend_win.copiar_settings_store(
        pasta / "settings-store_inicio.json")
    imagem = conferir_imagem()
    sessao["imagem"] = imagem
    sessao["energia_inicio"] = en = energia()
    problemas = list(conf["motivos"]) + list(en["motivos"])
    # Notebook limpo (DECISOES_WINDOWS.md, 12.4): só se o resto passou, para
    # não gastar 60 s numa sessão que já seria recusada.
    if not problemas:
        sessao["notebook_limpo"] = limpo = limpeza(fotografar_processos)
        processos_win.imprimir_limpeza(limpo)
        problemas += list(limpo["motivos"])
    if not imagem["imagem_id"]:
        problemas.append(f"imagem {o.IMAGEM} ausente neste backend (W15)")
    elif imagem["ferramentas_faltando"]:
        problemas.append("imagem sem: " + ", ".join(imagem["ferramentas_faltando"]))
    elif not imagem["igual_ao_linux"] and not args.aceitar_imagem_diferente:
        problemas.append(f"ID da imagem {imagem['imagem_id']} ≠ ID do Linux (W15)")
    if problemas:
        sessao["parada"] = {"motivo": "pré-condição", "detalhes": problemas}
        _fechar(pasta, sessao, coletar, args, codigo=codigos_saida_win.PRE_CONDICAO)
        for p in problemas:
            print(f"  FALHA: {p}", flush=True)
        return 2

    parada = ParadaSegura()
    parada.instalar()
    manter_acordado(True)
    codigo = 0
    try:
        for ordem, n in enumerate(args.niveis, start=1):
            ram = ler_ram_host()
            if ram < args.ram_host_minima_mib:
                sessao["parada"] = {"motivo": "freio_ram_host_antes", "n": n, "ram_mib": ram}
                print(f"  FREIO: Windows com {ram:.0f} MiB disponíveis antes de N={n}.", flush=True)
                break
            print(f"Rodada piloto {ordem}/{len(args.niveis)}: N={n}", flush=True)
            inicio_utc = datetime.now(timezone.utc)
            r = rodada_piloto(n, ordem, pasta, ler_ram_host=ler_ram_host,
                              ram_host_parada_mib=args.ram_host_parada_mib,
                              ram_vm_minima_pct=args.ram_vm_minima_pct,
                              fabrica_coletor=fabrica_coletor,
                              fotografar_processos=fotografar_processos)
            e = aplicar_espera(r, pasta, inicio_utc, datetime.now(timezone.utc), espera)
            aplicar_cpu_externa(r, pasta)
            sessao["rodadas"].append({k: r.get(k) for k in (
                "rodada", "containers", "status", "valida", "freio", "erro",
                "motivo_falha_workload", "motivo_invalidade", "interferencia_externa",
                "eps_agregado_medio_diagnostico", "diferenca_primeiro_ultimo_inicio_ms",
                "memoria_vm_antes_soltura", "ram_host_minima_durante_carga_mib",
                "limpeza_confirmada", "cpu_processos")})
            sessao["rodadas"][-1]["espera_windows"] = {
                k: e.get(k) for k in ("estado", "valida", "motivo", "eventos",
                                      "intervalos_na_rodada")}
            if e.get("estado") != "sem_espera":
                print(f"  ESPERA DO WINDOWS: {e.get('motivo')}", flush=True)
            print(f"  N={n}: {r['status']} | eps agregado (diagnóstico) = "
                  f"{r.get('eps_agregado_medio_diagnostico')}", flush=True)
            if not r["valida"]:
                sessao["parada"] = {"motivo": f"rodada N={n} {r['status']}", "n": n}
                print(f"  Escalada interrompida em N={n} ({r['status']}).", flush=True)
                break
    except KeyboardInterrupt:
        sessao["parada"] = {"motivo": "parada segura (Ctrl+C/CTRL_BREAK)"}
        codigo = 130
        print("  Parada segura: rodada limpa, nenhum N seguinte será iniciado.", flush=True)
    finally:
        manter_acordado(False)
        codigo = _fechar(pasta, sessao, coletar, args, interrompido=codigo == 130)
        parada.restaurar()
    print(f"Pasta do piloto: {pasta}", flush=True)
    print(f"Código de saída {codigo}: {codigos_saida_win.SIGNIFICADO[codigo]}", flush=True)
    return codigo


def _fechar(pasta, sessao, coletar, args, interrompido=False, codigo=None):
    evid = coletar()
    o.salvar_json(pasta / "backend_fim_evidencias.json", evid)
    fim = backend_win.conferir_backend(args.backend, evid,
                                       aceitar_inconclusivo=args.aceitar_backend_inconclusivo)
    sessao["backend_fim"] = fim
    inicio = sessao.get("backend_inicio") or {}
    sessao["mesmo_backend_e_versao"] = (
        inicio.get("backend_inferido") == fim["backend_inferido"]
        and inicio.get("docker_desktop_versao") == fim["docker_desktop_versao"])
    sessao["fim_local"] = datetime.now().isoformat(timespec="seconds")
    codigo = codigos_saida_win.registrar(sessao, codigo if codigo is not None else
                                         codigos_saida_win.codigo_saida(
                                             sessao, interrompido=interrompido))
    o.salvar_json(pasta / "sessao_piloto.json", sessao)
    o.gerar_sha256sums(pasta)
    return codigo


def _niveis(texto):
    niveis = [int(x) for x in texto.split(",") if x.strip()]
    if not niveis or len(set(niveis)) != len(niveis) or any(
            n not in o.NIVEIS_ACEITOS for n in niveis):
        raise argparse.ArgumentTypeError(f"níveis devem ser únicos e em {o.NIVEIS_ACEITOS}")
    return sorted(niveis)


def analisar_argumentos(argv=None):
    p = argparse.ArgumentParser(description="Piloto de capacidade Sysbench no Windows (não oficial).")
    p.add_argument("--backend", required=True, choices=backend_win.BACKENDS_WIN)
    p.add_argument("--niveis", type=_niveis, default=list(NIVEIS_PADRAO),
                   help="ex.: 1,4,16,64 (executados em ordem crescente)")
    p.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    p.add_argument("--ram-host-minima-mib", type=float, default=RAM_HOST_MINIMA_MIB)
    p.add_argument("--ram-host-parada-mib", type=float, default=RAM_HOST_PARADA_MIB)
    p.add_argument("--ram-vm-minima-pct", type=float, default=RAM_VM_MINIMA_PCT)
    p.add_argument("--aceitar-backend-inconclusivo", action="store_true",
                   help="só pilotos: segue se a regra de evidências não decidir (fica registrado)")
    p.add_argument("--aceitar-imagem-diferente", action="store_true",
                   help="só pilotos: segue com imagem de ID diferente do Linux (fica registrado)")
    return p.parse_args(argv)


def principal(argv=None):
    args = analisar_argumentos(argv)
    if sys.platform == "win32" and not sys.flags.utf8_mode:
        print("Defina PYTHONUTF8=1 (ou use python -X utf8) antes de rodar.", file=sys.stderr)
        return 2
    return executar_piloto(args)


if __name__ == "__main__":
    raise SystemExit(principal())
