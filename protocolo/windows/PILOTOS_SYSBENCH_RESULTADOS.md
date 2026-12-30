# Pilotos de capacidade do Sysbench no Windows — registro (30/12/2026)

**NÃO OFICIAL.** Pilotos de capacidade (Etapa B, W7): sem protocolo congelado,
sem gate de baseline, sem calibração. Servem só para escolher os níveis de N.
Nenhum número daqui entra em resultado, gráfico ou comparação. Os valores de
eps são o diagnóstico `eps_agregado_medio_diagnostico` do kit
(`scripts/windows/piloto_sysbench_win.py`), média dos relatórios 11..70.

Fonte: [RELATADO pela autora]. As pastas `PILOTO_sysbench_*` ficam em
`%USERPROFILE%\evidencias_windows\pilotos\` e não vão para o repositório
(`resultados/` e `dados/` são só do Linux). Campos marcados [PENDENTE] devem ser
copiados do `sessao_piloto.json` de cada sessão.

Kit usado nos pilotos: commit 1426bcb (antes das correções de energia, espera,
CPU por processo e coletor). Com esse kit:

- `valida=true` não considerava espera do Windows nem interferência externa;
- a suficiência amostral do host era só registrada no Sysbench (não entra em
  `valida`), e podia reprovar por um defeito do coletor (contador de uma CPU
  lógica que volta), corrigido depois — ver DECISOES_WINDOWS.md, seção 7, e
  `scripts/windows/coletor_win.py`.

## 1. W-WSL2 — descartado por espera moderna

| N | eps (diag.) | `valida` do kit | Situação |
|---|---|---|---|
| 1 | [PENDENTE] | [PENDENTE] | [PENDENTE: conferir se a rodada terminou antes de 11:43:23] |
| 4 | [PENDENTE] | [PENDENTE] | [PENDENTE: idem] |
| 16 | [PENDENTE] | **true** | **Descartada:** Windows em espera moderna durante a rodada |
| 64 | [PENDENTE] | [PENDENTE] | **Descartada:** espera moderna durante a rodada |

- Log System: Kernel-Power **506** (entrada na espera moderna) às **11:43:23**
  e **507** (saída) às **12:05:24**, hora local.
- Causa provável [HIPÓTESE]: tela desligando por inatividade na tomada
  (`SetThreadExecutionState` do kit não impede isso). Correção nos kits:
  recusa se tela/suspensão na tomada ≠ Nunca ou na bateria, e consulta
  Kernel-Power 42/107/506/507 por rodada (DECISOES_WINDOWS.md, seção 6).
- CPU do host em N=16 no W-WSL2: **4,1** CPUs lógicas equivalentes
  [PENDENTE: confirmar de qual execução veio; se da rodada com espera, o valor
  não serve de referência].

## 2. W-DVMM — N=16: rodada original e repetições

| Execução | N | eps (diag.) | CPU do host (CPUs lógicas eq.) | `valida` do kit | Observação |
|---|---|---|---|---|---|
| Original | 16 | **9.375** | **6,1** | true | Atividade do Instalador de Módulos do Windows |
| Repetição 1 | 16 | 10.508 | [PENDENTE] | [PENDENTE] | |
| Repetição 2 | 16 | 10.612 | [PENDENTE] | [PENDENTE] | |
| Repetição 3 | 16 | 10.501 | [PENDENTE] | [PENDENTE] | |

Demais N do W-DVMM: [PENDENTE].

Observações:

- A rodada original fica **registrada como foi** (`valida=true` pelo kit). Não
  há critério de interferência fixado antes dela, e ela **não é descartada pela
  vazão**: a diferença para as repetições não é critério (DECISOES_WINDOWS.md,
  7.1, princípio 1). O que existe a favor da interferência é só o uso do host
  (6,1 CPUs lógicas e o Instalador de Módulos), sem medida por processo,
  porque o kit 1426bcb não a gravava.
- A diferença 6,1 × 4,1 CPUs lógicas não separa interferência externa de custo
  próprio do backend; a partir do commit desta correção, cada rodada grava
  `cpu_processos.json` (tempo de CPU por processo no início e no fim da
  janela, 15 maiores) para essa separação.
- Para W7, a escolha dos níveis de N é da autora; este registro não sugere
  usar nem descartar nenhuma das execuções.

## 3. O que repetir

- W-WSL2: o piloto inteiro, com o kit corrigido (energia, espera, coletor).
- W-DVMM: [PENDENTE: decisão da autora] repetir também com o kit corrigido,
  para ter `cpu_processos.json` e a suficiência amostral sem o defeito do
  coletor nos dois backends.
