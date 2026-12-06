# Contexto do projeto para a sessão de desenvolvimento remota (branch `redis`)

Resumo das regras locais do projeto, que não são versionadas, para quem
desenvolve fora do notebook de medição. Estado em 06/12/2026. Detalhes do
Redis: `protocolo/redis_contexto.md`. Protocolo do Sysbench:
`protocolo/PROTOCOLO_SYSBENCH.md`.

## 1. Papéis

- **Operadora**: decide e executa manualmente tudo o que mede. Nenhum agente
  mede.
- **Agente de implementação local** (no notebook): código, documentação,
  verificação estática e análise depois da coleta, só no branch do Sysbench.
- **Sessão remota** (este contexto): desenvolve o Redis no branch `redis`.
  Não mede, não roda Docker e não toca nos dados.
- **Revisor independente**: revisa o que a operadora cola. Quando pedirem
  "para o revisor", entregar o código inline, numerado e com SHA-256.

## 2. Regra do branch `redis`

- **Nunca** alterar `scripts/host_monitor.py` nem `scripts/baseline.py`: a
  campanha Sysbench confere o SHA-256 dos dois (tag
  `pre-k8-codigo-congelado-2`).
- Mexer **o mínimo possível** em `scripts/orchestrator.py` e
  `scripts/lancar_sessao.sh`. Preferir módulos novos (`scripts/redis_*.py`).
  Se for inevitável mudar o orchestrator, a mudança deve ser pequena, isolada,
  testada e justificada no commit.
- O merge do `redis` só acontece **depois do fim da campanha Sysbench**, com
  a aprovação da operadora e do revisor.
- `dados/`, `config/propostas/`, `config/limiares_*.json` e
  `config/historico/` nunca vão para o Git.

## 3. Regras invioláveis (adaptadas)

1. Nada de Docker, sudo, pilotos, sessões ou sorteio sem autorização
   explícita da operadora para aquele comando.
2. Nunca `swapoff -a`.
3. Congelamento do Sysbench, como na seção 2. Depois do 1º K=8 oficial,
   nenhuma mudança de código no caminho de execução do Sysbench até o fim da
   campanha.
4. Git:
   - commits pequenos e temáticos (`docs:`, `fix:`, `test:`, `feat:`, `chore:`);
   - nunca `git add -A` nem `git add .`;
   - nunca merge, rebase, amend, `reset --hard`, force, clean ou `stash drop`;
   - nunca apagar tags;
   - push só com autorização;
   - mostrar `git diff --stat` antes de cada commit;
   - não mencionar ferramentas de assistência em código, docs ou commits.
5. Worktree limpa antes de qualquer medição.
6. Não inventar dados, versões ou referências. Usar os rótulos [VERIFICADO],
   [RELATADO], [HIPÓTESE], [PROPOSTA] e [PENDENTE].
7. Antes de mudança importante, analisar o impacto no protocolo e perguntar.
8. Depois de qualquer mudança de código ou teste, rodar
   `python3 -B -W error::ResourceWarning -m unittest discover -s tests -q` e
   reportar a contagem.

## 4. Desenho experimental (Sysbench, em vigor)

- **Hardware:** um notebook (i7-1255U: CPUs 0–3 são 2 P-cores com HT, 4–11
  são E-cores), ~11 GiB de RAM, Ubuntu. VM do Docker: 4 vCPU, ~4 GiB, 1 GiB
  de swap.
- **Backends:** L-DVMM (Docker Desktop + Docker VMM) e L-QEMU (Docker Desktop
  + QEMU/KVM). O Windows está congelado.
- **Fator:** N containers simultâneos. Unidade experimental: a rodada.
  30 repetições válidas por condição.
- **Sysbench CPU:**
  - 1 thread por container, `--cpu-max-prime=10000 --events=0
    --report-interval=1 --time=72`;
  - janela analisada de [11s] a [70s];
  - agregado = soma por índice entre os workers;
  - métrica da rodada = média dos 60 agregados.
- **Rodada nominal de 125 s:** 20 s de baseline + 3 s + 72 s de carga + 30 s
  de recuperação. Baseline de sessão: 60 s.
- **Sessões ABBA** (sorteadas com S = 20261206): 1 L-DVMM, 2 L-QEMU,
  3 L-QEMU, 4 L-DVMM. Cada uma tem 15 blocos aleatorizados, com sementes S+1
  a S+4.
- **[PENDENTE] Plano novo:** N alto (cerca de 5 níveis, escolhidos depois de
  um piloto de capacidade), mantendo as 30 repetições e as durações. Precisa
  de emenda declarada antes da sessão 1.

## 5. Calibração e gate (regra v1)

- **K=8:** 8 baselines de 60 s por backend.
- **6 métricas:**
  - CPU total média;
  - desvio da CPU total;
  - CPU lógica mais ocupada;
  - RAM disponível mínima;
  - swap-in e swap-out.
- **Limites:**
  - superior = máximo × 1,25 + folga (CPU +1 p.p.; swap +100 páginas);
  - RAM: inferior = mínimo × 0,90.
- **Aprovação:** só com 0 reprovações no leave-one-out, por uma pessoa
  (`aprovar_calibracao.py`).

## 6. Decisões D1–D23 (resumo)

- **Gate e calibração**
  - **D1:** o gate é sanidade operacional, não teste estatístico.
  - **D2:** aprovar só com LOO 0/8.
  - **D3:** aprovação explícita e rastreável.
  - **D4:** K=8 por backend com identidade de código.
- **Ambiente e preparação**
  - **D5:** preflight oficial antes de cada K=8 e de cada sessão.
  - **D6:** K=8 e baselines substituem o repouso antigo.
  - **D10:** piloto funcional do L-QEMU antes da 1ª sessão desse backend.
  - **D11:** congelamento com checagem de SHA.
  - **D12:** Resource Saver inativo.
  - **D13:** teste de Ctrl+C real com registro do sinal.
  - **D14:** A = L-DVMM, B = L-QEMU.
  - **D15:** `--backend` obrigatório.
  - **D16:** **substituída**: os dois backends ficam preparados antes da
    sessão 1.
- **Execução e análise**
  - **D7:** nenhuma exclusão por resultado.
  - **D8:** swap absoluto não é métrica.
  - **D9:** overhead do coletor medido depois da campanha.
  - **D17:** `--repeticoes` = número de blocos.
  - **D18:** reboot limpo antes de cada sessão e de cada K=8.
  - **D19:** S = 20261206.
  - **D20:** plano de análise congelado.
  - **D21:** reserva e substituições:
    - só critério técnico invalida;
    - sessão de continuação;
    - até 3 blocos extras;
    - inválidas acima de 10 % param a campanha;
    - todas as tentativas são reportadas.
  - **D22:** frequência e temperatura não são amostradas.
  - **D23:** parar com um único Ctrl+C ou `kill -INT`.

## 7. Emendas

- **Emenda 1** (antes de qualquer dado):
  - 300 s de espera depois do Docker ficar "running", antes de todo preflight;
  - o `docker run --version` da captura só depois dos pilotos.
- **Emenda 2** (antes de qualquer dado de sessão):
  - no máximo 2 tentativas de K=8 por backend;
  - a tentativa reprovada é preservada e reportada;
  - mitigação de tela (sem escurecer nem bloquear), exigida pelo checklist a
    partir de quando a operadora a aplicar.

## 8. Ambiente durante as medições

- Boot limpo e um só terminal aberto: nenhum editor, agente ou navegador.
- Nenhuma VM de outro hipervisor; módulo do VirtualBox descarregado.
- Carregador ligado, perfil `balanced`, sem suspensão, tampa aberta.
- Resource Saver inativo.
- Notebook quieto durante a coleta.

## 9. Estado em 06/12/2026

- Protocolo Sysbench congelado (tag `protocolo-sysbench-congelado`), com as
  emendas 1 e 2 (tags próprias).
- Sorteio feito: ABBA.
- K=8 do L-DVMM, tentativa 1: **calibração reprovada** (LOO 1/8), causa
  provável o bloqueio de tela. A tentativa 2 está pendente.
- Ainda não houve sessão oficial.
- Redis: protótipo funcional (seção 6 de `redis_contexto.md`); desenho
  científico pendente.
