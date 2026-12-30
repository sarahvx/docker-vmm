"""Códigos de saída dos kits de piloto Windows (Sysbench e Redis).

Um piloto só sai com 0 se rodou TODOS os N pedidos e todas as rodadas são
válidas. Antes (até 28ff3c4) o kit saía com 0 mesmo com rodada inválida ou com a
escalada interrompida (CP3, W-DVMM).

| Código | Significado |
|---|---|
| 0 | Todos os N pedidos rodaram; todas as rodadas válidas; backend e versão iguais no início e no fim. |
| 2 | Pré-condição recusada antes de qualquer rodada (backend, versão, imagens, contexto, energia, argumentos). |
| 3 | Houve rodada inválida (inclui freio de memória, espera do Windows, falha de workload ou de instrumentação); a escalada parou nela. |
| 4 | Escalada interrompida sem rodada inválida (freio de RAM do host antes do próximo N; no Redis, N reprovado pelo critério de capacidade com a rodada válida). |
| 5 | Backend ou versão do Docker Desktop diferentes no fim da sessão. |
| 130 | Parada segura (Ctrl+C/CTRL_BREAK). |

Se mais de um caso acontecer, vale o primeiro desta ordem: 130, 3, 5, 4.
"""
OK = 0
PRE_CONDICAO = 2
RODADA_INVALIDA = 3
ESCALADA_INTERROMPIDA = 4
BACKEND_MUDOU = 5
INTERROMPIDO = 130

SIGNIFICADO = {
    OK: "todos os N rodaram e todas as rodadas são válidas",
    PRE_CONDICAO: "pré-condição recusada",
    RODADA_INVALIDA: "houve rodada inválida",
    ESCALADA_INTERROMPIDA: "escalada interrompida sem rodada inválida",
    BACKEND_MUDOU: "backend ou versão do Docker Desktop mudou na sessão",
    INTERROMPIDO: "parada segura (Ctrl+C)",
}


def codigo_saida(sessao, *, interrompido=False):
    """Código final da sessão, pela ordem 130, 3, 5, 4, 0."""
    rodadas = sessao.get("rodadas") or []
    if interrompido:
        return INTERROMPIDO
    if any(not r.get("valida") for r in rodadas):
        return RODADA_INVALIDA
    if sessao.get("mesmo_backend_e_versao") is False:
        return BACKEND_MUDOU
    if sessao.get("parada") or len(rodadas) < len(sessao.get("niveis") or []):
        return ESCALADA_INTERROMPIDA
    return OK


def registrar(sessao, codigo):
    sessao["codigo_saida"] = codigo
    sessao["codigo_saida_significado"] = SIGNIFICADO[codigo]
    return codigo
