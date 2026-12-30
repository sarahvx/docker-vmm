"""Métodos de ocupação de CPU do host a partir de tempos por CPU lógica.

Funções puras (sem psutil, sem Windows), usadas pelo diagnóstico
(diagnostico_cpu_win.py) e pelos testes. Unidades: segundos de CPU.

Contexto: nos pilotos de 30/12/2026 o tempo `idle` por CPU lógica, lido pelo
psutil (NtQuerySystemInformation, SystemProcessorPerformanceInformation),
recuou de 0,016 a 3,375 s entre leituras de 1 s (N=1: 35 de 72 e 27 de 72
amostras). No psutil, `system = KernelTime - IdleTime` (KernelTime inclui o
ocioso), então um recuo só do Idle também INFLA `system`.

Métodos:
- "atual" (coletor 967905c, só pilotos): corta deltas negativos em zero e usa
  ocupado / (user + system + idle) por CPU; somado sobre as CPUs.
- "proposto" [PROPOSTA]: delta(user + system) / (delta do relógio monotônico
  x CPUs lógicas). O denominador não depende do `idle`.
- "bruto": como "atual", sem corte (pode dar < 0 ou > 100 %).
"""
import random

CAMPOS = ("user", "system", "idle")


def deltas_cpu(antes, depois):
    return [{c: d[c] - a[c] for c in CAMPOS} for a, d in zip(antes, depois)]


def ocupacao_atual(deltas):
    """CPUs lógicas equivalentes pelo método do coletor 967905c (corte em zero)."""
    ocupado = total = 0.0
    for d in deltas:
        u, s, i = (max(0.0, d[c]) for c in CAMPOS)
        if u + s + i > 0:
            ocupado += u + s
            total += u + s + i
    return None if total <= 0 else ocupado / total * len(deltas)


def ocupacao_bruta(deltas):
    ocupado = sum(d["user"] + d["system"] for d in deltas)
    total = sum(d["user"] + d["system"] + d["idle"] for d in deltas)
    return None if total <= 0 else ocupado / total * len(deltas)


def ocupacao_proposta(deltas, dt_s):
    """delta(user+system) / dt, em CPUs lógicas; dt do relógio monotônico."""
    if dt_s <= 0:
        return None
    return sum(d["user"] + d["system"] for d in deltas) / dt_s


def recuos(deltas):
    """Por campo: quantas CPUs recuaram e o maior recuo (s)."""
    saida = {}
    for c in CAMPOS:
        negativos = [-d[c] for d in deltas if d[c] < 0]
        saida[c] = {"cpus": len(negativos), "maior_s": max(negativos, default=0.0)}
    return saida


# ---------------------------------------------------------------- simulação

def simular_series(ocupacao_real, rng, *, n_intervalos=600, dt=1.0, recuo_max=3.4,
                   p_recuo=0.05, cenario="so_idle", modelo="oscilacao"):
    """Contadores acumulados de cada CPU, com o erro do Windows, e os deltas.

    Erro no Idle informado: em cada leitura, com probabilidade p_recuo, ele fica
    D abaixo do verdadeiro, com D escolhido para o delta da leitura recuar
    0,016..recuo_max s.
    modelo "oscilacao": o erro vale só naquela leitura (o contador volta ao
      valor certo na seguinte, com um salto para cima);
    modelo "deriva": o erro fica (o contador perde D de vez).
    cenario "so_idle": só o Idle tem o erro; psutil system = Kernel - Idle infla.
    cenario "idle_e_kernel": o Kernel (que inclui o ocioso) tem o mesmo erro.
    Devolve a lista de intervalos, cada um com os deltas no formato do psutil.
    """
    n = len(ocupacao_real)
    erro_ant = [0.0] * n
    deriva = [0.0] * n
    intervalos = []
    for _ in range(n_intervalos):
        deltas = []
        for c, b in enumerate(ocupacao_real):
            idle_dt = (1 - b) * dt
            erro = deriva[c]
            if rng.random() < p_recuo:
                d = idle_dt + rng.uniform(0.016, recuo_max)
                if modelo == "deriva":
                    deriva[c] += d
                    erro = deriva[c]
                else:
                    erro = deriva[c] + d
            de = erro - erro_ant[c]
            erro_ant[c] = erro
            didle = idle_dt - de
            dkernel = b * dt * 0.4 + idle_dt - (de if cenario == "idle_e_kernel" else 0.0)
            deltas.append({"user": b * dt * 0.6, "system": dkernel - didle, "idle": didle})
        intervalos.append(deltas)
    return intervalos


def quantificar_vies(ocupacao_real, *, semente=30122026, dt=1.0, **kw):
    """Viés (CPUs lógicas) da média por amostra de cada método contra o real."""
    rng = random.Random(semente)
    intervalos = simular_series(ocupacao_real, rng, dt=dt, **kw)
    real = sum(ocupacao_real)
    saida = {"real_cpus": round(real, 3),
             "amostras_com_recuo_pct": round(100 * sum(
                 any(d["idle"] < 0 for d in ds) for ds in intervalos) / len(intervalos), 1)}
    for nome, f in (("atual", ocupacao_atual), ("bruto", ocupacao_bruta),
                    ("proposto", lambda d: ocupacao_proposta(d, dt))):
        valores = [v for v in (f(d) for d in intervalos) if v is not None]
        media = sum(valores) / len(valores)
        saida[nome] = {"medio_cpus": round(media, 3), "vies_cpus": round(media - real, 3)}
    return saida


CASOS_VIES = {
    "repouso (12 x 3 %)": [0.03] * 12,
    "N=1 (4 a 100 %, 8 a 3 %)": [1.0] * 4 + [0.03] * 8,
    "carga (4 a 100 %, 8 a 30 %)": [1.0] * 4 + [0.3] * 8,
}


def tabela_vies(p_recuo=0.05):
    """Casos da DECISOES_WINDOWS.md: 12 CPUs lógicas, recuos de 0,016 a 3,4 s.

    p_recuo = 0,05 por CPU e leitura dá ~45 % das amostras com algum recuo,
    perto de 35/72 = 49 % observado em N=1.
    """
    return {nome: {f"{modelo}/{cen}": quantificar_vies(oc, cenario=cen, modelo=modelo,
                                                      p_recuo=p_recuo)
                   for modelo in ("oscilacao", "deriva")
                   for cen in ("so_idle", "idle_e_kernel")}
            for nome, oc in CASOS_VIES.items()}
