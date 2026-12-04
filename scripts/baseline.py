"""Coleta e avaliação de referências do hospedeiro para sessões e rodadas."""

import csv
import hashlib
import math
import statistics
import subprocess
import time
from pathlib import Path

DURACAO_BASELINE_SESSAO_S = 60
DURACAO_BASELINE_RODADA_S = 20
DURACAO_RECUPERACAO_S = 30
TOLERANCIA_CADENCIA_S = 1.05
COLUNAS_AMOSTRA = {
    "tipo_amostra", "monotonic_ns", "cpu_total_pct", "ram_disponivel_kib",
    "swap_usada_kib", "pswpin_delta_paginas", "pswpout_delta_paginas",
    "prazos_periodicos_pulados", "amostra_com_valores_invalidos", "deltas_invalidos",
}


def pasta_categoria(raiz, categoria, workload):
    if categoria not in ("piloto", "oficial"):
        raise ValueError(f"Categoria inválida: {categoria}")
    if workload not in ("testes_basicos", "prototipo_redis"):
        raise ValueError(f"Workload inválido: {workload}")
    return Path(raiz) / "dados" / categoria / workload


def validar_metadados_sessao(
    categoria, sessao_id=None, sequencia=None, posicao_sessao=None, origem_sorteio=None
):
    if categoria not in ("piloto", "oficial"):
        raise ValueError(f"Categoria inválida: {categoria}")
    if (sequencia is None) != (posicao_sessao is None):
        raise ValueError("Sequência e posição da sessão devem ser informadas juntas.")
    if sequencia is not None:
        if not sequencia or any(simbolo not in "AB" for simbolo in sequencia):
            raise ValueError("Sequência deve conter somente A e B.")
        if not 1 <= posicao_sessao <= len(sequencia):
            raise ValueError("Posição da sessão fora do tamanho da sequência.")
    if categoria == "oficial" and not all(
        valor is not None and str(valor).strip()
        for valor in (sessao_id, sequencia, posicao_sessao, origem_sorteio)
    ):
        raise ValueError(
            "Modo oficial exige --sessao-id, --sequencia, --posicao-sessao e --origem-sorteio."
        )
    return {
        "sessao_id": sessao_id,
        "sequencia": sequencia,
        "posicao_sessao": posicao_sessao,
        "origem_sorteio": origem_sorteio,
    }


def identidade_codigo(raiz, arquivos):
    raiz = Path(raiz)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=raiz, capture_output=True,
        text=True, timeout=10,
    )
    if head.returncode:
        raise RuntimeError(f"Não foi possível registrar HEAD: {head.stderr.strip()}")
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=raiz, capture_output=True, text=True, timeout=10,
    )
    if status.returncode:
        raise RuntimeError(f"Não foi possível registrar o estado Git: {status.stderr.strip()}")
    hashes = {}
    for arquivo in arquivos:
        caminho = raiz / arquivo
        hashes[arquivo] = hashlib.sha256(caminho.read_bytes()).hexdigest()
    return {
        "commit": head.stdout.strip(),
        "worktree_limpo": not status.stdout.strip(),
        "worktree_status_porcelain": status.stdout.splitlines(),
        "arquivos_sha256": hashes,
    }


def capturar_processos():
    def listar(ordenacao):
        resultado = subprocess.run(
            ["ps", "-eo", "pid=,comm=,%cpu=,rss=", f"--sort=-{ordenacao}"],
            capture_output=True, text=True, timeout=10,
        )
        if resultado.returncode:
            raise RuntimeError(f"Falha ao consultar processos: {resultado.stderr.strip()}")
        processos = []
        for linha in resultado.stdout.splitlines():
            campos = linha.split(None, 3)
            if len(campos) != 4:
                raise ValueError(f"Linha inesperada na saída de ps: {linha!r}")
            processos.append({
                "pid": int(campos[0]),
                "comando": campos[1],
                "cpu_pct": float(campos[2]),
                "rss_kib": int(campos[3]),
            })
        return processos[:15]

    return {
        "top15_cpu": listar("%cpu"),
        "top15_ram": listar("rss"),
    }


def _ler_eventos(caminho):
    with Path(caminho).open(newline="", encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


def _limites_evento(eventos, inicio, fim):
    encontrados_inicio = [e for e in eventos if e["evento"] == inicio]
    encontrados_fim = [e for e in eventos if e["evento"] == fim]
    if len(encontrados_inicio) != 1 or len(encontrados_fim) != 1:
        return None
    inicio_ns = int(encontrados_inicio[0]["monotonic_ns"])
    fim_ns = int(encontrados_fim[0]["monotonic_ns"])
    if fim_ns <= inicio_ns:
        return None
    return inicio_ns, fim_ns


def _amostras_janela(pasta, evento_inicio, evento_fim):
    pasta = Path(pasta)
    eventos = _ler_eventos(pasta / "eventos_host.csv")
    limites = _limites_evento(eventos, evento_inicio, evento_fim)
    if limites is None:
        return None, None
    inicio_ns, fim_ns = limites
    with (pasta / "host.csv").open(newline="", encoding="utf-8") as arquivo:
        leitor = csv.DictReader(arquivo)
        if not COLUNAS_AMOSTRA.issubset(leitor.fieldnames or ()):
            raise ValueError("CSV do host não contém os campos de suficiência exigidos")
        amostras = [
            linha for linha in leitor
            if linha["tipo_amostra"] == "periodica"
            and inicio_ns <= int(linha["monotonic_ns"]) <= fim_ns
        ]
    return (inicio_ns, fim_ns), amostras


def _media_desvio(valores):
    if not valores:
        return {"media": None, "desvio_padrao": None}
    return {
        "media": statistics.fmean(valores),
        "desvio_padrao": statistics.stdev(valores) if len(valores) > 1 else 0.0,
    }


def resumir_janela(pasta, evento_inicio, evento_fim):
    limites, amostras = _amostras_janela(pasta, evento_inicio, evento_fim)
    if limites is None:
        return None
    campos_cpu = sorted(
        (campo for campo in amostras[0] if campo == "cpu_total_pct"
         or (campo.startswith("cpu") and campo.endswith("_pct") and campo != "cpu_logicas_equivalentes")),
        key=lambda campo: (campo != "cpu_total_pct", campo),
    ) if amostras else []
    cpu = {
        campo: _media_desvio([float(a[campo]) for a in amostras if a[campo] != ""])
        for campo in campos_cpu
    }
    ram = [int(a["ram_disponivel_kib"]) for a in amostras]
    swap_usada = [int(a["swap_usada_kib"]) for a in amostras]
    intervalos = [
        (int(atual["monotonic_ns"]) - int(anterior["monotonic_ns"])) / 1e9
        for anterior, atual in zip(amostras, amostras[1:])
    ]
    return {
        "amostras_periodicas": len(amostras),
        "cpu_pct": cpu,
        "ram_disponivel_kib": {
            "media": statistics.fmean(ram) if ram else None,
            "minimo": min(ram) if ram else None,
            "maximo": max(ram) if ram else None,
        },
        "swap_usada_kib": {
            "media": statistics.fmean(swap_usada) if swap_usada else None,
            "inicio": swap_usada[0] if swap_usada else None,
            "fim": swap_usada[-1] if swap_usada else None,
            "maximo": max(swap_usada) if swap_usada else None,
        },
        "pswpin_delta_paginas": sum(int(a["pswpin_delta_paginas"]) for a in amostras),
        "pswpout_delta_paginas": sum(int(a["pswpout_delta_paginas"]) for a in amostras),
        "prazos_periodicos_pulados": sum(
            int(a["prazos_periodicos_pulados"]) for a in amostras
        ),
        "amostras_com_valores_invalidos": sum(
            a["amostra_com_valores_invalidos"].lower() not in ("false", "0")
            for a in amostras
        ),
        "amostras_com_deltas_invalidos": sum(
            bool(a["deltas_invalidos"]) for a in amostras
        ),
        "intervalo_maximo_s": max(intervalos) if intervalos else None,
        "inicio_monotonic_ns": limites[0],
        "fim_monotonic_ns": limites[1],
    }


def avaliar_suficiencia(pasta, evento_inicio, evento_fim, duracao_s=60):
    amostras_minimas = max(1, math.ceil(duracao_s) - 2)
    try:
        limites, amostras = _amostras_janela(pasta, evento_inicio, evento_fim)
    except (OSError, ValueError, KeyError, csv.Error) as erro:
        return {"estado": "nao_avaliavel", "motivos": [str(erro)], "amostras": 0}
    if limites is None:
        return {
            "estado": "nao_avaliavel",
            "motivos": ["marcadores ausentes, duplicados ou fora de ordem"],
            "amostras": 0,
        }

    inicio_ns, fim_ns = limites
    motivos = []
    if len(amostras) < amostras_minimas:
        motivos.append(f"menos de {amostras_minimas} amostras periódicas")
    if not amostras:
        motivos.extend(["sem primeira amostra", "sem última amostra"])
    else:
        try:
            distancia_inicio = (int(amostras[0]["monotonic_ns"]) - inicio_ns) / 1e9
            distancia_fim = (fim_ns - int(amostras[-1]["monotonic_ns"])) / 1e9
            if not 0 <= distancia_inicio <= TOLERANCIA_CADENCIA_S:
                motivos.append("primeira amostra fora da tolerância do início")
            if not 0 <= distancia_fim <= TOLERANCIA_CADENCIA_S:
                motivos.append("última amostra fora da tolerância do fim")
            intervalos = [
                (int(atual["monotonic_ns"]) - int(anterior["monotonic_ns"])) / 1e9
                for anterior, atual in zip(amostras, amostras[1:])
            ]
            if any(intervalo <= 0 for intervalo in intervalos):
                motivos.append("timestamps monotônicos não são estritamente crescentes")
            if intervalos and max(intervalos) > TOLERANCIA_CADENCIA_S:
                motivos.append("intervalo entre amostras excede a tolerância")
            if any(
                not a["prazos_periodicos_pulados"]
                or int(a["prazos_periodicos_pulados"]) != 0
                for a in amostras
            ):
                motivos.append("há prazos periódicos pulados")
            if any(
                a["amostra_com_valores_invalidos"].lower() not in ("false", "0")
                or bool(a["deltas_invalidos"])
                for a in amostras
            ):
                motivos.append("há amostras ou deltas inválidos")
        except (TypeError, ValueError, KeyError):
            motivos.append("há campos de qualidade ausentes ou inválidos")
    return {
        "estado": bool(not motivos),
        "motivos": motivos,
        "amostras": len(amostras),
        "tolerancia_cadencia_s": TOLERANCIA_CADENCIA_S,
        "amostras_minimas": amostras_minimas,
    }


def capturar_janela(coletor, pasta, nome, duracao_s):
    evento_inicio = f"{nome}_inicio"
    evento_fim = f"{nome}_fim"
    coletor.registrar(evento_inicio)
    time.sleep(duracao_s)
    coletor.registrar(evento_fim)
    return {
        "duracao_nominal_s": duracao_s,
        "resumo": resumir_janela(pasta, evento_inicio, evento_fim),
        "suficiencia": avaliar_suficiencia(
            pasta, evento_inicio, evento_fim, duracao_s=duracao_s
        ),
    }


def avaliar_gate_sessao(resumo, suficiencia, resource_saver, limiares=None):
    if not limiares:
        return {"estado": "nao_calibrado", "motivos": ["limiares de baseline não calibrados"]}
    motivos = []
    if suficiencia.get("estado") is not True:
        motivos.append("baseline sem amostragem suficiente")
    if resource_saver == "desconhecido":
        motivos.append("estado do Resource Saver não declarado")
    obrigatorios = {
        "cpu_total_media_pct_max", "cpu_total_desvio_pct_max",
        "ram_disponivel_min_kib", "swap_usada_max_kib",
        "pswpin_max_paginas", "pswpout_max_paginas",
        "resource_saver_esperado", "cpu_logicas",
    }
    if not obrigatorios.issubset(limiares):
        return {"estado": "nao_calibrado", "motivos": ["conjunto de limiares incompleto"]}
    if resumo is None:
        return {"estado": "reprovado", "motivos": motivos + ["baseline sem resumo"]}

    cpu_total = resumo["cpu_pct"].get("cpu_total_pct", {})
    cpus_logicas_observadas = {
        nome for nome in resumo["cpu_pct"]
        if nome.startswith("cpu") and nome.endswith("_pct") and nome != "cpu_total_pct"
    }
    if cpus_logicas_observadas != set(limiares["cpu_logicas"]):
        return {
            "estado": "nao_calibrado",
            "motivos": ["topologia lógica observada diverge dos limiares calibrados"],
        }
    if cpu_total.get("media") is None or cpu_total["media"] > limiares["cpu_total_media_pct_max"]:
        motivos.append("CPU total média acima do limite")
    if (cpu_total.get("desvio_padrao") is None
            or cpu_total["desvio_padrao"] > limiares["cpu_total_desvio_pct_max"]):
        motivos.append("dispersão da CPU total acima do limite")
    for cpu, limites in limiares["cpu_logicas"].items():
        valores = resumo["cpu_pct"].get(cpu, {})
        if valores.get("media") is None or valores["media"] > limites["media_pct_max"]:
            motivos.append(f"CPU média acima do limite em {cpu}")
        if (valores.get("desvio_padrao") is None
                or valores["desvio_padrao"] > limites["desvio_pct_max"]):
            motivos.append(f"dispersão da CPU acima do limite em {cpu}")
    ram = resumo["ram_disponivel_kib"]["minimo"]
    if ram is None or ram < limiares["ram_disponivel_min_kib"]:
        motivos.append("RAM disponível abaixo do limite")
    swap = resumo["swap_usada_kib"]["maximo"]
    if swap is None or swap > limiares["swap_usada_max_kib"]:
        motivos.append("swap ocupada acima do limite")
    if resumo["pswpin_delta_paginas"] > limiares["pswpin_max_paginas"]:
        motivos.append("atividade de swap-in acima do limite")
    if resumo["pswpout_delta_paginas"] > limiares["pswpout_max_paginas"]:
        motivos.append("atividade de swap-out acima do limite")
    if resource_saver != limiares["resource_saver_esperado"]:
        motivos.append("estado do Resource Saver diverge do esperado")
    return {"estado": "reprovado" if motivos else "aprovado", "motivos": motivos}
