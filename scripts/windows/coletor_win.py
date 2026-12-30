"""Coletor do host Windows em processo separado (kit de pilotos).

Mesma ideia de scripts/host_monitor.py (que não é alterado): uma amostra por
segundo em prazos do relógio monotônico, prazos perdidos contados sem rajadas,
amostra final após o pedido de parada e estado_coletor.json ao terminar.

Diferenças em relação ao Linux:
- Os contadores vêm do psutil (decisão W9): tempos por CPU lógica
  (user, system, idle, interrupt, dpc), RAM disponível e uso do pagefile.
- CPU ocupada = user + system; total = user + system + idle. interrupt e dpc
  são gravados à parte, sem somar [HIPÓTESE: já estão dentro do tempo de
  kernel; conferir no checkpoint do coletor].
- As colunas pswpin/pswpout existem (os resumos do baseline.py exigem o
  cabeçalho), mas ficam VAZIAS: o Windows não tem equivalente direto e a
  decisão W4 proíbe preenchê-las com zero.
- Contadores por CPU lógica que voltam ou não avançam (30/12/2026): no Windows
  os tempos por CPU podem diminuir entre duas leituras (o próprio psutil
  documenta isso e corta deltas negativos em zero; issues 392, 645 e 1210) e
  uma CPU ociosa pode ficar um intervalo inteiro sem atualizar os contadores
  [HIPÓTESE]. A regra herdada do Linux marcava a amostra inteira como inválida,
  o que reprova a suficiência amostral e, no kit Redis, invalida a rodada.
  Agora [PROPOSTA, só nos kits Windows]: delta negativo vira zero (como o
  psutil), a CPU sem avanço fica com porcentagem vazia, e os dois casos são
  registrados nas colunas cpus_delta_negativo, cpus_sem_avanco e
  maior_regressao_cpu_s. A amostra só é inválida se o conjunto das CPUs não
  avançar (soma dos deltas ≤ 0).
  VALE SÓ PARA PILOTOS, NÃO PARA A CAMPANHA: nos dados reais o idle recuou de
  0,016 a 3,375 s (não milissegundos); zerar o delta reduz o denominador e pode
  inflar o uso de CPU (ou reduzir, se o contador volta na leitura seguinte).
  Viés quantificado em scripts/windows/ocupacao_cpu_win.py; diagnóstico no
  CP2b (scripts/windows/diagnostico_cpu_win.py). DECISOES_WINDOWS.md, seção 8.
- O pai fala com o filho por stdin, mas sem select (no Windows o select só
  aceita sockets): uma thread lê o pipe e acorda o laço por um Event.
- No Windows o filho nasce num grupo de processos novo
  (CREATE_NEW_PROCESS_GROUP), para que o Ctrl+C do console não o derrube: quem
  o encerra é o pai, pelo pipe.

Executar o filho: python -B -m scripts.windows.coletor_win <pasta> <rodada> <intervalo> <leitor>
"""
import csv
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from scripts.baseline import _amostras_janela, _media_desvio, avaliar_suficiencia
from scripts.host_monitor import (
    CAMPOS_EVENTO,
    FATOR_ALERTA_INTERVALO,
    INTERVALO_S,
    diagnosticar_amostra,
    registrar_evento,
)

RAIZ = Path(__file__).resolve().parents[2]
CAMPOS_TEMPO = ("user", "system", "idle", "interrupt", "dpc")
LEITORES = ("psutil", "simulado")
LIMITE_PRONTO_S = 10


# ---------------------------------------------------------------- leitores

def leitor_psutil():
    """Uma leitura do sistema. psutil é importado só aqui (os testes não o exigem)."""
    import psutil

    cpus = psutil.cpu_times(percpu=True)
    memoria = psutil.virtual_memory()
    pagefile = psutil.swap_memory()
    return {
        "cpus": [{campo: float(getattr(t, campo, 0.0)) for campo in CAMPOS_TEMPO} for t in cpus],
        "ram_total_bytes": int(memoria.total),
        "ram_disponivel_bytes": int(memoria.available),
        "pagefile_total_bytes": int(pagefile.total),
        "pagefile_usado_bytes": int(pagefile.used),
    }


class LeitorSimulado:
    """Contadores determinísticos para testes: CPU k com (5 + k) % de ocupação."""

    def __init__(self, cpus=12, ram_total_kib=11 * 1024 * 1024):
        self.cpus = cpus
        self.ram_total = ram_total_kib * 1024
        self.passo = 0

    def __call__(self):
        self.passo += 1
        t = float(self.passo)
        return {
            "cpus": [{"user": t * (5 + k) / 200, "system": t * (5 + k) / 200,
                      "idle": t * (95 - k) / 100, "interrupt": 0.0, "dpc": 0.0}
                     for k in range(self.cpus)],
            "ram_total_bytes": self.ram_total,
            "ram_disponivel_bytes": self.ram_total // 2 - self.passo * 4096,
            "pagefile_total_bytes": 2 * 1024 ** 3,
            "pagefile_usado_bytes": 100 * 1024 ** 2,
        }


def criar_leitor(nome):
    if nome == "psutil":
        return leitor_psutil
    if nome == "simulado":
        return LeitorSimulado()
    raise ValueError(f"leitor desconhecido: {nome}")


# ---------------------------------------------------------------- métricas

def calcular_metricas_win(antes, depois):
    """Converte duas leituras em porcentagens e memória (KiB), como no Linux."""
    cpus = depois["cpus"]
    dados = {
        "cpus_logicas_online": len(cpus),
        "ram_total_kib": depois["ram_total_bytes"] // 1024,
        "ram_disponivel_kib": depois["ram_disponivel_bytes"] // 1024,
        "ram_usada_kib": (depois["ram_total_bytes"] - depois["ram_disponivel_bytes"]) // 1024,
        "swap_total_kib": depois["pagefile_total_bytes"] // 1024,
        "swap_livre_kib": (depois["pagefile_total_bytes"] - depois["pagefile_usado_bytes"]) // 1024,
        "swap_usada_kib": depois["pagefile_usado_bytes"] // 1024,
    }
    anomalias, negativas, sem_avanco = [], [], []
    maior_regressao = 0.0
    ocupado_total = soma_total = 0.0
    for indice, atual in enumerate(cpus):
        porcentagem = None
        if antes is not None:
            anterior = antes["cpus"][indice]
            deltas = {}
            for campo in ("user", "system", "idle"):
                delta = atual[campo] - anterior[campo]
                if delta < 0:
                    maior_regressao = max(maior_regressao, -delta)
                    delta = 0.0     # como psutil._cpu_times_deltas
                deltas[campo] = delta
            if any(atual[c] - anterior[c] < 0 for c in ("user", "system", "idle")):
                negativas.append(f"cpu{indice}")
            total = sum(deltas.values())
            if total <= 0:
                sem_avanco.append(f"cpu{indice}")
            else:
                ocupado = deltas["user"] + deltas["system"]
                porcentagem = 100 * ocupado / total
                ocupado_total += ocupado
                soma_total += total
        dados[f"cpu{indice}_pct"] = porcentagem
    total_pct = 100 * ocupado_total / soma_total if antes is not None and soma_total > 0 else None
    if antes is not None and total_pct is None:
        anomalias.append("cpu")
    dados["cpu_total_pct"] = total_pct
    dados["cpu_logicas_equivalentes"] = None if total_pct is None else total_pct * len(cpus) / 100
    dados["cpus_delta_negativo"] = ",".join(negativas)
    dados["cpus_sem_avanco"] = ",".join(sem_avanco)
    dados["maior_regressao_cpu_s"] = round(maior_regressao, 6)
    # W4: sem equivalente no Windows; vazio, nunca zero.
    dados["pswpin_delta_paginas"] = ""
    dados["pswpout_delta_paginas"] = ""
    dados["deltas_invalidos"] = ",".join(anomalias)
    return dados


# ---------------------------------------------------------------- resumo de janela

def resumir_janela_win(pasta, evento_inicio, evento_fim):
    """Como baseline.resumir_janela, sem pswpin/pswpout (vazios no Windows, W4).

    A swap do Windows é o uso do pagefile (swap_usada_kib); a variação na janela
    é a métrica de swap do W4.
    """
    try:
        limites, amostras = _amostras_janela(pasta, evento_inicio, evento_fim)
        if limites is None:
            return None
        campos_cpu = sorted(
            (c for c in (amostras[0] if amostras else {})
             if c == "cpu_total_pct" or (c.startswith("cpu") and c.endswith("_pct"))),
            key=lambda c: (c != "cpu_total_pct", c))
        ram = [int(a["ram_disponivel_kib"]) for a in amostras]
        pagefile = [int(a["swap_usada_kib"]) for a in amostras]
        intervalos = [(int(b["monotonic_ns"]) - int(a["monotonic_ns"])) / 1e9
                      for a, b in zip(amostras, amostras[1:])]
        return {
            "amostras_periodicas": len(amostras),
            "cpu_pct": {c: _media_desvio([float(a[c]) for a in amostras if a[c] != ""])
                        for c in campos_cpu},
            "ram_disponivel_kib": {"media": sum(ram) / len(ram) if ram else None,
                                   "minimo": min(ram, default=None),
                                   "maximo": max(ram, default=None)},
            "pagefile_usado_kib": {"inicio": pagefile[0] if pagefile else None,
                                   "fim": pagefile[-1] if pagefile else None,
                                   "maximo": max(pagefile, default=None),
                                   "variacao": pagefile[-1] - pagefile[0] if pagefile else None},
            "prazos_periodicos_pulados": sum(int(a["prazos_periodicos_pulados"]) for a in amostras),
            "amostras_com_valores_invalidos": sum(
                a["amostra_com_valores_invalidos"].lower() not in ("false", "0") for a in amostras),
            "intervalo_maximo_s": max(intervalos, default=None),
            "inicio_monotonic_ns": limites[0],
            "fim_monotonic_ns": limites[1],
        }
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as erro:
        return {"estado": "nao_avaliavel", "motivos": [str(erro)]}


def capturar_janela_win(coletor, pasta, nome, duracao_s):
    """Como baseline.capturar_janela, com o resumo do Windows."""
    coletor.registrar(f"{nome}_inicio")
    time.sleep(duracao_s)
    coletor.registrar(f"{nome}_fim")
    return {"duracao_nominal_s": duracao_s,
            "resumo": resumir_janela_win(pasta, f"{nome}_inicio", f"{nome}_fim"),
            "suficiencia": avaliar_suficiencia(pasta, f"{nome}_inicio", f"{nome}_fim",
                                               duracao_s=duracao_s)}


# ---------------------------------------------------------------- laço do filho

def coletar(pasta, rodada, intervalo, leitor, acordar, estado, pronto=None):
    """Amostra em prazos monotônicos até `estado["fim"]` ou perda do responsável.

    `acordar` (threading.Event) é sinalizado por quem lê o stdin; `estado` diz
    se foi pedido de fim ("fim") ou EOF sem pedido ("perdido").
    """
    pasta = Path(pasta)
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
    anterior = mono_anterior = None
    prazos_pulados = 0
    fim = False
    registrar_evento(pasta, rodada, "inicio_coleta")
    try:
        with (pasta / "host.csv").open("x", newline="", encoding="utf-8") as arquivo:
            prazo = time.monotonic()
            escritor = None
            while True:
                mono = time.monotonic_ns()
                epoch = time.time_ns()
                atual = leitor()
                leitura_ns = time.monotonic_ns() - mono
                if anterior is not None and len(atual["cpus"]) != len(anterior["cpus"]):
                    raise ValueError("Conjunto de CPUs lógicas mudou durante a rodada")
                delta = None if mono_anterior is None else (mono - mono_anterior) / 1e9
                tipo = "final" if fim else "inicial" if anterior is None else "periodica"
                linha = {"rodada": rodada, "epoch_ns": epoch, "monotonic_ns": mono,
                         "intervalo_s": delta, "leitura_ns": leitura_ns,
                         "cpu_coletor_ns": time.process_time_ns() - cpu_inicio,
                         "tipo_amostra": tipo, "prazos_periodicos_pulados": prazos_pulados}
                linha.update(calcular_metricas_win(anterior, atual))
                diagnostico = diagnosticar_amostra(linha, intervalo)
                linha.update(diagnostico)
                linha["contadores_cpu_s"] = json.dumps(atual["cpus"], separators=(",", ":"))
                inicio_escrita = time.monotonic_ns()
                if escritor is None:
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
                if amostras == 1 and pronto is not None:
                    pronto()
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
                if acordar.wait(max(0.0, prazo - agora)):
                    if estado.get("motivo") != "fim":
                        codigo = 1
                        motivo = ("responsavel_encerrado" if estado.get("motivo") == "perdido"
                                  else str(estado.get("motivo", "desconhecido")))
                        break
                    fim = True  # Inclui uma última leitura após o pedido de parada.
    except (OSError, ValueError, KeyError, ImportError) as erro:
        codigo, motivo = 1, f"{type(erro).__name__}: {erro}"
    finally:
        resumo = {"codigo": codigo, "motivo": motivo, "amostras": amostras,
                  "cpu_coletor_ns": time.process_time_ns() - cpu_inicio,
                  "escrita_csv_ns": escrita_ns, "qualidade_dados": qualidade,
                  "plataforma": sys.platform}
        (pasta / "estado_coletor.json").write_text(json.dumps(resumo, indent=2) + "\n",
                                                  encoding="utf-8")
        registrar_evento(pasta, rodada, "fim_coleta", detalhe=motivo)
    return codigo


def _ler_stdin(canal, acordar, estado):
    dado = canal.read(1)
    estado["motivo"] = "fim" if dado == b"1" else "perdido"
    acordar.set()


def principal_filho(argv):
    pasta, rodada, intervalo, nome_leitor = argv
    acordar = threading.Event()
    estado = {}

    def interromper(numero, _):
        estado["motivo"] = f"sinal {numero}"
        acordar.set()

    for nome in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, nome):
            try:
                signal.signal(getattr(signal, nome), interromper)
            except (OSError, ValueError):
                pass
    threading.Thread(target=_ler_stdin, args=(sys.stdin.buffer, acordar, estado),
                     daemon=True).start()
    return coletar(Path(pasta), rodada, float(intervalo), criar_leitor(nome_leitor),
                   acordar, estado, pronto=lambda: print("pronto", flush=True))


# ---------------------------------------------------------------- lado do pai

class ColetorWin:
    """Mesma interface do host_monitor.ColetorHost: iniciar, registrar, parar."""

    leitor = "psutil"

    def __init__(self, pasta, rodada, *, intervalo=INTERVALO_S):
        self.pasta = Path(pasta).resolve()
        self.rodada = rodada
        self.intervalo = intervalo
        self.processo = None

    def iniciar(self):
        with (self.pasta / "eventos_host.csv").open("x", newline="", encoding="utf-8") as arquivo:
            csv.writer(arquivo).writerow(CAMPOS_EVENTO)
        extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                 if sys.platform == "win32" else {"start_new_session": True})
        self.processo = subprocess.Popen(
            [sys.executable, "-B", "-m", "scripts.windows.coletor_win", str(self.pasta),
             self.rodada, str(self.intervalo), self.leitor],
            cwd=RAIZ, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env={**os.environ, "PYTHONUTF8": "1"}, **extra,
        )
        recebido = {}
        leitor = threading.Thread(
            target=lambda: recebido.setdefault("linha", self.processo.stdout.readline()),
            daemon=True)
        leitor.start()
        leitor.join(LIMITE_PRONTO_S)
        if recebido.get("linha", b"").strip() != b"pronto":
            self._encerrar_a_forca()
            leitor.join(5)
            self.processo.stdout.close()
            raise RuntimeError("Coletor do host indisponível. Consulte estado_coletor.json.")
        self.processo.stdout.close()

    def registrar(self, evento, worker="", detalhe="", timestamp=None):
        registrar_evento(self.pasta, self.rodada, evento, worker, detalhe, timestamp)

    def _encerrar_a_forca(self):
        processo = self.processo
        if processo.poll() is None:
            processo.kill()
        try:
            processo.wait(timeout=5)
        finally:
            if processo.stdin and not processo.stdin.closed:
                processo.stdin.close()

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
                    except (BrokenPipeError, OSError):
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


class ColetorWinSimulado(ColetorWin):
    """Para testes: o filho usa LeitorSimulado em vez do psutil."""

    leitor = "simulado"


if __name__ == "__main__":
    raise SystemExit(principal_filho(sys.argv[1:]))
