# Pilotos de capacidade do Redis no Windows — registro

**NÃO OFICIAL.** Pilotos de capacidade (Etapa B, W7): sem protocolo congelado,
sem gate de baseline. Servem só para escolher os níveis de N. Nenhum número
daqui entra em resultado, gráfico ou comparação. Fonte: [RELATADO pela autora];
a pasta `PILOTO_redis_*` fica em `%USERPROFILE%\evidencias_windows\pilotos\` e
não vai para o repositório.

## W-DVMM

- Kit: commit **28ff3c4**. Roteiro: [PILOTOS_REDIS.md](PILOTOS_REDIS.md).
- Imagens Redis com os mesmos IDs do Linux (DECISOES_WINDOWS.md, 8.5).

| N (pares) | Válida | GET/s agregado | RAM livre mínima do host (%) | Latência |
|---|---|---|---|---|
| 1 | sim | 98.243 | 44,17 | `confiavel = False` |
| 4 | sim | 169.601 | 42,91 | `confiavel = False` |
| 16 | sim | 174.620 | 38,10 | `confiavel = False` |
| 32 | sim | 110.985 | 27,74 | `confiavel = False` |

- **Latência:** não confiável em todas as rodadas pelo defeito herdado do
  Linux (leitura do `.hgrm` em vez da tabela `.txt`; DECISOES_WINDOWS.md,
  seção 9). Corrigido no kit Windows depois de 28ff3c4. Para este piloto:
  rodar o recálculo somente leitura e registrar aqui o p99 agregado
  [PENDENTE]:
  ```powershell
  $p = Get-ChildItem (Join-Path $env:USERPROFILE "evidencias_windows\pilotos") -Directory -Filter "PILOTO_redis_W-DVMM_*" | Sort-Object Name | Select-Object -Last 1
  .\.venv\Scripts\python -B -m scripts.windows.recalcular_latencia_win $p.FullName
  ```
- RAM livre mínima do host: porcentagem da RAM total do Windows disponível no
  pior momento da rodada, segundo o kit.
- Com o kit de 28ff3c4, o código de saída não refletia rodada inválida; aqui
  todas as rodadas foram válidas, então isso não afeta o registro.

## W-WSL2

[PENDENTE].
