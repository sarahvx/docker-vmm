# Protocolo experimental

O estudo tem duas campanhas, uma por benchmark. Cada pasta traz o protocolo,
os registros de sorteio e o guia de execução da campanha.

## Sysbench CPU — [`sysbench/`](sysbench/)

| Arquivo | Conteúdo |
|---|---|
| [PROTOCOLO_SYSBENCH.md](sysbench/PROTOCOLO_SYSBENCH.md) | Protocolo e plano de análise (decisões D1–D26 e emendas 1–3) |
| [planejamento_sorteio.md](sysbench/planejamento_sorteio.md) | Sorteio da ordem das sessões (método e resultado) |
| `sorteio_sessoes.json`, `.sha256`, `sorteio_sessoes.python.txt` | Registro do sorteio, hash e versão do Python |
| [roteiro_manual_campanha.md](sysbench/roteiro_manual_campanha.md) | Guia de execução da campanha |

O texto congelado antes da coleta está nas tags `protocolo-sysbench-congelado`
e `protocolo-sysbench-emenda-1`, `-2` e `-3`. O código usado na coleta está na
tag `campanha-sysbench-concluida`.

## Redis — [`redis/`](redis/)

| Arquivo | Conteúdo |
|---|---|
| [PROTOCOLO_REDIS.md](redis/PROTOCOLO_REDIS.md) | Protocolo (decisões DR1–DR10 e emendas de 06–07/12) |
| [PLANO_ANALISE_REDIS.md](redis/PLANO_ANALISE_REDIS.md) | Plano de análise, congelado antes da sessão 1 |
| `niveis_redis.json`, `.sha256` | Níveis oficiais de N escolhidos depois do piloto (DR2) |
| `sorteio_sessoes_redis.json`, `.sha256`, `sorteio_sessoes_redis.python.txt` | Registro do sorteio (R = 20270101), hash e versão do Python |
| [roteiro_redis.md](redis/roteiro_redis.md) | Guia de execução da campanha |

O texto congelado antes da coleta e o código usado nela estão na tag
`pre-redis-codigo-congelado`; as sessões rodaram no commit `7153737` (a tag
mais 2 linhas num teste).

Nas duas campanhas, as mudanças posteriores à coleta são editoriais (caminhos,
links e redação) e não alteram o método. Na coleta, todos esses arquivos
ficavam direto em `protocolo/`; é esse caminho que aparece nos registros das
sessões.
