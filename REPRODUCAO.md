# Como reproduzir o estudo

Este guia é para quem quer refazer o estudo L-DVMM × L-QEMU a partir deste
repositório. O estudo tem duas campanhas, uma por benchmark:

- **Sysbench CPU:** N containers simultâneos (N = 1, 4, 16 e 64), cada um com
  1 thread de Sysbench.
- **Redis:** N pares cliente/servidor (N = 1, 4, 16 e 32), cada par com um
  servidor Redis e um cliente memtier fazendo só GET.

Há dois níveis de reprodução:

1. **Reproduzir a análise** com os dados brutos arquivados (seções 1, 2, 9,
   10 e 11). Os números, as tabelas e as figuras saem idênticos.
2. **Repetir o experimento** em outro host (seções 1 a 9). Os números
   absolutos dependem do hardware e das versões; o que se reproduz é o
   procedimento.

| | Sysbench | Redis |
|---|---|---|
| Protocolo | [PROTOCOLO_SYSBENCH.md](protocolo/sysbench/PROTOCOLO_SYSBENCH.md) | [PROTOCOLO_REDIS.md](protocolo/redis/PROTOCOLO_REDIS.md) e [PLANO_ANALISE_REDIS.md](protocolo/redis/PLANO_ANALISE_REDIS.md) |
| Guia de execução | [roteiro_sysbench.md](protocolo/sysbench/roteiro_sysbench.md) | [roteiro_redis.md](protocolo/redis/roteiro_redis.md) |
| Relatório final | [RELATORIO_SYSBENCH.md](resultados/sysbench/RELATORIO_SYSBENCH.md) | [RELATORIO_REDIS.md](resultados/redis/RELATORIO_REDIS.md) |

**Códigos de decisão.** Os protocolos numeram as decisões: **D1–D26** no
Sysbench e **DR1–DR10** no Redis. A lista completa está no protocolo de cada
campanha. As citadas neste guia são:

| Código | O que decide |
|---|---|
| D10 | Piloto funcional do L-QEMU (1 bloco de todos os níveis) antes da primeira sessão oficial desse backend |
| D13 | Teste de interrupção com sinal real nos dois backends, com registro `sinal_recebido` |
| D18 | Reboot limpo antes de cada sessão oficial e de cada K=8, seguido de checklist e preflight oficial |
| D21 | Reposições: sessão interrompida → sessão de continuação; condição com menos de 30 válidas → blocos extras; só critério técnico invalida uma rodada |
| D23 | Parar uma sessão com **um único** Ctrl+C ou **um único** `kill -INT -- -<PID>` e esperar a limpeza |
| Emenda 1 | Espera de 300 s depois de o Docker Desktop ficar "running", antes do preflight |
| Emenda 2 | No máximo 2 tentativas de K=8 por backend; escurecimento e bloqueio de tela desligados |
| DR3 | Piloto de capacidade do Redis: 2 rodadas válidas por N (5 nos 2 maiores) e memória livre da VM |
| DR6 | O Redis reaproveita a calibração do gate feita para o Sysbench, sem escrever em `config/` |

## 1. Obter o código

```bash
git clone https://github.com/sarahvx/docker-vmm.git
cd docker-vmm
git tag -n1
```

| Para | Use | Commit |
|---|---|---|
| Repetir a coleta Sysbench com o mesmo código | tag `campanha-sysbench-concluida` | `1935767` |
| Repetir a coleta Redis com o mesmo código | tag `pre-redis-codigo-congelado` (as sessões rodaram em `7153737`, a tag mais 2 linhas num teste) | `71935c7` |
| Reproduzir a análise e os relatórios | branch `main` | último commit |
| Ler os protocolos como foram congelados | tags `protocolo-sysbench-congelado`, `protocolo-sysbench-emenda-1`, `-2`, `-3` e `pre-redis-codigo-congelado` | ver o [README](README.md#tags) |

Para a coleta, use o código da tag da campanha, por exemplo:

```bash
git switch --detach campanha-sysbench-concluida
```

- Os scripts de coleta do Sysbench (`orchestrator.py`, `host_monitor.py`,
  `baseline.py`, `lancar_sessao.sh`) não mudaram depois da tag
  `pre-k8-codigo-congelado-3` (`77a385d`), a não ser pelo cabeçalho de
  comentários do `orchestrator.py`, reescrito depois da coleta.
- O Redis usa o mesmo `host_monitor.py` e o mesmo `baseline.py`; o driver
  confere o SHA-256 dos dois em cada sessão.
- Para conferir o código usado em cada sessão, compare o commit registrado em
  `configuracao_sessao.json` com o da tag.
- Nas tags de coleta, os arquivos de `protocolo/` ficam direto na pasta, sem
  as subpastas `sysbench/` e `redis/`.

## 2. Requisitos

**Para a análise**
- Python 3 com numpy, scipy e matplotlib. Versões usadas nos relatórios:
  Python 3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7 (registradas
  nos `metadados.json` de `resultados/`).
- Não há arquivo de dependências (`requirements.txt` ou equivalente). Os
  scripts de coleta usam só a biblioteca padrão do Python.

**Para a coleta**
- Qualquer host **Linux x86-64 com KVM** e **Docker Desktop for Linux** serve.
  Não é preciso usar o mesmo notebook. A tabela abaixo descreve o host do
  estudo, para comparação; ela não é requisito.

| Item | Valor no estudo |
|---|---|
| Notebook | Lenovo IdeaPad 1-15IAU7, Intel Core i7-1255U (2 P-cores com HT + 8 E-cores = 12 CPUs lógicas), cerca de 11 GiB de RAM |
| Sistema | Ubuntu, kernel 7.0.0-44-generic |
| Docker Desktop | 4.99.0 (245822); cliente 29.10.0; engine 29.9.3 (igual nas duas campanhas) |
| VM do Docker | 4 vCPU, cerca de 4 GiB de memória, 1 GiB de swap; kernel 7.0.14-linuxkit |
| Energia | Carregador ligado; perfil `balanced`; turbo permitido |

- **O que o código confere na VM do Docker**, e precisa ser igual em outro
  host (ou ajustado e declarado como desvio):
  - contexto Docker `desktop-linux`;
  - VM com 4 vCPU (constante `VCPUS_ESPERADAS` do `orchestrator.py`);
  - no L-QEMU, um processo QEMU usando KVM com `-smp 4` e `-m 4084` (constante
    `MEMORIA_QEMU_MIB`). O `-m` é o valor de memória da VM no estudo. Com
    outra memória configurada, o orquestrador recusa o backend.
- **Memória para o Redis:** com N=32 (64 containers), a VM ficou com 45,8 % de
  memória livre no pior caso, e os freios de memória pedem pelo menos 2 GiB
  livres no host antes de cada rodada. Um host com menos RAM pode precisar de
  níveis menores, escolhidos por um piloto de capacidade (seção 7).
- Os scripts não usam `sudo`. O usuário precisa rodar a CLI do Docker e ler as
  evidências de KVM em `/proc` sem privilégios extras.
- O preflight lê `/proc`, `/sys`, `free`, `swapon`, `ps`, `dpkg-query`,
  `powerprofilesctl` e `systemd-inhibit`. Os nomes e a disponibilidade desses
  recursos podem variar entre distribuições.

## 3. Testes

```bash
python3 -B -W error::ResourceWarning -m unittest discover -s tests -q
```

Os testes não precisam de Docker nem de `sudo`. Os testes dos scripts de
operação (blocos) ficam no pacote de dados de cada campanha, junto com os
blocos (seção 11).

## 4. Imagens da carga

**Sysbench.** Imagem local `dockervmm-benchmark:1.0`, construída a partir de
[`docker/Dockerfile`](docker/Dockerfile) (`ubuntu:24.04` + `sysbench` pelo
APT):

```bash
docker build -t dockervmm-benchmark:1.0 docker/
docker image inspect --format '{{.Id}}' dockervmm-benchmark:1.0
docker run --rm dockervmm-benchmark:1.0 --version
```

| Item | Valor no estudo |
|---|---|
| ID da imagem | `sha256:398307c0d1278fa1f03cc20413190a10cc5039f6d9a50f0ab0883b8255b285f5` |
| Sysbench dentro da imagem | 1.0.20 |

- O Dockerfile não fixa a versão do pacote `sysbench`, nem o digest da imagem
  base. Uma nova construção terá outro ID e pode trazer outra versão. Registre
  o ID e a saída do `--version` antes de coletar.

**Redis.** Duas imagens, as mesmas nos dois backends:

| Imagem | Origem | ID no estudo |
|---|---|---|
| `redis:8.2.11-bookworm` (servidor) | Docker Hub | `sha256:bb302517211721bf85ae3152b663c848a7cb36e79b02d69239ce20b5ddce95be` |
| `docker-vmm-memtier:2.5.1` (cliente) | [`docker/Dockerfile.memtier`](docker/Dockerfile.memtier) | `sha256:9478d004829e33c682272b82c8380b6098447b842de7f05dfaf7cbc728ade865` |

- O Dockerfile do cliente usa uma imagem base fixada por digest e instala o
  pacote `memtier-benchmark_2.5.1~bookworm_amd64.deb`, publicado pela Redis.
  O `.deb` não está no Git: baixe-o, coloque-o num contexto de build próprio,
  junto com o Dockerfile, e confira o SHA-256
  `00bfa6781605f479a5cc804d29319edd73d8d9d0bcf863636b63c9fc0a271bb1` (o
  próprio build também confere):

  ```bash
  docker build -t docker-vmm-memtier:2.5.1 -f Dockerfile.memtier <contexto-com-o-deb>
  ```

- No estudo, as duas imagens foram salvas uma vez (`docker save`) e
  carregadas no outro backend só se faltassem, com os IDs conferidos contra
  um manifesto antes de cada bloco (DR5). O tar e o manifesto estão no pacote
  de dados (seção 11). Para usar exatamente as mesmas imagens:
  `docker load -i imagens_redis.tar`.
- `scripts/manifesto_imagens.py` (Sysbench) grava as referências, os IDs, os
  digests das camadas e as versões da engine num JSON. `scripts/redis_imagens.py`
  (Redis) salva as duas imagens num tar e grava o manifesto (SHA-256 do tar e,
  por imagem, ID, digests e camadas); também carrega e confere.

## 5. Preparar o host

**Ambiente durante qualquer medição** (calibração, piloto ou sessão):
- boot limpo e um só terminal aberto, sem outros aplicativos;
- nenhuma VM de outro hipervisor, e o módulo do VirtualBox descarregado;
- carregador ligado, tampa aberta e suspensão automática desligada (os
  launchers usam `systemd-inhibit`);
- Resource Saver do Docker Desktop inativo;
- escurecimento e bloqueio de tela desligados (emenda 2);
- notebook sem uso durante a sessão.

**Escolher o backend.** Nas configurações do Docker Desktop, na opção de
máquina virtual, escolha **Docker VMM** (L-DVMM) ou **QEMU** (L-QEMU), aplique
e reinicie o host. Com L-DVMM não deve haver processo `qemu`; com L-QEMU deve
haver exatamente um `qemu-system-x86_64`. O orquestrador e o driver Redis
recusam a execução se o backend detectado não bater com `--backend`.

**Espera de assentamento (emenda 1).** Depois que o Docker Desktop fica
"running", espere 300 s antes do preflight.

**Preflight oficial** (só lê o host; não consulta o Docker):

```bash
python3 -B scripts/preflight_ambiente.py \
  --modo oficial --resource-saver inativo --saida preflight_oficial.json
```

O código de saída é 1 se algum item falhar. Corrija os itens com FAIL antes de
continuar. O estado do Resource Saver é declarado por quem opera, não
verificado pelo programa.

## 6. Calibrar o gate no próprio host (K=8)

O gate de baseline confere se o host está quieto antes de cada sessão. Os
limites dependem do host: não reutilize os de `config/limiares_*.json` em
outra máquina. A regra está na seção 6 do
[protocolo Sysbench](protocolo/sysbench/PROTOCOLO_SYSBENCH.md). No estudo, o
Redis reaproveitou a calibração do Sysbench (DR6); num estudo novo, calibre
uma vez por backend e use nas duas campanhas.

Para cada backend, com a worktree limpa:

1. Colete 8 baselines de 60 s:

   ```bash
   python3 -B scripts/orchestrator.py \
     --backend L-QEMU --categoria piloto \
     --resource-saver inativo --somente-baseline 8
   ```

2. Gere a proposta. Ela fica em `config/propostas/`, ainda sem efeito:

   ```bash
   python3 -B scripts/calibrar_baseline.py --backend L-QEMU --diretorio <pasta-do-K8>
   ```

3. Revise a tabela das 6 métricas e o leave-one-out. A aprovação exige 0
   reprovações no leave-one-out e é uma decisão humana:

   ```bash
   python3 -B scripts/aprovar_calibracao.py <proposta.json> --backend L-QEMU --aprovador "<nome>"
   ```

   O resultado é gravado em `config/limiares_<backend>.json`. Sem esse arquivo,
   o modo oficial fica bloqueado (`nao_calibrado`). A aprovação recusa
   sobrescrever uma calibração existente; `--substituir` arquiva a anterior em
   `config/historico/`.

No estudo, foram permitidas no máximo 2 tentativas de K=8 por backend, cada
uma depois de um reboot (emenda 2).

## 7. Antes das sessões

**Sysbench**
- **Testes de interrupção (D13, D23):** em cada backend, um Ctrl+C real em
  primeiro plano e um `kill -INT -- -<PID>` pelo launcher. Confira o registro
  `sinal_recebido SIGINT` e que não sobraram containers, volumes ou redes
  `dvmm`.
- **Piloto funcional (D10):** 1 bloco de N = 1, 4, 16 e 64 com
  `--categoria piloto`.

**Redis**
- **Piloto de capacidade (DR3):** N = 1, 2, 4, 8, 16 e 32 em ordem crescente
  em cada backend, para escolher os níveis oficiais. No estudo, N=32 foi o
  maior nível aprovado nos dois backends, e N=64 foi bloqueado pela projeção
  de memória. O procedimento está na seção 6 do
  [guia Redis](protocolo/redis/roteiro_redis.md).

**Ordem das sessões (as duas campanhas).** Foi sorteada uma única vez por
campanha, com `scripts/sortear_sessoes.py`. Para repetir o mesmo desenho, use
a ordem registrada: `protocolo/sysbench/sorteio_sessoes.json` (S = 20261206)
e `protocolo/redis/sorteio_sessoes_redis.json` (R = 20270101). As duas deram
ABBA: sessões 1 e 4 em L-DVMM, 2 e 3 em L-QEMU. Num estudo novo, sorteie de
novo com `scripts/sortear_sessoes.py --semente <S>` antes de qualquer dado.

## 8. Executar as sessões oficiais

**Como foi feito no estudo.** Cada etapa foi executada por scripts de
operação (blocos), rodados num terminal comum:

| Campanha | Sessão K (K = 1 a 4) | Conferência depois da sessão |
|---|---|---|
| Sysbench | `bash ~/campanha_blocos/bloco_D.sh K` | `bash ~/campanha_blocos/bloco_E.sh K` |
| Redis | `bash ~/campanha_blocos_redis/bloco_RD.sh K` | `bash ~/campanha_blocos_redis/bloco_RE.sh K` |

O bloco de sessão faz, em ordem: checklist do host, captura só de leitura do
ambiente, espera de 300 s, preflight oficial, conferência da worktree limpa e,
por fim, chama o launcher com os argumentos da sessão K. Os comandos abaixo
são exatamente o que o bloco roda por dentro. Sem os blocos, é o que se usa
diretamente, depois de fazer à mão os passos das seções 5 a 7.

**Sysbench** (a partir de uma pasta fora do repositório, para que os logs não
sujem a worktree):

```bash
cd <pasta-de-logs>
<repositorio>/scripts/lancar_sessao.sh --backend L-DVMM --categoria oficial \
  --resource-saver inativo --sessao-id sessao-<K> --sequencia ABBA \
  --posicao-sessao <K> --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=<sha>" \
  --niveis 1 4 16 64 --repeticoes 15 --semente <S+K>
```

**Redis:**

```bash
cd <pasta-de-logs>
<repositorio>/scripts/lancar_redis.sh --backend L-DVMM --categoria oficial \
  --resource-saver inativo --sessao-id redis-sessao-<K> --sequencia ABBA \
  --posicao-sessao <K> --origem-sorteio "protocolo/sorteio_sessoes_redis.json SHA256=<sha>" \
  --niveis 1 4 16 32 --repeticoes 15 --semente <R+K> \
  --manifesto-imagens <pasta-das-imagens>/manifesto_imagens_redis.json
```

- `--repeticoes` é o número de blocos: 15 blocos de 4 rodadas = 60 rodadas por
  sessão. As sementes das sessões 1 a 4 são S+1 a S+4 (Sysbench: 20261207 a
  20261210) e R+1 a R+4 (Redis: 20270102 a 20270105).
- O `--backend` de cada sessão vem do sorteio (seção 7).
- O launcher imprime o PID. Para parar, mande **um único**
  `kill -INT -- -<PID>` e espere a limpeza (D23). Não mande um segundo sinal.
- Reposições (sessão de continuação ou blocos extras) seguem a D21 no Sysbench
  e a seção 1 do protocolo Redis. No Sysbench, não foram necessárias. No
  Redis, a tentativa de bloco extra do L-QEMU foi bloqueada pelo gate e não
  houve outra (seção 10 do [guia Redis](protocolo/redis/roteiro_redis.md)).

Os blocos não estão no Git; estão no pacote de dados de cada campanha (seção
11), com o próprio `SHA256SUMS`. O que cada bloco faz, em que ordem e com que
argumentos está nos guias de execução.

## 9. Verificar os dados

Cada pasta de sessão e de calibração tem o próprio `SHA256SUMS`:

```bash
cd <pasta-da-sessao> && sha256sum -c SHA256SUMS
```

Cada campanha tem um verificador independente, que recalcula a métrica
primária direto dos arquivos brutos, sem usar o código da coleta, e compara
com o valor gravado:

```bash
# Sysbench: EPS agregado a partir dos logs dos workers
python3 -B scripts/verificar_agregado_independente.py <pasta-sessao-1> <pasta-sessao-2> ...
# Redis: GET/s agregado a partir dos contadores INFO do Redis e do JSON do memtier
python3 -B scripts/verificar_redis_independente.py --dados dados/oficial/redis --saida verificacao.csv
```

Uma rodada só conta como válida se tiver `valida: true` no resultado **e**
passar no verificador. No estudo, passaram as 240 rodadas do Sysbench
(divergência 0,000000) e as 238 rodadas válidas do Redis (diferença 0).

## 10. Rodar a análise

Com as sessões oficiais em `dados/oficial/testes_basicos/` (Sysbench) e em
`dados/oficial/redis/` (Redis):

```bash
python3 scripts/analise_sysbench.py --saida /tmp/reproducao_sysbench
python3 scripts/analise_sysbench_exploratoria.py --saida /tmp/reproducao_sysbench/exploratoria

python3 scripts/analise_redis.py --saida /tmp/reproducao_redis
python3 scripts/figuras_redis.py --entrada /tmp/reproducao_redis
python3 scripts/verificar_redis_independente.py --saida /tmp/reproducao_redis/verificacao_independente.csv
python3 scripts/analise_redis_exploratoria.py --saida /tmp/reproducao_redis/exploratoria
python3 scripts/analise_redis_sem_primeira_rodada.py --saida /tmp/reproducao_redis/exploratoria
```

Os scripts de análise e o verificador Redis aceitam `--dados <pasta>` para
ler as sessões de outro lugar; `figuras_redis.py` lê os CSV de `--entrada`. As
duas análises do Sysbench e a exploratória do Redis aceitam `--sem-figuras`.

- A saída é determinística: bootstrap com semente fixa (S ou R + rótulo da
  estimativa) e SVG sem data.
- Compare com `resultados/sysbench/` e `resultados/redis/` (e as subpastas
  `exploratoria/`): CSV, PNG e SVG devem sair idênticos byte a byte. No
  Sysbench, só o commit e o horário de geração mudam em `metadados.json` e na
  linha 3 dos `tabelas*.md`.
- Os planos de análise estão na seção 6 do protocolo Sysbench e no
  [PLANO_ANALISE_REDIS.md](protocolo/redis/PLANO_ANALISE_REDIS.md). As
  análises exploratórias não foram pré-registradas.

## 11. Dados arquivados

Os dados brutos **não** estão no repositório. Cada campanha tem um pacote de
arquivo fora do Git, com `MANIFESTO.md` e `SHA256SUMS`. Os pacotes não são
publicados junto com o repositório.

**Sysbench** (`arquivo_campanha_sysbench_20261207/`)

| Arquivo do pacote | Conteúdo |
|---|---|
| `dados_campanha_sysbench.tar.gz` | As 4 sessões oficiais, as calibrações K=8 (inclusive a tentativa reprovada), os pilotos de capacidade, os testes de interrupção, o piloto funcional, os preflights e os manifestos de imagem. Caminhos relativos à raiz do repositório |
| `config_calibracao.tar.gz` | `config/limiares_*.json` aprovados e as propostas de calibração, inclusive a da tentativa reprovada |
| `campanha_logs.tar.gz` | Logs de lançamento, resumos dos blocos, capturas de ambiente e tabelas de capacidade |
| `campanha_blocos.tar.gz` | Scripts de operação (blocos B, C, D, E e P) e o `SHA256SUMS` deles |
| `protocolo.tar.gz` | `protocolo/` no commit `1935767` |
| `verificacao_independente_240_rodadas.txt` | Saída do verificador independente |

**Redis** (`arquivo_campanha_redis_20261208/`)

| Arquivo do pacote | Conteúdo |
|---|---|
| `dados_campanha_redis.tar.gz` | As 4 sessões oficiais, a tentativa de bloco extra (0 rodadas), as 19 pastas do piloto de capacidade e os preflights. Caminhos relativos à raiz do repositório |
| `campanha_redis_imagens.tar.gz` | As duas imagens (`docker save`) e o manifesto delas |
| `campanha_logs_redis.tar.gz` | Logs de lançamento, resumos dos blocos RP, RD e RE, arquivos de parada, capturas de ambiente e tabelas do piloto |
| `campanha_blocos_redis.tar.gz` | Scripts de operação (blocos RP, RD e RE), o `SHA256SUMS` deles e os testes com stubs |
| `protocolo_redis.tar.gz` | `protocolo/` no commit `7153737` |
| `verificacao_independente_238_rodadas.csv` | Saída do verificador independente |

Para usar um pacote:

```bash
cd <pasta-do-pacote> && sha256sum -c SHA256SUMS
tar -xzf dados_campanha_<benchmark>.tar.gz -C <raiz-do-repositorio>
```

## 12. Limitações para quem reproduz

- O estudo usou um único host. Os limites do gate, a topologia P/E e os
  níveis absolutos de EPS, GET/s, CPU e RAM são desse host.
- O Sysbench não é fixado por versão no Dockerfile (seção 4). O `.deb` do
  memtier não está no Git.
- Frequência e temperatura da CPU não são amostradas.
- O Resource Saver é declarado por quem opera, não verificado pelo programa.
- O alinhamento, ao segundo, entre a janela de coleta do host e a carga não
  foi demonstrado.
- Com 2 sessões por backend, sessão e backend ficam parcialmente
  confundidos; os relatórios tratam isso (Sysbench, seções 7.6 e 8.1; Redis,
  seções 7.7 e 10).
