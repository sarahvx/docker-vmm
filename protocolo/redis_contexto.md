# Contexto do Redis (para desenvolvimento no branch `redis`)

Estado em 06/12/2026. Este documento reúne o que existe sobre o Redis no
repositório e nos registros locais que não são versionados. Rótulos:
**[VERIFICADO]** visto no código ou nos arquivos nesta data; **[RELATADO]**
registrado em documento local, sem conferência nova; **[PENDENTE]** ainda não
decidido ou ausente.

Nada aqui é resultado. Os dados do Redis existentes são diagnósticos
funcionais e não entram no TCC como medida.

## 1. Papel do Redis no estudo

- **[RELATADO]** O enunciado da disciplina exige ao menos um workload
  representativo além do microbenchmark. O Sysbench CPU é o microbenchmark; o
  Redis é o workload cliente-servidor proposto (contexto consolidado de
  novembro; ESTADO_ATUAL).
- **[RELATADO]** Plano: 30 repetições válidas por condição (backend × N ×
  workload), com a rodada como unidade experimental. Com os 2 backends Linux e
  3 níveis de N, seriam mais 180 rodadas Redis.
- **[PENDENTE]** O desenho do Sysbench está sendo revisto para N alto (cerca
  de 5 níveis, escolhidos depois de um piloto de capacidade). Se o Redis vai
  seguir os mesmos níveis de N ainda não foi decidido.

## 2. Topologia B: N pares independentes em bridge

- **[RELATADO]** Decisão de 28/11/2026 (DECISOES.md): "Prototipar Redis em
  bridge, com N pares independentes e 2N containers. Manter cliente e servidor
  em containers distintos. Analisar escalabilidade por workload. A aprovação
  atual vale para desenvolvimento e testes locais. O protocolo científico, o
  build e a primeira execução real têm decisões ou autorizações próprias."
- **[RELATADO]** AGENTS.md: "No protótipo Redis em bridge, N conta pares
  independentes de servidor e cliente, com 2N containers. A escolha Redis é
  válida para prototipação. O desenho científico ainda depende de aprovação."
- **[VERIFICADO]** No código, `RodadaRedis.preparar` cria uma rede
  `bridge --internal` própria da tentativa
  (`scripts/redis_prototipo.py:316`) e, para cada par, um servidor e um
  cliente com `--pull never` na mesma rede (linhas 324 e 336). A
  configuração registra `containers_carga = 2 * n` (linha 227).
- **[RELATADO]** AGENTS.md: "A bridge mede comunicação interna à VM."
  Registrar a lacuna de reconexão e os limites da carga GET em laço fechado.

## 3. Parâmetros do protótipo

| Parâmetro | Valor | Onde | Rótulo |
|---|---|---|---|
| Imagem do servidor | `redis:8.2.11-bookworm` (oficial) | `redis_prototipo.py:36`, `manifesto_imagens.py:17` | [VERIFICADO] |
| Imagem do cliente | `docker-vmm-memtier:2.5.1` | `redis_prototipo.py:37`, `manifesto_imagens.py:18` | [VERIFICADO] |
| Versões | Redis 8.2.11, memtier 2.5.1 | `redis_prototipo.py:38-39`, `redis_cliente.py:15` | [VERIFICADO] |
| Dados | 10.000 chaves de 256 B, prefixo `piloto:` | `redis_prototipo.py:40-42` | [VERIFICADO] |
| Operação | só GET (`--ratio 0:1`), chaves aleatórias (`R:R`) de 1 a 10.000 | `redis_cliente.py:83-95` | [VERIFICADO] |
| Conexões | `--threads 1 --clients 16 --pipeline 1` | `redis_cliente.py:83-95` | [VERIFICADO] |
| Fases | 10 s de aquecimento + 60 s de medição (`FASES`) | `redis_cliente.py:16` | [VERIFICADO] |
| Percentis | 50, 95 e 99; HDR quando suportado | `redis_cliente.py:83-95` | [VERIFICADO] |
| Laço | fechado (cada conexão espera a resposta antes do próximo GET) | AGENTS.md; pipeline 1 | [RELATADO] |
| Validação temporal | folga de 1.000 ms; dispersão ≤ 250 ms; sobreposição ≥ 59.000 ms; oscilação do relógio ≤ 50 ms | `redis_prototipo.py:47-50` | [VERIFICADO] |
| N aceito na CLI | `--n` com `choices=(1, 2, 4)` | `redis_prototipo.py:771` | [VERIFICADO] |
| Backends | `--ambiente` com `choices=("L-DVMM", "L-QEMU")` | `redis_prototipo.py:770` | [VERIFICADO] |

## 4. Opções A/B/C

- **[PENDENTE]** Os registros locais citam "Opções A/B/C pendentes" e
  "decisão A/B/C" para o Redis, mas **o texto original de cada opção não foi
  encontrado** em nenhum arquivo do repositório nem nos registros locais
  (docs/, AGENTS.md, histórico de novembro, pastas do revisor). Ele não será
  reconstruído aqui. A operadora ou o revisor deve colar o texto original
  nesta seção antes de qualquer decisão.

## 5. Dockerfile do memtier e o `.deb` não versionado

- **[VERIFICADO]** `docker/Dockerfile.memtier`:
  - base `debian:bookworm-20261123-slim`, fixada por digest
    (`sha256:311f7a19…464f`);
  - copia `memtier-benchmark_2.5.1~bookworm_amd64.deb` do contexto de build;
  - confere o SHA-256 do pacote
    (`00bfa6781605f479a5cc804d29319edd73d8d9d0bcf863636b63c9fc0a271bb1`), que
    também vai no rótulo `dvmm.redis.memtier.deb.sha256`;
  - instala o pacote, `python3` e `redis-tools`, confere a versão
    `2.5.1~bookworm` e imprime as versões.
- **[VERIFICADO]** O `.deb` **não está no Git** (REPRODUCAO.md). Um clone
  novo não consegue construir a imagem do cliente.
- **[RELATADO]** As dependências APT (`python3`, `redis-tools`) não têm versão
  fixada; um build novo pode ser diferente. Por isso a imagem validada é
  preservada por ID entre os backends.
- **[PENDENTE]** Decidir como rastrear o `.deb`: versionar no Git (o tamanho
  precisa ser conferido), guardar fora com SHA-256 e URL de origem, ou baixar
  no build conferindo o SHA-256. A origem é o pacote publicado pela Redis
  para Bookworm amd64, segundo o comentário do Dockerfile.

## 6. Código existente

**[VERIFICADO]** Arquivos e funções, com as linhas em 06/12/2026:

- `scripts/redis_prototipo.py` (936 linhas): uma tentativa diagnóstica em
  bridge.
  - `salvar_json` (72), `docker` (78), `carga_inicial` (87),
    `contadores_redis` (98), `validar_get` (114), `validar_janelas` (125),
    `auditar_cliente` (147).
  - `class Par` (174).
  - `class RodadaRedis` (182): `pre_voo` (265), `preparar` (294),
    `preparar_servidor` (351), `esperar_arquivos` (376), `liberar` (390),
    `registrar_contadores` (398), `executar_fases` (405),
    `recursos_rotulados` (428), `finalizar` (446), `auditar` (716).
  - `class Interrupcao` (763) e `principal` (768).
- `scripts/redis_cliente.py` (200 linhas): roda **dentro** do container
  cliente (copiado pelo Docker).
  - `conferir_cliente` (46), `aguardar_liberacao` (64),
    `comando_memtier` (83), `executar_fase` (97), `executar_cliente` (150),
    `main` (189).
- `scripts/redis_metricas.py` (119 linhas): parser puro do JSON do memtier
  2.5.1 (`ler_memtier`, 52), que aceita os dois formatos de chave de percentil.
- Testes:
  - `tests/test_redis_prototipo.py` (562 linhas);
  - `tests/test_redis_cliente.py` (201);
  - `tests/test_redis_metricas.py` (143).
- Ligações com o resto do código:
  - `RodadaRedis` usa `ColetorHost` (`scripts/host_monitor.py`) e as
    checagens KVM de `scripts/orchestrator.py` (`listar_processos_kvm`,
    `avaliar_backend`), segundo o MAPA_CODIGO.
  - `scripts/baseline.py:33` aceita o workload `prototipo_redis`.
  - `scripts/manifesto_imagens.py:17-18` lista as duas imagens.
- **[RELATADO]** Pontos de manutenção (MAPA_CODIGO):
  - parâmetros repetidos entre `comando_memtier`, a pré-carga, o Dockerfile e
    os metadados (usar o cliente como fonte única);
  - acoplamento ao orquestrador do Sysbench pelas duas funções KVM;
  - inventário frágil em `recursos_rotulados` sob falha parcial.

## 7. Execuções anteriores (só descrição)

- **[VERIFICADO]** `dados/prototipo_redis/` (fora do Git) tem 3 tentativas
  diagnósticas de 03/12/2026, todas com `uso = diagnostico_funcional`:
  - `20261203T201424Z_…`: N=1, `codigo` 1, com `erro_validacao`;
  - `20261203T203342Z_…`: N=1, `codigo` 0, com janela validada e vazão
    agregada calculada;
  - `20261203T204054Z_…`: N=2, `codigo` 0, com os mesmos campos.
- **[RELATADO]** São testes funcionais e não servem como resultado. Os números
  não são reproduzidos aqui.
- **[PENDENTE]** Em qual backend cada tentativa rodou: o campo não foi lido
  nesta conferência.

## 8. Pendências

1. **[PENDENTE]** Texto original e decisão das opções A/B/C (seção 4).
2. **[PENDENTE]** Driver de campanha: sessões, blocos aleatorizados,
   sementes, baseline e gate, como no Sysbench, reaproveitando o que existe.
3. **[PENDENTE]** Níveis de N do Redis. A CLI aceita só 1, 2 e 4 hoje; N alto
   implica 2N containers.
4. **[PENDENTE]** Pilotos ×5 e congelamento dos parâmetros.
5. **[PENDENTE]** Conferir o armazenamento de imagens do L-QEMU (as duas
   imagens precisam estar presentes com o mesmo ID nos dois backends).
6. **[PENDENTE]** Rastreamento do `.deb` do memtier (seção 5).
7. **[PENDENTE]** Plano de análise do Redis (métrica primária, percentis
   conjuntos só com histogramas compatíveis), congelado antes dos dados.
8. **[PENDENTE]** Campanha Redis, executada pela operadora, depois da campanha
   Sysbench.
