"""Coleta e avaliação de referências do hospedeiro para sessões e rodadas."""

import csv
import hashlib
import json
import math
import statistics
import subprocess
import sys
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
ARQUIVOS_IDENTIDADE_CALIBRACAO = (
    "scripts/orchestrator.py",
    "scripts/baseline.py",
    "scripts/host_monitor.py",
    "scripts/calibrar_baseline.py",
)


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


def identidade_codigo(raiz, arquivos, arquivo_calibracao=None):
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
    identidade = {
        "commit": head.stdout.strip(),
        "worktree_limpo": not status.stdout.strip(),
        "worktree_status_porcelain": status.stdout.splitlines(),
        "arquivos_sha256": hashes,
    }
    if arquivo_calibracao is not None:
        caminho = Path(arquivo_calibracao)
        if not caminho.is_absolute():
            caminho = raiz / caminho
        registro = Path(arquivo_calibracao)
        try:
            caminho_calibracao_relativo = caminho.resolve().relative_to(
                raiz.resolve()
            ).as_posix()
        except ValueError:
            caminho_calibracao_relativo = str(registro)
        try:
            sha256 = hashlib.sha256(caminho.read_bytes()).hexdigest()
        except FileNotFoundError:
            sha256 = None
        identidade["calibracao_baseline"] = {
            "arquivo": caminho_calibracao_relativo,
            "sha256": sha256,
        }
    return identidade


def validar_identidade_calibracao(identidade, *, exigir_worktree_limpa=True):
    if not isinstance(identidade, dict):
        return "identidade de código ausente ou inválida"
    commit = identidade.get("commit")
    if not isinstance(commit, str) or not commit.strip():
        return "commit da identidade de código ausente"
    worktree_limpa = identidade.get("worktree_limpo")
    if not isinstance(worktree_limpa, bool):
        return "estado da worktree ausente na identidade de código"
    if exigir_worktree_limpa and not worktree_limpa:
        return "identidade de código registra worktree suja"
    if not isinstance(identidade.get("versao_python"), str) or not identidade[
        "versao_python"
    ].strip():
        return "versão do Python ausente na identidade de código"
    hashes = identidade.get("arquivos_sha256")
    if not isinstance(hashes, dict) or set(hashes) != set(
        ARQUIVOS_IDENTIDADE_CALIBRACAO
    ):
        return "hashes dos scripts ausentes ou incompletos na identidade"
    for arquivo, sha256 in hashes.items():
        if (
            not isinstance(sha256, str)
            or len(sha256) != 64
            or any(caractere not in "0123456789abcdef" for caractere in sha256)
        ):
            return f"SHA-256 inválido na identidade: {arquivo}"
    return None


def identidade_calibracao(raiz=None):
    raiz = (
        Path(raiz) if raiz is not None
        else Path(__file__).resolve().parent.parent
    )
    identidade = identidade_codigo(raiz, ARQUIVOS_IDENTIDADE_CALIBRACAO)
    identidade.pop("worktree_status_porcelain", None)
    identidade["versao_python"] = sys.version
    return identidade


def validar_codigo_calibracao(identidade, raiz=None):
    raiz = (
        Path(raiz) if raiz is not None
        else Path(__file__).resolve().parent.parent
    )
    hashes = (
        identidade.get("arquivos_sha256")
        if isinstance(identidade, dict) else None
    )
    if not isinstance(hashes, dict):
        return "identidade de código ausente ou inválida"
    for arquivo in ("scripts/host_monitor.py", "scripts/baseline.py"):
        esperado = hashes.get(arquivo)
        if not isinstance(esperado, str):
            return f"hash ausente na identidade de coleta: {arquivo}"
        try:
            atual = hashlib.sha256((raiz / arquivo).read_bytes()).hexdigest()
        except OSError as erro:
            return f"não foi possível verificar {arquivo}: {erro}"
        if atual != esperado:
            return f"{arquivo} diverge da identidade de coleta"
    return None


def metadados_codigo_calibracao(calibracao, raiz=None):
    raiz = (
        Path(raiz) if raiz is not None
        else Path(__file__).resolve().parent.parent
    )
    identidade = calibracao.get("identidade_codigo_coleta", {})
    aprovacao = calibracao.get("aprovacao", {})
    hashes = identidade.get("arquivos_sha256", {})
    hash_orquestrador = hashes.get("scripts/orchestrator.py")
    if hash_orquestrador is None:
        diferenca_orquestrador = None
    else:
        atual = hashlib.sha256(
            (raiz / "scripts/orchestrator.py").read_bytes()
        ).hexdigest()
        diferenca_orquestrador = atual != hash_orquestrador
    return {
        "commit_coleta": identidade.get("commit"),
        "commit_aprovacao": aprovacao.get("commit_codigo"),
        "orchestrator_diferente_da_calibracao": diferenca_orquestrador,
    }


def capturar_processos():
    def listar(ordenacao):
        resultado = subprocess.run(
            ["ps", "-eo", "pid=,%cpu=,rss=,comm=", f"--sort=-{ordenacao}"],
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
                "cpu_pct_media_desde_inicio": float(campos[1]),
                "rss_kib": int(campos[2]),
                "comando": campos[3],
            })
        return processos[:15]

    return {
        "metodo_cpu_processo": "ps %cpu: média desde o início do processo; não é uso instantâneo",
        "top15_cpu_media_desde_inicio": listar("%cpu"),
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
        linhas = list(leitor)
        if linhas and any(valor is None for valor in linhas[-1].values()):
            linhas.pop()
        amostras = [
            linha for linha in linhas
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
    try:
        limites, amostras = _amostras_janela(pasta, evento_inicio, evento_fim)
        if limites is None:
            return None
        campos_cpu = sorted(
            (campo for campo in amostras[0] if campo == "cpu_total_pct"
             or (campo.startswith("cpu") and campo.endswith("_pct")
                 and campo != "cpu_logicas_equivalentes")),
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
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as erro:
        return {"estado": "nao_avaliavel", "motivos": [str(erro)]}


def avaliar_suficiencia(pasta, evento_inicio, evento_fim, duracao_s=60):
    amostras_minimas = max(1, math.ceil(duracao_s) - 2)
    try:
        limites, amostras = _amostras_janela(pasta, evento_inicio, evento_fim)
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as erro:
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
        except (TypeError, ValueError, KeyError) as erro:
            return {
                "estado": "nao_avaliavel",
                "motivos": [f"há campos de qualidade ausentes ou inválidos: {erro}"],
                "amostras": len(amostras),
                "tolerancia_cadencia_s": TOLERANCIA_CADENCIA_S,
                "amostras_minimas": amostras_minimas,
            }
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


def _validar_limiares(limiares):
    campos_numericos = (
        "cpu_total_media_pct_max",
        "cpu_total_desvio_pct_max",
        "cpu_logica_mais_ocupada_media_pct_max",
        "ram_disponivel_min_kib",
        "pswpin_max_paginas",
        "pswpout_max_paginas",
    )
    if not isinstance(limiares, dict):
        return "conjunto de limiares inválido"
    ausentes = [campo for campo in campos_numericos if campo not in limiares]
    ausentes.extend(
        campo for campo in ("cpu_logicas", "resource_saver_esperado")
        if campo not in limiares
    )
    if ausentes:
        return f"conjunto de limiares incompleto: {', '.join(ausentes)}"
    for campo in campos_numericos:
        valor = limiares[campo]
        if (isinstance(valor, bool) or not isinstance(valor, (int, float))
                or (isinstance(valor, float) and not math.isfinite(valor))
                or valor < 0):
            return f"limiar inválido: {campo}"
    cpus = limiares["cpu_logicas"]
    if (not isinstance(cpus, list) or not cpus
            or any(not isinstance(cpu, str) or not cpu for cpu in cpus)
            or len(set(cpus)) != len(cpus)):
        return "lista de CPUs lógicas inválida"
    if limiares["resource_saver_esperado"] not in ("ativo", "inativo"):
        return "estado esperado do Resource Saver inválido"
    return None


def caminho_calibracao_baseline(backend, raiz=None):
    if backend not in ("L-DVMM", "L-QEMU"):
        raise ValueError(f"Backend inválido para calibração: {backend}")
    base = (
        Path(raiz) if raiz is not None
        else Path(__file__).resolve().parent.parent
    )
    return base / "config" / f"limiares_{backend}.json"


def carregar_calibracao_baseline(backend, caminho=None):
    caminho = (
        Path(caminho) if caminho is not None
        else caminho_calibracao_baseline(backend)
    )
    try:
        caminho_registro = caminho.resolve().relative_to(
            Path(__file__).resolve().parent.parent
        ).as_posix()
    except ValueError:
        caminho_registro = str(caminho)
    base = {
        "arquivo": caminho_registro,
        "sha256": None,
        "versao": None,
        "regra": None,
        "backend": backend,
        "estado": "nao_calibrado",
        "motivos": [],
    }
    try:
        conteudo = caminho.read_bytes()
    except FileNotFoundError:
        base["motivos"] = ["arquivo de calibração ausente"]
        return base

    base["sha256"] = hashlib.sha256(conteudo).hexdigest()
    try:
        documento = json.loads(conteudo)
    except (json.JSONDecodeError, UnicodeDecodeError) as erro:
        base["motivos"] = [f"arquivo de calibração inválido: {erro}"]
        return base
    if not isinstance(documento, dict):
        base["motivos"] = ["arquivo de calibração deve conter um objeto JSON"]
        return base

    aprovacao = documento.get("aprovacao")
    campos_aprovacao = (
        "aprovado_por", "aprovado_em", "sha256_proposta", "commit_codigo",
    )
    if (
        not isinstance(aprovacao, dict)
        or aprovacao.get("status") != "aprovada"
        or any(
            not isinstance(aprovacao.get(campo), str)
            or not aprovacao[campo].strip()
            for campo in campos_aprovacao
        )
        or aprovacao.get("worktree_limpa") is not True
        or type(aprovacao.get("k")) is not int
        or aprovacao.get("k") != 8
        or type(aprovacao.get("loo_reprovacoes")) is not int
        or aprovacao.get("loo_reprovacoes") != 0
    ):
        base["motivos"] = ["aprovação explícita ausente ou inválida"]
        return base

    proposta_original = documento.get("proposta_original_json")
    if not isinstance(proposta_original, str):
        base["motivos"] = ["JSON original da proposta ausente"]
        return base
    sha_proposta = hashlib.sha256(
        proposta_original.encode("utf-8")
    ).hexdigest()
    if sha_proposta != aprovacao["sha256_proposta"]:
        base["motivos"] = ["SHA-256 da proposta diverge"]
        return base
    try:
        original = json.loads(proposta_original)
    except json.JSONDecodeError as erro:
        base["motivos"] = [f"JSON original da proposta inválido: {erro}"]
        return base
    payload_ativo = {
        chave: valor for chave, valor in documento.items()
        if chave not in ("aprovacao", "proposta_original_json")
    }
    if original != payload_ativo:
        base["motivos"] = ["conteúdo ativo diverge do JSON aprovado"]
        return base

    if documento.get("tipo") == "proposta_nao_oficial":
        if documento.get("backend") != backend:
            base["motivos"] = [
                f"backend da proposta diverge: {documento.get('backend')}"
            ]
            return base
        if (
            documento.get("regra") != "v1"
            or type(documento.get("k")) is not int
            or documento["k"] != 8
        ):
            base["motivos"] = [
                "proposta deve declarar regra v1 e exatamente 8 baselines"
            ]
            return base
        for campo in (
            "identidade_codigo_coleta", "identidade_codigo_proposta",
        ):
            erro_identidade = validar_identidade_calibracao(
                documento.get(campo)
            )
            if erro_identidade:
                base["motivos"] = [
                    f"{campo}: identidade de código inválida: {erro_identidade}"
                ]
                return base
        leave_one_out = documento.get("leave_one_out")
        if (
            not isinstance(leave_one_out, dict)
            or type(leave_one_out.get("total")) is not int
            or leave_one_out["total"] != 8
            or type(leave_one_out.get("reprovadas")) is not int
            or leave_one_out.get("reprovadas") != 0
            or not isinstance(leave_one_out.get("resultados"), list)
            or len(leave_one_out["resultados"]) != 8
            or any(
                not isinstance(resultado, dict)
                or resultado.get("reprovado") is not False
                for resultado in leave_one_out["resultados"]
            )
        ):
            base["motivos"] = [
                "proposta deve ter oito resultados leave-one-out sem reprovações"
            ]
            return base
        leave_one_out = documento.get("leave_one_out")
        if (
            type(aprovacao.get("loo_reprovacoes")) is not int
            or aprovacao["loo_reprovacoes"] != leave_one_out["reprovadas"]
        ):
            base["motivos"] = ["reprovações leave-one-out divergem da aprovação"]
            return base
        base["versao"] = "v1"
        base["regra"] = "v1"
        limiares = documento.get("limiares_propostos")
    else:
        base["motivos"] = [
            "formato legado 'conjuntos' não é aceito; use proposta v1 aprovada"
        ]
        return base
    erro_limiares = _validar_limiares(limiares)
    if erro_limiares:
        base["motivos"] = [erro_limiares]
        return base
    base.update(
        estado="calibrado",
        limiares=limiares,
        identidade_codigo_coleta=documento["identidade_codigo_coleta"],
        aprovacao=aprovacao,
    )
    return base


def avaliar_gate_sessao(resumo, suficiencia, resource_saver, calibracao=None):
    if not calibracao or calibracao.get("estado") != "calibrado":
        motivos = (
            calibracao.get("motivos", [])
            if calibracao else ["calibração de baseline não carregada"]
        )
        return {"estado": "nao_calibrado", "motivos": motivos}

    limiares = calibracao["limiares"]
    motivos = []
    if suficiencia.get("estado") is not True:
        motivos.append("baseline sem amostragem suficiente")
    if resource_saver == "desconhecido":
        motivos.append("estado do Resource Saver não declarado")
    if resumo is None or resumo.get("estado") == "nao_avaliavel":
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
    medias_cpu_logicas = [
        resumo["cpu_pct"].get(cpu, {}).get("media")
        for cpu in limiares["cpu_logicas"]
    ]
    if any(media is None for media in medias_cpu_logicas):
        motivos.append("média de CPU lógica indisponível")
    elif max(medias_cpu_logicas) > limiares["cpu_logica_mais_ocupada_media_pct_max"]:
        motivos.append("média da CPU lógica mais ocupada acima do limite")
    ram = resumo["ram_disponivel_kib"]["minimo"]
    if ram is None or ram < limiares["ram_disponivel_min_kib"]:
        motivos.append("RAM disponível abaixo do limite")
    if resumo["pswpin_delta_paginas"] > limiares["pswpin_max_paginas"]:
        motivos.append("atividade de swap-in acima do limite")
    if resumo["pswpout_delta_paginas"] > limiares["pswpout_max_paginas"]:
        motivos.append("atividade de swap-out acima do limite")
    if resource_saver != limiares["resource_saver_esperado"]:
        motivos.append("estado do Resource Saver diverge do esperado")
    return {"estado": "reprovado" if motivos else "aprovado", "motivos": motivos}
