# docker-vmm

Avaliação experimental do desempenho, do consumo de recursos e da escalabilidade do Docker VMM (TCC, IFPB). Equipe: Augusto Emanuel, Kauê Luan e Sarah Ferreira.

## Objetivo

Comparar dois backends de virtualização do Docker Desktop no Linux:
- **L-DVMM:** Docker Desktop com Docker VMM;
- **L-QEMU:** Docker Desktop com QEMU/KVM.

A comparação usa duas cargas, cada uma numa campanha própria:

| Campanha | Carga | Fator N | Métrica primária |
|---|---|---|---|
| **Sysbench CPU** | 1 thread de Sysbench por container | N = 1, 4, 16 e 64 containers simultâneos | EPS agregado (eventos/s somados entre os containers) |
| **Redis** | Pares cliente/servidor: Redis 8.2.11 + memtier 2.5.1, só GET, loop fechado | N = 1, 4, 16 e 32 pares (2 a 64 containers) | GET/s agregado (GET bem-sucedidos/s somados entre os pares) |

## Questões de pesquisa

Valem para as duas campanhas:
- **Desempenho (comparação primária):** dentro de cada N, a métrica primária difere entre os backends?
- **RQ3 — recursos do host:** a CPU e a RAM disponível do host (e, no Sysbench, o swap), durante a carga, diferem entre os backends?
- **RQ4 — escalabilidade:** como o desempenho e os recursos do host mudam com N dentro de cada backend?
- **Redis, secundária:** latência p99 das operações GET.

## Desenho em resumo

- Em cada campanha: 4 sessões em ordem ABBA, sorteada antes da coleta (sessões 1 e 4 em L-DVMM, 2 e 3 em L-QEMU).
- 15 blocos aleatorizados com os 4 níveis de N por sessão (60 rodadas por sessão).
- A unidade experimental é a rodada, com 30 rodadas válidas previstas por backend × N, ou seja, 240 por campanha.
- Protocolo e plano de análise foram congelados antes de cada coleta. As emendas foram declaradas antes de qualquer dado oficial.
- Coleta: Sysbench em 06–07/12/2026 (240/240 rodadas válidas); Redis em 07–08/12/2026 (238/240 válidas; duas condições com 29).

## Resultados em resumo

| | Sysbench CPU | Redis |
|---|---|---|
| Desempenho, L-DVMM − L-QEMU | 0,05 % com N=1 e +0,66 a +0,84 % com N ≥ 4, sem significância depois de Holm; menor que a variação entre sessões do mesmo backend (1,8 a 2,6 %) | N=1: −1,36 %, evidência fraca e sensível ao teste (Welch-Holm p = 0,034; Mann-Whitney-Holm p = 0,063). N=4: +0,32 %, sem significância. N=16: +1,52 % (p < 0,001), bem maior que a variação entre sessões do mesmo backend. N=32: +1,68 % (p = 0,034), da mesma ordem da variação entre sessões (0,8 a 1,5 %), portanto não robusta |
| Escalabilidade | Igual nos dois backends: ×3,6 de N=1 para N=4, depois queda de 5,8 a 5,9 % até N=64 | Igual nos dois backends: ×1,48 a 1,50 de N=1 para N=4, depois queda de 31 a 32 % até N=32 |
| CPU do host | Equivalente (diferença de até 0,06 p.p.) | Perto de 16,5 % com N=1 e de 32,3 a 33,0 % com N ≥ 4; L-DVMM 0,2 a 0,5 p.p. abaixo (exploratória; diferença pequena, e o custo do coletor não foi medido) |
| RAM disponível do host | De N=1 para N=64, o L-DVMM perdeu 620 a 740 MiB, contra 47 a 88 MiB no L-QEMU | Queda média durante a medição de 98 a 1.303 MiB no L-DVMM (N=1 a 32), contra 5 a 207 MiB no L-QEMU (em N=32, mediana de 86 MiB; a média é puxada por 3 rodadas) |

Nas duas cargas, a diferença de desempenho entre os backends é pequena (menos de 2 %), e a diferença grande e reprodutível é a RAM do host usada pelo L-DVMM com N alto. Os detalhes, as limitações e os desvios estão nos relatórios.

## Onde estão o protocolo e os resultados

| O quê | Sysbench | Redis |
|---|---|---|
| Protocolo e plano de análise | [`protocolo/sysbench/PROTOCOLO_SYSBENCH.md`](protocolo/sysbench/PROTOCOLO_SYSBENCH.md) | [`protocolo/redis/PROTOCOLO_REDIS.md`](protocolo/redis/PROTOCOLO_REDIS.md) e [`PLANO_ANALISE_REDIS.md`](protocolo/redis/PLANO_ANALISE_REDIS.md) |
| Sorteio da ordem das sessões | [`protocolo/sysbench/planejamento_sorteio.md`](protocolo/sysbench/planejamento_sorteio.md) | `protocolo/redis/sorteio_sessoes_redis.json` |
| Guia de execução da campanha | [`protocolo/sysbench/roteiro_sysbench.md`](protocolo/sysbench/roteiro_sysbench.md) | [`protocolo/redis/roteiro_redis.md`](protocolo/redis/roteiro_redis.md) |
| Relatório final | [`resultados/sysbench/RELATORIO_SYSBENCH.md`](resultados/sysbench/RELATORIO_SYSBENCH.md) | [`resultados/redis/RELATORIO_REDIS.md`](resultados/redis/RELATORIO_REDIS.md) |
| Tabelas, CSV e figuras da análise primária | [`resultados/sysbench/`](resultados/sysbench/) | [`resultados/redis/`](resultados/redis/) |
| Análises exploratórias (não pré-registradas) | [`resultados/sysbench/exploratoria/`](resultados/sysbench/exploratoria/) | [`resultados/redis/exploratoria/`](resultados/redis/exploratoria/) |

Como reproduzir as duas campanhas: [`REPRODUCAO.md`](REPRODUCAO.md).

## Estrutura do repositório

| Pasta | Conteúdo |
|---|---|
| `protocolo/` | Um subdiretório por campanha (`sysbench/`, `redis/`): protocolo, plano de análise, sorteio e guia de execução |
| `resultados/` | Um subdiretório por campanha: relatório, tabelas, CSV e figuras |
| `scripts/` | Código de coleta e de análise (tabela abaixo) |
| `config/` | Limites do gate de baseline aprovados por backend (`limiares_*.json`) e as propostas de calibração; usados pelas duas campanhas |
| `docker/` | `Dockerfile` (imagem do Sysbench) e `Dockerfile.memtier` (cliente Redis) |
| `tests/` | Testes automatizados (`python3 -m unittest discover -s tests`) |

**Scripts por campanha**

| Uso | Scripts |
|---|---|
| Comuns às duas campanhas | `host_monitor.py` (coletor do host), `baseline.py` (baseline e gate), `preflight_ambiente.py`, `calibrar_baseline.py`, `aprovar_calibracao.py`, `fechar_calibracao.sh`, `checagem_retrospectiva_gate.py`, `sortear_sessoes.py`, `calibracao_baseline.json`, `calibrar_host.py` (diagnóstico sem Docker) e `validation/` (diagnóstico do ambiente) |
| Sysbench: coleta | `orchestrator.py` (rodadas; também fornece funções de backend, saúde do Docker e sinais ao Redis), `lancar_sessao.sh`, `manifesto_imagens.py` |
| Sysbench: verificação e análise | `verificar_agregado_independente.py`, `analise_sysbench.py`, `analise_sysbench_exploratoria.py` |
| Redis: coleta | `redis_sessao.py` (sessão), `redis_prototipo.py` (rodada), `redis_cliente.py` (roda dentro do container cliente), `redis_metricas.py`, `redis_latencia.py`, `redis_imagens.py`, `redis_capacidade.py` (piloto), `redis_registrar_niveis.py`, `lancar_redis.sh` |
| Redis: verificação e análise | `verificar_redis_independente.py`, `analise_redis.py` (congelada), `figuras_redis.py`, `analise_redis_exploratoria.py`, `analise_redis_sem_primeira_rodada.py` |

Os dados brutos não estão no repositório. Cada campanha tem um pacote de arquivo fora do Git, com `SHA256SUMS` e manifesto; as análises leem os dados em `dados/oficial/testes_basicos/` (Sysbench) e `dados/oficial/redis/` (Redis).

## Tags

| Tag | Commit | Significado |
|---|---|---|
| `pre-k8-codigo-congelado` | `8abca5e` | 1º congelamento do código |
| `pre-k8-codigo-congelado-2` | `4f91374` | 2º congelamento (`host_monitor.py` e `baseline.py`) |
| `pre-k8-codigo-congelado-3` | `77a385d` | Último commit de código antes da coleta Sysbench (N até 128) |
| `protocolo-sysbench-congelado` | `b1ee486` | Protocolo e plano de análise do Sysbench congelados |
| `protocolo-sysbench-emenda-1` | `66c5927` | Espera de 300 s; `--version` da imagem depois dos pilotos |
| `protocolo-sysbench-emenda-2` | `ce7ddda` | No máximo 2 tentativas de calibração por backend; mitigação de tela |
| `protocolo-sysbench-emenda-3` | `491788e` | N = 1, 4, 16, 64; recuperação de 30 s mantida |
| `calibracoes-aprovadas` | `1935767` | Calibrações do gate aprovadas nos dois backends (usadas também no Redis) |
| `campanha-sysbench-concluida` | `1935767` | Código usado nas 4 sessões oficiais do Sysbench |
| `analise-sysbench-v1` | `af2513f` | Análise Sysbench (primária e exploratória) com o relatório final |
| `pre-redis-codigo-congelado` | `71935c7` | Protocolo, plano de análise e código do Redis congelados antes da coleta (sessões em `7153737` = a tag mais 2 linhas num teste) |
