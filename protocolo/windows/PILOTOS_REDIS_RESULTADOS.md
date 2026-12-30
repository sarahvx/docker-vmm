# Pilotos de capacidade do Redis no Windows — registro

**NÃO OFICIAL.** Pilotos de capacidade (Etapa B, W7): sem protocolo congelado,
sem gate de baseline. Servem só para escolher os níveis de N. Nenhum número
daqui entra em resultado, gráfico ou comparação. Fonte: [RELATADO pela autora];
a pasta `PILOTO_redis_*` fica em `%USERPROFILE%\evidencias_windows\pilotos\` e
não vai para o repositório.

**W7 do Redis aprovada pela autora a partir destes pilotos: N = 1, 4, 16, 32
pares** (DECISOES_WINDOWS.md, seção 10.4).

**Ressalva comum (CPU por processo):** no kit 28ff3c4, o total de CPU por
processo incluía o pid 0 ("System Idle Process", tempo ocioso) e dava sempre
~12 CPUs lógicas; esse total não vale. Os valores **por processo** valem. A CPU
externa por rodada (DECISOES_WINDOWS.md, 10.2) só é gravada a partir do commit
seguinte; para estes pilotos, ela pode ser lida dos `cpu_processos.json`
(leituras completas de início e fim) [PENDENTE: recálculo, se a autora quiser].

## W-DVMM

- Kit: commit **28ff3c4**. Roteiro: [PILOTOS_REDIS.md](PILOTOS_REDIS.md).
- Imagens Redis com os mesmos IDs do Linux (DECISOES_WINDOWS.md, 8.5).

| N (pares) | Válida | GET/s agregado | RAM livre mínima do host (%) | p50 / p99 agregados (ms, recálculo) |
|---|---|---|---|---|
| 1 | sim | 98.243 | 44,17 | 0,15 / 0,37 |
| 4 | sim | 169.601 | 42,91 | 0,31 / 1,14 |
| 16 | sim | 174.620 | 38,10 | 1,14 / 4,32 |
| 32 | sim | 110.985 | 27,74 | 3,87 / 15,23 |

- **Latência:** no piloto saiu `confiavel = False` em todas as rodadas pelo
  defeito herdado do Linux (leitura do `.hgrm`; DECISOES_WINDOWS.md, seção 9).
  Os valores da tabela vêm do **recálculo somente leitura**
  (`recalcular_latencia_win.py`, commit 26d6f38), **confiável nas 4 rodadas**
  (conferências contra o JSON do memtier e o `ops_get` aprovadas), executado
  **duas vezes com o mesmo resultado** [RELATADO pela autora]. Os originais
  não foram alterados. Vale a ressalva de CPU externa abaixo para N = 1, 4 e 32.
- RAM livre mínima do host: porcentagem da RAM total do Windows disponível no
  pior momento da rodada, segundo o kit.
- Com o kit de 28ff3c4, o código de saída não refletia rodada inválida; aqui
  todas as rodadas foram válidas, então isso não afeta o registro.
- **Ressalva — CPU externa:** o `msedgewebview2.exe` gastou **1,896 / 1,692 /
  0,089 / 2,811** CPUs lógicas em N = 1 / 4 / 16 / 32 (leituras de CPU por
  processo do kit). Com o limite provisório da [PROPOSTA] da seção 10.3
  (0,5 CPU lógica), as rodadas N = 1, 4 e 32 seriam inválidas por ambiente; o
  critério **não estava em vigor** e não foi aplicado. A rodada não é
  descartada pela vazão.
- **Repetição:** o piloto W-DVMM **será repetido como diagnóstico**, com o
  kit atual (CPU externa gravada). O original **fica registrado como está**,
  sem substituição.

## W-WSL2

- Feito em **30/12/2026 às 16:34**, com o kit do commit **28ff3c4** (de
  propósito, o mesmo do W-DVMM). Código de saída **0**, sem
  `--aceitar-imagem-diferente`.
- **Imagens:** IDs iguais aos do Linux, confirmados pela lógica do kit
  (DECISOES_WINDOWS.md, 10.5).

| N (pares) | Válida | GET/s agregado | RAM livre mínima do host (%) | Sobreposição (ms) | p50 / p99 agregados (ms, recálculo) |
|---|---|---|---|---|---|
| 1 | sim | 116.015 | 45,14 | 60.001 | 0,14 / 0,24 |
| 4 | sim | 193.515 | 47,29 | 59.995 | 0,29 / 0,94 |
| 16 | sim | 169.915 | 45,06 | 59.939 | 1,12 / 4,74 |
| 32 | sim | 139.178 | 40,66 | 59.879 | 2,94 / 12,54 |

- **CPU externa:** o `msedgewebview2.exe` **não aparece** entre os 5 maiores
  consumos em nenhuma rodada [RELATADO].
- **Latência:** no piloto, `confiavel = False` pelo defeito do `.hgrm`
  (DECISOES, 9.1). Os valores da tabela vêm do recálculo somente leitura
  (commit 26d6f38), **confiável nas 4 rodadas**, executado duas vezes com o
  mesmo resultado [RELATADO pela autora].
- Os valores de GET/s e de latência dos dois backends não são comparados aqui: são pilotos,
  e o W-DVMM tem a ressalva de CPU externa.
