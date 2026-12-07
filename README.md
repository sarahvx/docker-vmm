# docker-vmm

Avaliação experimental do desempenho, do consumo de recursos e da escalabilidade do Docker VMM (TCC, IFPB). Equipe: Augusto Emanuel, Kauê Luan e Sarah Ferreira.

## Objetivo

Comparar dois backends de virtualização do Docker Desktop no Linux, com uma carga de CPU (Sysbench) executada em N containers simultâneos:
- **L-DVMM:** Docker Desktop com Docker VMM;
- **L-QEMU:** Docker Desktop com QEMU/KVM.

## Questões de pesquisa

- **Desempenho (comparação primária):** dentro de cada N, o EPS agregado do Sysbench difere entre os backends?
- **RQ3 — recursos do host:** a CPU, a RAM disponível e o swap do host, durante a carga, diferem entre os backends?
- **RQ4 — escalabilidade:** como o desempenho e os recursos do host mudam com N (1, 4, 16 e 64 containers) dentro de cada backend?

## Desenho em resumo

- 4 sessões em ordem ABBA, sorteada antes da coleta.
- 15 blocos aleatorizados de N = 1, 4, 16 e 64 por sessão.
- A unidade experimental é a rodada, com 30 rodadas válidas por backend × N, ou seja, 240 rodadas.
- Protocolo e plano de análise foram congelados antes da coleta. As emendas foram declaradas antes de qualquer dado oficial.

## Onde estão o protocolo e os resultados

| O quê | Onde |
|---|---|
| Protocolo e plano de análise (com as emendas 1–3) | [`protocolo/PROTOCOLO_SYSBENCH.md`](protocolo/PROTOCOLO_SYSBENCH.md) |
| Sorteio da ordem das sessões | [`protocolo/planejamento_sorteio.md`](protocolo/planejamento_sorteio.md) |
| Guia de execução da campanha | [`protocolo/roteiro_manual_campanha.md`](protocolo/roteiro_manual_campanha.md) |
| Relatório final do Sysbench | [`resultados/sysbench/RELATORIO_SYSBENCH.md`](resultados/sysbench/RELATORIO_SYSBENCH.md) |
| Tabelas, CSV e figuras da análise primária | [`resultados/sysbench/`](resultados/sysbench/) |
| Análises exploratórias (não pré-registradas) | [`resultados/sysbench/exploratoria/`](resultados/sysbench/exploratoria/) |

## Estrutura do repositório

| Pasta | Conteúdo |
|---|---|
| `protocolo/` | Protocolo, emendas, sorteio e guias de execução |
| `scripts/` | Orquestrador das rodadas (`orchestrator.py`, `lancar_sessao.sh`), coletor do host (`host_monitor.py`), baseline e calibração do gate, preflight, sorteio, verificador independente e scripts de análise (`analise_sysbench*.py`). Os `redis_*.py` são o protótipo de uma carga cliente-servidor, fora da campanha Sysbench |
| `config/` | Limites do gate aprovados por backend (`limiares_*.json`) e as propostas de calibração |
| `docker/` | Dockerfiles das imagens de carga |
| `resultados/` | Saídas das análises (tabelas, CSV, figuras e relatório) |
| `tests/` | Testes automatizados (`python3 -m unittest discover -s tests`) |

Os dados brutos não estão no repositório. Eles ficam num pacote de arquivo fora do Git, com `SHA256SUMS` e manifesto, e a análise lê esses dados em `dados/oficial/testes_basicos/`.

## Como reproduzir a análise

Com os dados brutos extraídos em `dados/oficial/testes_basicos/`, rode:

```bash
python3 scripts/analise_sysbench.py --saida /tmp/reproducao_sysbench
python3 scripts/analise_sysbench_exploratoria.py --saida /tmp/reproducao_exploratoria
```

Versões usadas: Python 3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7. A saída é determinística. Os detalhes (sementes, conferência de hashes e o que muda entre execuções) estão na seção 11 do [relatório final](resultados/sysbench/RELATORIO_SYSBENCH.md#11-reprodutibilidade).

## Tags

| Tag | Commit | Significado |
|---|---|---|
| `pre-k8-codigo-congelado` | `8abca5e` | 1º congelamento do código |
| `pre-k8-codigo-congelado-2` | `4f91374` | 2º congelamento (`host_monitor.py` e `baseline.py`) |
| `pre-k8-codigo-congelado-3` | `77a385d` | Último commit de código antes da coleta (N até 128) |
| `protocolo-sysbench-congelado` | `b1ee486` | Protocolo e plano de análise congelados |
| `protocolo-sysbench-emenda-1` | `66c5927` | Espera de 300 s; `--version` da imagem depois dos pilotos |
| `protocolo-sysbench-emenda-2` | `ce7ddda` | No máximo 2 tentativas de calibração por backend; mitigação de tela |
| `protocolo-sysbench-emenda-3` | `491788e` | N = 1, 4, 16, 64; recuperação de 30 s mantida |
| `calibracoes-aprovadas` | `1935767` | Calibrações do gate aprovadas nos dois backends |
| `campanha-sysbench-concluida` | `1935767` | Código usado nas 4 sessões oficiais |
| `analise-sysbench-v1` | último commit da análise | Análise primária e exploratória com o relatório final |
