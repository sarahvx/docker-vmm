# Protocolo do experimento Redis em Linux

> Versão editorial. O texto congelado antes da coleta está na tag
> `pre-redis-codigo-congelado` (`71935c7`). Mudanças posteriores só corrigem
> caminhos e links. O resultado da campanha, os desvios e o que foi
> confirmado no equipamento estão no
> [relatório final](../../resultados/redis/RELATORIO_REDIS.md).

Versão de 07/12/2026. Este documento define o desenho, a execução, os critérios
de validade e a análise da campanha Redis. As decisões são atribuídas à equipe.
Os resultados da seção 8 são exclusivamente do piloto de capacidade e não são
resultados científicos da campanha.

Rótulos: **[DECIDIDO]** decisão formal; **[VERIFICADO]** confirmado no código,
em teste ou em registro; **[PILOTO]** dado do piloto de capacidade;
**[HIPÓTESE]** ainda precisa de validação; **[PENDENTE]** depende de
verificação; **[ESTIMATIVA]** valor previsto.

## 1. Objetivo e desenho

A campanha compara dois backends Linux no mesmo notebook e na mesma máquina
virtual do Docker Desktop:

- **L-DVMM:** Docker Desktop com Docker VMM.
- **L-QEMU:** Docker Desktop com QEMU.

O fator experimental é **N**, número de pares cliente/servidor. Cada par tem
um servidor Redis e um cliente memtier; cada rodada cria **2N containers**.
Os níveis oficiais, escolhidos após o piloto, são **N = 1, 4, 16 e 32**
(2, 8, 32 e 64 containers). **[DECIDIDO: DR2]**

A unidade experimental é a rodada. Cada backend × N terá 30 rodadas válidas,
distribuídas por duas sessões daquele backend. Cada sessão tem 15 blocos; em
cada bloco cada nível é executado uma vez, em ordem aleatorizada. Pares,
conexões e segundos não são réplicas independentes.

São quatro sessões, em ordem ABBA ou BAAB, sorteada uma única vez:
A = L-DVMM e B = L-QEMU. A semente mestra é **R = 20270101**. A sessão K usa
R+K; continuações usam R+10+K e blocos extras usam R+20+K. O procedimento de
sorteio consta no [guia de execução](roteiro_redis.md), seção 3.

## 2. Ambiente e carga

O equipamento é um notebook Linux com processador Intel Core i7-1255U e
aproximadamente 11 GiB de RAM. A VM do Docker Desktop usa 4 vCPUs e
aproximadamente 4 GiB de memória. Os dois backends usam as mesmas versões e
os mesmos IDs de imagem:

- Servidor: `redis:8.2.11-bookworm`,
  `sha256:bb302517211721bf85ae3152b663c848a7cb36e79b02d69239ce20b5ddce95be`.
- Cliente: `docker-vmm-memtier:2.5.1`,
  `sha256:9478d004829e33c682272b82c8380b6098447b842de7f05dfaf7cbc728ade865`.
- O pacote memtier 2.5.1 usado na imagem tem SHA-256
  `00bfa6781605f479a5cc804d29319edd73d8d9d0bcf863636b63c9fc0a271bb1`.

O Redis não usa persistência: `--save ""`, `--appendonly no` e `/data` em
tmpfs. Os containers usam rede bridge interna, sem portas publicadas. Cada
servidor recebe 10.000 chaves, `piloto:1` a `piloto:10000`, com valores de
256 bytes. A pré-carga é verificada por resposta e por `DBSIZE`.

O memtier executa somente GET, com 1 thread, 16 conexões, pipeline 1 e padrão
de chave `R:R`. A carga é fechada, sem limite de taxa: cada conexão espera a
resposta antes de enviar o próximo GET. Uma rodada tem 10 s de aquecimento e
60 s de medição. As duas fases são execuções distintas do memtier. **[DECIDIDO:
DR9, modelo P1]**

A sessão usa baseline de 60 s e 15 blocos por backend. A recuperação é de
**30 s nas sessões oficiais**. No piloto, as rodadas de N=16 e N=32 usam
120 s para observar a recuperação da RAM do host; esse tempo não se aplica às
sessões oficiais.

## 3. Calibração, preparação e integridade

O gate de baseline reaproveita as calibrações aprovadas do Sysbench em
`config/limiares_L-DVMM.json` e `config/limiares_L-QEMU.json`, vinculadas à tag
`calibracoes-aprovadas` (`1935767`). O Redis lê esses arquivos e não grava em
`config/`. Não se usa `aprovar_calibracao.py --substituir`. **[DECIDIDO: DR6]**

Em cada sessão oficial, os SHA-256 de `scripts/host_monitor.py` e
`scripts/baseline.py` devem ser idênticos aos da base aprovada. O gate de
baseline deve aprovar antes da primeira rodada. Se reprovar, admite-se uma
única nova tentativa para a sessão, após investigação, novo reboot e repetição
da preparação completa. Duas reprovações seguidas exigem interrupção e nova
decisão documentada; não se recalibra silenciosamente.

Antes de cada bloco de campanha: backend selecionado e conferido, reboot,
checklist, captura ambiental de leitura, espera de 300 s, preflight e
verificação dos IDs de imagem. Os blocos verificam seus hashes e interrompem
a execução no primeiro erro. Dados, logs e registros de falhas são
preservados.

## 4. Métricas

### 4.1 Primária: GET/s agregado

A métrica primária é a soma das taxas GET bem-sucedidas de todos os pares:

`GET/s agregado = soma(keyspace_hits_do_par × 1000 / duracao_real_ms_do_par)`

Cada taxa usa a janela de medição real daquele par. `keyspace_hits` é obtido
dos contadores Redis antes e depois da fase; `duracao_real_ms` vem dos
timestamps do cliente, no relógio monotônico da VM. A soma de `Ops/sec` do
JSON do memtier é uma conferência, não a métrica primária. Também se relata
GET/s por par (agregado dividido por N).

A métrica agrega taxas de janelas próprias, não contagens em uma janela comum.
O skew de início é registrado por rodada e por N. A análise pode recalcular a
taxa na janela comum como sensibilidade, usando as séries temporais do JSON do
memtier; essa análise não substitui a métrica primária.

### 4.2 Latência

A latência é secundária. Os histogramas HDR de todos os pares são somados
contagem a contagem; p50 e p99 são lidos do histograma agregado. Não se somam
nem se calculam médias de percentis. Também se relatam a mediana dos p99 por
par e o pior p99 entre pares.

A carga é de loop fechado e não aplica correção de omissão coordenada. Assim,
quando o serviço demora, requisições que seriam iniciadas nesse intervalo não
existem e o p99 pode subestimar a latência sob taxa fixa. A soma dos histogramas
HDR é aproximada à resolução impressa no arquivo. Os percentis do JSON do
memtier são conferidos contra a grade do histograma. Se a conferência falhar,
somente a latência daquela rodada é marcada como não confiável; throughput e
validade geral da rodada permanecem independentes.

### 4.3 CPU e RAM do host

O coletor registra CPU total e por CPU lógica, RAM disponível, swap-in e
swap-out no baseline e na janela de carga. As medidas são descritivas e
comparativas entre backend × N.

As colunas de RAM do host são:

- `ram_disponivel_media_kib_baseline`: média de RAM disponível no baseline de
  20 s da rodada;
- `queda_ram_kib_carga`: média do baseline menos o mínimo de RAM disponível na
  janela de carga; valor positivo indica redução;
- mínimos de RAM disponível nas fases de criação, aquecimento, carga e
  recuperação;
- `ram_disponivel_fim_recuperacao_kib`: última amostra da recuperação;
- `n_anterior`: nível da rodada precedente na mesma sessão, vazio na primeira.

A limpeza, entre o fim da carga e o início da recuperação, não integra o
intervalo de mínimos por fase. A RAM livre da VM também é registrada nos pontos
de verificação descritos na seção 6; não substitui as medidas do host.

## 5. Critérios de validade

Uma rodada só é válida quando todos os critérios técnicos abaixo são
atendidos. O valor de GET/s, da latência ou de qualquer outra métrica não
determina validade.

1. Os 2N containers terminam com código zero e nenhum termina com `OOMKilled`.
2. Cada servidor completa a pré-carga de 10.000 chaves sem erro e informa
   `DBSIZE = 10.000`.
3. O JSON do memtier é válido; a medição dura 60 s ± 1 s; há zero erros de
   conexão, zero misses e nenhum registro de falha.
4. Em cada par, `calls == keyspace_hits > 0` e
   `0 <= calls - ops_get <= 16`. A diferença máxima corresponde às requisições
   que podem estar em voo nas 16 conexões com pipeline 1.
5. A sobreposição das janelas de medição é de pelo menos **59.000 ms** e a
   oscilação do offset do relógio da VM é de no máximo **50 ms**.
6. O coletor do host tem amostragem suficiente no baseline, carga e recuperação
   e termina com código zero.
7. A limpeza é confirmada: não sobram containers, volumes ou redes da rodada.
8. Nenhum sinal de interrupção é recebido durante a rodada.
9. O freio de memória não é acionado.

Skew de início superior a **250 ms** é alerta, não motivo de invalidação.
Registra-se o número de alertas, a mediana e o máximo por N. **[DECIDIDO:
DR7]**

Falha de infraestrutura — prazo esgotado de comando Docker, erro do Docker ou
falha de criação, início, cópia ou inspeção — é classificada separadamente de
falha do workload. Na campanha oficial, invalida somente a rodada, que deve
ser relatada; não é evidência de limite de capacidade. No piloto, a tentativa
é excluída e reposta, com no máximo duas reposições por nível em cada execução.
Se a falha persistir após as reposições, o nível fica “não avaliado”, nunca
“capacidade atingida”. Limpeza não confirmada, Docker sem resposta ou freio de
memória interrompem a sessão para evitar contaminação das rodadas seguintes.

## 6. Memória e freios

Os limites são:

- Host: pelo menos **2 GiB** de `MemAvailable` antes de iniciar uma rodada.
- VM: pelo menos **15% livre** nas leituras que governam o freio do driver.
- Aprovação de nível no piloto: pico estimado da VM de pelo menos **20% livre**.
- Projeção para o próximo nível no piloto: pelo menos **25% livre**.
- `MemTotal` do container comparado ao `docker info`: diferença máxima de 1%;
  acima disso, interromper como leitura de memória não confiável.

As leituras ociosas da VM (durante a criação, após o preparo e entre as fases)
continuam sujeitas ao freio. Uma leitura ociosa ausente ou inválida não é
tratada como memória disponível: a rodada para de forma segura.

### 6.1 Leitura durante o aquecimento: melhor esforço

Desde a emenda de 07/12/2026, a leitura da VM no aquecimento é **melhor
esforço**. Uma única consulta ao volume compartilhado verifica os registros
dos clientes e tenta ler `/proc/meminfo` enquanto o memtier do aquecimento
está ativo. Se a chamada falhar ou exceder o prazo, registra-se
`leitura_aquecimento_ok=false`, o motivo e a duração. Essa falha não invalida
a rodada nem aciona o freio.

Se a leitura for obtida e indicar menos de 15% livre, o freio é acionado. Após
a rodada, os timestamps monotônicos gravados por cada cliente determinam se
todos os memtier estavam ativos durante a leitura. A leitura só vale para a
estimativa de pico quando os intervalos de atividade dos N clientes cobrem
integralmente o intervalo da leitura.

Sem uma leitura validada no aquecimento, usa-se como estimativa de pico o
menor valor das leituras ociosas da rodada menos **3 pontos percentuais**.
Esse valor é usado tanto para o limite de aprovação de 20% como para a
projeção de 25%. A margem de 3 pontos percentuais é baseada no maior desvio
observado no piloto (1,73 p.p.), com folga; acima de N=32 permanece uma
hipótese.

Nenhum `docker exec` executado sob carga pode decidir validade ou freio. A
falha da consulta no aquecimento não se converte em “capacidade atingida”.

## 7. Piloto de capacidade e emendas

O piloto percorre N=1, 2, 4, 8, 16 e 32 em ordem crescente. Cada nível requer
duas rodadas válidas; nos dois maiores níveis aprovados são necessárias mais
três, totalizando cinco. N=64 é apenas exploratório e só poderia ser tentado
após aprovação de N=32 e sem bloqueio por projeção. O piloto termina no
primeiro nível reprovado, na projeção abaixo do limite ou em condição que
exija interrupção.

Um nível do piloto é aprovado quando alcança o número de rodadas válidas
exigido, não apresenta reprovação técnica ou de memória, mantém pelo menos
20% de memória livre segundo a leitura validada ou a estimativa substituta e
não é bloqueado pela projeção para N seguinte. Todas as tentativas, inclusive
as excluídas por infraestrutura, são mantidas e relatadas.

### Emendas anteriores à campanha

- **06/12/2026 — alinhamento:** invalida-se por sobreposição inferior a 59 s ou
  oscilação do relógio da VM acima de 50 ms. Skew acima de 250 ms passa a ser
  alerta. Motivo: medições anteriores do Sysbench mostraram que o skew em
  64 containers podia ultrapassar o valor observado em pilotos curtos.
- **06/12/2026 — contadores:** admite-se diferença de 0 a 16 entre chamadas
  Redis e operações GET do memtier por par, em vez de exigir igualdade exata;
  os valores representam operações ainda em voo ao final da janela.
- **07/12/2026 — aquecimento:** a leitura durante o aquecimento passa a
  melhor esforço; falha não invalida nem freia. A validação posterior usa os
  timestamps dos clientes. Sem leitura validada, aplica-se o desconto de
  3 p.p. às leituras ociosas.
- **07/12/2026 — infraestrutura do piloto:** falhas de infraestrutura são
  excluídas e repostas, com até duas reposições por nível. Não contam como
  reprovação por capacidade. Falhas anteriores à emenda são reclassificadas
  apenas na análise; os arquivos originais não são alterados.
- **Recuperação:** as rodadas piloto de N=16 e N=32 usam 120 s para observar
  a RAM do host. As sessões oficiais mantêm 30 s.
- **RAM do host:** registram-se as colunas de baseline, queda durante a carga,
  mínimos por fase, fim da recuperação e N anterior, conforme a seção 4.3.

## 8. Resultados do piloto de capacidade

Todos os valores desta seção são **[PILOTO]**, não resultados científicos.
“Válidas” mostra rodadas válidas sobre tentativas registradas. “Consulta /
leitura” apresenta as durações máximas em segundos, na ordem consulta dos
clientes / leitura da VM. “Margem” é a margem mínima da leitura no aquecimento
até o fim previsto dessa fase. Um “?” significa que a tabela de resumo não
informou a duração da consulta; não significa zero.

| Backend | N | Válidas | Skew máx. (ms) | Sobreposição mín. (ms) | VM livre mín. | Consulta / leitura máx. (s) | Margem mín. (s) | GET/s mediana |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L-DVMM | 1 | 2/2 | 0 | 60001 | 85% | 0,11 / 0,09 | 4,80 | 154133 |
| L-DVMM | 2 | 2/2 | 7 | 59995 | 81% | 0,10 / 0,08 | 4,82 | 176515 |
| L-DVMM | 4 | 2/2 | 7 | 59994 | 79% | 0,82 / 0,28 | 3,90 | 232250 |
| L-DVMM | 8 | 2/2 | 26 | 59978 | 76% | 0,52 / 0,25 | 4,22 | 230310 |
| L-DVMM | 16 | 5/5 | 116 | 59887 | 66% | 0,72 / 0,52 | 4,00 | 199334 |
| L-DVMM | 32 | 5/5 | 208 | 59799 | 49% | 1,53 / 0,80 | 3,09 | 162851 |
| L-QEMU | 1 | 5/5 | 0 | 60001 | 86% | 0,09 / 0,07 | 4,84 | 157482 |
| L-QEMU | 2 | 5/5 | 1 | 60000 | 85% | 0,11 / 0,07 | 4,82 | 181291 |
| L-QEMU | 4 | 2/4 | 6 | 59995 | 84% | 2,51 / 0,46 | 2,03 | 237145 |
| L-QEMU | 8 | 2/2 | 10 | 59992 | 80% | ? / 0,26 | 7,74 | 241870 |
| L-QEMU | 16 | 5/5 | 69 | 59934 | 69% | ? / 0,75 | 7,25 | 207063 |
| L-QEMU | 32 | 5/5 | 155 | 59852 | 51% | ? / 1,42 | 6,58 | 164212 |

No L-QEMU N=4, duas das quatro tentativas foram falhas de infraestrutura e
foram excluídas; as duas válidas foram aprovadas. Em N=8, 16 e 32 não foram
registradas falhas. Os máximos de skew da tabela são inferiores a 250 ms e
todas as sobreposições excedem 59.000 ms. O menor valor de VM livre foi 49%
no L-DVMM e 51% no L-QEMU, ambos acima do limite de aprovação de 20%.

O nível máximo comum aprovado foi N=32, com cinco rodadas válidas em cada
backend. N=64 foi bloqueado pelo freio de projeção e não integra os resultados.
No resumo do L-QEMU, as durações da consulta para N=8, 16 e 32 não estão
informadas, embora as margens da leitura estejam registradas. Esses resultados
descrevem somente o piloto de capacidade.

## 9. Plano de análise

A análise primária compara GET/s agregado por backend × N. Para cada condição,
relatam-se média, dispersão e intervalo de confiança de 95% por bootstrap. As
comparações entre backends em cada N usam Welch, com correção de Holm para as
comparações múltiplas entre níveis. Mann–Whitney é análise de sensibilidade.
Sessão é a unidade de agrupamento na análise de sensibilidade, para considerar
as quatro sessões e a ordem ABBA/BAAB; pares e blocos não são tratados como
unidades independentes.

RQ4 descreve a escalabilidade do GET/s agregado conforme N e backend. RQ3
descreve CPU e RAM do host, incluindo as colunas da seção 4.3. Latência
agregada é secundária e usa somente rodadas com latência confiável. Análises
exploratórias ficam separadas das análises pré-especificadas. As opções
estatísticas completas e a execução reprodutível constam em
[`PLANO_ANALISE_REDIS.md`](PLANO_ANALISE_REDIS.md) e `scripts/analise_redis.py`.

## 10. Registro das decisões DR1–DR10

| Decisão | Regra adotada |
|---|---|
| **DR1 — métrica primária** | M1: GET/s agregado, soma das taxas Redis por par e por janela real. |
| **DR2 — níveis oficiais** | N=1, 4, 16 e 32 pares; escolhidos após o piloto e registrados em `protocolo/redis/niveis_redis.json`. |
| **DR3 — piloto** | Duas válidas por nível; cinco nos dois maiores níveis aprovados; mínimo de 20% de memória livre na VM; falhas de infraestrutura são excluídas e repostas. |
| **DR4 — semente** | R=20270101; sessões R+K, continuações R+10+K e extras R+20+K. |
| **DR5 — imagens** | Salvar e carregar as imagens entre backends, preservando e conferindo o manifesto e os IDs. |
| **DR6 — calibração** | Reaproveitar os limiares aprovados do Sysbench; nenhuma escrita Redis em `config/`; duas reprovações de baseline seguidas exigem parada e nova decisão documentada. |
| **DR7 — skew** | Invalidar somente por sobreposição menor que 59 s ou oscilação do relógio da VM maior que 50 ms; skew acima de 250 ms é alerta. |
| **DR8 — latência não confiável** | Excluir somente a latência da rodada; manter a validade e o throughput se os demais critérios forem atendidos. |
| **DR9 — modelo de carga** | P1: loop fechado, pipeline 1 e sem limite de taxa; memtier envia o próximo GET após a resposta. |
| **DR10 — memória** | Host ≥2 GiB antes da rodada; VM ≥15% nos freios do driver; aprovação do piloto ≥20%; projeção do próximo nível ≥25%. O pico é estimado durante o aquecimento ou pelas leituras ociosas menos 3 p.p. |

## 11. Limitações e verificações no equipamento

O estudo usa um único notebook e dois backends de virtualização. Em N alto,
containers disputam quatro vCPUs; o efeito de N combina contenção de CPU e
rede virtual. A criação sequencial pode deixar os primeiros servidores ativos
por mais tempo. Frequência e temperatura do processador não são amostradas.

O skew cresce com N e as taxas primárias somam janelas deslocadas. A latência
de loop fechado não corrige omissão coordenada. A calibração de baseline foi
feita para o Sysbench e é reaproveitada por decisão; essa diferença de contexto
é uma limitação declarada.

A leitura de pico da VM ocorre no aquecimento de 10 s, não na medição de 60 s,
para manter comandos Docker fora da janela medida. A aproximação assume que a
memória requerida por par é semelhante nas duas fases. Sem leitura válida no
aquecimento, a estimativa usa leituras ociosas menos 3 p.p.; a regra acima de
N=32 não foi medida.

No equipamento da campanha devem ser confirmados: execução real em ambos os
backends; memória e alinhamento em N alto; `.hgrm` real e correspondência com
JSON; `/proc/meminfo` da VM; igualdade dos IDs após `docker save`/`load`;
limpeza após sinal real; e duração real das sessões.
