# docker-vmm
Avaliação experimental do desempenho, consumo de recursos e escalabilidade do Docker VMM em ambientes Windows e Linux.

## Estado do projeto

- **Sysbench CPU (Linux): campanha concluída** em 07/12/2026. São 4 sessões oficiais em ABBA (L-DVMM, L-QEMU, L-QEMU, L-DVMM) e 240 de 240 rodadas válidas, com N = 1, 4, 16 e 64 containers.
- **Redis:** em desenvolvimento. Entra no `main` só depois da campanha Redis.

| O quê | Onde |
|---|---|
| Protocolo e plano de análise congelados (com as emendas 1–3) | [`protocolo/PROTOCOLO_SYSBENCH.md`](protocolo/PROTOCOLO_SYSBENCH.md) |
| Relatório preliminar (análise primária + exploratórias) | [`resultados/sysbench/RELATORIO_PRELIMINAR.md`](resultados/sysbench/RELATORIO_PRELIMINAR.md) |
| Tabelas e figuras | [`resultados/sysbench/`](resultados/sysbench/) e [`resultados/sysbench/exploratoria/`](resultados/sysbench/exploratoria/) |
| Como reproduzir | [`REPRODUCAO.md`](REPRODUCAO.md) |

Tags de referência:

| Tag | Commit | Significado |
|---|---|---|
| `pre-k8-codigo-congelado-3` | `77a385d` | último commit de código antes da campanha |
| `protocolo-sysbench-emenda-3` | `491788e` | protocolo final: N = 1, 4, 16, 64 |
| `calibracoes-aprovadas` | `1935767` | calibrações do gate aprovadas nos dois backends |
| `campanha-sysbench-concluida` | `1935767` | código usado nas 4 sessões oficiais |

Os dados brutos não estão no repositório. Eles ficam num pacote de arquivo com `SHA256SUMS`, fora do Git.
