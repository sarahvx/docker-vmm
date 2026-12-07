# Protocolo Redis (Linux) — RASCUNHO

**Estado:** RASCUNHO de 06/12/2026, preparado no branch `redis`, a partir de
`v0.6-baseline` (commit `1bdb21c`; merge de `1935767` em 06/12; merge do
`main` = `0f2f815`, base oficial depois da campanha Sysbench, em 07/12/2026
~10h -03:00, commit `57edd55`). Decisões da
Sarah registradas na seção 10: DR1, DR3, DR5, DR8, DR9, DR10 (06/12/2026, noite,
-03:00) e DR4, DR6, DR7 (06/12/2026 22h34 -03:00). Pendente: DR2. Datas e
horas sempre em America/Sao_Paulo, com o fuso explícito. Mensagens de commits
anteriores (ex.: `1e0fdab`) citam "07/12" por causa do UTC; a data correta é
06/12/2026, noite, -03:00. O
resto é **[PROPOSTA]**, salvo quando outro rótulo aparece. As decisões são da Sarah
(operadora e responsável) e do revisor. Este arquivo não muda o
[PROTOCOLO_SYSBENCH.md](PROTOCOLO_SYSBENCH.md), que continua congelado. A
operação está em [roteiro_redis.md](roteiro_redis.md).

Rótulos: **[VERIFICADO]** conferido no código ou em teste; **[HIPÓTESE]**
plausível, ainda não conferido; **[PROPOSTA]** sugestão para decisão;
**[PENDENTE]** depende de algo que não foi feito; **[ESTIMATIVA]** tempo
previsto, não medido.

## 1. Desenho

- **Backends:** L-DVMM e L-QEMU, o mesmo notebook e a mesma VM do Sysbench
  (4 vCPU, ~3,87 GiB, 1 GiB de swap). **[RELATADO]**
- **Fator:** N = número de **pares** cliente/servidor. Cada par tem um
  servidor Redis e um cliente memtier; **cada N cria 2N containers**.
  O código aceita N em {1, 2, 4, 8, 16, 32, 64} (64 pares = 128 containers, o
  mesmo teto de containers do Sysbench). **[VERIFICADO no código]**
- **Unidade experimental:** a rodada. 30 rodadas válidas por condição
  (backend × N). Pares, conexões e segundos não são repetições.
- **Sessões:** 4, em ABBA ou BAAB (A = L-DVMM, B = L-QEMU, como a D14), sorteio
  com `scripts/sortear_sessoes.py` e uma **semente mestra Redis R própria**:
  **R = 20270101** (DR4, decidida em 06/12/2026 22h34 -03:00, antes do piloto e
  sem ver resultado; diferente de 20261206). Sementes derivadas na seção 8. Cada sessão tem 15 blocos; cada
  bloco roda uma vez cada N, em ordem aleatorizada pela semente da sessão
  (R+K). 2 sessões × 15 blocos = 30 rodadas por condição.
- **Sorteio dos blocos:** o mesmo algoritmo do Sysbench
  (`random.Random(semente).shuffle` por bloco; o driver Redis chama a própria
  `gerar_cronograma` do orquestrador). **[VERIFICADO em teste]**

## 2. Carga e rodada

- **Imagens:** `redis:8.2.11-bookworm` (servidor) e
  `docker-vmm-memtier:2.5.1` (cliente, Debian bookworm com o pacote
  `memtier-benchmark 2.5.1~bookworm`, SHA-256 fixo no Dockerfile).
  **[VERIFICADO no código]** As duas imagens precisam ter **o mesmo ID nos dois
  backends** (seção 7).
- **Servidor:** sem persistência (`--save ""`, `--appendonly no`, `/data` em
  tmpfs), rede bridge `--internal`, sem porta publicada. Pré-carga de 10 000
  chaves `piloto:1..10000` com valores de 256 bytes (SET via RESP), conferida
  por `DBSIZE`. **[VERIFICADO no código]**
- **Cliente:** memtier GET-only (`--ratio 0:1`), `--key-pattern R:R`,
  1 thread, 16 conexões, pipeline 1, percentis 50/95/99, JSON
  (`--json-out-file`) e histogramas HDR (`--hdr-file-prefix`).
  **[VERIFICADO no código]**
- **Barreira:** cada cliente espera um arquivo de liberação num volume
  compartilhado; o alvo é o relógio monotônico da VM + 2 s. Aquecimento de
  10 s e medição de 60 s são duas execuções do memtier, liberadas em
  sequência. **[VERIFICADO no código]**
- **Rodada nominal:** baseline de 20 s + 3 s + criação dos 2N containers e
  pré-carga (cresce com N) + 2 s + 10 s de aquecimento + 2 s + 60 s de medição +
  limpeza + 30 s de recuperação. **Sessão:** baseline de 60 s + gate.
- **Driver:** `python3 -B -m scripts.redis_sessao` (módulo novo; o
  `orchestrator.py`, o `host_monitor.py` e o `baseline.py` não foram
  alterados). **[VERIFICADO]**

## 3. Calibração, gate e preflight

- Calibração: **DR6 = reaproveitar** as calibrações aprovadas do Sysbench
  (tag `calibracoes-aprovadas`; seção 3.2). O driver Redis recusa o modo oficial se os SHA-256 de
  `host_monitor.py` e `baseline.py` divergirem da identidade de coleta da
  calibração (mesma função do Sysbench). **[VERIFICADO no código]**
- Além disso, em **toda** sessão (piloto ou oficial) o driver compara o
  SHA-256 de `host_monitor.py` e `baseline.py` com os valores da tag
  `pre-k8-codigo-congelado-3` (`77a385d`) e bloqueia antes do baseline de
  sessão se divergirem (`bloqueado_codigo_congelado_diferente`). O gate, sozinho,
  só compara com a identidade da calibração, que pode vir de outro commit.
  **[VERIFICADO em teste]**
- Recuperação: `DURACAO_RECUPERACAO_S` importada de `baseline.py` (30 s,
  mantida pela emenda 3 / D25). Nenhum 30 s fixo no código Redis.
  **[VERIFICADO no código]** A duração é um parâmetro (`--recuperacao-s`,
  padrão 30 s). O modo oficial recusa qualquer valor diferente de 30 s; o
  piloto aceita de 30 a 300 s. O BLOCO RP usa 120 s nas rodadas de 16 e 32
  pares, para medir a curva de retorno da RAM do host.
- Mitigação de tela (emenda 2): o checklist dos blocos Redis é o mesmo do
  BLOCO B atual (exige a mitigação quando `~/campanha_logs/mitigacao_tela.txt`
  existe); o BLOCO RP a exige sempre, como o BLOCO P. **[VERIFICADO em teste]**
- No modo oficial o driver exige: worktree limpa, Resource Saver inativo,
  Docker respondendo, nenhum VirtualBox de usuário, gate do baseline de sessão
  **aprovado**, backend conferido pelos processos KVM e IDs das imagens iguais
  aos do manifesto. **[VERIFICADO em teste com Docker simulado]**
- O preflight oficial é rodado pelo bloco, como no Sysbench, depois do reboot,
  do checklist e da espera de 300 s (Emenda 1a). O driver também grava a
  avaliação do preflight na configuração da sessão (só registro).

### 3.1 `config/` é rastreado: regras

**[VERIFICADO]** Desde `1935767` (tag `calibracoes-aprovadas`, objeto
`dc8fcd6`, aponta para `1935767`), `config/limiares_L-DVMM.json`,
`config/limiares_L-QEMU.json` e as propostas em `config/propostas/` são
**rastreados no Git**. A regra antiga "limiares nunca vão para o Git" **não vale
mais**. Regras para a campanha Redis:

- **(a) O Redis nunca escreve em `config/`.** Os scripts Redis só **leem**
  `config/limiares_<backend>.json` (`scripts/redis_sessao.py:517-518`;
  `scripts/redis_prototipo.py` pelo `carregar_calibracao_baseline`). Nenhum
  script nem bloco Redis cria, move ou altera arquivo em `config/`.
  **[VERIFICADO no código]**
- **(b) Nunca usar `aprovar_calibracao.py --substituir` com arquivo
  rastreado.** O `--substituir` **move** o arquivo ativo para
  `config/historico/` (`shutil.move`, `scripts/aprovar_calibracao.py:143-145`)
  e grava um novo no lugar. Com o arquivo rastreado, isso deixa a worktree
  suja (arquivo rastreado alterado + arquivos novos não rastreados), e o modo
  oficial exige worktree limpa. **[VERIFICADO no código]**
- **(c) A tag `calibracoes-aprovadas` tem que ser ancestral do HEAD do
  `redis`.** Conferência: `git fetch origin --tags` e depois
  `git merge-base --is-ancestor calibracoes-aprovadas HEAD && echo ANCESTRAL`.
  **[VERIFICADO em 06/12/2026]**: `ANCESTRAL` (o `redis` contém `1935767` pelo
  merge `1326a70`).

### 3.2 DR6 — calibração do gate: REAPROVEITAR (decidido, 06/12/2026 22h34 -03:00)

**Decisão da Sarah (06/12/2026 22h34 -03:00):** a campanha Redis usa as calibrações aprovadas do
Sysbench, `config/limiares_L-DVMM.json` e `config/limiares_L-QEMU.json`
(tag `calibracoes-aprovadas` → `1935767`; coleta no commit `6ef3ffd`).

**Como o gate carrega os limiares** [VERIFICADO no código, sem alterar
`baseline.py`]:
1. `carregar_calibracao_baseline(backend, caminho=None)` (`baseline.py:453`) lê o caminho recebido ou, sem ele, o fixo `config/limiares_<backend>.json`; o driver Redis passa esse mesmo caminho (`redis_sessao.py:517-518`).
2. O arquivo só vale como `calibrado` com aprovação explícita (K=8, 0 reprovações no leave-one-out, worktree limpa), SHA-256 da proposta conferido e `backend` igual ao pedido (`baseline.py:489-604`).
3. `avaliar_gate_sessao` (`baseline.py:606`) compara o baseline de sessão de 60 s com esses limiares; no modo oficial, reprovado = sessão bloqueada antes da 1ª rodada (`bloqueado_por_gate_baseline`).

**Opção descartada: K=8 novo (limiares só do Redis).** Motivo: custaria 8
baselines por backend e um passo de aprovação que hoje só existe com
`--substituir` (proibido, seção 3.1 b);
o gate mede o host **antes** de qualquer carga, com `host_monitor.py` e
`baseline.py` idênticos aos da calibração (SHA-256 conferido), então a carga
Redis não muda o que o gate mede.

**Regras:**
- O Redis só **lê** `config/`; nunca escreve (seção 3.1 a).
- Nunca usar `aprovar_calibracao.py --substituir` com arquivo rastreado (3.1 b).
- **Gate reprovado 2 vezes seguidas = PARE.** Se o baseline de sessão de 60 s
  reprovar, o BLOCO RD dá PARE e permite **uma** nova tentativa da mesma sessão
  (**aprovada pela Sarah com condição**, rodada 8): depois do ok do revisor, a
  nova tentativa repete o checklist **completo**, como numa sessão nova
  (confirmações manuais, checklist, imagens, captura, espera de 300 s e
  preflight), mais o **reboot conferido** (D18: o `uptime -s` tem de ser
  posterior ao lançamento bloqueado; senão PARE antes de lançar) e a
  **mitigação de tela obrigatória**. Mesma semente; nenhuma rodada tinha
  rodado. Se reprovar de novo, o BLOCO RD dá PARE e recusa novas
  tentativas: nova decisão da Sarah, **com emenda**; **sem recalibração
  silenciosa**. A tentativa bloqueada fica na pasta de dados e é relatada.
  **[VERIFICADO em teste com stubs]**
- **Desvio declarado (limitação):** os limiares foram calibrados para a
  campanha Sysbench, antes da campanha Redis; o estado do notebook (Docker
  Desktop, sistema, processos de fundo) pode ter mudado desde a coleta. A
  identidade de coleta lista `orchestrator.py` e `calibrar_baseline.py` do
  Sysbench, não o código Redis; o gate só confere `host_monitor.py` e
  `baseline.py`. Entra na seção 11.

## 4. Métricas (pré-definidas)

### 4.1 Métrica primária — opções

| Opção | O que é | Prós | Contras |
|---|---|---|---|
| **M1** | GET/s **agregado** = soma entre os pares dos GET bem-sucedidos na janela de 60 s, contados pelo **Redis** (delta de `keyspace_hits`) ÷ duração real de cada par | Contado no servidor; conferido contra o memtier (critério 4: 0 a 16 GETs em voo); análogo ao "EPS agregado" do Sysbench | Ignora latência |
| M2 | Soma do `Ops/sec` do JSON do memtier | Direto do cliente | Taxa arredondada pelo memtier; é o que M1 confere |
| M3 | p99 agregado (seção 4.2) | Mostra a degradação que o throughput esconde em N alto | Mais variável; depende de histogramas corretos |

**Decisão da Sarah (06/12/2026): M1** como primária; M2 só como conferência;
latência (M3) como secundária principal. Secundária adicional: GET/s por par
(M1 ÷ N), análogo ao "EPS por worker".

### 4.1.1 Agregação no tempo e efeito do skew

- **[VERIFICADO no código]** M1 é a **soma das taxas de cada par, cada uma na
  sua própria janela**, não GETs totais numa janela comum de relógio:
  - `redis_prototipo.py:778`: `get_bem_sucedidos_s = keyspace_hits × 1000 / duracao_real_ms`
    (delta do Redis entre "entre-fases" e "depois-medicao", dividido pela
    `Total duration` do JSON do memtier daquele par, `redis_metricas.py:85-110`);
  - `redis_sessao.py:275`: `get_s_redis_agregado = sum(p["get_s"] for p in pares)`.
- **[VERIFICADO no código-fonte do memtier 2.5.1]** O JSON tem série por
  segundo: `"Time-Serie"` dentro de `"Gets"`, com `Count` por segundo desde o
  início do teste (run_stats.cpp:1269-1279; o índice é `m_second`, "from start
  of test", run_stats_types.h:136), mais `"Start time"`/`"Finish time"` em ms
  (run_stats.cpp:1857-1861). O `medicao.json` de cada par é guardado. Logo, dá
  para recalcular o agregado **só nos segundos inteiros dentro da
  sobreposição** como análise de sensibilidade (resolução de 1 s; não
  implementado). **[HIPÓTESE]** o segundo k do memtier cobre
  [Start time + k s, Start time + (k+1) s).
- **Cota do erro [HIPÓTESE]:** com durações iguais D e skew de início S, cada
  par passa exatamente S fora da janela comum (no começo ou no fim). Se a taxa
  de um par nesses trechos for no máximo ρ vezes a taxa em regime (menos pares
  ativos → menos disputa), o erro relativo do agregado fica em
  **|erro| ≤ (S/D)·(ρ − 1)**. Com S = 0,45 s e D = 60 s, S/D = 0,75 %: ρ = 2 dá
  ≤ 0,75 %; ρ = 4 dá ≤ 2,25 %. Na prática a fração de pares ativos varia
  dentro dos S segundos, então o erro esperado fica abaixo da cota. O piloto
  (5 rodadas nos 2 maiores N) e a sensibilidade pela `Time-Serie` medem isso.

### 4.2 Latência — sem média de percentis

- Percentil não se soma nem se tira média. O **p50/p99 da rodada** é lido da
  **soma dos histogramas HDR** de todos os pares (cada par pesa pelo número de
  operações). Implementado em `scripts/redis_latencia.py`. **[VERIFICADO em
  teste]**
- Descritivos por par: **mediana dos p99 dos pares** e **p99 do pior par**
  (máximo). Servem para mostrar desigualdade entre pares, não substituem o
  agregado.
- **Latência de loop fechado** (pipeline 1: cada conexão espera a resposta antes
  do próximo GET), **sem correção de omissão coordenada**: quando o serviço
  atrasa, as requisições que sairiam nesse intervalo não existem e não são
  medidas, então o p99 tende a ser **subestimado** em relação a uma carga de
  taxa fixa. Vale igual para os dois backends; é declarado como limitação.
- Além da faixa de resolução, o total de operações do `.hgrm` tem de ser igual
  ao `ops_get` do JSON do mesmo par; p50/p99 ausente ou NaN também deixa a
  latência não confiável (sem exceção). As posições dos percentis usam
  aritmética inteira (`Fraction`). **[VERIFICADO em teste]**
- O histograma cobre **só a medição de 60 s**: aquecimento e medição são duas
  execuções do memtier, cada uma com o seu prefixo (`aquecimento-latencia`,
  `medicao-latencia`), e só o `medicao-latencia*` é lido. Entra a execução
  inteira de 60 s do memtier (inclusive a abertura das 16 conexões).
- **O p99 somado é aproximado**, não exato: o `.hgrm` traz só a grade impressa
  (granularidade 10 por metade da distância até 100 %, valores com 3 casas em
  ms). Cada contagem vai para o valor da linha (limite superior do
  intervalo), então o p99 somado nunca fica abaixo do exato da grade e fica, no
  máximo, uma linha acima.
- Conferência obrigatória, **dentro da resolução**: para cada par, o p50/p99 do
  JSON do memtier tem de cair entre o valor da linha anterior da grade e o da
  linha que alcança a posição do percentil (± 0,001 ms de arredondamento).
  **Regra: se não cair, só a LATÊNCIA daquela rodada é inválida**
  (`latencia_confiavel = False`, colunas de latência vazias no CSV, valores
  guardados no `resultado_rodada.json`). A rodada continua válida e o
  throughput entra na análise. **[VERIFICADO em teste]**, inclusive com fixture
  N = 1 (a "soma" de um histograma reproduz o p50/p99 do JSON).
- **[VERIFICADO no código-fonte do memtier 2.5.1]** Arquivos
  `<prefixo>_FULL_RUN_1.hgrm` e `<prefixo>_GET_command_run_1.hgrm`
  (run_stats.cpp:821 e 859); valores gravados em µs e impressos em ms
  (`run_stats_types.h`: `LATENCY_HDR_RESULTS_MULTIPLIER 1000`,
  `LATENCY_HDR_GRANULARITY 10`, 3 dígitos significativos); o JSON usa
  `hdr_value_at_percentile(…)/1000` com `%.3f` (run_stats.cpp:1301-1309).
  **[PENDENTE]** ver um arquivo real no notebook.

### 4.3 Host (RQ3)

Na janela de carga (do início da medição, com os 2 s de antecedência, até o
fim observado dos clientes) e no baseline de 20 s da própria rodada: CPU total
do host (média), CPU por CPU lógica, RAM disponível (mínima e média), deltas
de swap-in/swap-out e a diferença em relação ao baseline. Mesmo coletor e
mesmas funções do Sysbench. Extra Redis, só descritivo: memória livre da VM
(`MemAvailable` lido de `/proc/meminfo` dentro de um servidor) depois de criar
os 2N containers. **[HIPÓTESE]** esse `/proc/meminfo` é o da VM. Essas leituras
não pegam o pico; o pico é o mínimo do `MemAvailable` do host na carga (seção
6.2).

RAM disponível do host por rodada (`ram_host` no `resultado_rodada.json` e
colunas do CSV), só descritiva:
- `ram_disponivel_media_kib_baseline`: média no baseline de 20 s da rodada;
- `queda_ram_kib_carga`: essa média menos o mínimo na janela de carga
  (positiva = o host perdeu RAM disponível);
- mínimo por fase, entre eventos do `eventos_host.csv`: criação
  (`inicio_criacao_recursos` → `clientes_prontos`), aquecimento
  (`fim_comando_liberar_aquecimento` → `fim_aquecimento_observado`), carga
  (`janela_carga_inicio` → `janela_carga_fim`) e recuperação
  (`recuperacao_inicio` → `recuperacao_fim`). A limpeza, entre o fim da carga e
  o início da recuperação, não entra;
- `ram_disponivel_fim_recuperacao_kib`: última amostra da recuperação;
- `n_anterior`: N da rodada anterior na mesma sessão (vazio na primeira), para
  examinar o efeito de carryover.

## 5. Rodada inválida — só critérios técnicos

Uma rodada é **válida** só se todas as condições abaixo forem verdadeiras.
Nunca se invalida pelo valor medido.

1. Os 2N containers saem com código 0, sem `OOMKilled`.
2. Pré-carga com 10 000 respostas, 0 erros e `DBSIZE` = 10 000 em cada servidor.
3. memtier: JSON válido, não interrompido, duração de 60 s ± 1 s, 0 erros de
   conexão, 0 misses, CSV de falhas vazio.
4. Redis: 0 misses, 0 respostas de erro, `calls == keyspace_hits` e
   **0 ≤ calls − ops_get ≤ 16** em cada par (requisições em voo no fim: 16
   conexões com pipeline 1). **[HIPÓTESE; o piloto confirma]** O valor de
   `calls − ops_get` de cada par vai para o CSV (`get_em_voo_por_par`,
   `get_em_voo_max`). (Antes de 06/12: igualdade exata.)
5. Alinhamento: **sobreposição ≥ 59 s** e oscilação do offset do relógio da VM
   ≤ 50 ms. **O skew de início > 250 ms não invalida**: vira ALERTA registrado
   (`alerta_skew_inicio` no CSV), relatado por N como limitação, como no
   Sysbench. **DR7 decidida (06/12/2026 22h34 -03:00)**, antes de qualquer sessão oficial Redis;
   ver seção 5.1.
6. Coletor do host: amostragem suficiente no baseline da rodada, na carga e na
   recuperação; coletor encerrado com código 0.
7. Limpeza confirmada (nenhum container, volume ou rede da rodada sobrando).
8. Nenhum sinal recebido durante a rodada.
9. **[PROPOSTA, novo]** Freio de memória não acionado (seção 6.2).

### 5.1 Critérios de validade e emendas

- **Regra de congelamento:** os critérios desta seção ficam **congelados antes
  da 1ª sessão oficial Redis**. Qualquer mudança que venha do piloto entra como
  **emenda datada** neste arquivo (o que mudou, por quê, com que dado, antes de
  qual sessão), como as emendas do Sysbench. Nenhuma mudança depois de uma
  sessão oficial ter começado, salvo como emenda declarada e relatada.
- **Emendas já registradas (antes de qualquer dado Redis):**
  - 06/12 (rodada 4): critério 5 só por sobreposição; skew vira alerta.
    Motivo [RELATADO pelo chat do Sysbench]: na sessão 1 do Sysbench (L-DVMM,
    60/60 válidas) o skew com 64 containers teve mínimo 129, mediana 210 e
    máximo 452 ms (16 containers: mediana 17,8, máximo 29; 4: 1,7 e 5,7); o
    piloto de 1 rodada tinha dado 121 ms e subestimou a variação. Com 250 ms,
    32 pares (64 containers) teria muitas rodadas inválidas e a regra dos 10 %
    pararia a campanha.
  - 06/12 (rodada 5): critério 4 com 0–16 GETs em voo.
- **DR7 decidida (06/12/2026 22h34 -03:00): opção (b).** Invalidar só por sobreposição < 59 s
  ou oscilação do relógio da VM > 50 ms; skew de início > 250 ms é alerta
  registrado e relatado por N como limitação. Opções consideradas:

| Opção | Prós | Contras |
|---|---|---|
| (a) N mais baixo (parar onde o skew fica < 250 ms, ~8–16 pares) | Mantém o limite antigo; janelas bem alinhadas | Não chega a N alto (64 containers), que o professor pediu; perde a comparação com o Sysbench no mesmo número de containers |
| (b) **Só sobreposição ≥ 59 s** (skew vira alerta) — **decidida (DR7, 06/12/2026 22h34 -03:00)** | Mesmo tratamento do Sysbench (skew só registrado); garante ≥ 59 s de carga simultânea em todos os pares; invalida só o que é desalinhado de verdade (≥ ~1 s) | O agregado soma taxas de janelas deslocadas em até S (seção 4.1.1); precisa declarar o skew por N como limitação |
| (c) Limite tirado do piloto (ex.: máximo do piloto + margem) | Limite ajustado ao ambiente real | 5 rodadas por N ainda subestimam a cauda (o Sysbench mostrou 121 → 452 ms); limite escolhido depois de olhar dados, risco de parecer ajuste conveniente |

- **Limitação a declarar:** o skew de início cresce com N (no Sysbench, de
  poucos ms em 4 containers a centenas de ms em 64). Ele é relatado por N
  (mediana, máximo, número de rodadas com alerta) e entra na seção 11.

Categorias: `falha_workload` (3, 4, 5 e erro de execução), `falha_instrumentacao`
(6 e interrupção), `falha_infraestrutura` (7 e Docker sem resposta),
`freio_memoria` (9, junto com `falha_workload`).
Desde 07/12/2026 (piloto L-QEMU, N=4: um `docker exec` passou do prazo de 5 s com
a VM saturada), o **prazo esgotado de um comando docker** (`TimeoutExpired`) e o
**erro do próprio Docker** (código 125 do CLI, ou falha de create, start, cp,
inspect…) são `falha_infraestrutura`, não `falha_workload`. O código de saída do
comando rodado dentro do container (`exec`) continua sendo do workload, e o
prazo dos clientes (`container wait`) também. Se a leitura da VM do freio falhar
por isso, o freio continua agindo (fail-closed), mas a rodada leva as duas
categorias (`falha_infraestrutura` e `freio_memoria`). No piloto, uma falha de
infraestrutura **não é capacidade atingida**: o N fica "não avaliado", a rodada
continua contada como tentativa e fica fora da aprovação e da duração média. As
rodadas gravadas antes dessa regra são reclassificadas só na leitura (pelo texto
`TimeoutExpired`), sem alterar os arquivos.
Limpeza não confirmada, Docker sem resposta ou freio de memória **encerram a
sessão** (as rodadas seguintes poderiam ser contaminadas ou derrubar o Docker).

Latência que não confere com o JSON (seção 4.2) **não** invalida a rodada: só
a latência dela fica fora da análise.

Equivalente Redis de "worker sem os 60 relatórios" do Sysbench: um par que não
completa a medição sai com código ≠ 0 (critério 1), não gera JSON válido de
60 s ± 1 s (critério 3) ou tem GETs do Redis ≠ GETs do memtier (critério 4).
O memtier não grava relatório por segundo no nosso comando; a duração real de
cada medição vem do relógio da VM (`duracao_real_ms`).

## 6. Níveis de N e piloto de capacidade

### 6.1 Opções de níveis

| Opção | Pares (containers) | Prós | Contras | Campanha [ESTIMATIVA, seção 6.3] |
|---|---|---|---|---|
| N-A | 1, 2, 4, 8 (2–16) | Mais curta; contínua com o protótipo; pouco risco de saturar a VM | Não chega a N alto, que o professor pediu | 9,8–10,1 h |
| N-B (**fora do teto desde 06/12**) | 1, 4, 16, 64 (2–128) | Cobre de 2 a 128 containers (o teto do Sysbench) com 4 níveis; razão 4 | Pode passar da capacidade; níveis espaçados; 64 pares = o N que falhou no Sysbench L-DVMM | 10,7–12,4 h |
| N-C | 1, 2, 4, 8, 16 (2–32) | Dobra a cada nível, como o Sysbench | 5 níveis = sessões mais longas; não chega ao teto | 12,2–12,8 h |
| N-D | potências de 2 até o N máximo do piloto | Usa toda a capacidade medida | Duração só se sabe depois do piloto | 9,8–20,2 h |

**Teto (rodada 4, 06/12):** 32 pares (64 containers), o mesmo teto do
Sysbench oficial; 64 pares só como exploratório. As opções com 64 pares
(N-B, N-D até 64) ficam fora do desenho oficial.

**Recomendação:** decidir **depois do piloto**, com uma regra fixada antes
dele: 4 níveis, de 1 até o maior N aprovado nos **dois** backends, espaçados
geometricamente (por exemplo 1, 4, 16, 32 se 32 passar; 1, 2, 4, 8 se só 8
passar). Os níveis vão para `protocolo/niveis_redis.json` (com SHA-256) antes
da sessão 1.

### 6.2 Piloto de capacidade (BLOCO RP)

Em cada backend, depois do reboot, checklist (com a mitigação de tela,
obrigatória no RP), 300 s e preflight:

1. **Escalada:** N = 1, 2, 4, 8, 16, 32 (teto: 32 pares = 64 containers, o teto
   do Sysbench oficial), em ordem crescente, **2 rodadas por N** (sessão piloto
   com `--ordem-fixa`).
2. **Extras:** nos **2 maiores N aprovados**, +3 rodadas (5 no total), para medir a
   dispersão do skew e da sobreposição. O N só fica aprovado com as 5 válidas.
3. **Exploratório:** 64 pares (128 containers), **1 rodada, por último**, só se
   N = 32 foi aprovado com as 5 rodadas e sem freio por projeção. **Fora do
   desenho oficial**; aparece na tabela como EXPLORATÓRIO e não conta para o N
   máximo.

N aprovado = rodadas válidas suficientes (2 na escalada; 5 nos N das extras),
nenhuma outra rodada inválida (sobreposição ≥ 59 s e os demais critérios da
seção 5) e VM com ≥ 20 % livre no menor valor entre pós-preparo, **meio do
aquecimento** e entre-fases (rodada 8). Desde a emenda de 07/12/2026 (abaixo),
falha de infraestrutura não reprova: a rodada é excluída e reposta, e a leitura
do aquecimento que falhou é trocada pelas leituras ociosas − 3 p.p. A escalada
para no primeiro N **reprovado**:

- alguma rodada inválida que não seja de infraestrutura; ou
- memória livre da VM < 20 % nessas leituras; ou
- Docker sem resposta, limpeza não confirmada ou interrupção (PARE);
- **freio de memória** (abaixo).

Ou para com o N **não avaliado** quando as falhas de infraestrutura continuam
depois de 2 reposições (abaixo); isso não é capacidade atingida.

Saída: tabela por backend e N (válidas, duração, skew de início mediana/máximo,
rodadas com skew > 250 ms, sobreposição mínima, memória livre, GET/s) e o maior
N aprovado nos dois backends (`scripts/redis_capacidade.py`).

**Custo [ESTIMATIVA]** por backend, com os tempos de referência do Sysbench
(seção 6.3), 9 lançamentos × ~90 s (baseline de sessão de 60 s + início e fim)
e ~10 min de preparo (checklist, imagens, captura, 300 s, preflight):

| Backend | Escalada (12 rodadas) | Extras (6) | Exploratório (1) | Lançamentos | Total | Antes (2 × 1…64) |
|---|---|---|---|---|---|---|
| L-DVMM | 27 min | 14 min | 3 min | 13,5 min | **~67 min** (pessimista 74) | ~53 min |
| L-QEMU | 28 min | 15 min | 3 min | 13,5 min | **~69 min** (pessimista 76) | ~55 min |

Ou seja, **+~15 min por backend** em relação ao piloto anterior.

**O que acontece se a rodada exploratória (64 pares) falhar no L-DVMM** (como o
Sysbench com 128 containers): fica registrada como inválida, sem PARE e sem
mudar o N máximo. Se a falha for o Docker parar de responder, a sessão termina
como `docker_nao_responsivo` e o bloco dá **PARE**. Se uma rodada extra falhar,
aquele N deixa de ser aprovado (o N máximo baixa) e o bloco segue.
**[VERIFICADO em teste com stubs]**

**Freio de memória [PROPOSTA]** — para a escalada **antes** de derrubar o Docker:

| Onde | O que confere | Limite | Efeito |
|---|---|---|---|
| Driver, antes de criar recursos | `MemAvailable` do host (`/proc/meminfo`) | ≥ 2 GiB | rodada inválida (`freio_memoria`) sem criar containers; sessão encerrada |
| Driver, durante a criação | `MemAvailable/MemTotal` da VM a cada 8 servidores iniciados e no último | ≥ 15 % | para antes da carga, limpa, rodada inválida, sessão encerrada |
| Driver, depois de criar os 2N (a **pré-carga já aconteceu**) | idem | ≥ 15 % | idem |
| Driver, **no meio do aquecimento** (rodada 8: alvo + ~2 s, os N memtier do aquecimento ativos) — **melhor esforço** desde a emenda de 07/12/2026 | idem | ≥ 15 % | leitura obtida e abaixo do limite: para **antes da medição**, limpa, rodada inválida, sessão encerrada. Leitura que falha, passa do prazo ou não pega os N memtier ativos: **só registro** (`leitura_aquecimento_ok` = false e o motivo), sem invalidar nem frear |
| Driver, **entre as fases** (clientes ativos, antes de liberar a medição) | idem | ≥ 15 % | para **antes da medição**, limpa, rodada inválida, sessão encerrada |
| Driver, depois da medição | idem | — | **só registro** |
| Driver, na 1ª leitura de cada rodada | `MemTotal` do container × `MemTotal` do `docker info` | diferença ≤ 1 % | acima: **freio cego** (`freio_cego`): o RP e o RE dão **PARE** |
| Bloco RP, entre níveis | **Pico da VM**: menor % livre da VM **no meio do aquecimento** no nível (sem a leitura validada: menor ociosa − 3 p.p.), projetado para o próximo N (reta pelo consumo por par entre o nível anterior e o atual) | ≥ 25 % | o próximo N **não roda**; o nível atual continua aprovado |
| Bloco RP, por nível | Menor % livre da VM entre pós-preparo, **meio do aquecimento** e entre-fases, nas rodadas válidas (sem a leitura do aquecimento validada: menor ociosa − 3 p.p.) | ≥ 20 % | nível reprovado |
| Registro (sem freio) | `MemAvailable` mínimo do `host.csv` na janela de carga (`memoria_host_carga`, colunas `ram_disponivel_min_kib_carga`, `host_livre_min_pct_carga`) | — | conferência cruzada; aparece na tabela do RP |

Ordem dentro da preparação [VERIFICADO no código]: os N servidores são
criados e iniciados primeiro (leituras a cada 8, **sem dados**); depois, par a
par, a pré-carga (10 000 chaves de 256 B) e a criação do cliente; depois o
início dos clientes; e só então a leitura "depois de criar os 2N". Então as
leituras durante a criação não incluem a pré-carga (~2,5 MB de valores por
servidor), mas a leitura "depois de criar" e a "entre as fases" incluem.

**O que está vivo em cada leitura da VM** [VERIFICADO no código:
`redis_prototipo.py` `preparar`/`executar_fases`, `redis_cliente.py`
`executar_cliente`/`executar_fase`]:

| Leitura | Servidores Redis | Clientes do aquecimento (memtier) | Clientes da medição (memtier) |
|---|---|---|---|
| Durante a criação (a cada 8 e no último) | os já iniciados, **sem dados** | containers dos clientes ainda não criados | não |
| Pós-preparo ("depois de criar os 2N") | N, com a pré-carga | containers iniciados, só o `redis_cliente.py` esperando a liberação; **memtier não iniciado** | não |
| **Meio do aquecimento** (rodada 8) | N, com a pré-carga, recebendo GETs | **N memtier ativos** (cada cliente publica `aquecimento-iniciado.json` logo depois de iniciar o memtier; a leitura só vale com os N) | não iniciado |
| Entre-fases | N, com a pré-carga | **memtier já encerrou** (o estado da fase só é publicado depois de o processo sair) | não iniciado (o cliente espera a liberação) |
| Depois-medição | N, com a pré-carga | — | **já encerrados** (o driver espera `docker container wait` de todos) |

**O memtier da medição não está ativo em nenhuma leitura da VM**, e não pode
haver `docker exec` dentro da janela de medição. Por isso o **pico** é lido no
**meio do aquecimento**, que tem a mesma carga por par (mesmo comando do
memtier, 16 conexões, pipeline 1) e fica **fora** da janela de medição. Como é
feito [VERIFICADO no código e em teste com Docker simulado]: depois de liberar
o aquecimento, o driver espera 2 s + 2 s (alvo + ~2 s; até 07/12/2026, 2 s + 5 s), confere com uma
consulta ao volume compartilhado que **todos** os clientes publicaram
`aquecimento-iniciado.json` (prazo: alvo + 8 s) e lê `/proc/meminfo` com a
mesma `memoria_vm`. A leitura é gravada em `memoria_vm_aquecimento` e na
coluna `vm_memavailable_kib_aquecimento`. **[HIPÓTESE]** o relógio do driver
(host) e o alvo (relógio da VM) diferem só pela latência do `docker exec` de
liberação, então "alvo + 2 s" é aproximado; por isso o driver também confere
que a leitura terminou antes do fim previsto do aquecimento. Se não terminou, a
leitura não vale e o freio age. **[HIPÓTESE]** a memória de 10 s de
aquecimento representa a de 60 s de medição (mesma carga; o memtier não acumula
estado que cresça com o tempo além dos buffers das conexões); o piloto
compara com o registro do host.

**Tempos e margem da leitura no aquecimento (rodada 9, 07/12/2026 00h40 -03:00)**
[VERIFICADO no código e em teste]: cada rodada grava em
`tempos_leitura_aquecimento` e no CSV (`aquecimento_consulta_clientes_s`,
`aquecimento_leitura_vm_s`, `aquecimento_margem_s`): (a) a duração de
`clientes_aquecendo()`; (b) a duração da leitura `memoria_vm`; (c) a margem =
fim previsto do aquecimento − fim da leitura, em s (negativa = leitura atrasada,
que não vale). A tabela do RP mostra, por nível, a consulta e a leitura máximas e
a margem mínima. `clientes_aquecendo()` faz **uma** chamada `docker exec` (no
cliente do par 1) que lê os N arquivos `aquecimento-iniciado.json` do volume
compartilhado de uma vez; repete a cada 0,15 s só se algum ainda faltar. A
leitura da VM é outra chamada. Então o custo é de **2 `docker exec`** (mais
repetições se algum cliente atrasar), **não N**. **[HIPÓTESE, não medido]**
cada `docker exec` leva décimos de segundo com a VM folgada, e pode levar
vários segundos com 32 ou 64 pares saturando as 4 vCPUs. Até 07/12/2026 a janela útil era de
alvo + 5 s a alvo + 10 s (a confirmação vai até alvo + 8 s): com 2 chamadas de
até ~2 s cabe; acima de ~2,5 s cada, a leitura falha e o freio age (fail-closed;
o nível não passa, sem viés no resultado). O piloto mede esses tempos por N.

**Mudança de 07/12/2026 (depois do piloto L-DVMM e da 1ª parte do piloto
L-QEMU)** [VERIFICADO no código e em teste]: no L-QEMU, N=4, a consulta levou
2,51 s numa rodada e passou do prazo fixo de 5 s na outra (VM com as 4 vCPUs
saturadas); no L-DVMM a consulta máxima foi 1,53 s até N=32. Com o desenho
anterior, uma consulta de 5 s que desse certo já deixaria a leitura atrasada
(começava em alvo + 5 s). Agora a consulta começa em alvo + 2 s
(`LEITURA_AQUECIMENTO_S` = 2) e o prazo de cada `docker exec` da consulta vai
até o prazo de confirmação (alvo + 8 s; mínimo de 1 s), em vez de 5 s fixos.
A janela para consulta + leitura passa de ~5 s para ~8 s. Prazo esgotado
continua sendo `falha_infraestrutura`. Os dois valores ficam gravados nos
parâmetros da rodada (`leitura_aquecimento_s`, `prazo_confirmar_aquecimento_s`).
**Consequência declarada:** o piloto L-DVMM inteiro e a 1ª parte do
piloto L-QEMU (N = 1, 2 e as 2 rodadas de N = 4) leram a VM em alvo + ~5 s; a
continuação do L-QEMU e as sessões oficiais, em alvo + ~2 s. **[HIPÓTESE]** o
momento importa pouco: nos pilotos, a VM livre no aquecimento e entre as fases
diferiram de −87 a +69 MiB, sem crescimento sistemático. A leitura entre as fases e as
métricas da janela de medição não mudam.

**Emenda de 07/12/2026 (~19h, antes do congelamento): nenhum `docker exec` sob
carga decide validade ou freio.** Motivo: na continuação do piloto L-QEMU
(N = 4), a leitura da VM no aquecimento levou 7,66 s e terminou 0,04 s depois do
fim previsto do aquecimento; pela regra anterior isso virou freio de memória e
o nível foi dado como "capacidade atingida", com a VM 84 % livre. No QEMU, o
`docker exec` sob carga trava por segundos (consulta: até 2,51 s e uma acima de
5 s; leitura: até 7,66 s); com os containers ociosos responde em décimos de
segundo. **[VERIFICADO nos pilotos]** a leitura do aquecimento ficou no máximo
1,73 p.p. abaixo da menor leitura ociosa da mesma rodada (L-DVMM, 32 pares), e
≤ 0,85 p.p. nos demais níveis (L-DVMM 1 a 16 pares; L-QEMU 1, 2 e 4). Regras:

1. **Leitura do aquecimento = melhor esforço.** Um único `docker exec` no
   cliente do par 1, em alvo + ~2 s, conta os clientes que já publicaram o
   início do aquecimento, lê `/proc/meminfo` e marca o relógio monotônico da VM
   antes e depois. O prazo da chamada é o fim previsto do aquecimento (com
   menos de 1 s até lá, não tenta). Falha ou prazo esgotado: só registro
   (`leitura_aquecimento_ok` = false, `leitura_aquecimento_motivo`, duração), sem
   invalidar a rodada nem frear. Leitura obtida e com < 15 % livre: freia como
   as outras (o valor é real).
2. **Validação depois da rodada, sem `docker exec`:** a leitura só vale como
   pico se, para todos os N pares, o memtier do aquecimento começou antes dela e
   terminou depois dela (`inicio_monotonic_ns` ≤ antes e `fim_monotonic_ns` ≥
   depois em `aquecimento-estado.json`, mesmo relógio da VM).
3. **Sem a leitura validada**, o pico da rodada é a menor leitura ociosa
   (pós-preparo, entre-fases) **− 3 p.p.** (cerca de 1,7 × o maior valor
   observado, 1,73 p.p.); a aprovação (≥ 20 %) e a projeção (≥ 25 %) usam esse
   valor. **[HIPÓTESE]** a diferença cresce pouco com N; acima de 32 pares não
   foi medida.
4. **Piloto (BLOCO RP):** falha de infraestrutura (prazo de um comando docker
   esgotado, erro do Docker, ou, nos dados anteriores a esta emenda, freio por
   falha da leitura do aquecimento) **não é capacidade atingida**, nem na
   mensagem nem na decisão: a rodada é excluída e reposta, até **2 reposições
   por nível** em cada execução do bloco. Aprovação = rodadas válidas
   suficientes e nenhuma reprovação (VM abaixo do limite, projeção, freio por %
   livre ou outra rodada inválida). Todas as tentativas são relatadas.
5. **Continuação:** começa no N em que a execução anterior parou (reboot,
   checklist, 300 s e preflight), não altera nada do que já foi rodado e conta as
   rodadas válidas já obtidas. Cada continuação grava em arquivos próprios
   (`_continuacao`, `_continuacao2`, …). No L-QEMU, N = 4 já tem 2 válidas
   (uma do piloto e uma da 1ª continuação) e 2 falhas de infraestrutura.

O piloto L-DVMM inteiro e as rodadas do L-QEMU até esta emenda seguiram a regra
anterior (leitura do aquecimento obrigatória, fail-closed); a reavaliação deles
pela regra nova é feita só na leitura, sem alterar arquivos, e não muda nenhum
nível do L-DVMM.

**Por que não o host (rodada 8):** % livre do host não serve para o freio de
25 %. Em repouso o host tem ~7,7–7,9 GiB livres (K=8: 8.241.512 KiB no
L-DVMM, 8.089.800 KiB no L-QEMU) de ~11 GiB, e a VM ocupa no máximo ~4 GiB;
mesmo com a VM cheia o host ficaria com ~31–34 % livres [HIPÓTESE]. No
piloto do Sysbench com 128 containers o host só caiu a 5819 MiB (L-DVMM) e
6043 MiB (L-QEMU) livres [RELATADO]. Um limite de 25 % do host nunca seria
atingido (freio inerte). O mínimo do host na carga continua gravado, só como
**registro e conferência cruzada**; o freio do host ≥ 2 GiB antes da rodada
continua.

**Leitura que falha também aciona o freio** (host sem `MemAvailable`, ou
`docker exec … cat /proc/meminfo` com erro ou sem os campos), **exceto a do
aquecimento** desde a emenda de 07/12/2026: as leituras com os containers
ociosos (durante a criação, pós-preparo, entre-fases) nunca seguem sem freio.
No RP, sessão encerrada pelo freio = nível reprovado (sem PARE). No RD, o
BLOCO RE dá **PARE** com `freio_memoria` (não continuar sem o revisor).
**[VERIFICADO em teste]** com Docker simulado e stubs; **[HIPÓTESE]** o
`/proc/meminfo` de dentro do container é o da VM.

### 6.3 Duração da campanha (refeita com os tempos medidos do Sysbench)

**Fonte [VERIFICADO]:** piloto de capacidade do Sysbench
(PROTOCOLO_SYSBENCH.md §10.2, 1 rodada por N). Atenção: a segunda coluna
passada na rodada 2 (1,5; 20,7; 40,8; 121,0; 583,7 e 0,8; 24,7; 74,6; 243,9;
753,6) é o **skew de início em ms**, não logs + limpeza. Logs + limpeza
medidos: 0,5–6,1 s (L-DVMM) e 0,7–7,7 s (L-QEMU).

**Modelo [HIPÓTESE]:** rodada Redis com N pares ≈ rodada Sysbench com 2N
containers (que já inclui baseline de 20 s, 3 s, criação, carga e recuperação
de 30 s) + logs/limpeza + 2 s (a rodada Redis nominal é 127 s; a do Sysbench,
125 s). Abaixo de 8 containers usa o valor de 8. Faixa pessimista: + 1,2 s por
par (≈ 6 `docker exec` a mais por par, em série: PING, INFO server, pré-carga,
DBSIZE e 3 × INFO stats). Sessão = 15 min de preparo + 60 s de baseline + 15
blocos; campanha = 2 sessões por backend. Reproduzir com
`python3 -B -m scripts.redis_capacidade --referencia-sysbench --conjuntos 1,4,16,32 1,4,16,64`.

| Pares (containers) | L-DVMM (s) | L-QEMU (s) | Fórmula antiga 135 + 5·N (s) | Erro da antiga |
|---|---|---|---|---|
| 1 (2) | 129,8 | 131,9 | 140 | +6 a +8 % |
| 4 (8) | 129,8 | 131,9 | 155 | +18 a +19 % |
| 16 (32) | 136,7 | 142,8 | 215 | +51 a +57 % |
| 32 (64) | 146,9 | 158,2 | 295 | +86 a +101 % |
| 64 (128) | 168,4 | 188,8 | 455 | +141 a +170 % |

| Níveis | Bloco DVMM / QEMU | Sessão DVMM / QEMU | Campanha (4 sessões) | Pessimista | Fórmula antiga |
|---|---|---|---|---|---|
| 1, 4, 16, 32 | 9,1 / 9,4 min | 2,5 / 2,6 h | **10,3 h** | 11,4 h | 14,5 h |
| 1, 4, 16, 64 | 9,4 / 9,9 min | 2,6 / 2,75 h | **10,7 h** | 12,4 h | 17,1 h |

- A fórmula antiga **superestimava**: ~5 s por par contra ~0,6–0,8 s por par
  medidos no Sysbench (0,28 s por container no L-DVMM e 0,42 s no L-QEMU).
  Na campanha, sobrava +40 % (1, 4, 16, 32) e +60 % (1, 4, 16, 64).
- **Risco:** 64 pares = 128 containers, exatamente o N em que o Sysbench teve a
  rodada inválida no L-DVMM. A duração de 64 pares no L-DVMM vem dessa rodada
  inválida (n = 1).
- Mais os pilotos: ~50 min por backend se tudo passar (7 níveis × 2 rodadas,
  ~31 min de rodadas + ~20 min de preparo). O piloto mede a reta de verdade e o
  bloco RP refaz a estimativa **por backend**.

## 7. Imagens: o `.deb` do memtier e o mesmo ID nos dois backends

**[VERIFICADO no Git]** O `docker/Dockerfile.memtier` copia
`memtier-benchmark_2.5.1~bookworm_amd64.deb`, que não está no repositório; um
clone novo não consegue reconstruir a imagem.

| Opção | Como | Prós | Contras |
|---|---|---|---|
| **I1** | Não reconstruir: `docker save` das duas imagens num tar, SHA-256 do tar e manifesto com IDs e camadas (`scripts/redis_imagens.py`); `docker load` no outro backend; o driver confere os IDs antes de cada sessão | Garante bytes idênticos nos dois backends; não depende de rede; já implementado e testado com simulação | O tar (algumas centenas de MB [ESTIMATIVA]) fica fora do Git; precisa ser guardado com o SHA-256 |
| I2 | Dockerfile baixa o `.deb` da URL oficial com `ADD --checksum=sha256:00bfa678…` | Clone novo reconstrói, verificado pelo hash | **[PENDENTE]** URL não conferida (a rede desta nuvem bloqueou `packages.redis.io`); rebuild gera **outro ID**, então não serve para a campanha em curso |
| I3 | Versionar o `.deb` no Git (ou Git LFS) | Autocontido | Binário no repositório; **[HIPÓTESE]** memtier é GPL-2.0: redistribuir o binário pede indicar a fonte |
| I4 | Publicar a imagem num registry e usar por digest | Pull por digest em qualquer máquina | Conta, rede e exposição pública; mais uma dependência |

**Recomendação:** I1 para a campanha (o bloco RP cria o manifesto no 1º
backend e carrega o tar no 2º se as imagens faltarem) **e** registrar no texto
o SHA-256 do `.deb` (`00bfa678…`) e do tar. I2 depois da campanha, só para
reprodutibilidade, conferindo no notebook que o arquivo baixado tem o mesmo
SHA-256.

**[HIPÓTESE]** Com o *containerd image store* do Docker Desktop, o ID após
`docker load` pode diferir do original mesmo com as mesmas camadas. O
`redis_imagens conferir` distingue "mesmo conteúdo, ID diferente" e para; a
decisão fica com a Sarah. **[PENDENTE]** saber se os dois backends do Docker
Desktop compartilham o armazenamento de imagens (o bloco funciona nos dois
casos).

## 8. Parada, falhas e reserva

- Parar com **um único** Ctrl+C ou um único `kill -INT -- -<PID>` (o PID do
  launcher é o do `systemd-inhibit`). A limpeza da rodada corre com os sinais
  bloqueados; **um segundo sinal só é registrado** (`sinal_recebido`) e não
  interrompe a limpeza — diferença em relação à D23 do Sysbench.
  **[VERIFICADO em teste com sinal real e Docker simulado]**
- Mesmas regras da D21, com a semente Redis: continuação no mesmo backend com
  semente R+10+k e só os blocos restantes (o último bloco iniciado só conta se
  todas as suas rodadas forem válidas); até 3 blocos extras por backend com
  semente R+20+k; todas as válidas entram; todas as tentativas são relatadas;
  mais de 10 % de inválidas numa condição = parar e investigar.
- **Sementes com R = 20270101 (DR4)** [VERIFICADO no `bloco_RD.sh` e por
  conta]: sessões R+K (K = 1..4) = 20270102–20270105; continuações R+10+k
  (no máximo 4) = 20270111–20270114; extras R+20+k (no máximo 3 por backend,
  6 no total) = 20270121–20270126. Nenhuma colide com as do Sysbench
  (20261207–20261230). O
  BLOCO RD recusa só R = 20261206; 20270101 é aceito.

## 9. Plano de análise

Como a D20, por condição (backend × N): média, DP, mediana, IC 95 % bootstrap
por rodada (semente fixa registrada), diferença de médias com IC e diferença
relativa. Comparação primária: L-DVMM × L-QEMU em cada N (correção de Holm
para o número de níveis). Efeito de N dentro de cada backend. Sessão como
bloco (sessões 1 e 4 × 2 e 3). Latência: mesmas estatísticas sobre o p99
agregado das rodadas com `latencia_confiavel`.

**[PROPOSTA] Sensibilidade do agregado (não implementada):** recalcular o GET/s
agregado só na **janela comum** a todos os pares (do maior início ao menor fim),
somando, par a par, a série por segundo (`Time-Serie`) do JSON do memtier
nesse intervalo, e comparar com M1 por N. Serve para medir o efeito do skew
(seção 4.1.1); não muda a métrica primária. Os dados para isso já são
guardados: o JSON do memtier de cada par e fase (`par-<i>/aquecimento.json` e
`par-<i>/medicao.json`, com a série por segundo) fica na pasta da rodada e entra
no `SHA256SUMS` da sessão. **[VERIFICADO em teste]**

## 10. Decisões (registro de 06/12/2026, noite, -03:00) e pendências

| # | Decisão | Opções | Situação |
|---|---|---|---|
| DR1 | Métrica primária | M1, M2, M3 (seção 4.1) | **Decidido (Sarah, 06/12/2026): M1** |
| DR2 | Níveis de N | seção 6.1, com teto de 32 pares | **PENDENTE** (depois do piloto) |
| DR3 | Critérios do piloto | 2 rodadas por N (5 nos 2 maiores aprovados); VM ≥ 20 % | **Decidido (06/12/2026): como está** |
| DR4 | Semente mestra Redis R | qualquer inteiro ≠ 20261206, registrado antes do sorteio | **Decidido (Sarah, 06/12/2026 22h34 -03:00): R = 20270101**, antes do piloto, sem ver resultado (seção 8) |
| DR5 | Imagens | I1 a I4 (seção 7) | **Decidido (06/12/2026): I1** |
| DR6 | Calibração do gate | reaproveitar a do Sysbench / novo K=8 (seção 3.2) | **Decidido (Sarah, 06/12/2026 22h34 -03:00): reaproveitar** (tag `calibracoes-aprovadas`); K=8 novo **descartado**; gate reprovado 2 vezes seguidas = PARE com emenda |
| DR7 | Skew de início em N alto | (a), (b), (c) da seção 5.1 | **Decidido (Sarah, 06/12/2026 22h34 -03:00): (b)** — inválida só com sobreposição < 59 s ou oscilação do relógio da VM > 50 ms; skew > 250 ms = alerta, relatado por N |
| DR8 | Latência não confiável | só a latência fica fora / invalida a rodada | **Decidido (06/12/2026): só a latência fica fora** |
| DR9 | Modelo de carga | P1, P2, P3 (seção 10.1) | **Decidido (06/12/2026): P1.** P2 só exploratório, depois do oficial, se sobrar tempo |
| DR10 | Limites do freio de memória | host ≥ 2 GiB; VM ≥ 15 % (driver); projeção ≥ 25 % (RP) | **Decidido (06/12/2026): 2 GiB / 15 % / 25 %.** Rodada 8 (06/12/2026, noite, -03:00): aprovação (20 %) e projeção (25 %) pela VM **no meio do aquecimento** (o pico); o host fica só como registro (seção 6.2) |

### 10.1 DR9 — modelo de carga (opções; decidido P1 em 06/12/2026)

**[VERIFICADO no código-fonte do memtier 2.5.1]** `--rate-limiting=NUMBER` é
"The max number of requests to make per second from an individual connection"
(memtier_benchmark.cpp:2662-2665): o limite é **por conexão**. Com 1 thread e
16 conexões, a taxa por par é 16 × r. O valor é um inteiro ≥ 1
(memtier_benchmark.cpp:2070-2071). A resolução é de pelo menos 50 eventos/s:
o memtier manda `ceil(r/50)` requisições a cada intervalo
(memtier_benchmark.cpp:4791-4799), então a taxa efetiva pode ficar alguns %
abaixo de r quando r > 50 (ex.: r = 101 → 3 a cada 30,3 ms ≈ 99/s); com r ≤ 50 é exata (1 a cada 1/r s). Se r não puder ser atingido, "memtier will
do as many requests as possible" (mesmas linhas 2662-2665). O JSON grava
`rate_limit` (linha 721). **[HIPÓTESE, leitura de shard_connection.cpp:1357-1440]**
é um teto por conexão, não um agendamento aberto: com pipeline 1, uma
resposta lenta atrasa as próximas e o atraso não vira fila medida.

| | P1 — loop fechado (atual) | P2 — taxa fixa por par (mesmo r para todo N) | P3 — carga total fixa dividida entre os N pares |
|---|---|---|---|
| O que é | 16 conexões por par, sem limite: cada par faz o máximo que consegue | `--rate-limiting r`: cada par faz 16·r GET/s; total = 16·r·N, cresce com N | total R fixo; cada conexão faz R/(16·N) GET/s |
| Pergunta respondida | quanto cada backend aguenta (throughput) sob disputa | como a latência e a CPU mudam com N com a mesma carga por serviço | quanto custa espalhar o mesmo trabalho em N serviços |
| Métrica primária | GET/s (M1) | GET/s fica fixo por desenho: primária vira p99 ou CPU do host (DR1 muda) | idem P2 |
| Custo em tempo de código | nenhum (já implementado e testado) | ~1–2 h: parâmetro no driver e no cliente, registro de r, critério de "taxa atingida", testes | igual a P2, mais a divisão por N |
| Custo em tempo de notebook | nenhum além do piloto | r só pode ser escolhido depois do piloto P1 (capacidade no N máximo, no backend mais lento) + ~30 min por backend de confirmação de r no N máximo | piloto P1 + confirmação em N = 1 (um só memtier com 1 thread precisa dar R) e no N máximo, ~30–40 min por backend |
| Duração da rodada | igual (60 s) | igual | igual |
| Riscos | latência medida sob saturação, com cargas diferentes nos dois backends (a latência compara situações diferentes); em N alto a latência mistura fila e contenção de CPU | se r ficar alto, no N máximo o backend mais lento não atinge 16·r·N e vira P1 sem avisar → precisa de critério pré-declarado de taxa atingida (ex.: ≥ 95 % do alvo), que é critério sobre valor medido (decisão da Sarah); se r ficar baixo, N baixo fica ocioso e as diferenças somem | R ≤ capacidade de 1 par (N = 1) → em N alto a carga fica muito leve; R/(16·N) tem de ser inteiro para todos os N (para 1, 4, 16, 64: R múltiplo de 1024); em N alto a taxa por conexão fica baixa (ex.: R = 20 480 → 20/s por conexão em N = 64) e a latência passa a medir um serviço quase ocioso |
| Comparabilidade com o Sysbench | igual (Sysbench também é loop fechado, saturando CPU) | diferente | diferente |

## 11. Limitações

As mesmas do Sysbench (um notebook, 2 sessões por backend, janela do host não
alinhada ao segundo, frequência e temperatura não amostradas) e mais: em N
alto os 2N containers disputam 4 vCPUs, então o efeito de N mistura
contenção de CPU e de rede virtual; a criação sequencial dos pares deixa os
primeiros servidores ociosos por mais tempo; a memória da VM é lida em poucos
pontos (criação, depois de criar, entre as fases, depois da medição), não
continuamente. **Skew de início por N** (seção 5.1): cresce com N e é só
alerta; o agregado soma taxas de janelas deslocadas (cota na seção 4.1.1).
**Latência de loop fechado** sem correção de omissão coordenada (seção 4.2).
**Calibração reaproveitada do Sysbench** (DR6, seção 3.2): desvio declarado; os
limiares não foram coletados para a campanha Redis. **Memória:** o pico é lido
no meio do aquecimento (10 s), não na medição (60 s), para não pôr
`docker exec` na janela de medição; supõe-se a mesma memória por par nas duas
fases [HIPÓTESE] (seção 6.2).

### 11.1 Falhas herdadas da suíte de testes — resolvidas

**[VERIFICADO]** Os 4 testes que liam o `config/` real foram tornados
herméticos no `main` (commit `f9252f8`). O `redis` recebeu o `main` (`0f2f815`)
pelo merge `57edd55` (07/12/2026, -03:00) e o teste do protótipo Redis voltou à
versão hermética do `main` (`917cc94`). Suíte do `redis`: **265 testes, OK**
(100 % verde); **qualquer falha é problema real**. Os testes de análise do
Sysbench vindos do `main` precisam de `numpy`, `scipy` e `matplotlib`
instalados. Histórico em
[pendencias_testes_herdados.md](pendencias_testes_herdados.md).

## 12. O que só pode ser validado no notebook

Este branch foi preparado numa máquina **sem daemon Docker** (só o cliente
`docker` 29.9.3 instalado) e sem acesso a `packages.redis.io`. Tudo que
envolve Docker foi testado com simulação. **[PENDENTE]** no notebook:

1. Rodada real em cada backend com N = 1 (o primeiro passo do BLOCO RP).
2. N alto: memória da VM, tempo de criação por par (o b da seção 6.3) e
   dispersão do início das medições com 2N containers em 4 vCPUs.
3. Prazo do cliente esperando a liberação, `espera_liberacao_s(N) = 90 + N` s
   (`redis_cliente.py`). Conta [HIPÓTESE, ~0,3 s por `docker start` e ~0,2 s
   por `docker exec`, em série]: com 64 pares, do 1º cliente pronto até a
   liberação do aquecimento ≈ 63 × 0,3 (iniciar os outros) + espera dos
   `pronto.json` + 64 × 0,2 (INFO) + 2 s ≈ 35 s; entre as fases ≈ 64 × 0,2
   (estados) + 64 × 0,2 (INFO) + leitura de memória ≈ 26 s. Com 90 s fixos a
   folga seria ~55 s; com 154 s fica ~120 s. O piloto mede o tempo real.
4. Um `.hgrm` real do memtier 2.5.1 (nomes e unidade já conferidos no
   código-fonte) e a conferência `.hgrm` × JSON
   (unidade em ms).
5. `/proc/meminfo` dentro do container mostrando a memória da VM.
6. `docker save`/`docker load` entre os backends com o **mesmo ID**
   (containerd image store) e se os backends compartilham imagens.
7. Um Ctrl+C real (e o `kill -INT -- -<PID>` do launcher) com containers
   reais: limpeza completa e `sinal_recebido` no `eventos_host.csv`.
8. Duração real da rodada e da sessão (refazer a tabela da seção 6.3).
9. O SHA-256 do `.deb` baixado da fonte oficial (para a opção I2).
