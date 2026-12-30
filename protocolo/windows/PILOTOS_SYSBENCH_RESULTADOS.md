# Pilotos de capacidade do Sysbench no Windows — registro (30/12/2026)

**NÃO OFICIAL.** Pilotos de capacidade (Etapa B, W7): sem protocolo congelado,
sem gate de baseline, sem calibração. Servem só para escolher os níveis de N.
Nenhum número daqui entra em resultado, gráfico ou comparação. Os valores de
eps são o diagnóstico `eps_agregado_medio_diagnostico` do kit
(`scripts/windows/piloto_sysbench_win.py`), média dos relatórios 11..70.

Fonte: [RELATADO pela autora]. As pastas `PILOTO_sysbench_*` ficam em
`%USERPROFILE%\evidencias_windows\pilotos\` e não vão para o repositório
(`resultados/` e `dados/` são só do Linux).

Kit usado: [PENDENTE: o commit de cada sessão, registrado no
`sessao_piloto.json`]. Com o kit dos pilotos:

- `valida=true` não considerava espera do Windows nem interferência externa
  (essas verificações entraram depois, em 8ae955e e 967905c);
- a suficiência amostral do host é só registrada no Sysbench (não entra em
  `valida`);
- a CPU do host lida pelo coletor é provisória (seção 3).

## 1. W-WSL2

### 1.1 Primeira execução — descartada por espera moderna

| N | Situação |
|---|---|
| 16 | **Descartada:** Windows em espera moderna durante a rodada; o kit marcou `valida=true` |
| 64 | **Descartada:** espera moderna durante a rodada |

- Log System: Kernel-Power **506** (entrada na espera moderna) às **11:43:23**
  e **507** (saída) às **12:05:24**, hora local.
- Causa provável [HIPÓTESE]: tela desligando por inatividade na tomada
  (`SetThreadExecutionState` do kit não impede isso). Correção nos kits:
  recusa se tela/suspensão na tomada ≠ Nunca ou na bateria, e consulta
  Kernel-Power 42/107/506/507 por rodada (DECISOES_WINDOWS.md, seção 6).
- Os valores dessa execução não são usados.

### 1.2 Execução válida

| N | eps (diag.) | `valida` do kit |
|---|---|---|
| 1 | 3.738,013 | true |
| 4 | 10.968,685 | true |
| 16 | 10.669,47 | true |
| 64 | 10.282,086 | true |

- CPU do host em N=16 (rodada das **12:10**): **4,1** CPUs lógicas
  equivalentes — **provisório** (ver seção 3).

## 2. W-DVMM — N=16: rodada original e repetições

| Execução | N | eps (diag.) | CPU do host (CPUs lógicas eq.) | `valida` do kit | Observação |
|---|---|---|---|---|---|
| Original | 16 | **9.375** | **6,1** (provisório) | true | Atividade do Instalador de Módulos do Windows |
| Repetição 1 | 16 | 10.508 | — | true | |
| Repetição 2 | 16 | 10.612 | — | true | |
| Repetição 3 | 16 | 10.501 | — | true | |

Observações:

- A rodada original fica **registrada como foi** (`valida=true` pelo kit). Não
  havia critério de interferência fixado antes dela, e ela **não é descartada
  pela vazão**: a diferença para as repetições não é critério
  (DECISOES_WINDOWS.md, 7.1, princípio 1). O indício de interferência é só o
  uso do host (6,1 CPUs lógicas, valor provisório, e o Instalador de Módulos),
  sem medida por processo, porque o kit 1426bcb não a gravava.
- Para W7, a escolha dos níveis de N é da autora; este registro não sugere
  usar nem descartar nenhuma das execuções.

## 3. CPU do host: valores provisórios

As 6,1 (W-DVMM) e 4,1 (W-WSL2) CPUs lógicas equivalentes vêm do coletor dos
pilotos, que lê os tempos por CPU do Windows. Nesses dados o tempo ocioso por
CPU recuou de 0,016 a 3,375 s entre leituras (N=1: 35/72 e 27/72 amostras com
recuo), e a correção 967905c (corte em zero) pode inflar ou reduzir a
ocupação (DECISOES_WINDOWS.md, seção 8). Por isso os dois valores são
**provisórios** e não servem para comparar os backends nem para o critério de
interferência, até o CP2b
([CHECKPOINT_CP2b_DIAGNOSTICO_CPU.md](CHECKPOINT_CP2b_DIAGNOSTICO_CPU.md))
definir o método de medida.

## 4. Repetição

Decisão da autora: **não é preciso repetir** estes pilotos. A primeira
execução do W-WSL2 (com espera moderna) fica descartada e registrada; os
valores de vazão acima são os pilotos de referência para W7.
