"""Calibração K=8 e gate de baseline do Windows (W5, W6; regra v1 do Linux).

Segue a seção 2 do PROTOCOLO_SYSBENCH.md com as adaptações aprovadas:

- K = 8 baselines de 60 s **por backend Windows**, cada um depois de um reboot
  limpo (W5, W13): um comando por baseline, retomável; ele mostra "k de 8".
- Mesma identidade de código em todos (commit, worktree limpa, SHA-256 dos
  arquivos de ARQUIVOS_IDENTIDADE e versão do Python).
- Métricas, com o método de CPU aprovado (DECISOES_WINDOWS.md, 8.3, 11, 12.3):
  média e desvio da CPU total, média da CPU lógica mais ocupada, RAM disponível
  mínima e o crescimento do uso do pagefile na janela (W4, no lugar de
  pswpin/pswpout). O hipervisor fica registrado em paralelo, sem limite.
- Regra v1: limite superior = máximo × 1,25 + folga (CPU +1,0 p.p.; pagefile
  +400 KiB, equivalente às 100 páginas de 4 KiB do Linux); RAM: mínimo × 0,90;
  aprovação só com 0 reprovações no leave-one-out.
- Fluxo: `baseline` (8 vezes, com reboot) → `propor` (só escreve em
  config/windows/propostas/) → revisão pela autora e `retrospectiva` com o
  baseline sujo (W6) → `aprovar --aprovador` (worktree limpa; grava
  config/windows/limiares_<backend>.json; não sobrescreve sem --substituir).
  Sem calibração aprovada, `carregar_calibracao_win` devolve `nao_calibrado`.

Uso (PowerShell, na raiz do clone):
  .\\.venv\\Scripts\\python -B -m scripts.windows.calibracao_win baseline --backend W-WSL2
  .\\.venv\\Scripts\\python -B -m scripts.windows.calibracao_win estado --backend W-WSL2
  .\\.venv\\Scripts\\python -B -m scripts.windows.calibracao_win baseline --backend W-WSL2 --sujo
  .\\.venv\\Scripts\\python -B -m scripts.windows.calibracao_win propor --backend W-WSL2
  .\\.venv\\Scripts\\python -B -m scripts.windows.calibracao_win retrospectiva --limiares <proposta ou limiares> --baseline <baseline_sujo_*.json>
  .\\.venv\\Scripts\\python -B -m scripts.windows.calibracao_win aprovar --proposta <proposta> --aprovador "<nome>"
"""
import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from scripts import baseline as bl
from scripts.windows import backend_win, energia_win, processos_win

RAIZ = Path(__file__).resolve().parents[2]
BACKENDS = backend_win.BACKENDS_WIN
K = 8
DURACAO_BASELINE_S = 60
ESPERA_POS_BOOT_S = 300          # W13
FATOR_LIMITE_SUPERIOR = 1.25
FOLGA_CPU_PCT = 1.0
FOLGA_PAGEFILE_KIB = 400         # 100 páginas × 4 KiB, a folga de swap do Linux
FATOR_RAM_MINIMA = 0.90
DESTINO_PADRAO = Path.home() / "evidencias_windows" / "calibracao"
ARQUIVOS_IDENTIDADE = (
    "scripts/windows/calibracao_win.py",
    "scripts/windows/coletor_win.py",
    "scripts/windows/diagnostico_cpu_win.py",
    "scripts/windows/processos_win.py",
    "scripts/baseline.py",
    "scripts/host_monitor.py",
)
METRICAS_SUPERIORES = (
    ("cpu_total_media_pct", "cpu_total_media_pct_max", FOLGA_CPU_PCT),
    ("cpu_total_desvio_pct", "cpu_total_desvio_pct_max", FOLGA_CPU_PCT),
    ("cpu_logica_max_media_pct", "cpu_logica_mais_ocupada_media_pct_max", FOLGA_CPU_PCT),
    ("pagefile_crescimento_kib", "pagefile_crescimento_max_kib", FOLGA_PAGEFILE_KIB),
)
CAMPOS_LIMIARES = tuple(c for _, c, _ in METRICAS_SUPERIORES) + ("ram_disponivel_min_kib",)


class ErroCalibracao(ValueError):
    pass


# ---------------------------------------------------------------- identidade e caminhos

def identidade(raiz=RAIZ):
    ident = bl.identidade_codigo(raiz, ARQUIVOS_IDENTIDADE)
    ident.pop("worktree_status_porcelain", None)
    ident["versao_python"] = sys.version
    return ident


def validar_identidade(ident, *, exigir_worktree_limpa=True):
    if not isinstance(ident, dict) or not str(ident.get("commit") or "").strip():
        return "identidade de código ausente ou sem commit"
    if not isinstance(ident.get("worktree_limpo"), bool):
        return "estado da worktree ausente"
    if exigir_worktree_limpa and not ident["worktree_limpo"]:
        return "worktree suja"
    if not str(ident.get("versao_python") or "").strip():
        return "versão do Python ausente"
    hashes = ident.get("arquivos_sha256")
    if not isinstance(hashes, dict) or set(hashes) != set(ARQUIVOS_IDENTIDADE):
        return "hashes dos scripts ausentes ou incompletos"
    if any(not _sha256_valido(v) for v in hashes.values()):
        return "SHA-256 inválido na identidade"
    return None


def _sha256_valido(valor):
    return isinstance(valor, str) and len(valor) == 64 and all(c in "0123456789abcdef" for c in valor)


def pasta_k8(destino, backend):
    destino = Path(destino).resolve()
    if destino == RAIZ or RAIZ in destino.parents:
        raise ErroCalibracao(f"Destino dentro do repositório: {destino}. Use uma pasta fora dele.")
    return destino / f"K8_{backend}"


def caminho_limiares(backend, raiz=RAIZ):
    if backend not in BACKENDS:
        raise ErroCalibracao(f"backend inválido: {backend}")
    return Path(raiz) / "config" / "windows" / f"limiares_{backend}.json"


# ---------------------------------------------------------------- métricas e regra v1

def extrair_metricas(baseline, backend, nome="baseline"):
    """As cinco métricas do gate Windows, mais o hipervisor (só registro)."""
    if not isinstance(baseline, dict) or baseline.get("backend") != backend:
        raise ErroCalibracao(f"{nome}: backend ausente ou diferente de {backend}")
    if baseline.get("codigo_coletor") != 0:
        raise ErroCalibracao(f"{nome}: coletor não encerrou com código 0")
    if (baseline.get("suficiencia") or {}).get("estado") is not True:
        raise ErroCalibracao(f"{nome}: baseline sem amostragem suficiente")
    return metricas_do_resumo(baseline.get("resumo"), nome)


def _num(valor, campo, nome, *, pode_negativo=False):
    if (isinstance(valor, bool) or not isinstance(valor, (int, float))
            or (isinstance(valor, float) and not math.isfinite(valor))
            or (valor < 0 and not pode_negativo)):
        raise ErroCalibracao(f"{nome}: métrica ausente ou inválida: {campo}")
    return valor


def metricas_do_resumo(resumo, nome="baseline"):
    if not isinstance(resumo, dict) or resumo.get("estado") == "nao_avaliavel":
        raise ErroCalibracao(f"{nome}: resumo ausente ou não avaliável")
    cpu = resumo.get("cpu_pct") or {}
    total = cpu.get("cpu_total_pct") or {}
    logicas = sorted((c for c in cpu if c.startswith("cpu") and c.endswith("_pct")
                      and c != "cpu_total_pct"), key=lambda c: int(c[3:-4]))
    if not logicas:
        raise ErroCalibracao(f"{nome}: topologia lógica ausente")
    # Método aprovado: a média por CPU lógica pode, em tese, sair < 0 numa
    # janela curta; o máximo entre elas é o que importa e entra com sinal.
    medias = [_num((cpu[c] or {}).get("media"), c, nome, pode_negativo=True) for c in logicas]
    pagefile = resumo.get("pagefile_usado_kib") or {}
    inicio, maximo = pagefile.get("inicio"), pagefile.get("maximo")
    if inicio is None or maximo is None:
        raise ErroCalibracao(f"{nome}: uso do pagefile ausente (W4)")
    hv = (resumo.get("hv_cpu_logicas") or {}).get("media")
    equivalentes = (resumo.get("cpu_logicas_equivalentes") or {}).get("media")
    return {
        "cpu_total_media_pct": _num(total.get("media"), "cpu_total_media_pct", nome,
                                    pode_negativo=True),
        "cpu_total_desvio_pct": _num(total.get("desvio_padrao"), "cpu_total_desvio_pct", nome),
        "cpu_logica_max_media_pct": max(medias),
        "ram_disponivel_min_kib": _num((resumo.get("ram_disponivel_kib") or {}).get("minimo"),
                                       "ram_disponivel_min_kib", nome),
        "pagefile_crescimento_kib": max(0, maximo - inicio),
        "cpu_logicas": logicas,
        # Em paralelo, sem limite (DECISOES_WINDOWS.md, 11).
        "registro_cpu_logicas_equivalentes": equivalentes,
        "registro_hv_cpu_logicas": hv,
    }


def calcular_limiares(amostras):
    limiares = {limite: max(a[m] for a in amostras) * FATOR_LIMITE_SUPERIOR + folga
                for m, limite, folga in METRICAS_SUPERIORES}
    limiares["ram_disponivel_min_kib"] = (
        min(a["ram_disponivel_min_kib"] for a in amostras) * FATOR_RAM_MINIMA)
    limiares["cpu_logicas"] = amostras[0]["cpu_logicas"]
    return limiares


def motivos_reprovacao(m, limiares):
    motivos = [m_nome for m_nome, limite, _ in METRICAS_SUPERIORES if m[m_nome] > limiares[limite]]
    if m["ram_disponivel_min_kib"] < limiares["ram_disponivel_min_kib"]:
        motivos.append("ram_disponivel_min_kib")
    if m["cpu_logicas"] != limiares["cpu_logicas"]:
        motivos.append("cpu_logicas")
    return motivos


def gerar_proposta(baselines, backend):
    if backend not in BACKENDS:
        raise ErroCalibracao(f"backend inválido: {backend}")
    if len(baselines) != K:
        raise ErroCalibracao(f"a regra v1 exige exatamente {K} baselines; há {len(baselines)}")
    idents = [b.get("identidade_codigo") for b in baselines]
    for i, ident in enumerate(idents, 1):
        erro = validar_identidade(ident)
        if erro:
            raise ErroCalibracao(f"baseline_{i:02d}: identidade de código inválida: {erro}")
    if any(ident != idents[0] for ident in idents[1:]):
        raise ErroCalibracao("identidade de código diverge entre os baselines")
    boots = [b.get("boot_epoch") for b in baselines]
    if any(not isinstance(x, (int, float)) for x in boots):
        raise ErroCalibracao("boot ausente em um ou mais baselines")
    if len(set(boots)) != K:
        raise ErroCalibracao("dois baselines no mesmo boot: W5 exige reboot antes de cada um")
    amostras = [extrair_metricas(b, backend, f"baseline_{i:02d}") for i, b in enumerate(baselines, 1)]
    if len({tuple(a["cpu_logicas"]) for a in amostras}) != 1:
        raise ErroCalibracao("topologia lógica diverge entre os baselines")
    limiares = calcular_limiares(amostras)
    loo = []
    for i, a in enumerate(amostras):
        motivos = motivos_reprovacao(a, calcular_limiares(amostras[:i] + amostras[i + 1:]))
        loo.append({"baseline": i + 1, "reprovado": bool(motivos), "motivos": motivos})
    reprovadas = sum(x["reprovado"] for x in loo)
    return {
        "tipo": "proposta_nao_oficial", "regra": "v1-windows", "backend": backend, "k": K,
        "identidade_codigo_coleta": idents[0],
        "limiares_propostos": limiares,
        "regra_calculo": {
            "limites_superiores": "máximo observado × 1,25 + folga",
            "folga_cpu_pontos_percentuais": FOLGA_CPU_PCT,
            "folga_pagefile_kib": FOLGA_PAGEFILE_KIB,
            "limite_inferior_ram": "mínimo observado × 0,90",
            "metodo_cpu": "Δ(user+system)/Δt monotônico, sem corte em zero (DECISOES 8.3, 11)",
            "hipervisor": "registrado em paralelo; sem limite",
        },
        "leave_one_out": {"reprovadas": reprovadas, "total": K,
                          "taxa_falsa_reprovacao": reprovadas / K, "resultados": loo},
        "metricas_por_baseline": [
            {"baseline": i, "boot_epoch": b["boot_epoch"], "inicio_utc": b.get("inicio_utc"),
             **{k: v for k, v in a.items() if k != "cpu_logicas"}}
            for i, (b, a) in enumerate(zip(baselines, amostras), 1)],
    }


# ---------------------------------------------------------------- estado do K=8

def baselines_validos(pasta):
    return sorted(Path(pasta).glob("baseline_[0-9][0-9].json"))


def estado(pasta):
    caminhos = baselines_validos(pasta)
    docs = [json.loads(c.read_text(encoding="utf-8")) for c in caminhos]
    return {"feitos": len(docs), "k": K, "boots": [d.get("boot_epoch") for d in docs],
            "identidade": docs[0].get("identidade_codigo") if docs else None,
            "falhas": len(list((Path(pasta) / "falhas").glob("*.json")))}


# ---------------------------------------------------------------- um baseline

def _boot_epoch():
    import psutil
    return float(psutil.boot_time())


def _containers():
    codigo, saida, erro = backend_win.rodar(["docker", "ps", "-aq"], 30)
    if codigo != 0:
        return None, erro.strip() or f"docker ps saiu com {codigo}"
    return [linha for linha in saida.split() if linha.strip()], None


def _salvar(caminho, dados, modo="x"):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open(modo, encoding="utf-8") as f:
        f.write(json.dumps(dados, indent=2, ensure_ascii=False) + "\n")


def executar_baseline(backend, destino=DESTINO_PADRAO, *, sujo=False,
                      coletar=backend_win.coletar_evidencias,
                      energia=energia_win.conferir_energia,
                      espera=energia_win.avaliar_espera_rodada,
                      limpeza=processos_win.checar_notebook_limpo,
                      boot_epoch=_boot_epoch, containers=_containers,
                      ident=identidade, fabrica_coletor=None, capturar=None,
                      relogio=time.time, agora=lambda: datetime.now(timezone.utc),
                      duracao_s=DURACAO_BASELINE_S):
    """Um baseline do K=8 (ou o baseline sujo do W6). Devolve o código de saída.

    0: baseline gravado (ou K=8 já completo); 2: pré-condição; 3: baseline
    inválido (gravado em falhas/, não conta).
    """
    if fabrica_coletor is None or capturar is None:
        from scripts.windows import coletor_win
        fabrica_coletor = fabrica_coletor or coletor_win.ColetorWin
        capturar = capturar or coletor_win.capturar_janela_win
    pasta = pasta_k8(destino, backend)
    pasta.mkdir(parents=True, exist_ok=True)
    atual = estado(pasta)
    k = atual["feitos"] + 1
    if not sujo and atual["feitos"] >= K:
        print(f"K=8 de {backend} completo ({K} de {K}). Próximo passo: propor.", flush=True)
        return 0
    rotulo = "baseline sujo (W6; não conta no K=8)" if sujo else f"baseline {k} de {K}"
    print(f"{backend}: {rotulo}", flush=True)

    momento = agora()
    marca = momento.strftime("%Y%m%dT%H%M%SZ")
    registro = {"tipo": "baseline_sujo_w6" if sujo else "baseline_k8", "backend": backend,
                "k": None if sujo else k, "inicio_utc": momento.isoformat()}
    problemas = []
    registro["identidade_codigo"] = id_atual = ident()
    erro = validar_identidade(id_atual)
    if erro:
        problemas.append(f"identidade de código: {erro}")
    elif not sujo and atual["identidade"] and atual["identidade"] != id_atual:
        problemas.append("identidade de código diferente da dos baselines anteriores "
                         "(commit, arquivos ou Python mudaram); o K=8 tem de recomeçar")
    registro["boot_epoch"] = boot = boot_epoch()
    registro["segundos_desde_boot"] = desde_boot = round(relogio() - boot, 1)
    if not sujo:
        if desde_boot < ESPERA_POS_BOOT_S:
            problemas.append(f"só {desde_boot:.0f} s desde o boot; esperar {ESPERA_POS_BOOT_S} s (W13)")
        if any(abs(boot - b) < 1 for b in atual["boots"] if b is not None):
            problemas.append("este boot já tem um baseline; reiniciar o Windows antes (W5)")
    registro["energia"] = en = energia()
    problemas += list(en.get("motivos", []))
    evid = coletar()
    registro["backend_conferencia"] = conf = backend_win.conferir_backend(backend, evid)
    problemas += list(conf["motivos"])
    lista, erro_docker = containers()
    if erro_docker:
        problemas.append(f"não foi possível listar containers: {erro_docker}")
    elif lista:
        problemas.append(f"há {len(lista)} container(s) no backend; o baseline exige nenhum")
    if not problemas and not sujo:
        registro["notebook_limpo"] = limpo = limpeza()
        processos_win.imprimir_limpeza(limpo)
        problemas += list(limpo["motivos"])
    if problemas:
        registro["pre_condicao"] = problemas
        _salvar(pasta / "falhas" / f"precondicao_{marca}.json", registro)
        for p in problemas:
            print(f"  FALHA: {p}", flush=True)
        print("  Nada foi medido; o baseline não conta.", flush=True)
        return 2

    nome = f"baseline_sujo_{marca}" if sujo else f"baseline_{k:02d}_{marca}"
    brutos = pasta / ("sujo" if sujo else "brutos") / nome
    brutos.mkdir(parents=True)
    coletor = fabrica_coletor(brutos, nome)
    inicio_janela = agora()
    coletor.iniciar()
    codigo = None
    try:
        janela = capturar(coletor, brutos, "baseline_sessao", duracao_s)
    finally:
        codigo = coletor.parar()
    fim_janela = agora()
    registro.update(janela)
    registro["codigo_coletor"] = codigo
    registro["espera_windows"] = esp = espera(inicio_janela, fim_janela)
    registro["arquivos_brutos"] = brutos.relative_to(pasta).as_posix()
    host_csv = brutos / "host.csv"
    registro["host_csv_sha256"] = (hashlib.sha256(host_csv.read_bytes()).hexdigest()
                                   if host_csv.exists() else None)
    motivos = []
    if codigo != 0:
        motivos.append(f"coletor saiu com {codigo}")
    if (janela.get("suficiencia") or {}).get("estado") is not True:
        motivos.append("amostragem insuficiente: " + "; ".join(
            (janela.get("suficiencia") or {}).get("motivos", [])))
    if not esp.get("valida"):
        motivos.append(f"espera do Windows: {esp.get('motivo') or esp.get('estado')}")
    if registro["host_csv_sha256"] is None:
        motivos.append("host.csv ausente")
    if not motivos:
        try:
            registro["metricas"] = metricas_do_resumo(janela.get("resumo"), nome)
        except ErroCalibracao as e:
            motivos.append(str(e))
    registro["valido"] = not motivos
    registro["motivos_invalidade"] = motivos
    if sujo:
        _salvar(pasta / "sujo" / f"{nome}.json", registro)
        print(f"  Baseline sujo gravado: {pasta / 'sujo' / (nome + '.json')}", flush=True)
        return 0 if not motivos else 3
    if motivos:
        _salvar(pasta / "falhas" / f"{nome}.json", registro)
        for m in motivos:
            print(f"  INVÁLIDO: {m}", flush=True)
        print(f"  Não conta: continua {atual['feitos']} de {K}. Reiniciar e repetir.", flush=True)
        return 3
    _salvar(pasta / f"baseline_{k:02d}.json", registro)
    m = registro["metricas"]
    print(f"  OK: baseline {k} de {K} gravado. CPU total {m['cpu_total_media_pct']:.3f} % "
          f"(desvio {m['cpu_total_desvio_pct']:.3f}); lógica mais ocupada "
          f"{m['cpu_logica_max_media_pct']:.3f} %; RAM mín. {m['ram_disponivel_min_kib']} KiB; "
          f"pagefile +{m['pagefile_crescimento_kib']} KiB; hipervisor "
          f"{m['registro_hv_cpu_logicas']} CPU.", flush=True)
    print("  Próximo: reiniciar o Windows." if k < K else "  K=8 completo. Próximo: propor.",
          flush=True)
    return 0


# ---------------------------------------------------------------- proposta

def carregar_k8(pasta, backend):
    pasta = Path(pasta)
    caminhos = baselines_validos(pasta)
    if len(caminhos) != K:
        raise ErroCalibracao(f"{pasta}: {len(caminhos)} baselines válidos; a regra v1 exige {K}")
    baselines = [json.loads(c.read_text(encoding="utf-8")) for c in caminhos]
    for c, b in zip(caminhos, baselines):
        host = pasta / b.get("arquivos_brutos", "") / "host.csv"
        try:
            sha = hashlib.sha256(host.read_bytes()).hexdigest()
        except OSError as e:
            raise ErroCalibracao(f"{c.name}: host.csv ilegível: {e}") from e
        if sha != b.get("host_csv_sha256"):
            raise ErroCalibracao(f"{c.name}: SHA-256 de host.csv diverge")
    proposta = gerar_proposta(baselines, backend)
    digest = hashlib.sha256()
    for c in caminhos:
        digest.update(c.name.encode() + b"\0" + hashlib.sha256(c.read_bytes()).digest())
    proposta["baselines_sha256"] = digest.hexdigest()
    proposta["pasta_k8"] = str(pasta)
    return proposta


def salvar_proposta(proposta, *, raiz=RAIZ, agora=None):
    agora = agora or datetime.now(timezone.utc)
    destino = (Path(raiz) / "config" / "windows" / "propostas"
               / f"limiares_{proposta['backend']}_{agora:%Y%m%dT%H%M%SZ}.json")
    destino.parent.mkdir(parents=True, exist_ok=True)
    conteudo = json.dumps(proposta, indent=2, ensure_ascii=False) + "\n"
    with destino.open("x", encoding="utf-8") as f:
        f.write(conteudo)
    sha = hashlib.sha256(conteudo.encode("utf-8")).hexdigest()
    with destino.with_suffix(".json.sha256").open("x", encoding="ascii") as f:
        f.write(f"{sha}  {destino.name}\n")
    return destino, sha


def tabela_revisao(proposta):
    linhas = ["baseline | CPU total média % | desvio % | lógica máx. % | RAM mín. KiB | "
              "pagefile + KiB | hipervisor CPU"]
    for m in proposta["metricas_por_baseline"]:
        linhas.append(f"{m['baseline']:>8} | {m['cpu_total_media_pct']:.3f} | "
                      f"{m['cpu_total_desvio_pct']:.3f} | {m['cpu_logica_max_media_pct']:.3f} | "
                      f"{m['ram_disponivel_min_kib']} | {m['pagefile_crescimento_kib']} | "
                      f"{m['registro_hv_cpu_logicas']}")
    lim = proposta["limiares_propostos"]
    linhas.append("limiares: " + "; ".join(f"{c} = {lim[c]:.3f}" for c in CAMPOS_LIMIARES))
    loo = proposta["leave_one_out"]
    linhas.append(f"leave-one-out: {loo['reprovadas']} de {loo['total']} reprovados")
    return "\n".join(linhas)


# ---------------------------------------------------------------- aprovação e carga

def _worktree_limpa(raiz):
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=normal"],
                       cwd=raiz, capture_output=True, text=True, timeout=10)
    return r.returncode == 0 and not r.stdout.strip()


def _commit(raiz):
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=raiz, capture_output=True,
                       text=True, timeout=10)
    return r.stdout.strip() if r.returncode == 0 else ""


def aprovar(caminho_proposta, aprovador, *, raiz=RAIZ, substituir=False,
            worktree_limpa=_worktree_limpa, commit=_commit, agora=None):
    """Separada da proposta: só a autora aprova, com a worktree limpa."""
    if not str(aprovador or "").strip():
        raise ErroCalibracao("--aprovador é obrigatório")
    caminho = Path(caminho_proposta)
    bruto = caminho.read_bytes()
    sha = hashlib.sha256(bruto).hexdigest()
    lateral = caminho.with_suffix(".json.sha256")
    if not lateral.exists() or lateral.read_text(encoding="ascii").split()[0] != sha:
        raise ErroCalibracao("SHA-256 da proposta não confere com o arquivo .sha256")
    texto = bruto.decode("utf-8")
    proposta = json.loads(texto)
    if proposta.get("tipo") != "proposta_nao_oficial" or proposta.get("regra") != "v1-windows":
        raise ErroCalibracao("não é uma proposta v1-windows")
    if proposta.get("k") != K or proposta["leave_one_out"]["reprovadas"] != 0:
        raise ErroCalibracao("aprovação exige K=8 e 0 reprovações no leave-one-out")
    if not worktree_limpa(raiz):
        raise ErroCalibracao("worktree suja: commitar ou descartar antes de aprovar")
    destino = caminho_limiares(proposta["backend"], raiz)
    if destino.exists() and not substituir:
        raise ErroCalibracao(f"{destino} já existe; use --substituir para trocar")
    documento = dict(proposta)
    documento["aprovacao"] = {
        "status": "aprovada", "aprovado_por": aprovador.strip(),
        "aprovado_em": (agora or datetime.now(timezone.utc)).isoformat(),
        "sha256_proposta": hashlib.sha256(texto.encode("utf-8")).hexdigest(),
        "arquivo_proposta": caminho.name, "commit_codigo": commit(raiz),
        "worktree_limpa": True, "k": K, "loo_reprovacoes": 0}
    documento["proposta_original_json"] = texto
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w" if substituir else "x", encoding="utf-8") as f:
        f.write(json.dumps(documento, indent=2, ensure_ascii=False) + "\n")
    return destino


def carregar_calibracao_win(backend, caminho=None, *, raiz=RAIZ):
    caminho = Path(caminho) if caminho else caminho_limiares(backend, raiz)
    base = {"arquivo": str(caminho), "backend": backend, "estado": "nao_calibrado",
            "sha256": None, "motivos": []}
    try:
        bruto = caminho.read_bytes()
    except FileNotFoundError:
        base["motivos"] = ["arquivo de calibração ausente"]
        return base
    base["sha256"] = hashlib.sha256(bruto).hexdigest()
    try:
        doc = json.loads(bruto)
        ap = doc["aprovacao"]
        original = doc["proposta_original_json"]
    except (ValueError, KeyError, TypeError) as e:
        base["motivos"] = [f"calibração inválida ou sem aprovação: {e}"]
        return base
    if (ap.get("status") != "aprovada" or not str(ap.get("aprovado_por") or "").strip()
            or ap.get("worktree_limpa") is not True or ap.get("k") != K
            or ap.get("loo_reprovacoes") != 0):
        base["motivos"] = ["aprovação explícita ausente ou inválida"]
        return base
    if hashlib.sha256(original.encode("utf-8")).hexdigest() != ap.get("sha256_proposta"):
        base["motivos"] = ["SHA-256 da proposta diverge"]
        return base
    ativo = {k: v for k, v in doc.items() if k not in ("aprovacao", "proposta_original_json")}
    if json.loads(original) != ativo:
        base["motivos"] = ["conteúdo ativo diverge do JSON aprovado"]
        return base
    if doc.get("backend") != backend or doc.get("regra") != "v1-windows" or doc.get("k") != K:
        base["motivos"] = ["backend, regra ou K divergem"]
        return base
    erro = validar_identidade(doc.get("identidade_codigo_coleta"))
    if erro:
        base["motivos"] = [f"identidade de coleta inválida: {erro}"]
        return base
    lim = doc.get("limiares_propostos") or {}
    if any(not isinstance(lim.get(c), (int, float)) or isinstance(lim.get(c), bool)
           for c in CAMPOS_LIMIARES) or not lim.get("cpu_logicas"):
        base["motivos"] = ["limiares incompletos"]
        return base
    base.update(estado="calibrado", limiares=lim, aprovacao=ap,
                identidade_codigo_coleta=doc["identidade_codigo_coleta"])
    return base


def conferir_codigo_da_calibracao(calibracao, raiz=RAIZ):
    """Sessão oficial: o coletor e o resumo têm de ser os mesmos da calibração."""
    hashes = calibracao["identidade_codigo_coleta"]["arquivos_sha256"]
    for arquivo in ("scripts/windows/coletor_win.py", "scripts/baseline.py",
                    "scripts/host_monitor.py"):
        atual = hashlib.sha256((Path(raiz) / arquivo).read_bytes()).hexdigest()
        if atual != hashes.get(arquivo):
            return f"{arquivo} diverge da identidade da calibração"
    return None


def avaliar_gate_win(resumo, suficiencia, calibracao):
    """Gate do baseline de sessão (60 s) contra a calibração aprovada."""
    if not calibracao or calibracao.get("estado") != "calibrado":
        return {"estado": "nao_calibrado",
                "motivos": (calibracao or {}).get("motivos") or ["calibração não carregada"]}
    motivos = []
    if (suficiencia or {}).get("estado") is not True:
        motivos.append("baseline sem amostragem suficiente")
    try:
        m = metricas_do_resumo(resumo)
    except ErroCalibracao as e:
        return {"estado": "reprovado", "motivos": motivos + [str(e)], "metricas": None}
    if m["cpu_logicas"] != calibracao["limiares"]["cpu_logicas"]:
        return {"estado": "nao_calibrado", "metricas": m,
                "motivos": ["topologia lógica observada diverge dos limiares calibrados"]}
    motivos += motivos_reprovacao(m, calibracao["limiares"])
    return {"estado": "reprovado" if motivos else "aprovado", "motivos": motivos, "metricas": m}


def retrospectiva(caminho_limiares_ou_proposta, caminho_baseline, backend=None):
    """W6: o gate tem de reprovar o baseline sujo. Aceita a proposta (antes da
    aprovação) ou os limiares aprovados."""
    doc = json.loads(Path(caminho_limiares_ou_proposta).read_text(encoding="utf-8"))
    baseline = json.loads(Path(caminho_baseline).read_text(encoding="utf-8"))
    backend = backend or doc.get("backend")
    if baseline.get("backend") != backend:
        raise ErroCalibracao("baseline e limiares de backends diferentes")
    if "aprovacao" in doc:
        cal = carregar_calibracao_win(backend, caminho_limiares_ou_proposta)
    else:
        cal = {"estado": "calibrado", "limiares": doc["limiares_propostos"],
               "origem": "proposta (ainda não aprovada)"}
    gate = avaliar_gate_win(baseline.get("resumo"), baseline.get("suficiencia"), cal)
    return {"backend": backend, "limiares": str(caminho_limiares_ou_proposta),
            "baseline": str(caminho_baseline), "gate": gate,
            "w6_ok": gate["estado"] == "reprovado"}


# ---------------------------------------------------------------- CLI

def principal(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="comando", required=True)
    b = sub.add_parser("baseline", help="um baseline (rodar depois de cada reboot)")
    b.add_argument("--backend", choices=BACKENDS, required=True)
    b.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    b.add_argument("--sujo", action="store_true", help="baseline sujo do W6 (não conta)")
    e = sub.add_parser("estado")
    e.add_argument("--backend", choices=BACKENDS, required=True)
    e.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    p = sub.add_parser("propor")
    p.add_argument("--backend", choices=BACKENDS, required=True)
    p.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    r = sub.add_parser("retrospectiva")
    r.add_argument("--limiares", type=Path, required=True)
    r.add_argument("--baseline", type=Path, required=True)
    a = sub.add_parser("aprovar")
    a.add_argument("--proposta", type=Path, required=True)
    a.add_argument("--aprovador", required=True)
    a.add_argument("--substituir", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.comando == "baseline":
            return executar_baseline(args.backend, args.destino, sujo=args.sujo)
        if args.comando == "estado":
            s = estado(pasta_k8(args.destino, args.backend))
            print(f"{args.backend}: {s['feitos']} de {K} baselines válidos; "
                  f"{s['falhas']} tentativa(s) que não contam.")
            return 0
        if args.comando == "propor":
            proposta = carregar_k8(pasta_k8(args.destino, args.backend), args.backend)
            proposta["identidade_codigo_proposta"] = identidade()
            destino, sha = salvar_proposta(proposta)
            print(tabela_revisao(proposta))
            print(f"Proposta (NÃO aprovada): {destino}\nSHA-256: {sha}")
            return 0 if proposta["leave_one_out"]["reprovadas"] == 0 else 1
        if args.comando == "retrospectiva":
            res = retrospectiva(args.limiares, args.baseline)
            print(json.dumps(res, indent=1, ensure_ascii=False))
            print("W6: o gate REPROVOU o baseline sujo (esperado)." if res["w6_ok"] else
                  "W6: o gate NÃO reprovou o baseline sujo — calibração não validada.")
            return 0 if res["w6_ok"] else 1
        if args.comando == "aprovar":
            destino = aprovar(args.proposta, args.aprovador, substituir=args.substituir)
            print(f"Calibração aprovada gravada em: {destino}")
            return 0
    except (ErroCalibracao, OSError, ValueError) as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(principal())
