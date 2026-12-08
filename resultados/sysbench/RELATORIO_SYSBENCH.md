# Relatório técnico — Sysbench CPU no Linux: Docker VMM (L-DVMM) e QEMU (L-QEMU)

**Trabalho:** Avaliação experimental de desempenho do Docker VMM (TCC, IFPB).
**Equipe:** Augusto Emanuel, Kauê Luan e Sarah Ferreira.
**Coleta:** 06/12/2026 a 07/12/2026. **Versão do relatório:** 07/12/2026.

**Convenções**
- Cada seção de resultados traz uma nota de **proveniência** com o script, o commit e os arquivos de onde saem os números.
- Nenhum número foi digitado ou recalculado à mão.
- Diferenças são sempre **L-DVMM − L-QEMU**. A diferença relativa usa o L-QEMU como referência.
- Números decimais usam vírgula; separador de milhar é ponto.
- Afirmações não testadas pelos dados levam o rótulo **[HIPÓTESE]**.

## Resumo

Com 240 rodadas válidas em 4 sessões ABBA e N = 1, 4, 16 e 64 containers simultâneos, o desempenho de CPU foi praticamente igual nos dois backends.

**Desempenho**
- A diferença no EPS agregado foi de 0,05 % com N=1 e de 0,66 a 0,84 % a favor do L-DVMM com N ≥ 4.
- Essa diferença é menor que a variação entre sessões do mesmo backend (1,8 a 2,6 %).
- Ela não passou nos testes corrigidos para comparações múltiplas.

**Escalabilidade**
- Foi igual nos dois backends: ×3,6 de N=1 para N=4, depois queda de 5,8 a 5,9 % até N=64.

**CPU do host**
- Equivalente, com diferença de até 0,06 p.p.

**RAM disponível do host**
- É a única diferença grande e reprodutível.
- De N=1 para N=64, o L-DVMM perdeu 620 a 740 MiB, contra 47 a 88 MiB no L-QEMU.

**Escopo**
- Um notebook, uma VM de 4 vCPU e uma carga só de CPU.

## 1. Objetivo e questões

O objetivo é comparar dois backends de virtualização do Docker Desktop no Linux, com uma carga de CPU executada em N containers simultâneos:
- **L-DVMM:** Docker Desktop com Docker VMM;
- **L-QEMU:** Docker Desktop com QEMU/KVM.

São três perguntas:
- **Comparação primária de desempenho:** dentro de cada N, o EPS agregado (eventos por segundo do Sysbench, somados entre os containers) difere entre os backends?
- **RQ3 — recursos do host:** a CPU total, a CPU por CPU lógica, a RAM disponível e o swap do host, na janela de carga, diferem entre os backends?
- **RQ4 — escalabilidade:** como o EPS agregado e as métricas do host mudam com N, de 1 a 64, dentro de cada backend?

O protocolo e o plano de análise foram congelados antes da coleta ([`protocolo/sysbench/PROTOCOLO_SYSBENCH.md`](../../protocolo/sysbench/PROTOCOLO_SYSBENCH.md)). A análise da seção 7 segue esse plano. As análises da seção 8 não foram pré-registradas.

## 2. Ambiente

| Item | Valor |
|---|---|
| Notebook | Lenovo IdeaPad 1-15IAU7, Intel Core i7-1255U: CPUs lógicas 0–3 = 2 P-cores com HT; 4–11 = E-cores. Cerca de 11 GiB de RAM |
| Sistema do host | Ubuntu, kernel 7.0.0-44-generic; Python 3.14.4 |
| Energia | Carregador ligado; perfil `balanced`; governor `powersave` nos 12 CPUs; turbo permitido (`no_turbo` = 0) |
| Docker Desktop | 4.99.0 (245822); cliente 29.10.0; engine 29.9.3; containerd v2.4.2; runc 1.5.2 |
| VM do Docker | Kernel 7.0.14-linuxkit e 4 vCPU nos dois backends; memória total informada pelo Docker de 3,87 GiB (L-DVMM) e 3,81 GiB (L-QEMU); 1 GiB de swap configurado |
| Backends | L-DVMM: opção Docker VMM; L-QEMU: opção QEMU (um único processo `qemu-system-x86_64`) |
| Imagem | `dockervmm-benchmark:1.0`, ID `sha256:398307c0d1278fa1f03cc20413190a10cc5039f6d9a50f0ab0883b8255b285f5` |
| Sysbench | 1.0.20 (dentro da imagem, registrado nos dois backends) |
| Código do experimento | Commit `1935767` (tag `campanha-sysbench-concluida`), registrado na captura de ambiente de cada sessão |

**Proveniência:** capturas `ambiente_*` (campos `CPUs`, `Total Memory` e `Kernel Version` do `docker info` em todas as 8 capturas) e manifestos de imagem e engine (`dados/manifestos/`), resumidos no `MANIFESTO.md` do pacote de dados da campanha.

## 3. Desenho experimental

- **Fator:** N = número de containers simultâneos, com níveis 1, 4, 16 e 64 (emenda 3, D24). A progressão ×4 vai de 1 container até 16 containers por vCPU.
- **Unidade experimental:** a rodada. Workers e amostras por segundo não são repetições.
- **Repetições:** 30 rodadas válidas por condição (backend × N): 2 backends × 4 N × 30 = 240 rodadas válidas.
- **Sessões:** 4 sessões, 2 por backend, cada uma depois de um reboot limpo (D18).
  - A ordem foi sorteada entre ABBA e BAAB, com semente mestra S = 20261206, uma única vez e antes de qualquer dado.
  - O resultado foi **ABBA**: S1 e S4 = L-DVMM; S2 e S3 = L-QEMU (commit `1595086`, [`protocolo/sysbench/planejamento_sorteio.md`](../../protocolo/sysbench/planejamento_sorteio.md)).
- **Blocos aleatorizados:** cada sessão tem 15 blocos completos com N = 1, 4, 16 e 64, em ordem aleatória dentro do bloco, ou seja, 60 rodadas por sessão.
  - As sementes das sessões são S+1 a S+4 (20261207 a 20261210).
  - Continuações usariam S+10+k e blocos extras S+20+k (D21). Não houve nenhum dos dois.
- **Carga:** Sysbench CPU, 1 thread por container, com `--cpu-max-prime=10000 --events=0 --report-interval=1 --time=72`.
  - Os containers começam juntos, sincronizados por uma barreira `flock`.
  - Os relatórios [1s]–[10s] são descartados. A análise usa [11s]–[70s] (60 relatórios por worker, selecionados por índice).
- **Rodada nominal de 125 s:** 20 s de baseline do host, 3 s, 72 s de carga e 30 s de recuperação. Cada sessão começa com um baseline de sessão de 60 s.

| Sessão | Backend | Semente | Início (local, −03:00) | Fim | Rodadas | Válidas |
|---|---|---|---|---|---|---|
| S1 | L-DVMM | 20261207 | 06/12 17:56:37 | 06/12 20:08:22 | 60 | 60 |
| S2 | L-QEMU | 20261208 | 06/12 20:40:49 | 06/12 22:55:09 | 60 | 60 |
| S3 | L-QEMU | 20261209 | 06/12 23:10:13 | 07/12 01:24:30 | 60 | 60 |
| S4 | L-DVMM | 20261210 | 07/12 01:48:12 | 07/12 03:59:59 | 60 | 60 |

**Proveniência:** `protocolo/sysbench/sorteio_sessoes.json` e `resultado_sessao.json` de cada sessão, resumidos no `MANIFESTO.md` do pacote de dados.

## 4. Procedimento

- **Ambiente durante a medição:**
  - boot limpo e um só terminal aberto, sem outros aplicativos;
  - nenhuma VM de outro hipervisor, com o módulo do VirtualBox descarregado;
  - carregador ligado e suspensão bloqueada (`systemd-inhibit`, tampa aberta);
  - Resource Saver do Docker Desktop inativo (declarado com print antes de cada sessão);
  - escurecimento e bloqueio de tela desligados (emenda 2c);
  - notebook sem uso durante a sessão.
- **Espera de assentamento (emenda 1a):** depois que o Docker Desktop fica "running", espera de 300 s fixos antes do preflight de toda calibração e de toda sessão.
- **Checklist e preflight oficial:** antes de cada calibração e de cada sessão.
  - O checklist dos scripts de operação confere o backend ativo (pelos processos qemu), o Docker respondendo, a worktree limpa e a mitigação de tela.
  - O preflight (`scripts/preflight_ambiente.py`, só leitura do host) confere o Resource Saver, processos do VirtualBox, aplicativos pesados, o módulo do VirtualBox e a alimentação.
  - O orquestrador confere o backend detectado (D15) e o SHA-256 de `host_monitor.py` e `baseline.py` (D11).
- **Calibração K=8 e gate (D1–D3; regra v1):** são 8 baselines de 60 s por backend, cada um com reboot limpo e preflight.
  - Para cada uma das seis métricas, calcula-se um limite:
    - CPU total (média e desvio), CPU lógica mais ocupada e swap-in/swap-out: limite superior = máximo × 1,25 + folga (+1,0 p.p. para CPU; +100 páginas para swap);
    - RAM disponível mínima: limite inferior = mínimo × 0,90.
  - A calibração só é aprovada se o leave-one-out (LOO) tiver 0 reprovações.
  - O gate é uma verificação operacional de sanidade, aplicada ao baseline de sessão de 60 s. Não é um teste estatístico.

| Backend | K=8 aprovado | CPU total média ≤ | Desvio da CPU ≤ | CPU lógica mais ocupada ≤ | RAM disponível mínima ≥ | Swap-in / swap-out ≤ |
|---|---|---|---|---|---|---|
| L-QEMU | 06/12, pasta `20261206_164309_396953`; LOO 0/8 | 1,93 % | 1,54 p.p. | 3,13 % | 7.280.820 KiB | 100 / 100 páginas |
| L-DVMM | 06/12, pasta `20261206_172547_2c53cf` (tentativa 2); LOO 0/8 | 1,75 % | 1,52 p.p. | 3,26 % | 7.417.361 KiB | 100 / 100 páginas |

- **Coleta no host:** o `host_monitor.py` lê `/proc/stat`, `/proc/meminfo` e `/proc/vmstat` a cada 1 s, grava em CSV e registra os eventos da rodada.
  - A janela de análise do host vai de +10 s a +70 s depois do evento de início da carga, com 60 amostras em todas as 240 rodadas.
  - O "delta" de uma métrica do host é a média na janela menos a média no baseline de 20 s da mesma rodada.
- **Métricas da rodada:**
  - EPS agregado = soma, por índice de relatório, do EPS dos N workers, seguida da média dos 60 agregados;
  - EPS por worker = EPS agregado / N.
- **Testes de interrupção (D13, D23):** em cada backend houve um Ctrl+C real em primeiro plano e um `kill -INT` pelo launcher, com limpeza confirmada. Essas rodadas são de piloto e não entram na análise.
- **Piloto funcional do L-QEMU (D10):** 1 bloco com N = 1, 4, 16 e 64 antes da primeira sessão desse backend.

A operação passo a passo está em [`protocolo/sysbench/roteiro_sysbench.md`](../../protocolo/sysbench/roteiro_sysbench.md).

**Proveniência:** `config/limiares_L-QEMU.json` e `config/limiares_L-DVMM.json` (limites arredondados para 2 casas; RAM em KiB, como gravada), protocolo, seções 2, 4 e 8–10.

## 5. Critérios de validade e substituição

- **Rodada válida:** só um critério técnico pré-declarado invalida uma rodada, nunca o valor medido (D7, D21a). A rodada é válida quando o orquestrador registra `valida: true` **e** o verificador independente passa. Para o orquestrador ser válido, é preciso:
  - janela 11–70 completa em todos os workers;
  - nenhuma falha de workload, de instrumentação ou de infraestrutura;
  - limpeza confirmada;
  - coletor com código 0.

  O verificador independente (`scripts/verificar_agregado_independente.py`) recalcula o agregado a partir dos logs brutos.
- **Substituições (D21):**
  - (b) sessão interrompida → sessão de continuação no mesmo backend, só com os blocos restantes;
  - (c) condição com menos de 30 válidas → até 3 blocos extras por backend;
  - (d) todas as válidas entram;
  - (e) mais de 10 % de inválidas numa condição → parar e relatar como desvio;
  - (f) todas as tentativas são relatadas.
- **Resultado:**
  - 240 de 240 rodadas válidas;
  - nenhuma continuação e nenhum bloco extra;
  - `sha256sum -c` OK nas 4 sessões;
  - verificador independente OK nas 240 rodadas, com divergência de 0,000000;
  - o script de análise confere, em toda rodada, que a média dos 60 agregados é igual à soma das médias por worker.

| Backend | N=1 | N=4 | N=16 | N=64 | Total |
|---|---|---|---|---|---|
| L-DVMM (S1 e S4) | 30 | 30 | 30 | 30 | 120 |
| L-QEMU (S2 e S3) | 30 | 30 | 30 | 30 | 120 |

**Proveniência:** `scripts/analise_sysbench.py` (commit `3120295`), `contagem.csv`; saída do verificador independente no pacote de dados.

## 6. Pilotos de capacidade e escolha dos níveis

O plano original usava N = 1, 2, 4. Por orientação acadêmica, foram testados níveis altos.

O piloto de capacidade foi feito antes de qualquer calibração aprovada, com 1 rodada por N (8, 16, 32, 64 e 128) em cada backend e categoria piloto, sem gate.

| Backend | N | Válida | Workers 60/60 | Duração da rodada (s) | Logs + limpeza (s) | Skew de início (ms) | RAM disp. mín. do host (MiB) | Swap in/out |
|---|---|---|---|---|---|---|---|---|
| L-DVMM | 8 | sim | 8/8 | 127,3 | 0,5 | 1,5 | 7851 | 0/0 |
| L-DVMM | 16 | sim | 16/16 | 129,1 | 0,8 | 20,7 | 7723 | 0/0 |
| L-DVMM | 32 | sim | 32/32 | 133,1 | 1,6 | 40,8 | 7370 | 0/0 |
| L-DVMM | 64 | sim | 64/64 | 141,8 | 3,1 | 121,0 | 6881 | 0/0 |
| L-DVMM | 128 | **não** (falha de workload) | 127/128 | 160,3 | 6,1 | 583,7 | 5819 | 0/0 |
| L-QEMU | 8 | sim | 8/8 | 129,2 | 0,7 | 0,8 | 7741 | 0/0 |
| L-QEMU | 16 | sim | 16/16 | 132,3 | 1,0 | 24,7 | 7589 | 0/0 |
| L-QEMU | 32 | sim | 32/32 | 138,9 | 1,9 | 74,6 | 7340 | 0/0 |
| L-QEMU | 64 | sim | 64/64 | 152,5 | 3,7 | 244,0 | 6890 | 0/0 |
| L-QEMU | 128 | sim | 128/128 | 179,1 | 7,7 | 753,6 | 6043 | 0/0 |

- **N=128 no L-DVMM:** o worker 16 terminou com código 0, mas o relatório `[11s]` faltou e o `[12s]` veio duplicado (também `[13s]`/`[14s]`). Pela regra pré-declarada, a rodada é inválida (janela incompleta). O N=128 fica só como observação exploratória (n=1 por backend).
- **Escolha (D24):** N = 1, 4, 16, 64. O N=128 foi excluído por três motivos:
  - risco de passar de 10 % de inválidas e parar a campanha;
  - skew de início de 0,6 a 0,75 s;
  - rodadas de 160 a 179 s.
- **Recuperação (D25):** os 30 s de recuperação foram mantidos. No pior caso com N=64, a CPU do host voltou ao nível do baseline 7,1 s depois do fim da carga.

**Proveniência:** protocolo, seções 10.2–10.4 (tabelas de capacidade em `~/campanha_logs/capacidade_*.txt`, no pacote de dados).

## 7. Resultados pré-registrados

**Proveniência desta seção:** `scripts/analise_sysbench.py`, commit `3120295`.
- **Arquivos:** `resultados/sysbench/` (`tabelas.md`, `resumo_backend_N.csv`, `comparacoes_backend.csv`, `rq4_tendencia_N.csv`, `sessoes.csv`, `sessoes_diferencas.csv`, `skew.csv`, `cpu_logica.csv`).
- **Figuras:** regeneradas com o desenho atual no commit `7a5e18e`. Os CSV são idênticos byte a byte aos do commit `3120295`.
- **Método estatístico:**
  - IC 95% bootstrap percentil por rodada, com 10.000 reamostragens e semente 20261206;
  - Welch com correção de Holm (k = 4 por métrica);
  - Mann-Whitney só como sensibilidade.
- **Multiplicidade:** os IC **não** são corrigidos para as 4 comparações. A correção de Holm vale só para os p-valores.

### 7.1 Métrica primária: EPS agregado (eventos/s)

| N | L-DVMM: média [IC 95%] | L-QEMU: média [IC 95%] | Diferença [IC 95%] | Dif. relativa % [IC 95%] | Welch p (Holm) | Mann-Whitney p (Holm; sensibilidade) |
|---|---|---|---|---|---|---|
| 1 | 3.251,0 [3.248,7; 3.252,4] | 3.249,4 [3.246,0; 3.251,6] | 1,6 [−1,8; 5,5] | 0,05 [−0,06; 0,17] | 0,409 | 0,088 |
| 4 | 11.708,0 [11.668,6; 11.748,7] | 11.631,5 [11.577,6; 11.685,4] | 76,5 [9,2; 143,5] | 0,66 [0,08; 1,24] | 0,083 | 0,048 |
| 16 | 11.456,5 [11.405,8; 11.507,4] | 11.361,2 [11.308,1; 11.415,3] | 95,3 [20,5; 169,3] | 0,84 [0,18; 1,50] | 0,063 | 0,016 |
| 64 | 11.030,6 [10.981,5; 11.078,3] | 10.945,3 [10.891,9; 10.999,8] | 85,2 [14,3; 158,1] | 0,78 [0,13; 1,45] | 0,083 | 0,020 |

- **N=1:** diferença de 0,05 %; o IC contém o zero.
- **N ≥ 4:** o L-DVMM tem média 0,66 a 0,84 % maior. O IC 95% sem correção não contém o zero.
- **Testes:** nenhum Welch ajustado por Holm ficou abaixo de 0,05 (0,063 a 0,083). O Mann-Whitney é só sensibilidade e não é tratado como achado.

![Figura 1 — EPS agregado por N, com a diferença L-DVMM − L-QEMU no painel inferior](fig_eps_agregado.png)

**Figura 1 — EPS agregado por N.**
- **Painel superior:** média por backend com IC 95% bootstrap (30 rodadas por ponto). L-DVMM = círculo cheio e linha contínua (azul); L-QEMU = quadrado vazado e linha tracejada (laranja). As séries estão deslocadas na horizontal só para ficarem visíveis; os valores de N são os do eixo.
- **Painel inferior:** diferença relativa L-DVMM − L-QEMU (%), com IC 95% e linha do zero.

![Figura 2 — Diferença relativa do EPS agregado](fig_diferenca_eps.png)

**Figura 2 — Diferença relativa do EPS agregado, L-DVMM − L-QEMU (% do L-QEMU), com IC 95% bootstrap (30 + 30 rodadas por ponto) e linha do zero.**

### 7.2 Métrica secundária: EPS por worker (eventos/s)

| N | L-DVMM: média [IC 95%] | L-QEMU: média [IC 95%] |
|---|---|---|
| 1 | 3.251,0 [3.248,8; 3.252,4] | 3.249,4 [3.245,9; 3.251,5] |
| 4 | 2.927,0 [2.917,1; 2.937,3] | 2.907,9 [2.894,5; 2.921,3] |
| 16 | 716,0 [712,9; 719,1] | 710,1 [706,8; 713,4] |
| 64 | 172,4 [171,6; 173,1] | 171,0 [170,2; 171,9] |

Dentro de cada N, a diferença relativa e os p-valores são os mesmos do EPS agregado, porque o EPS por worker é o agregado dividido pelo mesmo N.

![Figura 3 — EPS por worker por N](fig_eps_por_worker.png)

**Figura 3 — EPS por worker por N.** Mesma codificação da Figura 1. O painel inferior mostra a diferença relativa L-DVMM − L-QEMU (%), com IC 95% e linha do zero.

### 7.3 RQ4: escalabilidade em N

Valores em relação ao N=1 do mesmo backend, com IC 95% bootstrap.

| N | L-DVMM: EPS agregado / EPS(N=1) | L-DVMM: eficiência por worker | L-QEMU: EPS agregado / EPS(N=1) | L-QEMU: eficiência por worker |
|---|---|---|---|---|
| 1 | 1,000 | 1,000 | 1,000 | 1,000 |
| 4 | 3,601 [3,589; 3,614] | 0,900 [0,897; 0,903] | 3,580 [3,563; 3,597] | 0,895 [0,891; 0,899] |
| 16 | 3,524 [3,508; 3,539] | 0,220 [0,219; 0,221] | 3,496 [3,480; 3,514] | 0,219 [0,217; 0,220] |
| 64 | 3,393 [3,378; 3,408] | 0,053 [0,053; 0,053] | 3,368 [3,352; 3,386] | 0,053 [0,052; 0,053] |

- O EPS agregado sobe de N=1 para N=4 (×3,58–3,60) e depois cai pouco, até ×3,37–3,39 em N=64. Os dois backends têm o mesmo formato.
- **A eficiência por worker em N=16 e N=64 é esperada e não mede sobrecarga.** A VM tem 4 vCPU e cada container roda 1 thread. Com N > 4, cada worker recebe no máximo 4/N da CPU: o teto é 0,25 em N=16 e 0,0625 em N=64. Em N=1, o único worker tem 1 vCPU inteiro. O custo real de mais containers está na variação do EPS agregado a partir de N=4 (seção 8.2).

![Figura 4 — Eficiência por worker relativa ao N=1](fig_eficiencia_worker.png)

**Figura 4 — Eficiência por worker relativa ao N=1** (EPS por worker / EPS agregado em N=1, adimensional), com IC 95%. Mesma codificação da Figura 1.

### 7.4 RQ3: CPU do host na janela de carga

| N | L-DVMM: CPU (%) | L-QEMU: CPU (%) | Dif. CPU [IC 95%] (Welch p Holm) | L-DVMM: delta (p.p.) | L-QEMU: delta (p.p.) | Dif. delta [IC 95%] (Welch p Holm) |
|---|---|---|---|---|---|---|
| 1 | 8,65 | 8,66 | −0,01 [−0,05; 0,03] (0,729) | 7,85 | 8,14 | −0,28 [−0,40; −0,15] (<0,001) |
| 4 | 33,59 | 33,65 | −0,06 [−0,12; 0,00] (0,121) | 32,85 | 33,08 | −0,24 [−0,34; −0,10] (<0,001) |
| 16 | 33,58 | 33,63 | −0,05 [−0,08; −0,01] (0,064) | 32,76 | 33,15 | −0,40 [−0,52; −0,31] (<0,001) |
| 64 | 33,61 | 33,67 | −0,05 [−0,10; −0,01] (0,105) | 32,80 | 33,15 | −0,34 [−0,48; −0,24] (<0,001) |

- A CPU total do host fica perto de 8,65 % em N=1 e de 33,6 % em N ≥ 4 nos dois backends. A diferença é de até 0,06 p.p., sem Welch-Holm abaixo de 0,05.
- O delta em relação ao baseline da rodada é 0,24 a 0,40 p.p. menor no L-DVMM (p < 0,001 com Holm). Essa diferença vem do baseline de 20 s, que é mais alto no L-DVMM, e não da janela de carga.
- **CPU por CPU lógica:** nenhuma comparação da CPU lógica mais ocupada fica abaixo de 0,05 depois de Holm (`cpu_logica.csv`).

![Figura 5 — CPU total do host na janela de carga](fig_cpu_host.png)

**Figura 5 — CPU total média do host (%) na janela de carga.** Mesma codificação da Figura 1. O painel inferior mostra a diferença absoluta L-DVMM − L-QEMU (p.p.), com IC 95% e linha do zero.

### 7.5 RQ3: RAM disponível e swap do host

| N | L-DVMM: mínima (MiB) | L-QEMU: mínima (MiB) | Dif. [IC 95%] (Welch p Holm) | L-DVMM: delta da média (MiB) | L-QEMU: delta da média (MiB) |
|---|---|---|---|---|---|
| 1 | 7.037,2 | 6.877,2 | 160,0 [50,7; 260,3] (0,012) | 18,1 [5,7; 30,5] | −6,9 [−10,1; −3,6] |
| 4 | 7.030,2 | 6.874,7 | 155,5 [52,8; 249,3] (0,012) | −19,4 [−29,9; −9,4] | −9,5 [−15,6; −4,2] |
| 16 | 6.899,2 | 6.842,1 | 57,1 [−7,9; 124,4] (0,109) | −131,0 [−149,8; −112,1] | −15,0 [−18,5; −11,0] |
| 64 | 6.407,9 | 6.825,1 | −417,1 [−501,6; −332,3] (<0,001) | −719,4 [−749,1; −692,6] | −94,8 [−174,3; −40,0] |

- **L-DVMM:** a RAM disponível do host cai com N. O delta da média vai de +18 MiB em N=1 a −719 MiB em N=64.
- **L-QEMU:** o delta vai de −7 a −95 MiB.
- **Níveis absolutos:** a RAM mínima de cada backend vem de sessões e boots diferentes, e o nível de partida varia entre sessões do mesmo backend (seção 8.1). Por isso a comparação de níveis entre backends é menos confiável que a mudança com N dentro de cada backend (seção 8.3).
- **Diferença relativa dos deltas:** não é usada, porque o denominador (o delta do L-QEMU) fica perto de zero.
- **Swap:** swap-in e swap-out foram 0 páginas na janela de carga em todas as 240 rodadas, então não há teste aplicável.

![Figura 6 — RAM disponível mínima do host](fig_ram_host.png)

**Figura 6 — RAM disponível mínima do host (MiB) na janela de carga**, com IC 95%. Mesma codificação da Figura 1.

### 7.6 Sessão como bloco (descritivo, sem teste)

Média do EPS agregado por sessão (15 rodadas por célula).

| N | S1 (L-DVMM) | S4 (L-DVMM) | S4 − S1 (%) | S2 (L-QEMU) | S3 (L-QEMU) | S3 − S2 (%) |
|---|---|---|---|---|---|---|
| 1 | 3.250,0 | 3.252,0 | 0,06 | 3.251,4 | 3.247,4 | −0,12 |
| 4 | 11.601,3 | 11.814,8 | 1,84 | 11.491,0 | 11.772,0 | 2,45 |
| 16 | 11.320,1 | 11.592,8 | 2,41 | 11.215,8 | 11.506,6 | 2,59 |
| 64 | 10.908,8 | 11.152,4 | 2,23 | 10.819,3 | 11.071,4 | 2,33 |

- **Variação entre sessões do mesmo backend:** em N ≥ 4, a segunda sessão de cada backend tem EPS 1,8 a 2,6 % maior que a primeira. Essa variação é maior que a diferença entre backends.
- **N=1:** as sessões ficam iguais (diferença de 0,1 % ou menos).
- **RAM do L-DVMM:** a RAM disponível média foi 232 a 332 MiB menor na S4 que na S1 (`sessoes_diferencas.csv`).

### 7.7 Skew de início entre workers (registrado, não é critério de validade)

| Backend | N=4: mín. / mediana / máx. (ms) | N=16 | N=64 |
|---|---|---|---|
| L-DVMM | 0,27 / 1,96 / 5,71 | 7,81 / 17,01 / 35,29 | 122,57 / 206,81 / 451,72 |
| L-QEMU | 0,81 / 2,71 / 7,29 | 8,51 / 19,41 / 39,12 | 54,48 / 245,92 / 467,81 |

Em N=1 o skew é 0, porque há um único worker. A janela 11–70 é contada pelo índice de cada worker. Por isso, com skew de até 0,47 s, os workers não cobrem exatamente o mesmo intervalo de tempo real.

## 8. Análises exploratórias (não pré-registradas)

As análises desta seção foram escolhidas depois de ver os resultados primários. Elas avaliam a robustez dos resultados e não substituem a seção 7.

**Proveniência desta seção:** `scripts/analise_sysbench_exploratoria.py`, commit `1ae6963`.
- **Arquivos:** `resultados/sysbench/exploratoria/` (`tabelas_exploratorias.md`, seções E1–E8, e os CSV citados).
- **Figuras:** regeneradas com o desenho atual (commit `e3c6cd5`). Os CSV são idênticos byte a byte.
- **Modelo misto:** não foi ajustado, porque o `statsmodels` não está instalado. A alternativa simples é a coluna "sessão como unidade" (seção 8.1).

### 8.1 Efeito de sessão e multiplicidade

**IC de Bonferroni** (98,75 %, 4 comparações) da diferença relativa do EPS agregado. O IC sai das mesmas 10.000 reamostragens do IC 95% da seção 7.1 (`bonferroni_diferencas.csv`).

| N | Dif. rel. (%) | IC 95% sem correção | IC 98,75% (Bonferroni) |
|---|---|---|---|
| 1 | 0,05 | [−0,06; 0,17] | [−0,08; 0,21] |
| 4 | 0,66 | [0,08; 1,24] | [−0,08; 1,40] |
| 16 | 0,84 | [0,18; 1,50] | [0,01; 1,66] |
| 64 | 0,78 | [0,13; 1,45] | [−0,08; 1,63] |

**Estimativas que usam a sessão** (EPS agregado; L-DVMM − L-QEMU em %, com IC 95%; `abba_backend.csv`):

| N | ABBA: média(S1,S4) − média(S2,S3) | Par S1 − S2 | Par S4 − S3 | Sessão como unidade (gl = 2) |
|---|---|---|---|---|
| 1 | 0,05 [−0,05; 0,17] | −0,04 [−0,18; 0,05] | 0,14 [0,02; 0,35] | 0,05 [−0,25; 0,35] |
| 4 | 0,66 [0,46; 0,86] | 0,96 [0,77; 1,14] | 0,36 [0,01; 0,73] | 0,66 [−5,87; 7,19] |
| 16 | 0,84 [0,67; 1,00] | 0,93 [0,78; 1,08] | 0,75 [0,46; 1,04] | 0,84 [−6,71; 8,39] |
| 64 | 0,78 [0,43; 1,10] | 0,83 [0,18; 1,39] | 0,73 [0,42; 1,03] | 0,78 [−6,11; 7,67] |

- **Mesma estimativa pontual:** com 15 rodadas por sessão e N, a estimativa ABBA é idêntica à diferença primária. Ela cancela uma deriva linear no tempo e um degrau entre as metades da campanha.
- **Sinal consistente:** nos dois pares de sessões vizinhas, o L-DVMM ficou à frente em N ≥ 4 (+0,36 a +0,96 %).
- **Degrau entre as metades:** média(S3,S4) − média(S1,S2) foi de +2,14 % [1,94; 2,35] em N=4, +2,50 % [2,33; 2,67] em N=16 e +2,28 % [1,92; 2,59] em N=64; em N=1, −0,03 %. O ABBA equilibra esse degrau, porque cada backend tem uma sessão em cada metade.
- **Sessão como unidade:** usa as 4 médias de sessão como observações. O IC fica em cerca de ±6 a ±8 % e inclui o zero em todos os N. Com 2 sessões por backend, a variância entre sessões é mal estimada.
- **CPU do host:** pela estimativa ABBA, o L-DVMM fica 0,05 a 0,06 p.p. abaixo em N ≥ 4. Com a sessão como unidade, o IC vai de cerca de −1 % a +1 %.

**Tendência no tempo** (`tendencia_inclinacoes.csv`): inclinação do EPS agregado contra as horas desde a 1ª rodada da sessão, em %/h, com IC 95% t (gl = 13).

| Sessão | N=4: %/h [IC 95%] | N=64: %/h [IC 95%] |
|---|---|---|
| S1 L-DVMM (17h58–20h06) | 0,06 [−0,08; 0,20] | −0,40 [−0,95; 0,16] |
| S2 L-QEMU (20h42–22h53) | −0,27 [−0,53; 0,00] | −0,76 [−1,56; 0,04] |
| S3 L-QEMU (23h11–01h22) | 0,08 [−0,47; 0,62] | 0,36 [−0,07; 0,79] |
| S4 L-DVMM (01h49–03h58) | 0,29 [−0,06; 0,63] | −0,13 [−0,44; 0,19] |

- **Dentro da sessão:** nenhuma das 16 inclinações (4 sessões × 4 N) tem IC que exclua o zero.
- **Entre sessões:** a mudança de nível aparece entre S2 e S3: S1 e S2 ficam num nível, e S3 e S4 em outro, 2,1 a 2,5 % acima.

![Figura 7 — EPS agregado pela ordem da rodada na sessão](exploratoria/fig_tendencia_ordem.png)

**Figura 7 — EPS agregado pela ordem da rodada na sessão (N=4 e N=64).**
- Pontos: rodadas válidas. Retas: mínimos quadrados por sessão.
- Azul = L-DVMM e laranja = L-QEMU.
- Marcador cheio e reta contínua = 1ª sessão do backend; marcador vazado e reta tracejada = 2ª sessão.

![Figura 8 — EPS agregado pelo horário de início da carga](exploratoria/fig_tendencia_horario.png)

**Figura 8 — EPS agregado pelo horário local de início da carga (06/12 → 07/12), N=4 e N=64.** Mesma codificação da Figura 7. Frequência e temperatura não foram medidas.

### 8.2 RQ4: variação do EPS agregado a partir de N=4

`rq4_variacao_desde_N4.csv`, IC 95% bootstrap.

| Medida | L-DVMM | L-QEMU | L-DVMM − L-QEMU |
|---|---|---|---|
| Variação de N=4 para N=16 | −2,15 % [−2,69; −1,59] | −2,32 % [−2,96; −1,67] | +0,18 p.p. [−0,67; 1,01] |
| Variação de N=4 para N=64 | −5,79 % [−6,31; −5,26] | −5,90 % [−6,55; −5,27] | +0,11 p.p. [−0,69; 0,94] |

Este é o indicador do custo real de ter mais containers sobre os mesmos 4 vCPU. A queda é igual nos dois backends: a diferença fica em 0,1–0,2 p.p., e o IC inclui o zero.

### 8.3 RAM disponível: repetibilidade, curva, carryover e sensibilidade

**Repetibilidade:** o delta da média em N=64 foi:
- L-DVMM: −719,6 MiB (S1) e −719,2 MiB (S4);
- L-QEMU: −98,8 MiB (S2) e −90,7 MiB (S3).

Em N=16, foi −113,9 e −148,2 MiB no L-DVMM, contra −16,3 e −13,7 MiB no L-QEMU.

![Figura 9 — RAM disponível do host ao longo de uma rodada N=64](exploratoria/fig_ram_rodada_N64.png)

**Figura 9 — RAM disponível do host ao longo de uma rodada N=64, em relação à média do baseline da rodada (MiB).**
- Cada curva é a mediana por segundo das 15 rodadas N=64 da sessão.
- Azul = L-DVMM e laranja = L-QEMU; linha contínua = 1ª sessão do backend, tracejada = 2ª.
- As duas sessões de cada backend quase coincidem, o que mostra a repetibilidade.
- Os containers são criados cerca de 10 s antes da carga e removidos antes da recuperação.

**Recuperação** (`ram_recuperacao.csv`):

| Sessão | Delta na carga (média, MiB) | Delta nos últimos 5 s da recuperação: média [mín.; máx.] | Baseline da rodada seguinte − atual (MiB) |
|---|---|---|---|
| S1 L-DVMM | −719,6 | −243,2 [−616,8; −153,7] | −216,6 |
| S4 L-DVMM | −719,2 | −241,2 [−546,2; −121,1] | −216,2 |
| S2 L-QEMU | −98,8 | −104,0 [−887,4; −23,2] | −101,3 |
| S3 L-QEMU | −90,7 | −96,5 [−814,5; −13,4] | −89,2 |

No L-DVMM, cerca de 1/3 da queda continua no fim dos 30 s de recuperação. Depois de rodadas com N ≤ 16, o baseline seguinte do L-DVMM sobe de +14 a +80 MiB (E6), o que indica que a memória volta aos poucos.

**Carryover** (`ram_carryover.csv`): no L-DVMM, o delta de uma rodada depende do N da rodada anterior.
- **N=16:** o delta foi −71,2 MiB depois de uma rodada N=64, contra −158,6 a −170,7 MiB depois de N = 1, 4 ou 16.
- **L-QEMU:** o efeito é menor (N=16: −6,0 MiB depois de N=64, contra −16,2 a −20,2 MiB).
- A ordem aleatorizada espalha esse efeito entre os N, mas não o equilibra exatamente.

**Sensibilidade a duas medidas que não usam o baseline da rodada** (`ram_baseline_sessao.csv`):

| N | Mínima absoluta (seção 7.5): L-DVMM / L-QEMU / dif. (MiB) | Delta da média vs. baseline de sessão de 60 s: L-DVMM / L-QEMU / dif. [IC 95%] (Welch p Holm) |
|---|---|---|
| 1 | 7.037,2 / 6.877,2 / +160,0 | −827,2 / −1.046,8 / +219,6 [118,5; 310,5] (<0,001) |
| 4 | 7.030,2 / 6.874,7 / +155,5 | −838,8 / −1.051,1 / +212,3 [125,6; 283,1] (<0,001) |
| 16 | 6.899,2 / 6.842,1 / +57,1 | −967,2 / −1.083,9 / +116,6 [69,4; 164,4] (<0,001) |
| 64 | 6.407,9 / 6.825,1 / −417,1 | −1.448,0 / −1.094,3 / −353,7 [−414,1; −285,9] (<0,001) |

**Mudança de N=1 para N=64 dentro de cada backend** (`ram_variacao_N1_N64.csv`; MiB, IC 95%):

| Medida | L-DVMM | L-QEMU |
|---|---|---|
| Mínima absoluta | −629,3 [−741,3; −516,7] | −52,2 [−142,7; 14,9] |
| Delta da média vs. baseline da rodada | −737,5 [−769,7; −708,0] | −87,9 [−167,6; −32,9] |
| Delta da média vs. baseline de sessão | −620,8 [−709,4; −537,4] | −47,5 [−134,2; 17,5] |
| Delta da mínima vs. baseline de sessão | −629,3 [−723,3; −542,8] | −52,2 [−136,4; 13,9] |

- **Contraste robusto:** a mudança com N dentro de cada backend.
  - De N=1 para N=64, o L-DVMM perde 620 a 740 MiB nas quatro medidas.
  - O L-QEMU perde 47 a 88 MiB, e o IC inclui o zero em 3 das 4 medidas.
- **Níveis absolutos entre backends:** são menos confiáveis, porque comparam sessões e boots diferentes. Exemplo: o L-DVMM aparece com 155 a 220 MiB a mais em N=1 e 4, mas o nível de partida do próprio L-DVMM muda 226 a 339 MiB entre S1 e S4 (E2).
- **Em N=64:** o L-DVMM tem menos RAM disponível nas três referências (−354 a −625 MiB). O tamanho da diferença depende da referência.

## 9. Discussão

**Desempenho de CPU**
- Com N ≥ 4, a diferença entre os backends é pequena (0,66 a 0,84 %) e tem o mesmo sinal nos dois pares de sessões vizinhas.
- Ela é menor que a variação entre as duas sessões do mesmo backend (1,8 a 2,6 %).
- Nenhum Welch ajustado por Holm ficou abaixo de 0,05, e com a sessão como unidade o IC inclui o zero.
- Os dados são compatíveis com uma vantagem pequena do L-DVMM, mas o desenho, com 2 sessões por backend, não a separa da variação entre sessões. Por isso ela não é apresentada como resultado robusto. Com 1 container, os backends são indistinguíveis (0,05 %).

**Escalabilidade (RQ4)**
- O formato é igual nos dois backends: ×3,6 de 1 para 4 containers, compatível com os 4 vCPU da VM.
- Depois disso, a queda é pequena: 2,2–2,3 % até 16 containers e 5,8–5,9 % até 64, sem diferença entre backends.
- A queda da eficiência por worker acima de N=4 segue o teto de 4/N da divisão dos vCPU e não indica sobrecarga do backend.
- [HIPÓTESE] A queda de cerca de 6 % de N=4 para N=64 pode vir do custo de escalonar mais processos sobre os mesmos vCPU. Os dados não testam essa causa.

**CPU do host (RQ3)**
- A CPU é equivalente (até 0,06 p.p.).
- [HIPÓTESE] Os níveis de cerca de 8,65 % e 33,6 % ficam perto de 1/12 e 4/12 das 12 CPUs lógicas, o que é compatível com 1 vCPU e com os 4 vCPU da VM ocupados.

**RAM do host (RQ3)**
- É a única diferença grande e reprodutível.
- Quando o número de containers cresce, o L-DVMM reduz muito mais a RAM disponível do host que o L-QEMU. Isso se repetiu nas duas sessões de cada backend e em quatro formas de medir.
- No L-DVMM, parte da memória ainda não tinha voltado 30 s depois da remoção dos containers.
- [HIPÓTESE] O padrão é compatível com o L-DVMM pedir memória ao host sob demanda quando os containers são criados e devolvê-la aos poucos, enquanto o L-QEMU manteria a memória da VM ocupada desde o início. Os dados não mostram o mecanismo, e isso não foi verificado na documentação dos backends.

**Efeito de sessão**
- O nível do EPS mudou 2,1 a 2,5 % entre a primeira e a segunda metade da campanha, sem inclinação dentro das sessões.
- [HIPÓTESE] Um nível diferente por boot, ou uma condição ambiente que mudou ao longo da noite (temperatura da sala, estado térmico ou de potência), é compatível com esse padrão. Frequência e temperatura não foram medidas, então a hipótese não é testável com estes dados.

## 10. Limitações e ameaças à validade

**Validade externa**
- Um único notebook (i7-1255U com núcleos híbridos), uma VM de 4 vCPU, uma versão do Docker Desktop e uma carga só de CPU. Os resultados não se estendem a cargas de E/S, rede ou memória, nem a outro hardware.

**Sessão e backend parcialmente confundidos**
- Há só 2 sessões por backend.
- Os IC e testes da seção 7 tratam as 30 rodadas como independentes e não incluem a variação entre sessões. Ela é maior que a diferença entre backends (seção 7.6).
- O modelo misto não foi ajustado (`statsmodels` ausente). Mesmo com ele, a variância entre sessões seria mal estimada.

**Multiplicidade**
- Os IC 95% não são corrigidos para as 4 comparações por métrica. Só os p-valores têm a correção de Holm.
- O IC de Bonferroni da seção 8.1 é uma sensibilidade exploratória.

**Frequência e temperatura não medidas (D22)**
- Não existe amostrador térmico.
- A hipótese térmica ou de potência para o efeito de sessão e para uma queda de EPS em cerca de s51–61 num piloto L-QEMU N=1 continua aberta.

**Calibração em duas tentativas no L-DVMM**
- O K=8 de "ensaio" de 05/12 não foi usado (D4).
- A tentativa 1 do L-DVMM (06/12, 12:21–12:30; pasta `20261206_122151_bbe9a7`) foi **reprovada** (LOO 1/8).
  - Só a baseline 1 reprovou, com pico nas CPUs 0 e 2.
  - [HIPÓTESE, confiança alta] Escurecimento e bloqueio da tela do GNOME por inatividade.
- A mitigação de tela foi aplicada (emenda 2), e a tentativa 2 foi aprovada (LOO 0/8). O L-QEMU foi aprovado na 1ª tentativa.
- As duas tentativas estão preservadas no pacote de dados. A tentativa 1 foi feita sem a mitigação, e as sessões oficiais, com ela.

**Skew de início**
- Em N=64, a mediana foi de 207–246 ms e o máximo de 452–468 ms, acima da faixa de 0,1–0,25 s vista no piloto de 1 rodada.
- Como a janela é contada por índice de cada worker, os workers não cobrem exatamente o mesmo intervalo de tempo real.

**Carryover de RAM no L-DVMM**
- Depois de uma rodada N=64, o baseline da rodada seguinte começa cerca de 216 MiB mais baixo. Assim, o delta de RAM em relação ao baseline da rodada depende do N anterior.
- A aleatorização espalha o efeito, mas não o equilibra exatamente.
- A conclusão de RAM foi checada com duas medidas que não usam esse baseline (seção 8.3).

**Níveis absolutos de RAM**
- Variam entre sessões e boots (226 a 339 MiB no L-DVMM entre S1 e S4), por isso a comparação de níveis entre backends é menos confiável que a mudança com N.

**Medição do host**
- O custo do próprio coletor do host (`host_monitor.py`, leitura de `/proc` a cada 1 s) não foi medido. A medição estava prevista para depois da campanha (D9) e não foi feita. A CPU medida inclui o coletor nos dois backends, mas o custo dele pode diferir entre eles. As diferenças de CPU do host entre backends são pequenas (até 0,06 p.p. na janela de carga; 0,24 a 0,40 p.p. no delta em relação ao baseline da rodada; seção 7.4) e devem ser lidas com cautela.
- A janela do host não está alinhada ao segundo com a carga: o alinhamento de cerca de 1 s não foi demonstrado.
- A janela começa no evento `janela_carga_inicio`, registrado antes da liberação da barreira. A liberação levou de 52 a 140 ms.

**Proteções e declarações operacionais**
- O `systemd-inhibit` não protege contra firmware ou bateria crítica.
- O Resource Saver é declarado pela operadora (com print), não verificado pelo programa.
- A aprovação da calibração é rastreabilidade, não autenticação.
- A identificação do backend usa processos e descritores KVM, o que é uma checagem de consistência e não uma identificação oficial.

**Escopo de N**
- O N=128 ficou fora do desenho oficial. Há 1 rodada por backend, e a do L-DVMM foi inválida por perda de relatório.

**Swap**
- Foi 0 em toda a campanha, então não diferencia os backends nestas condições.

**Incidente de 04/12**
- Um piloto anterior à campanha foi contaminado por outro hipervisor usando `/dev/kvm`. Isso não afeta os dados oficiais.

**Análises exploratórias**
- Foram escolhidas depois de ver os resultados primários. Servem para avaliar a robustez, não para confirmar hipóteses.

## 11. Reprodutibilidade

**Tags**

| Tag | Commit | Significado |
|---|---|---|
| `protocolo-sysbench-congelado` | `b1ee486` | Protocolo e plano de análise congelados antes da coleta |
| `protocolo-sysbench-emenda-1` | `66c5927` | Espera de 300 s; `--version` da imagem depois dos pilotos |
| `protocolo-sysbench-emenda-2` | `ce7ddda` | No máximo 2 tentativas de K=8 por backend; mitigação de tela |
| `protocolo-sysbench-emenda-3` | `491788e` | N = 1, 4, 16, 64; recuperação de 30 s mantida |
| `pre-k8-codigo-congelado-3` | `77a385d` | Último commit de código antes da coleta |
| `calibracoes-aprovadas` | `1935767` | Calibrações aprovadas nos dois backends |
| `campanha-sysbench-concluida` | `1935767` | Código usado nas 4 sessões oficiais |
| `analise-sysbench-v1` | — | Análise primária e exploratória: este relatório |

**Scripts e versões**
- **Scripts:**
  - `scripts/analise_sysbench.py`: análise primária (números do commit `3120295`; figuras com o desenho atual);
  - `scripts/analise_sysbench_exploratoria.py`: análises exploratórias (números do commit `1ae6963`);
  - `scripts/verificar_agregado_independente.py`: verificador independente.
- **Versões:** Python 3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7 (em `metadados.json`).

**Dados brutos**
- Não estão no repositório, que é público. Ficam num pacote de arquivo fora do Git, com `SHA256SUMS` e manifesto.
- O pacote contém as sessões, as calibrações, os pilotos, os preflights, os logs de operação e os scripts de operação (`campanha_blocos.tar.gz`).

**Como rodar a análise** (com os dados extraídos em `dados/oficial/testes_basicos/`):

```bash
python3 scripts/analise_sysbench.py --saida /tmp/reproducao_sysbench
python3 scripts/analise_sysbench_exploratoria.py --saida /tmp/reproducao_exploratoria
```

**Determinismo**
- Bootstrap com semente fixa (20261206 + rótulo da estimativa).
- SVG sem data e com `svg.hashsalt` fixo.
- Os CSV, PNG e SVG saem idênticos byte a byte entre execuções. Só o commit e o horário de geração mudam em `metadados.json` e na linha 3 dos `tabelas*.md`.
