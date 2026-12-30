"""Energia e espera do Windows nos pilotos (só leitura; nada é alterado).

Motivo: no piloto W-WSL2 de 30/12/2026 o Windows entrou em espera moderna
(Kernel-Power 506 às 11:43:23, 507 às 12:05:24) durante N=16 e N=64, e a
rodada N=16 saiu valida=true. SetThreadExecutionState(ES_SYSTEM_REQUIRED) não
impede que a tela desligue por inatividade, e em máquinas com espera moderna
(S0) o desligamento da tela pode levar à espera [HIPÓTESE coerente com os
eventos]. Por isso:

1. Antes de iniciar: recusa se, NA TOMADA, "desligar a tela" (SUB_VIDEO
   VIDEOIDLE) ou "suspender" (SUB_SLEEP STANDBYIDLE) não estiverem em 0 (Nunca)
   no esquema ativo, ou se o notebook estiver na bateria. Só lê `powercfg`.
2. Ao fim de cada rodada: lê no log System os eventos Kernel-Power 42 (entrada
   em suspensão), 107 (retorno da suspensão), 506 (entrada na espera moderna) e
   507 (saída da espera moderna) e invalida a rodada se algum intervalo de
   espera tocar qualquer parte dela, inclusive um que começou antes. Consulta
   com erro = rodada não validada.
"""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from scripts.windows.backend_win import rodar

EVENTOS_ENTRADA = {42: "suspensao", 506: "espera_moderna"}
EVENTOS_SAIDA = {107: "suspensao", 507: "espera_moderna"}
IDS_EVENTOS = (42, 107, 506, 507)
PROVEDOR = "Microsoft-Windows-Kernel-Power"
RETROSPECTO = timedelta(hours=24)   # janela anterior à rodada para achar esperas abertas
RE_HEX = re.compile(r":\s*0x([0-9a-fA-F]{8})\s*$")
NS = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}


# ------------------------------------------------------------ 1. configuração de energia

def ler_indices_ac_dc(texto):
    """`powercfg /query <esquema> <subgrupo> <config>`: as duas últimas linhas com
    valor hexadecimal são o índice na tomada (AC) e na bateria (DC), nessa ordem.
    Só os números são usados (o texto das linhas é traduzido pelo Windows)."""
    valores = [int(m.group(1), 16) for linha in texto.splitlines()
               if (m := RE_HEX.search(linha.strip()))]
    if len(valores) < 2:
        return None
    return {"ac": valores[-2], "dc": valores[-1]}


def ler_bateria():
    """psutil.sensors_battery(): None sem bateria; senão percent e power_plugged."""
    import psutil

    b = psutil.sensors_battery()
    if b is None:
        return {"tem_bateria": False}
    return {"tem_bateria": True, "percentual": b.percent, "na_tomada": b.power_plugged}


def conferir_energia(executor=rodar, bateria=ler_bateria):
    """Devolve {ok, motivos, ...}. Não altera nada; erro de leitura = recusa."""
    motivos = []
    registro = {"comandos": {}}

    def cmd(chave, comando):
        codigo, saida, erro = executor(comando, 30)
        registro["comandos"][chave] = {"comando": comando, "codigo": codigo,
                                       "stdout": saida, "stderr": erro}
        return saida if codigo == 0 else None

    esquema = cmd("esquema_ativo", ["powercfg", "/getactivescheme"])
    registro["esquema_ativo"] = (esquema or "").strip() or None
    if esquema is None:
        motivos.append("powercfg /getactivescheme falhou")
    for chave, sub, config, nome in (("tela", "SUB_VIDEO", "VIDEOIDLE", "desligar a tela"),
                                     ("suspensao", "SUB_SLEEP", "STANDBYIDLE", "suspender")):
        saida = cmd(chave, ["powercfg", "/query", "SCHEME_CURRENT", sub, config])
        indices = ler_indices_ac_dc(saida) if saida is not None else None
        registro[chave] = indices
        if indices is None:
            motivos.append(f"não foi possível ler '{nome}' ({sub} {config}) com powercfg")
        elif indices["ac"] != 0:
            motivos.append(f"'{nome}' na tomada = {indices['ac']} s; precisa ser 0 (Nunca) — W19")
    try:
        registro["bateria"] = b = bateria()
    except Exception as erro:
        registro["bateria"] = b = {"erro": f"{type(erro).__name__}: {erro}"}
    if "erro" in b:
        motivos.append(f"leitura da bateria falhou ({b['erro']})")
    elif b.get("tem_bateria") and b.get("na_tomada") is not True:
        motivos.append("notebook na bateria (ou estado da tomada desconhecido) — W19")
    registro["ok"] = not motivos
    registro["motivos"] = motivos
    return registro


# ------------------------------------------------------------ 2. eventos de espera

def _iso(momento):
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _data_evento(texto):
    """'2026-12-30T14:43:23.1234567Z' → datetime UTC (frações além de µs descartadas)."""
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?Z?", texto.strip())
    if not m:
        raise ValueError(f"data de evento inválida: {texto!r}")
    base = datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    micro = int((m.group(2) or "0")[:6].ljust(6, "0"))
    return base + timedelta(microseconds=micro)


def parsear_eventos_xml(texto):
    """Saída de `wevtutil qe … /f:xml` (eventos concatenados, sem raiz)."""
    texto = (texto or "").strip()
    if not texto:
        return []
    raiz = ET.fromstring(f"<eventos>{texto}</eventos>")
    eventos = []
    for ev in raiz.findall("e:Event", NS):
        sistema = ev.find("e:System", NS)
        provedor = sistema.find("e:Provider", NS).get("Name")
        evento_id = int(sistema.find("e:EventID", NS).text)
        quando = _data_evento(sistema.find("e:TimeCreated", NS).get("SystemTime"))
        registro = sistema.find("e:EventRecordID", NS)
        dados = {d.get("Name") or f"dado{i}": d.text
                 for i, d in enumerate(ev.findall("e:EventData/e:Data", NS))}
        eventos.append({"id": evento_id, "provedor": provedor,
                        "quando_utc": quando.isoformat(),
                        "registro": int(registro.text) if registro is not None else None,
                        "dados": dados})
    return sorted(eventos, key=lambda e: (e["quando_utc"], e["registro"] or 0))


def consulta_wevtutil(desde, ate):
    filtro_ids = " or ".join(f"EventID={i}" for i in IDS_EVENTOS)
    consulta = (f"*[System[Provider[@Name='{PROVEDOR}'] and ({filtro_ids}) and "
                f"TimeCreated[@SystemTime>='{_iso(desde)}' and @SystemTime<='{_iso(ate)}']]]")
    return ["wevtutil", "qe", "System", f"/q:{consulta}", "/f:xml", "/c:500"]


def intervalos_espera(eventos, desde, ate):
    """Pares entrada→saída. Saída sem entrada: começou antes de `desde`.
    Entrada sem saída: continua até `ate` (consulta feita depois da rodada)."""
    intervalos, aberto = [], None
    for ev in eventos:
        quando = datetime.fromisoformat(ev["quando_utc"])
        if ev["id"] in EVENTOS_ENTRADA:
            if aberto is None:
                aberto = {"tipo": EVENTOS_ENTRADA[ev["id"]], "inicio": quando,
                          "evento_inicio": ev["id"]}
        elif ev["id"] in EVENTOS_SAIDA:
            if aberto is None:
                intervalos.append({"tipo": EVENTOS_SAIDA[ev["id"]], "inicio": desde,
                                   "evento_inicio": None, "fim": quando,
                                   "evento_fim": ev["id"], "inicio_antes_da_consulta": True})
            else:
                intervalos.append({**aberto, "fim": quando, "evento_fim": ev["id"]})
                aberto = None
    if aberto is not None:
        intervalos.append({**aberto, "fim": ate, "evento_fim": None, "sem_saida": True})
    return intervalos


def avaliar_espera_rodada(inicio, fim, executor=rodar, agora=None):
    """Invalida se algum intervalo de espera toca [inicio, fim]. Erro = não validada."""
    agora = agora or datetime.now(timezone.utc)
    desde = inicio - RETROSPECTO
    comando = consulta_wevtutil(desde, agora)
    codigo, saida, erro = executor(comando, 60)
    resultado = {"inicio_rodada_utc": inicio.isoformat(), "fim_rodada_utc": fim.isoformat(),
                 "consulta_desde_utc": desde.isoformat(), "consulta_ate_utc": agora.isoformat(),
                 "comando": comando, "codigo": codigo, "eventos": [], "intervalos_na_rodada": []}
    if codigo != 0:
        resultado.update(estado="erro_consulta", valida=False,
                         motivo=f"wevtutil falhou (código {codigo}): {(erro or '').strip()[:300]}")
        return resultado
    try:
        eventos = parsear_eventos_xml(saida)
    except (ET.ParseError, ValueError, AttributeError, TypeError) as exc:
        resultado.update(estado="erro_consulta", valida=False,
                         motivo=f"saída do wevtutil ilegível: {type(exc).__name__}: {exc}",
                         saida_bruta=(saida or "")[:2000])
        return resultado
    resultado["eventos"] = eventos
    tocam = [i for i in intervalos_espera(eventos, desde, agora)
             if i["inicio"] <= fim and i["fim"] >= inicio]
    resultado["intervalos_na_rodada"] = [
        {**i, "inicio": i["inicio"].isoformat(), "fim": i["fim"].isoformat()} for i in tocam]
    if tocam:
        descr = "; ".join(f"{i['tipo']} {i['inicio'].isoformat()} → {i['fim'].isoformat()} "
                          f"(eventos {i['evento_inicio']}→{i['evento_fim']})" for i in tocam)
        resultado.update(estado="espera_durante_rodada", valida=False,
                         motivo=f"Windows em espera durante a rodada: {descr}")
    else:
        resultado.update(estado="sem_espera", valida=True, motivo="")
    return resultado
