# Relatório técnico — Redis no Linux: Docker VMM (L-DVMM) e QEMU (L-QEMU)

**Trabalho:** Avaliação experimental de desempenho do Docker VMM (TCC, IFPB).
**Equipe:** Augusto Emanuel, Kauê Luan e Sarah Ferreira.
**Coleta:** 07/12/2026 a 08/12/2026. **Versão do relatório:** 08/12/2026.

**Convenções**
- Cada seção de resultados traz uma nota de **proveniência** com o script, o commit e os arquivos de onde saem os números.
- Nenhum número foi digitado ou recalculado à mão.
- Diferenças são sempre **L-DVMM − L-QEMU**. A diferença relativa usa o L-QEMU como referência.
- Números decimais usam vírgula; separador de milhar é ponto.
- "GET/s" = operações GET bem-sucedidas por segundo.
- Afirmações não testadas pelos dados levam o rótulo **[HIPÓTESE]**.

## Resumo

Foram 238 rodadas válidas de 240 tentativas, em 4 sessões ABBA. O fator foi N = 1, 4, 16 e 32 pares cliente/servidor (2 a 64 containers).

**Desempenho (GET/s agregado)**
- Com N=1, a diferença foi de −1,36 % (L-DVMM − L-QEMU). A evidência é fraca e sensível ao teste: Welch-Holm p = 0,034 e Mann-Whitney-Holm p = 0,063. Nenhuma direção é concluída.
- Com N=4, no pico de vazão dos dois backends, a diferença foi de +0,32 %, sem significância.
- Com N=16, o L-DVMM ficou 1,52 % acima (Welch-Holm p < 0,001), bem mais que a variação entre as duas sessões do mesmo backend nesse nível (até 0,1 %).
- Com N=32, a diferença foi de +1,68 % (Welch-Holm p = 0,034). Ela é da mesma ordem da variação entre as duas sessões do mesmo backend nesse nível (0,8 a 1,5 %) e, por isso, não é robusta.
- A variação entre as duas sessões do mesmo backend foi menor que no Sysbench: até 0,5 % com N ≤ 16.

**Escalabilidade**
- O formato foi igual nos dois backends: ×1,48–1,50 de N=1 para N=4, depois queda de 31–32 % até N=32 (×1,01–1,04 em relação ao N=1).

**CPU do host**
- Ficou perto de 16,5 % com N=1 e de 32,3–33,0 % com N ≥ 4 nos dois backends. O L-DVMM usou 0,2 a 0,5 p.p. menos (análise exploratória). A diferença é pequena e deve ser lida com cautela, porque o custo do próprio coletor não foi medido (seção 10).

**RAM disponível do host**
- É a maior diferença e se repetiu nas duas sessões de cada backend.
- Durante a medição, a queda média foi de 98 a 1.303 MiB no L-DVMM (N=1 a N=32), contra 5 a 207 MiB no L-QEMU. No L-QEMU com N=32, a mediana foi de 86 MiB: a média de 207 MiB é puxada por 3 das 30 rodadas (seção 7.5).
- Sem a 1ª rodada de cada sessão, a diferença de RAM entre backends se mantém em todos os N (seção 8.8, exploratória).
- A memória do L-DVMM volta quase toda nos 30 s de recuperação.

**Latência (secundária)**
- Não houve latência agregada confiável pelo método pré-registrado: o driver leu o arquivo de histograma errado (seção 7.6).
- No recálculo exploratório a partir das tabelas de percentis (arquivo e folga de conferência definidos depois da coleta), o p99 do L-DVMM foi 8 % maior com N=4 e 8 % menor com N=32 (seção 8.4).

**Escopo**
- Um notebook, uma VM de 4 vCPU e uma carga de leitura (GET) em loop fechado.

## 1. Objetivo e questões

O objetivo é comparar dois backends de virtualização do Docker Desktop no Linux, com uma carga de rede e memória (Redis) executada em N pares cliente/servidor simultâneos:
- **L-DVMM:** Docker Desktop com Docker VMM;
- **L-QEMU:** Docker Desktop com QEMU/KVM.

São quatro perguntas:
- **Comparação primária de desempenho:** dentro de cada N, o GET/s agregado (soma das taxas GET dos pares) difere entre os backends?
- **RQ3 — recursos do host:** a CPU total e a RAM disponível do host durante a rodada diferem entre os backends?
- **RQ4 — escalabilidade:** como o GET/s agregado muda com N, de 1 a 32 pares, dentro de cada backend?
- **Latência (secundária):** p99 agregado das operações GET.

O protocolo e o plano de análise foram congelados antes da coleta ([`protocolo/redis/PROTOCOLO_REDIS.md`](../../protocolo/redis/PROTOCOLO_REDIS.md) e [`protocolo/redis/PLANO_ANALISE_REDIS.md`](../../protocolo/redis/PLANO_ANALISE_REDIS.md); tag `pre-redis-codigo-congelado`). A análise da seção 7 segue esse plano. As análises da seção 8 não foram pré-registradas.

## 2. Ambiente

| Item | Valor |
|---|---|
| Notebook | Lenovo IdeaPad 1-15IAU7, Intel Core i7-1255U: CPUs lógicas 0–3 = 2 P-cores com HT; 4–11 = E-cores. Cerca de 11 GiB de RAM |
| Sistema do host | Ubuntu, kernel 7.0.0-44-generic; Python 3.14.4 |
| Energia | Carregador ligado; perfil `balanced`; governor `powersave` nos 12 CPUs; turbo permitido (`no_turbo` = 0) |
| Docker Desktop | 4.99.0 (245822); cliente 29.10.0; engine 29.9.3; containerd v2.4.2; runc 1.5.2 |
| VM do Docker | Kernel 7.0.14-linuxkit e 4 vCPU nos dois backends; memória total informada pelo Docker de 3,87 GiB (L-DVMM) e 3,81 GiB (L-QEMU) |
| Backends | L-DVMM: opção Docker VMM; L-QEMU: opção QEMU |
| Servidor | `redis:8.2.11-bookworm`, ID `sha256:bb302517211721bf85ae3152b663c848a7cb36e79b02d69239ce20b5ddce95be` |
| Cliente | `docker-vmm-memtier:2.5.1` (memtier_benchmark 2.5.1), ID `sha256:9478d004829e33c682272b82c8380b6098447b842de7f05dfaf7cbc728ade865` |
| Código do experimento | Commit `7153737`, registrado com worktree limpa em cada sessão. Difere da tag `pre-redis-codigo-congelado` (`71935c7`) só em 2 linhas de um teste (`tests/test_blocos_redis.py`) |

Os IDs das imagens foram conferidos antes de cada sessão e são iguais nos dois backends.

**Proveniência:** capturas de ambiente `ambiente_redis_*` feitas antes de cada sessão (`docker version`, `docker info`, kernel, perfil de energia, governors, `no_turbo` e IDs das imagens) e `configuracao_sessao.json` de cada sessão (commit, worktree limpa e SHA-256 dos scripts).

## 3. Desenho experimental

- **Fator:** N = número de pares cliente/servidor, com níveis 1, 4, 16 e 32 (DR2). Cada rodada cria 2N containers (2, 8, 32 e 64).
- **Unidade experimental:** a rodada. Pares, conexões e segundos não são repetições.
- **Repetições:** previstas 30 rodadas válidas por condição (backend × N), ou seja, 240 no total.
- **Sessões:** 4 sessões, 2 por backend, cada uma depois de um reboot limpo.
  - A ordem foi sorteada entre ABBA e BAAB, com semente mestra R = 20270101, uma única vez e antes de qualquer dado.
  - O resultado foi **ABBA**: S1 e S4 = L-DVMM; S2 e S3 = L-QEMU ([`protocolo/redis/sorteio_sessoes_redis.json`](../../protocolo/redis/sorteio_sessoes_redis.json)).
- **Blocos aleatorizados:** cada sessão tem 15 blocos completos com N = 1, 4, 16 e 32, em ordem aleatória dentro do bloco, ou seja, 60 rodadas por sessão.
  - As sementes das sessões são R+1 a R+4 (20270102 a 20270105).
  - Continuações usariam R+10+K e blocos extras R+20+K. Nenhuma continuação foi necessária; blocos extras: ver seção 5.
- **Carga (DR9):**
  - servidor Redis sem persistência, com 10.000 chaves de 256 bytes;
  - memtier com 1 thread, 16 conexões, pipeline 1, só GET e padrão de chave `R:R`;
  - loop fechado e sem limite de taxa: cada conexão espera a resposta antes do próximo GET;
  - 10 s de aquecimento e 60 s de medição, como duas execuções separadas do memtier.
- **Rodada:** 20 s de baseline do host, criação e preparo dos pares, 10 s de aquecimento, 60 s de medição, limpeza e 30 s de recuperação.
  - A duração mediana foi de 130,5 s (N=1), 135,6 s (N=4), 154,3 s (N=16) e 179,2 s (N=32).
  - Cada sessão começa com um baseline de sessão de 60 s.

| Sessão | Backend | Semente | Início (local, −03:00) | Fim | Rodadas | Válidas |
|---|---|---|---|---|---|---|
| S1 | L-DVMM | 20270102 | 07/12 21:37:30 | 08/12 00:05:47 | 60 | 60 |
| S2 | L-QEMU | 20270103 | 08/12 02:11:44 | 08/12 04:45:29 | 60 | 59 |
| S3 | L-QEMU | 20270104 | 08/12 06:23:29 | 08/12 08:57:00 | 60 | 60 |
| S4 | L-DVMM | 20270105 | 08/12 09:45:19 | 08/12 12:13:37 | 60 | 59 |

**Proveniência:** `protocolo/redis/sorteio_sessoes_redis.json`, `configuracao_sessao.json` e `resultado_sessao.json` de cada sessão. O início é o do baseline de sessão e o fim é o último evento da última rodada (`eventos_host.csv`).

## 4. Procedimento

- **Ambiente durante a medição:** o mesmo da campanha Sysbench.
  - boot limpo e um só terminal aberto;
  - nenhuma VM de outro hipervisor;
  - carregador ligado e suspensão bloqueada;
  - Resource Saver do Docker Desktop inativo (declarado pela operadora nas 4 sessões);
  - escurecimento e bloqueio de tela desligados;
  - notebook sem uso durante a sessão.
- **Antes de cada sessão:**
  - seleção e conferência do backend;
  - reboot;
  - checklist (backend ativo, Docker respondendo, worktree limpa, mitigação de tela);
  - captura de ambiente;
  - espera de 300 s depois de o Docker ficar "running";
  - preflight oficial;
  - conferência dos IDs das imagens.
- **Gate de baseline (DR6):** reaproveita as calibrações aprovadas do Sysbench (`config/limiares_*.json`, tag `calibracoes-aprovadas`). O baseline de sessão de 60 s foi **aprovado** nas 4 sessões (e reprovado na tentativa de bloco extra; seção 5). Os SHA-256 de `host_monitor.py` e `baseline.py` foram conferidos em cada sessão.
- **Coleta no host:** o `host_monitor.py` lê `/proc/stat`, `/proc/meminfo` e `/proc/vmstat` a cada 1 s e registra os eventos da rodada.
  - A janela "de carga" do host vai do início ao fim da medição de 60 s (eventos `janela_carga_inicio` e `janela_carga_fim`).
- **Métrica primária (DR1):**
  - Em cada par: (`keyspace_hits` depois da medição − `keyspace_hits` entre as fases) × 1000 / duração da medição em ms.
  - A duração é a "Total duration" do JSON do memtier.
  - GET/s agregado = soma das taxas dos N pares. GET/s por par = agregado / N.
- **Memória da VM (DR10):**
  - Leituras ociosas de `/proc/meminfo` da VM, na criação, depois do preparo, entre as fases e depois da medição, com freio abaixo de 15 % livre.
  - A leitura durante o aquecimento é de melhor esforço (emenda de 07/12) e não decide validade.
  - O freio nunca foi acionado. A menor memória livre da VM foi de 45,8 % (N=32).
  - A leitura do aquecimento falhou por prazo em 2 rodadas L-QEMU N=4 (S2 `b04_p03` e S3 `b09_p01`). As duas são válidas, como prevê a emenda.

A operação passo a passo está em [`protocolo/redis/roteiro_redis.md`](../../protocolo/redis/roteiro_redis.md).

**Proveniência:** protocolo, seções 2–6; `configuracao_sessao.json` (`gate_baseline_sessao`, `resource_saver`, `codigo`); `resultados_redis.csv` de cada sessão (colunas `vm_memavailable_*`, `aquecimento_leitura_ok`).

## 5. Critérios de validade e resultado da coleta

- **Rodada válida (protocolo, seção 5):** só critérios técnicos invalidam, nunca o valor medido. Os critérios são:
  - containers com código 0 e sem OOM;
  - pré-carga com `DBSIZE` = 10.000;
  - medição de 60 s ± 1 s;
  - zero erros e zero misses;
  - `calls == keyspace_hits` e 0 ≤ `calls − ops_get` ≤ 16 em cada par;
  - sobreposição das janelas ≥ 59.000 ms e oscilação do relógio da VM ≤ 50 ms (DR7);
  - coletor completo;
  - limpeza confirmada;
  - nenhum sinal recebido e freio não acionado.
- **Resultado:**
  - 238 de 240 rodadas válidas;
  - nenhuma continuação;
  - `sha256sum -c` OK nas 4 sessões;
  - nenhum container, volume ou rede da campanha sobrou ao fim de cada sessão.
- **Rodadas inválidas:** as 2 foram classificadas como falha de workload pela guarda do relógio da VM (DR7). A oscilação da relação epoch − monotônico entre os clientes passou do limite de 50 ms:

| Sessão | Rodada | Backend | N | Oscilação do relógio da VM (ms) | Limite (ms) |
|---|---|---|---|---|---|
| S2 | `rodada_b09_p04_N4` | L-QEMU | 4 | 338,1 | 50 |
| S4 | `rodada_b15_p03_N16` | L-DVMM | 16 | 56,0 | 50 |

  Nas 238 rodadas válidas, o máximo foi de 21,8 ms (L-DVMM) e 5,2 ms (L-QEMU) (seção 8.7). O GET/s das duas rodadas inválidas, recalculado só para conferência, ficou dentro da faixa das válidas da mesma condição (233.187 e 194.455). Esses valores não entram em nenhuma análise.

- **Verificador independente** (`scripts/verificar_redis_independente.py`, sem importar o driver):
  - recalcula o GET/s agregado a partir dos contadores `INFO` do Redis e do JSON do memtier de cada par;
  - resultado OK em 238 de 238 rodadas válidas, com diferença relativa 0;
  - em todos os pares: `calls` = `keyspace_hits`, misses = 0 e nenhuma operação em voo (`hits − ops_get` = 0);
  - duração das medições entre 60.000 e 60.088 ms;
  - a soma de `Ops/sec` do memtier difere do GET/s do Redis em no máximo 0,0016 %.

| Backend | N=1 | N=4 | N=16 | N=32 | Total |
|---|---|---|---|---|---|
| L-DVMM (S1 e S4) | 30 | 30 | **29** | 30 | 119 |
| L-QEMU (S2 e S3) | 30 | **29** | 30 | 30 | 119 |

- **Desvio — blocos extras não executados:**
  - O protocolo prevê 30 rodadas válidas por condição e blocos extras (semente R+20+K) quando faltar alguma. A regra que indica um bloco extra depende só da contagem de rodadas válidas, não dos valores medidos.
  - Ao fim das sessões 3 e 4, o resumo da operação indicou 1 bloco extra para L-QEMU e 1 para L-DVMM.
  - Em 08/12, às 13:09, o bloco extra do L-QEMU (`redis-extra-L-QEMU-1`, semente 20270122, pasta `20261208_130918_b233ba`) foi **bloqueado pelo gate do baseline de sessão**: a dispersão da CPU total e a média da CPU lógica mais ocupada ficaram acima do limite. Nenhuma rodada foi medida.
  - O script de operação encerra um bloco extra na primeira reprovação do gate. A DR6 só exige parada e nova decisão documentada depois de **duas** reprovações seguidas, então ainda permitia uma 2ª tentativa.
  - A equipe decidiu **não fazer a 2ª tentativa nem o bloco extra do L-DVMM**. O motivo foi o prazo de entrega do trabalho. A decisão é mais conservadora que a DR6: nenhuma rodada foi acrescentada depois da reprovação do gate.
  - Para transparência: a decisão foi tomada depois de a análise primária já ter sido calculada (a tentativa extra rodou no commit `b0b23e0`, que já continha os resultados da seção 7).
  - **Resultado:** n = 29 rodadas válidas em L-QEMU N=4 e em L-DVMM N=16; n = 30 nas outras 6 condições. A análise usa todas as válidas, como foram coletadas. A pasta da tentativa extra não tem rodadas e não muda nenhum CSV nem figura; só entra na lista de hashes de entrada do `metadados.json`.
  - A tentativa extra rodou no commit `b0b23e0`, cujo código de coleta é igual ao de `7153737` (entre os dois só entraram scripts de análise, testes e resultados).
  - A proporção de inválidas por condição (1 de 30, 3,3 %) fica abaixo do limite de 10 % que exigiria parar.
- **Outra ocorrência antes da sessão 1:** a primeira tentativa de abrir a S1 (07/12 21:27:59) parou no checklist por worktree suja (`tests/test_blocos_redis.py`). Nada foi medido. O arquivo foi commitado (`7153737`) e a sessão foi aberta às 21:37.

**Proveniência:** `scripts/analise_redis.py` (`contagem.csv`); `resultados/redis/verificacao_independente.csv`; `resultados/redis/exploratoria/invalidas.csv` e `alinhamento.csv`; `resultado_rodada.json` das rodadas inválidas (`erro_validacao`); resumos e registro de parada dos scripts de operação.

## 6. Piloto de capacidade e escolha dos níveis

Antes da campanha, um piloto de capacidade percorreu N = 1, 2, 4, 8, 16 e 32 pares em ordem crescente, em cada backend.
- Cada nível exigiu 2 rodadas válidas; os dois maiores níveis aprovados exigiram 5.
- Um nível só era aprovado com pelo menos 20 % de memória livre estimada na VM e com a projeção para o nível seguinte acima de 25 %.

| Backend | N | Válidas | VM livre mín. | GET/s mediana |
|---|---|---|---|---|
| L-DVMM | 1 | 2/2 | 85 % | 154.133 |
| L-DVMM | 4 | 2/2 | 79 % | 232.250 |
| L-DVMM | 8 | 2/2 | 76 % | 230.310 |
| L-DVMM | 16 | 5/5 | 66 % | 199.334 |
| L-DVMM | 32 | 5/5 | 49 % | 162.851 |
| L-QEMU | 1 | 5/5 | 86 % | 157.482 |
| L-QEMU | 4 | 2/4 | 84 % | 237.145 |
| L-QEMU | 8 | 2/2 | 80 % | 241.870 |
| L-QEMU | 16 | 5/5 | 69 % | 207.063 |
| L-QEMU | 32 | 5/5 | 51 % | 164.212 |

- **L-QEMU N=4:** 2 das 4 tentativas foram falhas de infraestrutura (prazo esgotado de um `docker exec` de leitura durante o aquecimento) e foram excluídas e repostas.
- **Emendas de 07/12, antes da campanha:**
  - nenhum `docker exec` feito sob carga decide validade ou freio;
  - a leitura da memória da VM no aquecimento passa a ser de melhor esforço;
  - sem essa leitura, a estimativa usa as leituras ociosas menos 3 p.p.
- **Escolha (DR2):** N = 1, 4, 16 e 32.
  - N=32 foi o maior nível aprovado nos dois backends.
  - N=64 foi bloqueado pela projeção de memória.

**Proveniência:** protocolo, seção 8 (tabela completa, com skew, sobreposição e tempos de leitura), e `protocolo/redis/niveis_redis.json`. As linhas N=2 do piloto foram omitidas aqui.

## 7. Resultados pré-registrados

**Proveniência desta seção:** `scripts/analise_redis.py`, commit `71935c7` (sem alterações desde o congelamento).
- **Arquivos:** `resultados/redis/` (`resumo_backend_N.csv`, `comparacoes_primarias.csv`, `escalabilidade.csv`, `sessoes.csv`, `contagem.csv`, `rodadas.csv`, `metadados.json`).
- **Reprodutibilidade:** duas execuções geraram arquivos idênticos byte a byte.
- **Figuras:** `scripts/figuras_redis.py`, que só desenha os CSV acima e não recalcula estatística nenhuma.
- **Método estatístico:**
  - IC 95% bootstrap percentil por rodada, com 10.000 reamostragens e semente 20270101 (mais um rótulo por estimativa);
  - Welch com correção de Holm (k = 4);
  - Mann-Whitney com Holm só como sensibilidade.
- **Diferença relativa:** não é saída do script congelado. Vem de `exploratoria/bonferroni_diferencas.csv`, que repete as mesmas reamostragens da comparação primária: o IC da diferença absoluta é idêntico.
- **Multiplicidade:** os IC **não** são corrigidos para as 4 comparações. A correção de Holm vale só para os p-valores.

### 7.1 Métrica primária: GET/s agregado

| N | L-DVMM: média [IC 95%] (DP) | L-QEMU: média [IC 95%] (DP) | Diferença [IC 95%] | Dif. relativa % [IC 95%] | Welch p (Holm) | Mann-Whitney p (Holm; sensibilidade) |
|---|---|---|---|---|---|---|
| 1 | 154.520,0 [153.893,5; 155.161,1] (1.801,9) | 156.644,4 [155.263,9; 158.061,9] (4.005,4) | −2.124,4 [−3.708,6; −603,5] | −1,36 [−2,35; −0,39] | 0,034 | 0,063 |
| 4 | 232.160,2 [231.490,6; 232.833,4] (1.911,6) | 231.421,8 [229.871,3; 232.665,4] (3.892,0) | +738,4 [−655,5; 2.431,2] | +0,32 [−0,28; 1,06] | 0,363 | 0,688 |
| 16 | 196.693,6 [196.034,9; 197.551,7] (2.150,7) | 193.756,2 [192.954,1; 194.563,1] (2.281,9) | +2.937,4 [1.903,2; 4.087,8] | +1,52 [0,98; 2,12] | <0,001 | <0,001 |
| 32 | 160.409,1 [159.730,9; 161.172,5] (2.059,0) | 157.765,8 [155.738,1; 159.413,3] (5.272,5) | +2.643,3 [782,8; 4.792,2] | +1,68 [0,49; 3,07] | 0,034 | <0,001 |

- **N=1:** diferença de −1,36 %. É **evidência fraca e sensível ao teste**: Welch-Holm p = 0,034 e Mann-Whitney-Holm p = 0,063. Nenhuma direção é concluída.
- **N=4:** diferença de +0,32 %; o IC contém o zero.
- **N=16:** o L-DVMM ficou 1,52 % acima, com Welch-Holm e Mann-Whitney-Holm < 0,001. A diferença é bem maior que a variação entre as duas sessões do mesmo backend nesse nível (até 0,1 %; seção 7.7).
- **N=32:** diferença de +1,68 %, com Welch-Holm 0,034 e Mann-Whitney-Holm < 0,001. Ela é da mesma ordem da variação entre as duas sessões do mesmo backend nesse nível (0,8 a 1,5 %; seção 7.7) e, por isso, **não é robusta**.
- **Dispersão:** o L-QEMU teve desvio-padrão maior em N=1, 4 e 32 (2,0 a 2,6 vezes o do L-DVMM). Em N=4 e N=32, isso vem em parte de duas rodadas da S3 com CPU do host atípica (seção 8.2).
- **N=29:** as condições L-QEMU N=4 e L-DVMM N=16 têm 29 rodadas (seção 5).

![Figura 1 — GET/s agregado por N, com a diferença L-DVMM − L-QEMU no painel inferior](fig_get_agregado.png)

**Figura 1 — GET/s agregado por N.**
- **Painel superior:** média por backend com IC 95% bootstrap. L-DVMM = círculo cheio e linha contínua (azul); L-QEMU = quadrado vazado e linha tracejada (laranja). As séries estão deslocadas na horizontal só para ficarem visíveis; os valores de N são os do eixo.
- **Painel inferior:** diferença de médias L-DVMM − L-QEMU (mil GET/s), com IC 95% e linha do zero.

![Figura 2 — Diferença de médias do GET/s agregado](fig_diferenca_get.png)

**Figura 2 — Diferença de médias do GET/s agregado, L-DVMM − L-QEMU (mil GET/s), com IC 95% bootstrap e linha do zero.**

### 7.2 GET/s por par

| N | L-DVMM: média [IC 95%] | L-QEMU: média [IC 95%] |
|---|---|---|
| 1 | 154.520,0 [153.892,4; 155.146,0] | 156.644,4 [155.223,3; 158.077,0] |
| 4 | 58.040,1 [57.872,0; 58.209,1] | 57.855,4 [57.478,1; 58.162,4] |
| 16 | 12.293,3 [12.251,7; 12.346,6] | 12.109,8 [12.060,0; 12.159,6] |
| 32 | 5.012,8 [4.992,0; 5.036,5] | 4.930,2 [4.867,6; 4.983,0] |

Dentro de cada N, a diferença relativa entre backends é a mesma do GET/s agregado, porque o GET/s por par é o agregado dividido pelo mesmo N.

![Figura 3 — GET/s por par por N](fig_get_por_par.png)

**Figura 3 — GET/s por par por N.** Mesma codificação da Figura 1, sem painel de diferença.

### 7.3 RQ4: escalabilidade em N

GET/s agregado em relação ao N=1 do mesmo backend, com IC 95% bootstrap (numerador e denominador reamostrados de forma independente).

| N | L-DVMM: GET/s / GET/s(N=1) | L-DVMM: GET/s por par | L-QEMU: GET/s / GET/s(N=1) | L-QEMU: GET/s por par |
|---|---|---|---|---|
| 1 | 1,000 [0,994; 1,006] | 154.520,0 | 1,000 [0,987; 1,013] | 156.644,4 |
| 4 | 1,502 [1,495; 1,510] | 58.040,1 | 1,477 [1,461; 1,493] | 57.855,4 |
| 16 | 1,273 [1,266; 1,280] | 12.293,3 | 1,237 [1,225; 1,249] | 12.109,8 |
| 32 | 1,038 [1,032; 1,045] | 5.012,8 | 1,007 [0,991; 1,021] | 4.930,2 |

- O GET/s agregado sobe de N=1 para N=4 (×1,48–1,50) e depois cai: ×1,24–1,27 em N=16 e ×1,01–1,04 em N=32. Os dois backends têm o mesmo formato.
- O GET/s por par cai mais rápido que 1/N a partir de N=4.
- [HIPÓTESE] Com N=4 já são 8 containers (4 servidores e 4 clientes) para 4 vCPU, e cada par a mais passaria a dividir os mesmos vCPU. Os dados não medem a ocupação dos vCPU dentro da VM.
- O L-DVMM fica um pouco acima em todos os N > 1, porque começa abaixo em N=1 e termina acima em N=16 e N=32. A variação a partir de N=4 está na seção 8.3.

![Figura 4 — GET/s agregado relativo ao N=1](fig_escalabilidade.png)

**Figura 4 — GET/s agregado relativo ao N=1 do mesmo backend** (adimensional), com IC 95%. Mesma codificação da Figura 1.

### 7.4 RQ3: CPU do host na janela de medição

O plano pré-registrado é descritivo para o RQ3. A comparação com teste está na seção 8.5.

| N | L-DVMM: CPU (%) [IC 95%] | L-QEMU: CPU (%) [IC 95%] | L-DVMM: medição − baseline (p.p.) | L-QEMU: medição − baseline (p.p.) |
|---|---|---|---|---|
| 1 | 16,43 [16,39; 16,47] | 16,62 [16,58; 16,66] | 15,38 [15,28; 15,45] | 15,66 [15,60; 15,73] |
| 4 | 32,32 [32,26; 32,38] | 32,67 [32,53; 32,89] | 31,30 [31,20; 31,39] | 31,42 [31,03; 31,66] |
| 16 | 32,51 [32,47; 32,57] | 32,76 [32,71; 32,81] | 31,55 [31,49; 31,61] | 31,81 [31,75; 31,85] |
| 32 | 32,55 [32,52; 32,59] | 33,03 [32,71; 33,61] | 31,57 [31,50; 31,64] | 32,04 [31,72; 32,61] |

- A CPU total do host fica perto de 16,5 % com N=1 e entre 32,3 % e 33,0 % com N ≥ 4 nos dois backends.
- Em todos os N, a média do L-DVMM é menor (0,19 a 0,48 p.p.).
- O IC largo do L-QEMU em N=32 vem de uma rodada com 40,8 % de CPU (seção 8.2).

![Figura 5 — CPU total do host na janela de medição](fig_cpu_host.png)

**Figura 5 — CPU total média do host (%) na janela de medição**, com IC 95%. Mesma codificação da Figura 1.

### 7.5 RQ3: RAM disponível do host

Valores em MiB (a coleta grava KiB; 1 MiB = 1.024 KiB), média [IC 95%] (DP). O n e a mediana vêm de `resumo_backend_N.csv` (colunas `n` e `mediana`, convertidas para MiB).

**Queda de RAM disponível na medição** (média do baseline da rodada − mínimo na medição):

| N | L-DVMM: n | L-DVMM: média [IC 95%] (DP) | L-DVMM: mediana | L-QEMU: n | L-QEMU: média [IC 95%] (DP) | L-QEMU: mediana |
|---|---|---|---|---|---|---|
| 1 | 30 | 98,4 [83,6; 112,6] (41,6) | 97,4 | 30 | 5,4 [−3,8; 19,8] (35,5) | 2,4 |
| 4 | 30 | 159,5 [140,7; 182,7] (60,2) | 148,6 | 29 | 7,6 [−0,3; 17,0] (24,3) | 4,8 |
| 16 | 29 | 661,3 [640,8; 681,9] (57,0) | 664,2 | 30 | 38,5 [31,0; 47,1] (22,7) | 35,4 |
| 32 | 30 | 1.303,1 [1.269,6; 1.348,4] (112,4) | 1.283,6 | 30 | 207,1 [89,4; 360,9] (388,0) | 86,3 |

**RAM disponível mínima na medição:**

| N | L-DVMM: média [IC 95%] (DP) | L-QEMU: média [IC 95%] (DP) |
|---|---|---|
| 1 | 6.290,8 [6.194,5; 6.411,4] (311,5) | 6.019,0 [5.956,4; 6.082,2] (182,4) |
| 4 | 6.211,6 [6.110,5; 6.339,6] (330,4) | 5.997,5 [5.934,6; 6.062,2] (179,3) |
| 16 | 5.754,0 [5.657,5; 5.870,1] (299,4) | 5.984,3 [5.923,4; 6.047,1] (174,7) |
| 32 | 5.119,8 [5.018,4; 5.240,0] (321,0) | 5.924,0 [5.866,3; 5.982,8] (167,5) |

| N | Média no baseline da rodada: L-DVMM | L-QEMU | No fim da recuperação: L-DVMM | L-QEMU |
|---|---|---|---|---|
| 1 | 6.389,1 [6.289,6; 6.516,9] | 6.024,4 [5.963,2; 6.088,2] | 6.377,2 [6.280,8; 6.496,0] | 6.039,3 [5.979,3; 6.102,4] |
| 4 | 6.371,1 [6.262,0; 6.518,8] | 6.005,1 [5.943,5; 6.068,2] | 6.408,9 [6.312,8; 6.531,7] | 6.019,0 [5.957,7; 6.081,7] |
| 16 | 6.415,4 [6.314,2; 6.539,2] | 6.022,8 [5.959,9; 6.087,7] | 6.363,0 [6.278,5; 6.459,1] | 6.014,5 [5.953,1; 6.077,3] |
| 32 | 6.423,0 [6.305,7; 6.578,7] | 6.131,1 [5.983,4; 6.322,5] | 6.296,9 [6.219,2; 6.383,0] | 5.989,7 [5.934,1; 6.048,4] |

- **Queda na medição** = média do baseline da rodada − mínimo na medição.
  - **L-DVMM:** cresce com N, de 98 MiB (N=1) a 1.303 MiB (N=32).
  - **L-QEMU:** fica entre 5 e 39 MiB até N=16.
  - **L-QEMU N=32 (n = 30):** a mediana é de 86,3 MiB, mas a média é de 207,1 MiB e o DP de 388,0 MiB. A média é puxada por 3 das 30 rodadas, com quedas muito maiores que as outras (`rodadas.csv`):
    - a 1ª rodada da S2 (1.621 MiB) e a 1ª da S3 (1.502 MiB). As duas sessões começaram com N=32, e a 1ª rodada encontra a VM com memória ainda não alocada no host (seção 8.6);
    - a rodada `b02_p03_N32` da S3 (725 MiB), a mesma que teve CPU do host atípica (seção 8.2).
  - Sem a 1ª rodada de cada sessão (n = 28), a queda média do L-QEMU em N=32 fica em 110,3 MiB, com mediana de 85,1 MiB (seção 8.8).
- **Mínima absoluta:** com N ≤ 4, o L-DVMM tem mais RAM disponível; com N ≥ 16, tem menos. Os níveis absolutos dependem do nível de partida de cada sessão e boot (seção 8.6).
- **Mínimos por fase:** no L-DVMM, a queda começa na criação dos containers, e o menor valor aparece no aquecimento. Em N=32, os mínimos foram 5.270 MiB na criação, 5.068 no aquecimento e 5.120 na medição (`resumo_backend_N.csv`, colunas `ram_disponivel_min_kib_*`).
- **Swap:** swap-in e swap-out foram 0 páginas na janela de medição em todas as 240 rodadas.

![Figura 6 — Queda de RAM disponível do host durante a medição](fig_ram_queda.png)

**Figura 6 — Queda de RAM disponível do host durante a medição** (média do baseline da rodada − mínimo na medição, MiB), com IC 95%. Mesma codificação da Figura 1.

### 7.6 Latência (secundária): sem resultado pelo método pré-registrado

- **Resultado pré-registrado: sem resultado.** Nenhuma das 238 rodadas válidas teve latência marcada como confiável, então o p99 agregado pré-registrado tem n = 0 em todas as condições (DR8).
- **Causa:**
  - O driver lia o arquivo `medicao-latencia_GET_command_run_1.hgrm`.
  - No memtier 2.5.1, esse arquivo é um registro de intervalos do HdrHistogram, com histogramas comprimidos, e não a tabela de percentis impressa que o parser espera.
  - O parser parou na primeira linha (`"StartTimestamp","EndTimestamp",...`).
  - A tabela de percentis está em outro arquivo gravado pelo memtier na mesma pasta, `medicao-latencia_GET_command_run_1.txt`.
- **Pendência não cumprida:** o protocolo (seção 11) listava a conferência do `.hgrm` real contra o JSON como verificação a fazer no equipamento. Ela não foi feita antes da campanha.
- **Efeito (DR8):** só a latência fica sem resultado. A validade das rodadas e o throughput não dependem dela.
- **Recálculo exploratório:** a seção 8.4 recalcula a latência a partir das tabelas `.txt`, com as funções congeladas de `redis_latencia.py`.

**Proveniência:** `rodadas.csv` (coluna `latencia_confiavel` = False nas 240 linhas) e `resultado_rodada.json` (`metricas.latencia.erros`).

### 7.7 Sessão como agrupamento (descritivo, sem teste)

Média do GET/s agregado por sessão (15 rodadas por célula, 14 em S2 N=4 e S4 N=16).

| N | S1 (L-DVMM) | S4 (L-DVMM) | S4 − S1 (%) | S2 (L-QEMU) | S3 (L-QEMU) | S3 − S2 (%) |
|---|---|---|---|---|---|---|
| 1 | 154.778,9 | 154.261,2 | −0,33 | 156.786,9 | 156.502,0 | −0,18 |
| 4 | 232.703,7 | 231.616,7 | −0,47 | 231.203,5 | 231.625,5 | +0,18 |
| 16 | 196.593,9 | 196.800,4 | +0,11 | 193.799,0 | 193.713,4 | −0,04 |
| 32 | 161.587,5 | 159.230,8 | −1,46 | 158.379,0 | 157.152,6 | −0,77 |

- **Variação entre sessões do mesmo backend:** até 0,5 % em N ≤ 16 e de 0,8 a 1,5 % em N=32. Em N=16, ela é muito menor que a diferença entre backends (1,5 %).
- **Comparação com o Sysbench:** lá, a segunda sessão de cada backend ficou 1,8 a 2,6 % acima da primeira. No Redis não aparece esse degrau (seção 8.1).

## 8. Análises exploratórias (não pré-registradas)

As análises desta seção foram escolhidas depois de ver os resultados primários. Elas avaliam a robustez dos resultados e não substituem a seção 7.

**Proveniência desta seção:** `scripts/analise_redis_exploratoria.py`, commit `904efb2`; a seção 8.8 usa `scripts/analise_redis_sem_primeira_rodada.py`, commit `312d323`.
- **Arquivos:** `resultados/redis/exploratoria/` (CSV citados em cada subseção e `metadados.json`).
- **Método:** o script reutiliza a leitura das rodadas, o bootstrap e a correção de Holm do script congelado. Os p-valores desta seção recebem Holm dentro de cada família de 4 comparações (uma por N).
- **Modelo misto:** não foi ajustado; a alternativa simples é a "sessão como unidade" (seção 8.1).

### 8.1 Multiplicidade, sessão e tempo

**IC de Bonferroni** (98,75 %, 4 comparações) da diferença do GET/s agregado (`bonferroni_diferencas.csv`):

| N | Dif. rel. (%) | IC 95% sem correção | IC 98,75% (Bonferroni) |
|---|---|---|---|
| 1 | −1,36 | [−2,35; −0,39] | [−2,59; −0,08] |
| 4 | +0,32 | [−0,28; 1,06] | [−0,42; 1,29] |
| 16 | +1,52 | [0,98; 2,12] | [0,82; 2,28] |
| 32 | +1,68 | [0,49; 3,07] | [0,21; 3,50] |

**Estimativas que usam a sessão** (GET/s agregado; L-DVMM − L-QEMU em %, com IC 95% bootstrap estratificado por sessão; `abba_backend.csv`):

| N | ABBA: média(S1,S4) − média(S2,S3) | Par S1 − S2 | Par S4 − S3 | Degrau: média(S3,S4) − média(S1,S2) | Sessão como unidade (gl = 2) |
|---|---|---|---|---|---|
| 1 | −1,36 [−2,31; −0,39] | −1,28 [−2,39; −0,18] | −1,43 [−2,98; 0,19] | −0,26 [−1,25; 0,72] | −1,36 [−2,17; −0,54] |
| 4 | +0,32 [−0,28; 1,05] | +0,65 [−0,03; 1,32] | −0,00 [−0,97; 1,29] | −0,14 [−0,84; 0,46] | +0,32 [−0,76; 1,41] |
| 16 | +1,52 [0,95; 2,13] | +1,44 [0,66; 2,22] | +1,59 [0,84; 2,54] | +0,03 [−0,52; 0,62] | +1,52 [1,27; 1,77] |
| 32 | +1,68 [0,55; 3,04] | +2,03 [0,66; 3,19] | +1,32 [−0,41; 3,80] | −1,12 [−2,44; −0,07] | +1,68 [−1,95; 5,30] |

- **Sinal consistente:** em N=1, N=16 e N=32, os dois pares de sessões vizinhas têm o mesmo sinal da diferença primária. Em N=4, um par fica perto de +0,6 % e o outro perto de 0.
- **Sem degrau entre as metades:** o degrau fica entre −0,3 % e +0,03 % em N ≤ 16. Em N=32 é de −1,1 %, e o ABBA o equilibra, porque cada backend tem uma sessão em cada metade.
- **Sessão como unidade:** usa as 4 médias de sessão como observações. Em N=1 e N=16, o IC exclui o zero; em N=4 e N=32, inclui. Com 2 sessões por backend, a variância entre sessões é mal estimada.
- **CPU do host:** pela estimativa ABBA, o L-DVMM usa 0,19 a 0,48 p.p. menos, com o mesmo sinal nos dois pares de sessões em todos os N.

**Tendência no tempo** (`tendencia_inclinacoes.csv`): inclinação do GET/s agregado contra as horas desde a 1ª rodada da sessão, em %/h, com IC 95% t (gl = n − 2).

| Sessão | N=1 | N=4 | N=16 | N=32 |
|---|---|---|---|---|
| S1 L-DVMM (21h40–00h04) | +0,25 [−0,56; 1,05] | −0,12 [−0,72; 0,47] | −0,33 [−0,77; 0,12] | −0,27 [−1,27; 0,73] |
| S2 L-QEMU (02h14–04h44) | −0,80 [−2,35; 0,76] | +0,26 [−0,64; 1,15] | −0,84 [−1,90; 0,21] | −1,51 [−2,97; −0,06] |
| S3 L-QEMU (06h26–08h55) | −1,51 [−3,76; 0,74] | +0,40 [−1,26; 2,05] | +0,00 [−0,65; 0,65] | +1,49 [−1,77; 4,75] |
| S4 L-DVMM (09h47–12h12) | −0,39 [−1,44; 0,67] | −0,41 [−1,10; 0,27] | −0,78 [−2,04; 0,48] | +0,01 [−0,66; 0,67] |

- Só 1 das 16 inclinações tem IC que exclui o zero (S2, N=32, −1,51 %/h). Isso é esperado por acaso com 16 intervalos de 95 %.
- Em N=32, a 1ª rodada de S2 e de S3 foi a mais alta da sessão (seção 8.2), o que puxa a inclinação de S2 para baixo. Em S3, o efeito é compensado por uma rodada baixa no começo da sessão.

![Figura 7 — GET/s agregado de cada rodada válida, por sessão](exploratoria/fig_rodadas_sessao.png)

**Figura 7 — GET/s agregado de cada rodada válida, por sessão e N.**
- Azul/círculo = L-DVMM e laranja/quadrado = L-QEMU.
- Marcador cheio = 1ª sessão do backend; vazado = 2ª.
- Traço = mediana da sessão. Cada painel tem a própria escala.

![Figura 8 — GET/s agregado ao longo da sessão](exploratoria/fig_tendencia_sessao.png)

**Figura 8 — GET/s agregado ao longo da sessão (N=4 e N=32).**
- Pontos: rodadas válidas; retas: mínimos quadrados por sessão.
- Mesma codificação da Figura 7; reta contínua = 1ª sessão do backend, tracejada = 2ª.

### 8.2 Sensibilidade do GET/s agregado

Comparação L-DVMM − L-QEMU com três recortes. Nenhum deles substitui a análise primária (`sensibilidade_get.csv` e `sensibilidade_excluidas.csv`).

| Recorte | N | Rodadas (L-DVMM/L-QEMU) | Dif. relativa % [IC 95%] | Welch p (Holm) | Diferença das medianas |
|---|---|---|---|---|---|
| Todas as válidas (= seção 7.1) | 1 | 30/30 | −1,36 [−2,35; −0,39] | 0,034 | −1.600 |
| | 4 | 30/29 | +0,32 [−0,28; 1,06] | 0,363 | +831 |
| | 16 | 29/30 | +1,52 [0,98; 2,12] | <0,001 | +2.882 |
| | 32 | 30/30 | +1,68 [0,49; 3,07] | 0,034 | +2.389 |
| Sem a 1ª rodada de cada sessão | 4 | 29/29 | +0,27 [−0,34; 1,00] | 0,440 | +628 |
| | 32 | 29/28 | +1,97 [1,06; 3,30] | 0,006 | +2.458 |
| Sem as 2 rodadas com CPU do host atípica | 4 | 30/28 | +0,08 [−0,41; 0,57] | 0,765 | +629 |
| | 32 | 30/29 | +1,17 [0,30; 1,96] | 0,028 | +2.305 |

- **Linhas omitidas:** em N=1 e N=16, os dois recortes não mudam as rodadas. Os valores repetem a primeira parte da tabela, com IC bootstrap de outro fluxo de sorteio.
- **1ª rodada de cada sessão:**
  - S1, S2 e S3 começaram com N=32, e S4 com N=4.
  - Nas três sessões que começaram com N=32, essa foi a rodada N=32 mais alta da sessão: 167.980 (S1), 169.720 (S2) e 165.948 GET/s (S3). As demais rodadas N=32 dessas sessões tiveram médias de 161.131, 157.569 e 156.524 GET/s.
  - Ela também encontrou o host com 1,5 a 1,8 GiB a mais de RAM disponível (seção 8.6).
- **CPU do host atípica (critério escolhido depois de ver os dados):** rodada com CPU total na medição acima da mediana da condição + 2 p.p. Foram 2 rodadas, ambas do L-QEMU na S3:
  - `b02_p03_N32`: CPU de 40,8 % contra a mediana de 32,8 %; GET/s de 134.986, a menor rodada da campanha.
  - `b12_p02_N4`: CPU de 35,3 % contra 32,5 %; GET/s de 215.668.
  - [HIPÓTESE] Atividade de outro processo no host durante essas duas rodadas. A coleta não registra processos, então a causa não pode ser verificada.
- **Conclusão da sensibilidade:**
  - O sinal e a ordem de grandeza da diferença se mantêm nos recortes.
  - N=4 continua sem diferença.
  - N=32 fica entre +1,2 % e +2,0 %.
  - A diferença das medianas tem o mesmo sinal da diferença das médias em todos os N.

### 8.3 RQ4: variação do GET/s agregado a partir de N=4

`rq4_variacao_desde_N4.csv`, IC 95% bootstrap.

| Medida | L-DVMM | L-QEMU | L-DVMM − L-QEMU |
|---|---|---|---|
| Variação de N=4 para N=16 | −15,28 % [−15,66; −14,84] | −16,28 % [−16,86; −15,62] | +1,00 p.p. [0,24; 1,73] |
| Variação de N=4 para N=32 | −30,91 % [−31,26; −30,52] | −31,83 % [−32,77; −30,98] | +0,92 p.p. [0,00; 1,93] |

Depois do pico em N=4, o GET/s agregado cai cerca de 15 % até N=16 e 31 % até N=32 nos dois backends. A queda do L-DVMM é cerca de 1 p.p. menor; em N=32, o limite inferior do IC encosta no zero.

### 8.4 Latência recalculada das tabelas de percentis (.txt) — exploratória, não pré-registrada

O resultado pré-registrado da latência é "sem resultado" (n = 0, DR8; seção 7.6). Esta subseção é um recálculo exploratório e não substitui aquele resultado.

**Decisões tomadas depois da coleta:**
- **Arquivo:** a tabela de percentis `medicao-latencia_GET_command_run_1.txt` de cada par, no lugar do `.hgrm` previsto.
- **Folga da conferência:** 0,0055 ms, no lugar de 0,001 ms. O `.txt` imprime os valores com 2 casas decimais (o JSON tem 3), e a folga cobre meia unidade de cada arredondamento.
- A conferência do `.hgrm` real contra o JSON estava prevista no protocolo antes da campanha e não foi feita (seção 7.6). Se tivesse sido feita, o erro de arquivo teria aparecido antes da coleta.

**Método:**
- Usa as funções congeladas de `scripts/redis_latencia.py` (`ler_hgrm`, `contagens`, `somar`, `percentil` e `faixa_resolucao`).
- **Como o p99 agregado da rodada é calculado:**
  - Não é a média nem a soma dos p99 dos pares.
  - As contagens dos N histogramas são somadas faixa a faixa de latência, e o p99 é o menor valor em que a contagem acumulada da distribuição combinada alcança 99 % das operações da rodada.
  - Cada operação pesa igual, então um par com mais operações pesa mais. O mesmo vale para o p50.
- As tabelas abaixo mostram a média, entre as rodadas válidas, do p99 agregado de cada rodada. A unidade continua sendo a rodada.
- Cada par é conferido contra o p50/p99 do JSON do memtier e contra o número de operações.
- **Resultado da conferência:** OK em todos os pares das 238 rodadas válidas, inclusive na contagem de operações.

`latencia_resumo.csv` e `latencia_comparacoes.csv`; ms, média [IC 95%]; dif. relativa ao L-QEMU com IC 95%; Welch p com Holm por métrica.

| N | p99 agregado: L-DVMM | p99 agregado: L-QEMU | Dif. % [IC 95%] (Holm) | p50 agregado: L-DVMM | p50 agregado: L-QEMU | Dif. % [IC 95%] (Holm) |
|---|---|---|---|---|---|---|
| 1 | 0,172 [0,170; 0,174] | 0,169 [0,168; 0,170] | +1,8 [0,6; 3,4] (0,041); abaixo da grade, não interpretado | 0,100 | 0,100 | 0 (todas iguais) |
| 4 | 0,927 [0,921; 0,932] | 0,856 [0,852; 0,860] | +8,3 [7,5; 9,1] (<0,001) | 0,214 [0,213; 0,216] | 0,219 [0,216; 0,221] | −2,0 [−3,3; −0,6] (0,009) |
| 16 | 4,398 [4,373; 4,423] | 4,326 [4,271; 4,383] | +1,7 [0,3; 3,1] (0,041) | 1,039 [1,032; 1,046] | 1,009 [1,002; 1,016] | +3,0 [2,0; 4,0] (<0,001) |
| 32 | 10,055 [10,003; 10,103] | 10,950 [10,806; 11,130] | −8,2 [−9,7; −6,9] (<0,001) | 2,708 [2,691; 2,724] | 2,611 [2,575; 2,652] | +3,7 [1,9; 5,3] (<0,001) |

| N | Mediana dos p99 por par: L-DVMM / L-QEMU (dif. %) | Pior p99 entre pares: L-DVMM / L-QEMU (dif. %) |
|---|---|---|
| 1 | 0,173 / 0,168 (+2,9) | 0,173 / 0,168 (+2,9) |
| 4 | 0,908 / 0,848 (+7,1) | 1,009 / 0,907 (+11,2) |
| 16 | 4,369 / 4,320 (+1,1; Holm 0,204) | 5,121 / 4,975 (+2,9) |
| 32 | 9,977 / 10,850 (−8,1) | 11,476 / 12,626 (−9,1) |

- **Crescimento com N:** o p99 cresce de cerca de 0,17 ms (N=1) para 10–11 ms (N=32), em loop fechado.
- **Diferenças entre backends com sinal contrário:**
  - com N=4, o p99 do L-DVMM é 8 % maior;
  - com N=32, é 8 % menor;
  - a mediana e o pior p99 por par (lidos do JSON do memtier, sem a soma de histogramas) mostram o mesmo padrão.
- **N=1 não é interpretado:** a grade do `.txt` tem passos de 0,01 ms. Em N=1, a diferença do p99 (0,003 ms) é menor que um passo da grade, então o valor de p e o IC dessa linha não sustentam nenhuma conclusão.
- **Loop fechado:** a latência não corrige a omissão coordenada, então o p99 pode subestimar a cauda que uma carga de taxa fixa mostraria.

![Figura 9 — p99 agregado da latência GET](exploratoria/fig_latencia_p99.png)

**Figura 9 — p99 agregado da latência GET (ms), recalculado das tabelas `.txt`.** Mesma codificação da Figura 1. O painel inferior mostra a diferença relativa L-DVMM − L-QEMU (%), com IC 95% e linha do zero.

### 8.5 RQ3 com comparação entre backends

`rq3_comparacoes.csv` (diferença L-DVMM − L-QEMU [IC 95%], Welch p com Holm por métrica):

| N | CPU total (p.p.) | CPU: medição − baseline (p.p.) | Queda de RAM (MiB) | RAM mínima na medição (MiB) | RAM média no baseline (MiB) |
|---|---|---|---|---|---|
| 1 | −0,19 [−0,25; −0,13] (<0,001) | −0,28 [−0,40; −0,18] (<0,001) | +92,9 [72,9; 111,1] (<0,001) | +271,8 [151,8; 410,0] (<0,001) | +364,7 [240,8; 505,9] (<0,001) |
| 4 | −0,36 [−0,58; −0,20] (0,003) | −0,12 [−0,39; 0,28] (0,504) | +151,9 [131,0; 176,5] (<0,001) | +214,1 [91,2; 357,3] (0,003) | +365,9 [237,5; 522,1] (<0,001) |
| 16 | −0,24 [−0,31; −0,17] (<0,001) | −0,26 [−0,33; −0,18] (<0,001) | +622,9 [600,8; 644,4] (<0,001) | −230,2 [−347,5; −97,4] (0,002) | +392,6 [271,0; 525,4] (<0,001) |
| 32 | −0,48 [−1,06; −0,16] (0,083) | −0,47 [−1,05; −0,13] (0,187) | +1.096,1 [940,0; 1.221,5] (<0,001) | −804,2 [−925,8; −668,6] (<0,001) | +291,9 [61,4; 510,1] (0,013) |

- **CPU:** a do L-DVMM é 0,2 a 0,5 p.p. menor, com Holm < 0,05 em N=1, 4 e 16. Em N=32, o IC exclui o zero, mas o Welch-Holm não, por causa da rodada atípica do L-QEMU.
- **RAM:**
  - A queda durante a medição é muito maior no L-DVMM em todos os N.
  - O nível no baseline é cerca de 290 a 390 MiB maior no L-DVMM. Esse nível compara sessões e boots diferentes (seção 8.6).

### 8.6 RAM disponível: N=1 → N=32, primeira rodada, curva e recuperação

**Repetibilidade:** queda média na medição por sessão (MiB; `ram_sessoes.csv`):

| N | S1 L-DVMM | S4 L-DVMM | S2 L-QEMU | S3 L-QEMU |
|---|---|---|---|---|
| 1 | 100,1 | 96,6 | 12,4 | −1,6 |
| 4 | 154,4 | 164,6 | 7,8 | 7,4 |
| 16 | 661,9 | 660,8 | 38,3 | 38,7 |
| 32 | 1.313,2 | 1.293,1 | 191,6 | 222,5 |

As duas sessões de cada backend praticamente coincidem.

**Mudança de N=1 para N=32 dentro de cada backend** (`ram_variacao_N1_N32.csv`; MiB, IC 95%):

| Medida | Rodadas | L-DVMM | L-QEMU |
|---|---|---|---|
| Queda na medição | todas válidas | +1.204,8 [1.167,7; 1.251,7] | +201,6 [83,2; 352,9] |
| Queda na medição | sem a 1ª da sessão | +1.187,3 [1.160,9; 1.212,9] | +104,9 [67,9; 159,1] |
| Mínima absoluta na medição | todas válidas | −1.171,0 [−1.330,7; −1.015,0] | −94,9 [−181,5; −8,1] |
| Mínima absoluta na medição | sem a 1ª da sessão | −1.209,4 [−1.357,1; −1.071,1] | −119,5 [−204,0; −38,7] |
| Fim da recuperação − baseline | todas válidas | −114,1 [−192,9; −58,6] | −156,2 [−304,0; −52,5] |
| Fim da recuperação − baseline | sem a 1ª da sessão | −83,7 [−122,3; −50,5] | −58,8 [−74,5; −43,7] |

**A 1ª rodada de cada sessão** (`ram_carryover.csv`, linha "1ª da sessão"):
- Encontrou o host com mais RAM disponível no baseline: 8.045 MiB (S1), 7.972 MiB (S4, que começou com N=4) e 7.830 MiB em média em S2 e S3. Nas demais rodadas, as médias por backend, N e N anterior ficaram entre 5.867 e 6.507 MiB.
- Nas rodadas N=32, a queda foi de 1.811 MiB (S1) e de 1.502 e 1.621 MiB (S3 e S2). A RAM não voltou: no fim da recuperação, ficou 1.008 MiB (S1) e cerca de 1.505 MiB (S2 e S3) abaixo do baseline.
- **Interpretação:** depois da 1ª rodada, os dois backends mantêm cerca de 1,5 GiB a mais de memória ocupada no host até o fim da sessão.
  - No L-QEMU, essa é quase toda a mudança de RAM da sessão. Sem a 1ª rodada, a queda média em N=32 cai de 207 para 110 MiB.
  - No L-DVMM, cada rodada seguinte ainda pede memória ao host na criação dos containers e a devolve depois.
- [HIPÓTESE] Compatível com a memória da VM ser alocada no host no primeiro uso e mantida depois, nos dois backends. O L-DVMM, além disso, alocaria e devolveria memória a cada rodada. Os dados não mostram o mecanismo, e isso não foi verificado na documentação dos backends.

![Figura 10 — RAM disponível do host ao longo de uma rodada N=32](exploratoria/fig_ram_rodada_N32.png)

**Figura 10 — RAM disponível do host ao longo de uma rodada N=32, em relação à média do baseline da rodada (MiB).**
- Cada curva é a mediana por segundo das rodadas N=32 da sessão. A mediana reduz o peso da 1ª rodada.
- Azul = L-DVMM e laranja = L-QEMU; linha contínua = 1ª sessão do backend, tracejada = 2ª.
- Linhas verticais: tempos medianos dos eventos (criação dos containers, início do aquecimento, início e fim da medição, início da recuperação).
- No L-DVMM, a queda de cerca de 1,3 GiB acontece na criação dos containers, antes da medição. Ela começa a se desfazer na limpeza e termina cerca de 100 MiB abaixo do baseline.

**Carryover:** a queda e o nível do baseline dependem pouco do N da rodada anterior, fora o efeito da 1ª rodada.
- No L-DVMM N=16, a queda foi de 617 MiB depois de uma rodada N=32, contra 679 a 691 MiB depois de N = 1 ou 4.
- No L-DVMM N=32, a queda ficou entre 1.260 e 1.306 MiB para todos os N anteriores.

### 8.7 Alinhamento das janelas e relógio da VM

`alinhamento.csv`:

| Backend | N | Skew de início: mín. / mediana / máx. (ms) | Alertas > 250 ms | Sobreposição mín. (ms) | Oscilação do relógio da VM: mediana / máx. (ms) |
|---|---|---|---|---|---|
| L-DVMM | 1 | 0 / 0,0 / 0 | 0 | 60.000 | 1,54 / 20,08 |
| L-DVMM | 4 | 3 / 8,0 / 16 | 0 | 59.986 | 1,67 / 21,83 |
| L-DVMM | 16 | 36 / 58,0 / 92 | 0 | 59.910 | 1,52 / 21,84 |
| L-DVMM | 32 | 91 / 156,5 / 230 | 0 | 59.777 | 1,19 / 12,32 |
| L-QEMU | 1 | 0 / 0,0 / 0 | 0 | 60.000 | 1,22 / 5,08 |
| L-QEMU | 4 | 1 / 5,0 / 9 | 0 | 59.993 | 1,22 / 4,83 |
| L-QEMU | 16 | 26 / 41,0 / 66 | 0 | 59.941 | 1,13 / 5,17 |
| L-QEMU | 32 | 67 / 133,0 / 243 | 0 | 59.761 | 1,14 / 4,31 |

- **Skew e sobreposição:** nenhum alerta de skew (> 250 ms) e sobreposição mínima de 59.761 ms, acima do limite de 59.000 ms.
- **Oscilação do relógio:** recalculada a partir dos registros de cada cliente, com a mesma definição da guarda do driver. A mediana fica perto de 1–2 ms nos dois backends, mas o máximo é maior no L-DVMM (até 22 ms) que no L-QEMU (até 5 ms).
- **Rodadas inválidas:** passaram do limite de 50 ms, com 338,1 e 56,0 ms (seção 5).

### 8.8 GET/s e RAM sem a 1ª rodada de cada sessão

**Proveniência:** `scripts/analise_redis_sem_primeira_rodada.py`, commit `312d323`; `exploratoria/sem_primeira_rodada.csv` e `exploratoria/sem_primeira_rodada_excluidas.csv`.
- **Método:** o mesmo da seção 8 (IC 95% bootstrap e Welch, com Holm em cada família de 4 N). As linhas "todas as válidas" usam os mesmos sorteios do bootstrap da seção 7.1 (GET/s) e da seção 8.5 (RAM) e repetem exatamente aqueles valores.
- **Motivo:** a 1ª rodada de cada sessão encontra a VM com memória ainda não alocada no host (seção 8.6), e 3 das 4 sessões começaram com N=32.
- **Rodadas retiradas (4):** a 1ª rodada N=32 da S1 (L-DVMM), da S2 e da S3 (L-QEMU), e a 1ª rodada N=4 da S4 (L-DVMM).
- Em N=1 e N=16, nenhuma rodada sai. As pequenas mudanças nessas linhas vêm só de outro sorteio do bootstrap e de outra família de Holm.

Diferença L-DVMM − L-QEMU [IC 95%] (Welch p com Holm):

| Métrica | N | n (L-DVMM/L-QEMU): todas → sem a 1ª | Todas as válidas | Sem a 1ª rodada de cada sessão |
|---|---|---|---|---|
| GET/s agregado (%) | 1 | 30/30 → 30/30 | −1,36 [−2,35; −0,39] (0,034) | −1,36 [−2,31; −0,38] (0,023) |
| | 4 | 30/29 → 29/29 | +0,32 [−0,28; 1,06] (0,363) | +0,27 [−0,34; 1,00] (0,440) |
| | 16 | 29/30 → 29/30 | +1,52 [0,98; 2,12] (<0,001) | +1,52 [0,97; 2,12] (<0,001) |
| | 32 | 30/30 → 29/28 | +1,68 [0,49; 3,07] (0,034) | +1,97 [1,06; 3,30] (0,006) |
| Queda de RAM na medição (MiB) | 1 | 30/30 → 30/30 | +92,9 [72,9; 111,1] (<0,001) | +92,9 [73,1; 111,1] (<0,001) |
| | 4 | 30/29 → 29/29 | +151,9 [131,0; 176,5] (<0,001) | +143,5 [127,1; 160,6] (<0,001) |
| | 16 | 29/30 → 29/30 | +622,9 [600,8; 644,4] (<0,001) | +622,9 [600,7; 644,8] (<0,001) |
| | 32 | 30/30 → 29/28 | +1.096,1 [940,0; 1.221,5] (<0,001) | +1.175,3 [1.117,6; 1.216,9] (<0,001) |
| RAM mínima na medição (MiB) | 1 | 30/30 → 30/30 | +271,8 [151,8; 410,0] (<0,001) | +271,8 [151,9; 407,1] (<0,001) |
| | 4 | 30/29 → 29/29 | +214,1 [91,2; 357,3] (0,003) | +167,2 [70,1; 269,2] (0,002) |
| | 16 | 29/30 → 29/30 | −230,2 [−347,5; −97,4] (0,002) | −230,2 [−347,2; −101,4] (0,002) |
| | 32 | 30/30 → 29/28 | −804,2 [−925,8; −668,6] (<0,001) | −818,0 [−916,2; −709,5] (<0,001) |

Queda de RAM em N=32 sem a 1ª rodada, média / mediana: L-DVMM 1.285,6 / 1.276,8 MiB (n = 29); L-QEMU 110,3 / 85,1 MiB (n = 28).

**Leitura:** tirar a 1ª rodada de cada sessão não muda nenhuma conclusão.
- **GET/s:** N=4 continua sem diferença. Em N=32, a diferença passa de +1,68 % para +1,97 %, ainda próxima da variação entre as duas sessões do mesmo backend nesse nível (0,8 a 1,5 %, calculada com todas as rodadas; seção 7.7).
- **RAM:** a queda do L-DVMM continua muito maior em todos os N. Em N=32, a diferença fica mais precisa (IC de 99 MiB de largura, contra 282 MiB), porque a queda média do L-QEMU cai de 207 para 110 MiB.

## 9. Discussão

**Desempenho (GET/s agregado)**
- As diferenças entre backends são pequenas (até 1,7 %), e a força da evidência muda com N:
  - **1 par:** diferença de −1,4 %, com evidência fraca e sensível ao teste (Welch-Holm 0,034; Mann-Whitney-Holm 0,063). Nenhuma direção é concluída.
  - **4 pares,** no pico de vazão: sem diferença.
  - **16 pares:** o L-DVMM fica 1,5 % à frente. É o único resultado robusto de desempenho: a diferença é muito maior que a variação entre sessões do mesmo backend (até 0,1 %) e se mantém com a sessão como unidade e sem a 1ª rodada de cada sessão.
  - **32 pares:** o L-DVMM fica 1,7 % à frente (2,0 % sem a 1ª rodada de cada sessão). Essa diferença é da mesma ordem da variação entre as duas sessões do mesmo backend (0,8 a 1,5 %) e, por isso, não é robusta.
- Ao contrário do Sysbench, a variação entre as duas sessões do mesmo backend foi pequena em N ≤ 16, e o sinal se repetiu nos dois pares de sessões vizinhas.
- Ainda assim, com 2 sessões por backend, sessão e backend continuam parcialmente confundidos (seção 10).
- [HIPÓTESE] A vantagem do L-DVMM com muitos pares é compatível com um custo menor de rede virtual ou de troca de contexto quando 32 a 64 containers dividem 4 vCPU. Os dados não testam essa causa.

**Escalabilidade (RQ4)**
- O formato é igual nos dois backends: pico em N=4 (×1,5 sobre N=1) e queda de 31–32 % de N=4 para N=32.
- [HIPÓTESE] Com N=1, um servidor Redis de uma thread e um cliente usam cerca de 2 dos 4 vCPU. A CPU do host em cerca de 16,5 %, perto de 2/12 CPUs lógicas, é compatível com isso. Com N ≥ 4, a VM fica saturada (cerca de 32,5 %, perto de 4/12), e pares a mais só aumentam a disputa.

**CPU do host (RQ3)**
- O L-DVMM usou 0,19 a 0,48 p.p. menos CPU do host, com GET/s igual ou maior a partir de N=4.
- A diferença é pequena e deve ser lida com cautela: o custo do coletor do host não foi medido e pode diferir entre os backends (seção 10).

**RAM do host (RQ3)**
- É a diferença mais clara. A cada rodada, o L-DVMM retira do host cerca de 100 MiB (N=1) a 1,3 GiB (N=32) na criação dos containers e devolve a maior parte em até 30 s depois da limpeza.
- Depois da 1ª rodada, o L-QEMU varia pouco por rodada (queda média de até 110 MiB, em N=32).
- Nos dois backends, a 1ª rodada de cada sessão ocupa cerca de 1,5 GiB que não volta. As comparações de nível absoluto entre backends dependem desse estado e do boot.

**Latência (secundária)**
- O método pré-registrado não produziu resultado por um erro de arquivo no driver, e a recuperação é exploratória.
- Ela mostra diferenças de até 8–9 % no p99, com sinal contrário em N=4 e N=32. Também mostra p50 um pouco maior no L-DVMM em N ≥ 16, apesar do throughput maior.
- Esses resultados não foram pré-registrados e devem ser lidos como descritivos.

## 10. Limitações e ameaças à validade

**Validade externa**
- Um único notebook (i7-1255U com núcleos híbridos), uma VM de 4 vCPU e uma versão do Docker Desktop.
- Uma carga só de leitura (GET), com valores de 256 bytes, em loop fechado e rede bridge interna. Os resultados não se estendem a escritas, persistência, rede externa ou outro hardware.

**Sessão e backend parcialmente confundidos**
- Há só 2 sessões por backend. Os IC e testes da seção 7 tratam as rodadas como independentes e não incluem a variação entre sessões.
- No Redis essa variação foi pequena (seção 7.7), mas a sessão como unidade tem só 2 graus de liberdade.
- As sessões aconteceram em horários diferentes (S1 à noite, S2 e S3 de madrugada, S4 de manhã), e frequência e temperatura não foram medidas.

**Rodadas faltantes**
- Duas condições ficaram com n = 29 rodadas válidas (L-QEMU N=4 e L-DVMM N=16). A tentativa de bloco extra do L-QEMU foi bloqueada pelo gate, e a equipe decidiu, por prazo, não fazer a 2ª tentativa que a DR6 ainda permitia nem o bloco extra do L-DVMM (seção 5).

**Multiplicidade**
- Os IC 95% não são corrigidos para as 4 comparações. Só os p-valores têm Holm.
- As análises da seção 8 multiplicam o número de comparações e são exploratórias.

**Latência**
- O método pré-registrado não produziu resultado (seção 7.6). A conferência do `.hgrm`, prevista antes da campanha, não foi feita.
- O recálculo exploratório usa outro arquivo e uma folga de conferência maior (0,0055 ms), decididos depois da coleta.
- A grade do `.txt` (0,01 ms) é maior que a diferença do p99 em N=1, que não é interpretada.
- A latência é de loop fechado, sem correção de omissão coordenada.

**Métrica primária**
- Soma taxas de janelas próprias de cada par, não contagens numa janela comum. O skew máximo foi de 243 ms e a sobreposição mínima de 59,76 s.
- A duração usada é a "Total duration" do memtier (ms inteiros). As durações ficaram entre 60.000 e 60.088 ms.

**Rodadas atípicas**
- Duas rodadas L-QEMU tiveram CPU do host atípica, de causa desconhecida. Elas foram mantidas, porque nenhum critério técnico as invalida. A seção 8.2 mostra a sensibilidade.

**Estado da 1ª rodada**
- A 1ª rodada de cada sessão encontra a VM com memória ainda não alocada no host. Isso afeta as medidas de RAM dessa rodada e coincidiu com o GET/s mais alto da sessão em N=32.
- A aleatorização não controla esse efeito: 3 das 4 sessões começaram com N=32. Sem essas rodadas, as conclusões de GET/s e RAM não mudam (seção 8.8, exploratória).

**Calibração reaproveitada**
- O gate de baseline usa os limites calibrados para o Sysbench (DR6). Ele foi aprovado nas 4 sessões e reprovou na tentativa de bloco extra (seção 5).

**Medição do host**
- O custo do próprio coletor do host (`host_monitor.py`, leitura de `/proc` a cada 1 s) não foi medido. O protocolo do Sysbench previa essa medição depois da campanha (D9), e ela não foi feita. Esse custo pode diferir entre os backends, e a diferença de CPU do host entre eles (0,19 a 0,48 p.p.; seções 7.4 e 8.5) é pequena. Por isso, a diferença de CPU deve ser lida com cautela.
- A janela do host não está alinhada ao segundo com a medição.
- A RAM disponível é a do host inteiro (`MemAvailable`), não a do processo da VM.

**Proteções e declarações operacionais**
- O Resource Saver é declarado pela operadora, não verificado pelo programa.
- O `systemd-inhibit` não protege contra firmware ou bateria crítica.
- A identificação do backend usa processos e descritores KVM.

**Análises exploratórias**
- Foram escolhidas depois de ver os resultados primários. O corte de "CPU atípica" (mediana + 2 p.p.) também foi definido depois.

## 11. Reprodutibilidade

**Tags e commits**

| Referência | Commit | Significado |
|---|---|---|
| `calibracoes-aprovadas` | `1935767` | Limites do gate de baseline reaproveitados (DR6) |
| `pre-redis-codigo-congelado` | `71935c7` | Protocolo, plano de análise e código congelados antes da coleta |
| — | `7153737` | Código registrado nas 4 sessões (= tag + 2 linhas de teste) |
| — | `904efb2` | Verificador independente, figuras e análise exploratória |
| — | `312d323` | Análise exploratória sem a 1ª rodada de cada sessão (seção 8.8) |

**Scripts e versões**
- **Scripts:**
  - `scripts/analise_redis.py`: análise pré-registrada (congelada);
  - `scripts/figuras_redis.py`: figuras da seção 7, a partir dos CSV da análise pré-registrada;
  - `scripts/verificar_redis_independente.py`: verificador independente;
  - `scripts/analise_redis_exploratoria.py`: análises da seção 8 (8.1 a 8.7);
  - `scripts/analise_redis_sem_primeira_rodada.py`: seção 8.8.
- **Versões:** Python 3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7 (em `exploratoria/metadados.json`).

**Dados brutos**
- Não estão no repositório, que é público. Ficam num pacote de arquivo fora do Git, com `MANIFESTO.md` e `SHA256SUMS`: `dados_campanha_redis.tar.gz` (as 4 sessões, a tentativa extra, o piloto e os preflights), as imagens (`docker save`), os logs de operação, os scripts de operação e o protocolo no commit `7153737`. O conteúdo está na seção 11 do [`REPRODUCAO.md`](../../REPRODUCAO.md).
- Cada pasta de sessão tem o próprio `SHA256SUMS`.
- O `metadados.json` da análise pré-registrada guarda o SHA-256 de cada JSON de entrada.

**Como rodar** (com os dados em `dados/oficial/redis/`):

```bash
python3 scripts/analise_redis.py --dados dados/oficial/redis --saida /tmp/reproducao_redis
python3 scripts/figuras_redis.py --entrada /tmp/reproducao_redis
python3 scripts/verificar_redis_independente.py --saida /tmp/reproducao_redis/verificacao_independente.csv
python3 scripts/analise_redis_exploratoria.py --saida /tmp/reproducao_redis/exploratoria
python3 scripts/analise_redis_sem_primeira_rodada.py --saida /tmp/reproducao_redis/exploratoria
```

**Determinismo**
- Bootstrap com semente fixa (20270101 + rótulo da estimativa).
- SVG sem data e com `svg.hashsalt` fixo.
- Os CSV, PNG, SVG e `metadados.json` saem idênticos byte a byte entre execuções.
