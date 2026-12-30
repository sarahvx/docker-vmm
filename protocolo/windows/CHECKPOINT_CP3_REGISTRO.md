# Checkpoint CP3 — registro da execução (smoke do kit Redis)

Roteiro: [CHECKPOINT_CP3_SMOKE_REDIS.md](CHECKPOINT_CP3_SMOKE_REDIS.md).
**Não é piloto de capacidade nem dado oficial.** Fonte: [RELATADO pela autora];
as evidências ficam em `%USERPROFILE%\evidencias_windows\CP3_<data>_<hora>\` e
não vão para o repositório.

## Resultado

**CP3 ACEITO no W-DVMM**, com o kit do commit **28ff3c4** (inclui a correção
do coletor exigida como pré-requisito do CP3).

| Item | Registro |
|---|---|
| Backend | W-DVMM (o roteiro previa W-WSL2 em R1; a autora fez o CP3 no W-DVMM) |
| Commit do kit | 28ff3c4 |
| Imagens Redis | carregadas no W-DVMM com os mesmos IDs do Linux (DECISOES_WINDOWS.md, 8.5) |
| Critérios de aceite 1–8 | aceitos pela autora [PENDENTE: copiar de `testes.txt`, `sessao_piloto.json` e `rodadas.csv` os valores de cada critério] |

## 1ª tentativa — barrada pelo freio de memória

- A primeira tentativa foi **barrada pelo freio de memória** e não valeu
  [PENDENTE: pasta, horário e RAM disponível do Windows no momento].
- **Defeito 1 — mensagem:** o freio que parou a tentativa era da **RAM do
  host** (Windows), mas a mensagem da escalada dizia "FREIO DE MEMÓRIA do
  driver (VM abaixo do limite)". O texto vem de `redis_capacidade.avaliar_nivel`
  (código do Linux, não alterado), que atribui todo freio à VM.
- **Defeito 2 — código de saída:** o kit terminou com **código 0** apesar da
  rodada inválida (o kit Sysbench tinha o mesmo comportamento).

## Correções (commit seguinte a 28ff3c4)

- Kit Redis: o freio do host tem classe própria (`FreioMemoriaHost`) e a
  rodada registra `origem_freio` (`host` ou `vm`); quando a origem é o host, a
  mensagem da escalada passa a ser "FREIO DE MEMÓRIA do host (RAM disponível do
  Windows abaixo do limite)". O freio da VM mantém a mensagem original.
- Kits Redis e Sysbench: código de saída diferente de 0 quando há rodada
  inválida ou escalada interrompida; `codigo_saida` e o significado ficam no
  `sessao_piloto.json`. Códigos em `scripts/windows/codigos_saida_win.py`:

| Código | Significado |
|---|---|
| 0 | Todos os N pedidos rodaram, todas as rodadas válidas, backend e versão iguais no início e no fim |
| 2 | Pré-condição recusada antes de qualquer rodada |
| 3 | Houve rodada inválida (freio, espera do Windows, falha de workload ou de instrumentação) |
| 4 | Escalada interrompida sem rodada inválida (freio de RAM do host antes do próximo N; no Redis, N reprovado pelo critério de capacidade com rodada válida) |
| 5 | Backend ou versão do Docker Desktop diferentes no fim da sessão |
| 130 | Parada segura (Ctrl+C/CTRL_BREAK) |

Prioridade quando há mais de um caso: 130, 3, 5, 4. Com isso, no roteiro do
CP3, o critério 4 ("rodada N = 1 válida, com código de saída 0") e o critério 8
(código 130) continuam valendo; uma rodada barrada por freio passa a sair com 3.

## Pendências

- Valores de cada critério de aceite e dados da 1ª tentativa (acima).
- CP3 no W-WSL2: [PENDENTE: decisão da autora se é necessário].
