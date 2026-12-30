# Desenho da portabilidade para Windows (Etapa A)

Este documento planeja a repetição das campanhas Sysbench e Redis no Windows,
no mesmo notebook usado no Linux. Ele **não implementa nada**: faz o
levantamento do código existente, compara caminhos possíveis e lista as
decisões que precisam de aprovação antes de qualquer código novo ou coleta.

- **Base:** branch `windows`, criada a partir da `main` no commit
  `6ffd2832d95a5dc8ff04b97116b8a5a1b1a13dd0`. As tags
  `campanha-redis-concluida`, `analise-redis-v1`, `campanha-sysbench-concluida`,
  `analise-sysbench-v1`, `pre-redis-codigo-congelado`, `calibracoes-aprovadas`
  e `protocolo-sysbench-emenda-3` estão contidas na `main` (conferido com
  `git merge-base --is-ancestor`).
- **Observação sobre o histórico [VERIFICADO no repositório]:** as tags
  `protocolo-sysbench-congelado`, `protocolo-sysbench-emenda-1`,
  `protocolo-sysbench-emenda-2` e `pre-k8-codigo-congelado`, `-2` e `-3` **não**
  são ancestrais da `main` (o histórico delas é paralelo ao da `main`). Isso não
  afeta a base desta etapa, mas convém registrar, porque o texto editorial do
  protocolo Sysbench cita essas tags.
- **Escopo:** duas condições no Windows, **W-DVMM** (Docker Desktop com o Docker
  VMM) e **W-WSL2** (Docker Desktop com o WSL 2). A comparação é sempre
  W-DVMM × W-WSL2. **Não haverá comparação nem ranking Windows × Linux.**
- **Autoria das decisões:** as decisões do protocolo Windows são tomadas
  somente pela autora; o estado de cada uma está em
  [DECISOES_WINDOWS.md](DECISOES_WINDOWS.md). Os dados e o código das campanhas
  Linux continuam creditados ao trabalho original feito em grupo.

## 0. Como ler este documento

| Rótulo | Significado |
|---|---|
| **[VERIFICADO]** | Confirmado no código deste repositório (arquivo e função citados) ou na documentação oficial (URL citada). |
| **[RELATADO]** | Informação do histórico do projeto, ainda não conferida na máquina. |
| **[HIPÓTESE]** | Plausível, mas sem prova. Precisa de um checkpoint no notebook. |
| **[PROPOSTA]** | Sugestão deste desenho. Só vale depois de aprovada. |
| **[PENDENTE]** | Não foi possível confirmar (documentação inacessível ou silenciosa). |
| **[FATO]** | Usado na seção 5: comportamento documentado (com URL) ou observado no código. |

**Sobre as fontes.** Nesta sessão os sites `docs.docker.com`,
`learn.microsoft.com`, `docs.python.org` e `psutil.readthedocs.io` não estavam
acessíveis pela rede. As páginas foram lidas no **repositório-fonte oficial**
de cada uma, no GitHub (por exemplo `docker/docs`, `MicrosoftDocs/WSL`,
`MicrosoftDocs/sdk-api`, `python/cpython/Doc`), em 15/12/2026. O documento cita
a URL publicada; a tabela do apêndice A traz o arquivo-fonte de cada uma. O
código-fonte do psutil 7.2.2 foi lido no pacote publicado no PyPI.

**Informações relatadas (ainda não conferidas):**

- Windows com Docker Desktop **4.99.0**. [RELATADO]
- VM do Docker nominal com **4 vCPU, ~4 GiB e 1 GiB de swap**. [RELATADO]
- Distribuição `Ubuntu` do WSL **parada** nos dois backends e distribuição
  `docker-desktop` **em execução** no WSL 2. [RELATADO]

Pela documentação oficial, a 4.99.0 saiu em 09/11/2026 e o Docker VMM só se
tornou "generally available" na **4.101.0** (30/11/2026); a versão mais recente
listada em 15/12/2026 é a **4.103.0**. [VERIFICADO:
https://docs.docker.com/desktop/release-notes/] Ou seja, na 4.99.0 o Docker VMM
para Windows ainda era Beta. A versão a usar é a decisão W1 da seção 6.

---

## 1. Inventário de portabilidade

Classes: **(a)** roda igual no Windows; **(b)** adaptação pequena; **(c)**
reescrever; **(d)** não se aplica. Como **nenhum arquivo existente pode ser
alterado**, toda adaptação (b) ou reescrita (c) acontece num arquivo **novo**
(seção 2). "Roda igual" significa que a lógica não depende do sistema
operacional; o comportamento real só é provado nos checkpoints da seção 7.

### 1.1 Conferência das observações iniciais

| Observação | Veredito | Evidência |
|---|---|---|
| `host_monitor.py` lê `/proc/stat`, `/proc/meminfo` e `/proc/vmstat` | **Confirmada** | `ler_contadores()` abre os três arquivos. [VERIFICADO] |
| … usa `select.select` em pipes | **Confirmada** | `ColetorHost.iniciar()` faz `select.select([canal], …)` no stdout do filho; `coletar()` faz `select.select([sys.stdin], …)`. No Windows, `select` "only works for sockets". [VERIFICADO: https://docs.python.org/3/library/select.html] |
| … e `start_new_session` | **Confirmada** | `ColetorHost.iniciar()` usa `subprocess.Popen(…, start_new_session=True)`; o parâmetro é "Availability: POSIX". [VERIFICADO: https://docs.python.org/3/library/subprocess.html] |
| Mais dependências Linux no `host_monitor.py` | **Acréscimo** | `os.sysconf("SC_PAGE_SIZE")` e `os.sysconf("SC_CLK_TCK")` ("Availability: Unix") e `os.sched_getaffinity(0)` (seção do agendador: "They are only available on some Unix platforms"), em `configuracao_host()` [VERIFICADO: https://docs.python.org/3/library/os.html]; `ler_topologia()` lê `/sys/bus/event_source/devices/cpu_core` e `cpu_atom`; `boot_id` vem de `/proc/sys/kernel/random/boot_id`. |
| `lancar_sessao.sh` e `lancar_redis.sh` usam bash, `nohup`, `setsid` e `systemd-inhibit` | **Confirmada** | Ambos executam `nohup env --default-signal=INT setsid systemd-inhibit --what=sleep:idle:handle-lid-switch …` e orientam parar com `kill -INT -- -<PID>`. [VERIFICADO] |
| `orchestrator.py` só aceita L-DVMM e L-QEMU | **Confirmada** | `BACKENDS_VALIDOS = ("L-DVMM", "L-QEMU")`; o `argparse` usa `choices=BACKENDS_VALIDOS`. Além disso, `conferir_ambiente()` e `conferir_backend_sem_criar_container()` param com "Esta versao so sabe conferir o backend no Linux" se `sys.platform` não começa com `linux`, e exigem o contexto `desktop-linux`. [VERIFICADO] |
| … confirma o backend por processos com `/dev/kvm` em `/proc/<pid>/fd` | **Confirmada** | `listar_processos_kvm()` + `avaliar_backend()` (QEMU com `-smp 4 -m 4084`; DVMM = processo do Docker Desktop com descritor KVM). [VERIFICADO] |
| … lê `/sys`, `/proc/modules`, `dpkg-query` e `powerprofilesctl` | **Confirmada, com acréscimos** | `capturar_ambiente_host()` também chama `ps`, `journalctl -k`, `uname -r`, `uptime -s`, `swapon --show`, `free -k/-h` e `systemd-inhibit --list`; `capturar_energia_sysfs()` lê `power_supply`, `cpufreq`, `intel_pstate/no_turbo` e `thermal`. [VERIFICADO] |
| O gate usa `config/limiares_L-DVMM.json` e `config/limiares_L-QEMU.json` | **Confirmada** | `baseline.caminho_calibracao_baseline()` só aceita esses dois backends; `redis_sessao.executar_sessao()` monta `config/limiares_{backend}.json`. Os limiares também fixam `cpu_logicas` = `cpu0_pct`…`cpu11_pct` e `resource_saver_esperado`. [VERIFICADO] |
| `redis_sessao.py` e `redis_prototipo.py` leem `/proc/meminfo` | **Parcialmente correta** | `redis_sessao.py` lê o `/proc/meminfo` **do host** (`MEMINFO_HOST`, `conferir_memoria_host()`, freio de 2 GiB) **e** o da VM via `docker exec … cat /proc/meminfo` (`memoria_vm()`). Já `redis_prototipo.py` só lê o `/proc/meminfo` **dentro do container** (script `LER_MEMORIA_AQUECIMENTO` executado com `docker exec`), ou seja, o da VM — essa parte roda igual no Windows. [VERIFICADO] |
| A imagem `dockervmm-benchmark:1.0` e a barreira `flock` rodam dentro do container | **Confirmada** | `testar_rodada()` cria o guarda com `--entrypoint flock … -F -x /sync/lock` e os workers com `script_do_container()` (`flock -s /sync/lock`); o host só chama o CLI `docker` (`volume create`, `run`, `exec`, `kill`, `wait`). O shell usado é o do container (`sh -c`), não o do host. [VERIFICADO] |
| As análises e os verificadores são Python sobre CSV | **Confirmada, com ressalva** | Leem CSV/JSON/logs de `dados/oficial/`; não dependem do SO. Mas os nomes `L-DVMM`/`L-QEMU`, os IDs de sessão e os níveis de N estão **fixos no código** (`analise_sysbench.BACKENDS`, `REFERENCIA = "L-QEMU"`, `SESSOES_A/B`, etc.). [VERIFICADO] |

### 1.2 Tabela por componente

| Componente (arquivo → funções) | Classe | Justificativa |
|---|---|---|
| `scripts/host_monitor.py` → `ler_contadores`, `configuracao_host`, `ler_topologia`, `ColetorHost`, `coletar` | **(c)** | Toda a leitura é `/proc` e `/sys`; o protocolo pai↔filho usa `select` em pipe e `start_new_session` (POSIX). |
| `scripts/host_monitor.py` → `diagnosticar_amostra`, `registrar_evento`, `CAMPOS_EVENTO`, `INTERVALO_S`, `PRE_RODADA_S` | **(a)** | Funções puras / escrita CSV com `newline=""` e `encoding="utf-8"`. Reutilizáveis por importação. |
| `scripts/host_monitor.py` → `calcular_metricas` | **(b)** | A conta "ocupado = total − ocioso" serve, mas espera tuplas no formato do `/proc/stat` (`user, nice, …, guest_nice`) e páginas de swap. Precisa de uma versão com os campos do Windows. |
| `scripts/lancar_sessao.sh`, `scripts/lancar_redis.sh` | **(c)** | bash + `nohup` + `setsid` + `systemd-inhibit` + `kill -INT -- -PID`. No Windows: lançador em Python (ou PowerShell) que impeça a suspensão por API (seção 5) e permita uma parada limpa. |
| `scripts/fechar_calibracao.sh` | **(b)** | Só faz `git add`/`git commit`, mas aceita apenas `L-DVMM`/`L-QEMU`. Equivalente novo para `W-*`. |
| `scripts/validation/*.sh` | **(d)** | Inspeção de `/dev/kvm` e `free`; específicos do Linux. |
| `scripts/orchestrator.py` → `executar_docker`, `verificar_saude_docker`, `extrair_resultados`, `validar_parametros_campanha`, `gerar_cronograma`, `mostrar_cronograma`, `esperar_ate`, `script_do_container`, `gerar_sha256sums`, `salvar_json`, `salvar_json_com_sha256`, classes de falha | **(a)** | Só usam o CLI `docker`, CSV/JSON e aritmética. `gerar_sha256sums` usa `as_posix()`. Reutilizáveis por importação [HIPÓTESE: importar `orchestrator` no Windows funciona, pois os imports de topo — `select`, `signal`, `threading` — existem no Windows; checkpoint CP1]. |
| `scripts/orchestrator.py` → `testar_rodada` (barreira, coleta, validação da janela 11–70) | **(b)** | A lógica é portável, mas cria `ColetorHost` (Linux) e chama `capturar_ambiente_host` indiretamente. Precisa de uma versão que receba o coletor do Windows. |
| `scripts/orchestrator.py` → `listar_processos_kvm`, `avaliar_backend`, `conferir_ambiente`, `conferir_backend_sem_criar_container`, `capturar_ambiente_host`, `capturar_energia_sysfs`, `_parsear_processos_*`, `avaliar_preflight_host` | **(c)** | `/proc`, `/sys`, `ps`, `journalctl`, `dpkg-query`, `powerprofilesctl`, bloqueio explícito por `sys.platform`. |
| `scripts/orchestrator.py` → `principal`, `_executar_main`, `coletar_baselines`, `registrar_sinal_recebido`, `registrar_interrupcao` | **(b)** | O fluxo da sessão é reaproveitável, mas fixa `BACKENDS_VALIDOS` e instala handlers de `SIGTERM`/`SIGINT`. No Windows, `signal.signal` aceita `SIGINT`, `SIGTERM` e `SIGBREAK` [VERIFICADO: https://docs.python.org/3/library/signal.html], mas a forma de *enviar* a parada muda (`CTRL_C_EVENT`/`CTRL_BREAK_EVENT` só para processos de um mesmo console; outros valores matam o processo com `TerminateProcess`) [VERIFICADO: https://docs.python.org/3/library/os.html#os.kill]. |
| `scripts/baseline.py` → `resumir_janela`, `avaliar_suficiencia`, `capturar_janela`, `avaliar_gate_sessao`, `_validar_limiares`, `validar_metadados_sessao`, `pasta_categoria` | **(a)** | Leem `host.csv`/`eventos_host.csv` por nome de coluna. Servem se o coletor Windows gravar as mesmas colunas (`cpu_total_pct`, `cpuN_pct`, `ram_disponivel_kib`, `swap_usada_kib`, `pswpin_delta_paginas`, …). **Ressalva:** as colunas `pswp*` não têm equivalente direto no Windows (seção 3.4); gravar zeros nelas aprovaria o gate de swap sem medir nada. |
| `scripts/baseline.py` → `identidade_codigo` | **(a)** com risco | Só usa `git` e SHA-256. **Risco de fim de linha:** o repositório não tem `.gitattributes`; se o Git do Windows converter LF→CRLF no checkout, o SHA-256 de `host_monitor.py`/`baseline.py` muda e `redis_sessao.conferir_codigo_congelado()` reprova. [HIPÓTESE sobre a configuração do Git no notebook; checkpoint CP0] |
| `scripts/baseline.py` → `capturar_processos` | **(c)** | `ps -eo pid=,%cpu=,rss=,comm= --sort=…`. |
| `scripts/baseline.py` → `caminho_calibracao_baseline`, `carregar_calibracao_baseline` | **(b)** | O caminho só aceita `L-*`; `carregar_calibracao_baseline(backend, caminho)` aceita um caminho explícito, mas exige que o campo `backend` do arquivo bata com o argumento. Um carregador Windows pode chamá-lo com caminho explícito [HIPÓTESE: validar em teste da Etapa B]. |
| `scripts/calibrar_baseline.py`, `scripts/aprovar_calibracao.py` | **(b)** | Regra v1 (máx × 1,25 + folga; mín × 0,90; LOO) é pura, mas `BACKENDS = ("L-DVMM", "L-QEMU")` é conferido dentro de `gerar_proposta()` e no `argparse`. Precisa de entrada nova para `W-*` (e decisão sobre a métrica de swap). |
| `scripts/checagem_retrospectiva_gate.py` | **(d)** | Checagem histórica de um baseline Linux específico. A ideia (testar o gate contra um baseline sabidamente "sujo") vale para o Windows (decisão W6). |
| `scripts/calibrar_host.py` | **(c)** | `/proc/self/smaps_rollup`, `mmap.MAP_PRIVATE \| MAP_ANONYMOUS`, `powerprofilesctl`, `os.uname()`, `start_new_session`. A ideia (carga conhecida de CPU e RAM para validar o coletor) é a base do checkpoint CP3. |
| `scripts/preflight_ambiente.py` → `avaliar_preflight` | **(c)** | Consome o dicionário Linux (`free_k`, `modulos_kvm_vbox`, `energia_sysfs`, `processos_hipervisores`). A estrutura PASS/WARN/FAIL é reaproveitável como modelo. |
| `scripts/manifesto_imagens.py` | **(a)** | Só `docker image inspect`/`docker version` via `subprocess`. [HIPÓTESE: CLI do Windows devolve o mesmo formato; CP4] |
| `scripts/redis_imagens.py` (`salvar`, `carregar`, `conferir`) | **(a)** | Só CLI `docker --context desktop-linux`. **Importante no Windows:** cada VMM guarda imagens num disco próprio e "images, containers, and volumes that you create with one VMM aren't available in another" [VERIFICADO: https://docs.docker.com/desktop/features/vmm/]; o `docker save`/`docker load` com manifesto é exatamente o que garante os mesmos IDs nos dois backends. O nome do contexto no Windows é [PENDENTE] (CP4). |
| `scripts/redis_prototipo.py` → `RodadaRedis` (rodada, barreira por arquivo, fases, limpeza, auditoria), `docker`, `carga_inicial`, `contadores_redis`, `validar_get`, `validar_janelas`, `auditar_cliente`, scripts embutidos | **(b)** | A rodada só fala com o CLI `docker`, e as leituras de memória são da VM. Mas `__init__` cria `ColetorHost` (Linux) e `pre_voo()` chama `listar_processos_kvm`/`avaliar_backend` e exige `NCPU == 4`. Pode ser reaproveitada por **subclasse** que troca o coletor e o pré-voo, sem editar o arquivo [HIPÓTESE: confirmar em teste]. |
| `scripts/redis_sessao.py` → `Sessao`, `executar_sessao`, `principal`, `conferir_memoria_host`, `conferir_codigo_congelado` | **(c)** | Importa `BACKENDS_VALIDOS`, `capturar_ambiente_host` e `conferir_backend_sem_criar_container` (Linux); freio do host lê `/proc/meminfo`. |
| `scripts/redis_sessao.py` → `ram_fase_host`, `ram_host_rodada`, `montar_cronograma`, `validar_parametros`, `ler_meminfo`, `memoria_vm`, `validar_leitura_aquecimento`, `conferir_memoria_vm`, `conferir_memtotal_vm`, `metricas_rodada`, `categorias_da_rodada`, `linha_csv` | **(a)** | Puras ou só CLI `docker`; leem o CSV do coletor por nome de coluna. |
| `scripts/redis_cliente.py` | **(a)** | Roda dentro do container (copiado com `docker container cp`). |
| `scripts/redis_metricas.py`, `scripts/redis_latencia.py` | **(a)** | Parsing puro do JSON/HDR do memtier. |
| `scripts/redis_capacidade.py` | **(b)** | Análise pura do piloto, mas traz uma tabela de referência fixa para `L-DVMM`/`L-QEMU`. |
| `scripts/redis_registrar_niveis.py` | **(b)** | Grava em `protocolo/redis/niveis_redis.json` (caminho fixo). Precisa de destino `protocolo/windows/`. |
| `scripts/sortear_sessoes.py` | **(a)** com ressalva | Puro (`random.Random(semente).choice`). Mas `write_text` sem `newline` gravaria CRLF no Windows (o SHA-256 do arquivo muda). [PROPOSTA] Fazer o sorteio no Linux, como nas campanhas anteriores, ou com `PYTHONUTF8=1` e conferência de bytes. |
| `scripts/verificar_agregado_independente.py`, `scripts/verificar_redis_independente.py` | **(a)** | Parsing de logs e CSV; nenhum nome de backend fixo encontrado. |
| `scripts/analise_sysbench.py`, `analise_sysbench_exploratoria.py`, `analise_redis.py`, `analise_redis_exploratoria.py`, `analise_redis_sem_primeira_rodada.py`, `figuras_redis.py` | **(a)** quanto ao SO; **(b)** quanto aos rótulos | Podem rodar no Linux ou no Windows (numpy 2.3.5, scipy 1.16.3, matplotlib 3.10.7). Mas backends, referência da diferença, sessões ABBA e níveis estão fixos no código: é preciso um módulo Windows que reutilize as funções estatísticas (bootstrap, Welch, Holm, figuras) com os rótulos `W-DVMM`/`W-WSL2`. |
| `docker/Dockerfile`, `docker/Dockerfile.memtier` | **(a)** | As imagens são `linux/amd64` e rodam na VM Linux nos dois backends. O `Dockerfile` do Sysbench não fixa a versão do pacote APT: **não reconstruir**; transferir a imagem por `docker save`/`docker load` e registrar o ID. |
| `config/limiares_*.json`, `config/propostas/` | **(d)** | Calibrações do Linux. O Windows precisa de calibrações próprias (decisão W5). |
| `protocolo/sysbench`, `protocolo/redis`, `REPRODUCAO.md`, `README.md` | **(d)** | Documentos congelados do Linux; o Windows terá protocolo próprio em `protocolo/windows/`. |
| `tests/` | **(a)** no Linux | A suíte atual roda no Linux. Parte dela não rodaria no Windows (por exemplo, `test_lancar_sessao.py` e `test_lancar_redis.py` executam bash; `test_host_monitor.py` usa um `/proc` simulado). Os testes novos do Windows devem rodar **nos dois sistemas** (seção 7.2). |
| Python e codificação | **(b)** | No Linux foi usado Python 3.14.4 (registrado nas calibrações). Algumas escritas do código existente não fixam `encoding`/`newline` (por exemplo `orchestrator.testar_rodada` abre `throughput_janela.csv` com `open("w", newline="")` sem `encoding`). No Windows, antes do Python 3.15, o padrão não é UTF-8; o modo UTF-8 só passa a ser padrão no 3.15 (PEP 686) [VERIFICADO: https://docs.python.org/3/library/os.html#python-utf-8-mode]. [PROPOSTA] Rodar sempre com `PYTHONUTF8=1` (ou `-X utf8`). |

---

## 2. Estratégia de código

### Opção A — pacote novo e paralelo (`scripts/windows/`)

- Arquivos novos importam as funções puras do Linux (`orchestrator`,
  `baseline`, `host_monitor`, `redis_prototipo`, `redis_sessao`, análises) e
  **substituem só o que depende do SO**: coletor, conferência do backend,
  captura do ambiente, pré-voo, lançador, freio de RAM do host.
- Onde uma classe Linux cria o coletor por dentro (`RodadaRedis`), usa-se
  subclasse que troca o atributo depois do `__init__`.
- Nenhum byte dos arquivos congelados muda.

### Opção B — camada de plataforma no orquestrador

- Refatorar `orchestrator.py`, `host_monitor.py`, `baseline.py` e
  `redis_*.py` para chamar `plataforma.coletor()`, `plataforma.backend()`, etc.

### Comparação

| Critério | A (paralelo) | B (refatorar) |
|---|---|---|
| Arquivos congelados continuam idênticos | **Sim** | **Não**: muda o SHA-256 de `orchestrator.py`, `host_monitor.py` e `baseline.py`. |
| Calibrações Linux continuam válidas | **Sim** | **Não**: `config/limiares_*.json` guardam `identidade_codigo_coleta` com esses SHA-256; `redis_sessao.SHA256_CODIGO_CONGELADO` compara com a tag `pre-k8-codigo-congelado-3`. Qualquer reexecução Linux falharia na conferência. |
| Reprodutibilidade dos dados históricos | O código da coleta continua na `main` e nas tags, idêntico | O código da coleta continua nas tags, mas a `main` passaria a ter outro; quem reproduzir precisa voltar à tag |
| Risco de regressão no Linux | Nenhum (Linux não é tocado) | Alto (fluxos complexos: barreira, sinais, limpeza) sem poder testar no notebook Linux |
| Duplicação | Sim (lista abaixo) | Pouca |
| Custo de manutenção | Médio | Alto agora, menor depois |

**Recomendação [PROPOSTA]: Opção A.** O congelamento do Linux é uma regra do
estudo (D11 e DR6 nos protocolos), e a Opção B quebraria as identidades de
código registradas nas calibrações e nos dados. A duplicação é o preço
consciente de manter o Linux intocado; ela fica limitada às partes que
dependem do SO, e os testes da Etapa B devem comparar a parte duplicada com o
original sempre que fizer sentido (seção 7.2).

**O que ficaria duplicado (estimativa):**

1. O laço do coletor (prazos monotônicos, prazos pulados, amostra final,
   `estado_coletor.json`) — `host_monitor.coletar`.
2. O protocolo pai↔coletor (`ColetorHost.iniciar/parar`), trocando `select`
   por thread + `queue`/`Event`.
3. A captura do ambiente e o pré-voo (`capturar_ambiente_host`,
   `avaliar_preflight`) — conteúdo totalmente diferente no Windows.
4. A conferência do backend (`conferir_backend_sem_criar_container`).
5. O fluxo de sessão do Sysbench (`_executar_main`, `coletar_baselines`,
   `principal`) e do Redis (`Sessao`, `executar_sessao`, `principal`), por
   causa dos nomes de backend fixos e dos handlers de sinal.
6. A regra v1 de calibração como "envelope" (`gerar_proposta` com outra lista
   de backends e outra métrica de swap).
7. Os rótulos e caminhos das análises (`BACKENDS`, `REFERENCIA`, sessões).
8. O lançador (bash → Python/PowerShell).

---

## 3. Métricas do hospedeiro no Windows

Objetivo: em **1 Hz**, com **relógio monotônico**, registrar CPU total, CPU
por CPU lógica (12 lógicas no i7-1255U, núcleos P e E), RAM disponível e uso
do arquivo de paginação, num `host.csv` com as mesmas colunas do Linux sempre
que o significado for comparável.

### 3.1 Relógio

- `time.monotonic()` no Windows usa `QueryPerformanceCounter()` e
  `QueryPerformanceFrequency()` [VERIFICADO:
  https://docs.python.org/3/library/time.html#time.monotonic]. O coletor usa
  `time.monotonic_ns()`, como no Linux.
- [PENDENTE] A resolução efetiva e o comportamento após suspensão só podem ser
  vistos no notebook (CP2 registra `time.get_clock_info("monotonic")`).

### 3.2 Candidatos

| Candidato | O que fornece | Dependência | Custo do coletor | Granularidade | Idioma do Windows |
|---|---|---|---|---|---|
| **ctypes + `GetSystemTimes`** | CPU total (idle, kernel, user) somada em todas as CPUs; "This time value [kernel] also includes the amount of time the system has been idle" [VERIFICADO: https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes] | Nenhuma | Uma chamada de API por amostra [HIPÓTESE: microssegundos; medido em CP2] | Total apenas, sem CPU por CPU | Não depende |
| **ctypes + `NtQuerySystemInformation(SystemProcessorPerformanceInformation)`** | Tempos por CPU lógica | Nenhuma | Uma chamada | Por CPU | Não depende; mas a Microsoft avisa: "may be altered or unavailable in future versions of Windows" [VERIFICADO: https://learn.microsoft.com/windows/win32/api/winternl/nf-winternl-ntquerysysteminformation] |
| **ctypes + `GetPerformanceInfo` / `GlobalMemoryStatusEx`** | `PhysicalAvailable`/`ullAvailPhys`: "the amount of physical memory that can be immediately reused without having to write its contents to disk first. It is the sum of the size of the standby, free, and zero lists"; `CommitTotal`/`CommitLimit` [VERIFICADO: https://learn.microsoft.com/windows/win32/api/psapi/ns-psapi-performance_information e https://learn.microsoft.com/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex] | Nenhuma | Uma chamada | Sistema | Não depende |
| **ctypes + PDH com `PdhAddEnglishCounterW`** | Qualquer contador de desempenho (ex.: `\Paging File(_Total)\% Usage`) | Nenhuma (pdh.dll) | Abrir a consulta uma vez; `PdhCollectQueryData` por amostra [HIPÓTESE sobre custo] | Depende do contador | **Não depende**: "Adds the specified language-neutral counter"; com `PdhAddCounter` o caminho "must be localized" [VERIFICADO: https://learn.microsoft.com/windows/win32/api/pdh/nf-pdh-pdhaddenglishcounterw]. Com curinga, partes do caminho são localizadas e é preciso expandir (mesma página). |
| **psutil 7.2.2** | `cpu_times(percpu=True)`, `virtual_memory().available`, `swap_memory()` | Nova: `psutil==7.2.2` (publicado em 28/01/2026), roda com wheel `psutil-7.2.2-cp37-abi3-win_amd64.whl`, SHA-256 `eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988` (serve para Python 3.13 e 3.14, conferido com `pip download --platform win_amd64`) [VERIFICADO: https://pypi.org/project/psutil/7.2.2/] | Igual ao ctypes (usa as mesmas APIs) | Total e por CPU | Não depende (ver abaixo) |
| **`typeperf`** | Contadores PDH em texto/CSV; `-si` intervalo (padrão 1 s), `-sc` número de amostras [VERIFICADO: https://learn.microsoft.com/windows-server/administration/windows-commands/typeperf] | Nenhuma (vem com o Windows) | Processo externo + parsing de texto | Depende do contador | [PENDENTE] A página não diz se aceita nomes em inglês num Windows em outro idioma. |
| **`Get-Counter` (PowerShell)** | Contadores PDH | Nenhuma | Processo PowerShell + objetos | Depende | **Depende**: "Performance counter names are localized … Use the `Get-Counter -ListSet` command to see the localized names" [VERIFICADO: https://learn.microsoft.com/powershell/module/microsoft.powershell.diagnostics/get-counter] |

**O que o psutil 7.2.2 faz por dentro [VERIFICADO no código-fonte publicado,
arquivos `psutil/_pswindows.py`, `psutil/arch/windows/cpu.c` e `mem.c`]:**

- `cpu_times()` total: `GetSystemTimes`; `system = kernel − idle` ("Kernel
  time includes idle time").
- `cpu_times(percpu=True)`: `NtQuerySystemInformation(SystemProcessorPerformanceInformation)`,
  com campos `user`, `system` (= kernel − idle), `idle`, `interrupt`, `dpc`;
  conta as CPUs com `GetActiveProcessorCount(ALL_PROCESSOR_GROUPS)`.
- `virtual_memory().available`: `GetPerformanceInfo` → `PhysicalAvailable ×
  PageSize`. A documentação diz: "On Windows **available** and **free** are the
  same" [VERIFICADO: https://psutil.readthedocs.io/en/latest/#psutil.virtual_memory].
- `swap_memory()`: total = `CommitLimit − PhysicalTotal`; uso pelo contador
  `\Paging File(_Total)\% Usage` via `PdhAddEnglishCounterW` (independe do
  idioma); "**sin** and **sout** on Windows are always set to 0" [VERIFICADO:
  https://psutil.readthedocs.io/en/latest/#psutil.swap_memory].

### 3.3 Recomendação [PROPOSTA]

1. **Coletor principal com psutil 7.2.2 fixado por hash** (`pip install
   --require-hashes -r requirements-windows.txt`), lendo tempos **brutos**
   (`cpu_times(percpu=True)`, não `cpu_percent`) e calculando os deltas no
   próprio coletor, como o Linux faz com `/proc/stat`. Vantagens: código
   testado por terceiros, mesmas APIs que o ctypes usaria, nomes independentes
   do idioma, uma única dependência fixada.
2. **Verificação cruzada sem dependência** (só nos checkpoints): um script
   ctypes com `GetSystemTimes` e `GetPerformanceInfo` lido na mesma amostra,
   para mostrar que o psutil entrega o mesmo número.
3. `typeperf`/`Get-Counter` **não** entram no coletor (processo externo,
   parsing de texto, nomes localizados), só como conferência manual.
4. Alternativa, se a autora preferir zero dependências: ctypes puro com as
   mesmas três APIs + PDH em inglês. Custo: ~150–250 linhas de estruturas C a
   validar à mão. É a decisão W9 da seção 6.

### 3.4 Definição das métricas

| Métrica | Linux (congelado) | Windows [PROPOSTA] | Observação |
|---|---|---|---|
| CPU total (%) | 100 × (Δtotal − Δ(idle+iowait)) / Δtotal, de `/proc/stat` (`calcular_metricas`) | 100 × (Δtotal − Δidle) / Δtotal, com total = user + system + idle (psutil) | [HIPÓTESE] `interrupt` e `dpc` já estão dentro do tempo de kernel; somá-los contaria duas vezes. Conferir em CP3 (soma dos tempos ≈ 12 × intervalo). |
| CPU por CPU lógica | idem, por `cpuN` | idem, por elemento de `cpu_times(percpu=True)` | Colunas `cpu0_pct`…`cpu11_pct`, como no Linux. A **numeração** e o tipo P/E podem diferir do Linux (no Linux, 0–3 = P-cores com HT, 4–11 = E-cores). Tipo P/E no Windows: campo `EfficiencyClass` de `GetLogicalProcessorInformationEx` ("A core with a higher value…"; mínimo Windows 10) [VERIFICADO: https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-processor_relationship]. A correspondência entre `EfficiencyClass` e "P/E" no i7-1255U é [HIPÓTESE] (CP3). |
| RAM disponível (KiB) | `MemAvailable` (estimativa do kernel do que pode ser alocado sem swap, incluindo cache recuperável) | `PhysicalAvailable × PageSize / 1024` (listas standby + free + zero) | Conceitos **parecidos, não idênticos**. |
| Queda de RAM na carga (KiB) | `queda_ram_kib_carga` = média do baseline − mínimo na janela de carga (`redis_sessao.ram_host_rodada`) | Mesma fórmula sobre a RAM disponível do Windows | Positiva = redução. |
| Swap/pagefile | `SwapTotal − SwapFree` e Δ`pswpin`/`pswpout` (páginas) | Uso do pagefile (`swap_memory().used`, via `% Usage`) e, se aprovado, `\Memory\Pages Input/sec` e `\Memory\Pages Output/sec` por PDH em inglês | [PENDENTE] Não foi possível ler a definição oficial desses contadores de páginas; sem ela, eles **não** substituem `pswpin/pswpout`. As colunas `pswp*` **não** serão preenchidas com zero no Windows. |

**Declaração:** as magnitudes do Windows e do Linux **não serão comparadas
diretamente**. As definições de "RAM disponível", de "CPU ocupada" e de swap
diferem entre os sistemas, os kernels da VM diferem e a política de devolução
de memória ao host difere (seção 5). Cada número do Windows só é comparado com
outro número do Windows (W-DVMM × W-WSL2).

### 3.5 Custo e qualidade do coletor

- O coletor Windows grava, como o Linux, `cpu_coletor_ns`, `leitura_proc_ns`
  (renomeado `leitura_ns`), `prazos_periodicos_pulados`, `intervalo_s` e o
  `estado_coletor.json`. `time.process_time_ns()` existe no Windows.
- No Linux o custo do coletor não foi medido (D9 ficou nas limitações).
  [PROPOSTA] No Windows, medir **antes** da campanha (CP2/CP3): CPU do processo
  coletor ÷ duração.

---

## 4. Identificação do backend e troca de backend

### 4.1 O que a documentação oficial diz [VERIFICADO]

Fonte: https://docs.docker.com/desktop/features/vmm/ ,
https://docs.docker.com/desktop/settings-and-maintenance/settings/ ,
https://docs.docker.com/desktop/features/wsl/ ,
https://docs.docker.com/desktop/use-desktop/resource-saver/ ,
https://docs.docker.com/desktop/features/desktop-cli/ .

- **Como escolher:** "Go to **Settings** > **General** > **Virtual Machine
  Manager**. Select **Docker VMM**. Select **Apply & restart**." Para voltar,
  "select **WSL 2**, or **Hyper-V** on all-users installations, in the same
  setting." (vmm)
- **Requisitos do Docker VMM no Windows:** "x86_64 (Arm isn't supported), with
  the Windows Hypervisor Platform and Virtual Machine Platform features turned
  on"; "Runs the Linux VM with … Windows Hypervisor Platform"; exige "at least
  4 GB of memory allocated to the Docker Linux VM". (vmm)
- **Reinicialização:** a troca usa **Apply & restart** (reinicia o Docker
  Desktop). Há a nota "A restart of Docker Desktop may be required after
  switching to Docker VMM". Reinicializar o **Windows** só é exigido para ligar
  o recurso Windows Hypervisor Platform numa instalação por usuário ("then
  restart Windows"). (vmm)
- **Dados separados por VMM:** "Each VMM stores its data in a separate disk
  image. Images, containers, and volumes that you create with one VMM aren't
  available in another." Docker VMM guarda em `%LOCALAPPDATA%\Docker\vm-data`.
  (vmm)
- **Limites de recursos:** no WSL 2, "CPU, memory, and swap limits — Set in
  `.wslconfig`"; no Docker VMM, "Set in **Settings** > **Resources**" (CPU
  limit, Memory limit, Swap). "With the WSL 2 engine, Docker Desktop runs in the
  same WSL 2 VM as your other WSL distributions, so they share one set of
  memory and CPU limits". (vmm; settings: "In WSL 2 mode, configure memory,
  CPU, and swap limits on the WSL 2 utility VM")
- **Memória devolvida ao Windows:** Docker VMM "Returns idle memory to the host
  when containers aren't active" e tem "Lower memory use when idle, with unused
  memory returned to Windows". (vmm)
- **Arquivo de configuração:** `C:\Users\[USERNAME]\AppData\Roaming\Docker\settings-store.json`;
  a única chave documentada nas páginas lidas é `autoPauseTimeoutSeconds`
  (Resource Saver). (settings; resource-saver)
- **Docker Desktop CLI:** `docker desktop start|stop|restart|status`,
  `engine ls`/`engine use` ("Switch between Linux and Windows containers
  (Windows only)"), `update`, `logs`, `version`, `diagnose`… **Nenhum comando
  documentado troca o VMM.** (desktop-cli)
- **WSL 2:** "Docker Desktop runs inside its own `docker-desktop` WSL
  distribution". (wsl) `wsl --list --verbose` (`wsl -l -v`) mostra cada
  distribuição com o estado ("running or stopped") e a versão do WSL
  [VERIFICADO: https://learn.microsoft.com/windows/wsl/basic-commands].

### 4.2 Evidência objetiva proposta para conferir o backend [PROPOSTA]

Como no Linux, a conferência é **consistência de várias evidências**, não uma
identificação "oficial". O módulo Windows registra todas e só aprova se
apontarem para o mesmo backend:

| Evidência | W-WSL2 esperado | W-DVMM esperado | Status |
|---|---|---|---|
| Configuração no `settings-store.json` (cópia + SHA-256) | chave do VMM = WSL 2 | chave do VMM = Docker VMM | [PENDENTE] O nome da chave não está documentado; descobrir em CP4/CP5 comparando o arquivo antes e depois da troca. |
| `wsl -l -v` | `docker-desktop` = Running | `docker-desktop` ausente ou Stopped [HIPÓTESE] | Parcial (a saída do `wsl.exe` pode vir em UTF-16 [HIPÓTESE]; tratar na leitura). |
| `docker info` (`KernelVersion`, `OperatingSystem`, `NCPU`, `MemTotal`) | kernel do WSL (Microsoft) [HIPÓTESE: contém `microsoft-standard-WSL2`] | kernel do Docker (linuxkit) [HIPÓTESE] | [PENDENTE] Os valores reais vêm de CP4/CP5. |
| Processos do Windows (nome, caminho do executável, linha de comando) | processo da VM do WSL [HIPÓTESE: `vmmem`/`vmmemWSL`] | processo do Docker VMM [PENDENTE: nome não documentado] | Registrar com `Get-CimInstance Win32_Process`. |
| `docker context show` | [PENDENTE] (no Linux: `desktop-linux`) | idem | CP4. |
| Versão do Docker Desktop | registrada | registrada | `docker desktop version` e/ou `docker version`. |

### 4.3 A troca pode ser automatizada?

- Pela documentação, **não há comando** para trocar o VMM (o `engine use`
  troca entre containers Linux e Windows). [VERIFICADO, por ausência, em
  https://docs.docker.com/desktop/features/desktop-cli/]
- Editar o `settings-store.json` com o Docker Desktop parado é uma
  possibilidade **não documentada** [HIPÓTESE]; o próprio Docker Desktop
  "checks that a Windows host can run Docker VMM before switching to it"
  (notas da 4.90.0), o que sugere lógica além do arquivo.
- [PROPOSTA] A troca de backend é **manual** (interface gráfica), feita entre
  sessões, seguida de reinicialização do Windows (como a D18 do Linux) e da
  conferência automática da seção 4.2. Isso é coerente com o Linux, onde a
  troca também era manual. Se um checkpoint mostrar que uma troca exige
  reinicialização do Windows, registrar.

---

## 5. Ameaças ao controle do ambiente no Windows

Regra geral [PROPOSTA]: **registrar antes de mudar**; mudar só o que é
reversível pela própria interface e anotar como desfazer; **nunca desativar o
arquivo de paginação** (o equivalente ao "nunca `swapoff -a`" do Linux). A
Microsoft lembra que o pagefile também sustenta o despejo de memória em caso de
travamento ("a page file or dedicated dump file must exist") [VERIFICADO:
https://learn.microsoft.com/troubleshoot/windows-client/performance/how-to-determine-the-appropriate-page-file-size-for-64-bit-versions-of-windows].

| Ameaça | Tipo | Como registrar | Como evitar interferência sem mudança irreversível |
|---|---|---|---|
| **Windows Update** (download, instalação, reinício forçado) | [HIPÓTESE] pode reiniciar ou carregar a CPU/disco durante a sessão. [FATO] A 4.99.0 corrigiu "Windows updates stopping Docker Desktop abruptly, which could corrupt the engine databases" (https://docs.docker.com/desktop/release-notes/). | Lista de atualizações instaladas (`Get-HotFix`), horário ativo e estado de pausa; reinício pendente. [PENDENTE: fonte oficial dos comandos] | Instalar tudo **antes** da campanha, reiniciar, depois **pausar atualizações** pela interface (reversível) durante as sessões. Registrar a data de retomada. |
| **Microsoft Defender** (proteção em tempo real, varredura agendada) | [HIPÓTESE] varreduras e análise de arquivos novos (imagens, logs, CSV) consomem CPU/disco. | `Get-MpComputerStatus` (proteção em tempo real ligada?, última varredura) e `Get-MpPreference` (agenda). [PENDENTE: páginas oficiais não lidas] | **Não desligar a proteção.** Fazer uma varredura completa antes da campanha; conferir que nenhuma varredura agendada cai na sessão; registrar o estado. Sem exclusões de pasta (W12, decidido pela autora). |
| **Indexação (Windows Search)** | [HIPÓTESE] indexar a pasta de dados durante a sessão gera E/S e CPU. | Estado do serviço de busca (`Get-Service WSearch`) [PENDENTE: nome do serviço não conferido na documentação]. | Gravar os dados numa pasta fora das bibliotecas indexadas; não parar o serviço. |
| **Suspensão/hibernação e tampa** | [FATO] `SetThreadExecutionState(ES_CONTINUOUS \| ES_SYSTEM_REQUIRED)` mantém o sistema acordado enquanto vale; sem `ES_CONTINUOUS` só reinicia o temporizador; atividades como "disk or CPU activity" **não** são detectadas automaticamente (https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate). [PENDENTE] A página não diz que impede a suspensão por fechamento da tampa. | Plano de energia ativo, ação da tampa e solicitações ativas (`powercfg /getactivescheme`, `powercfg /requests`) [PENDENTE: página do `powercfg` não lida]. | Lançador chama `SetThreadExecutionState` durante a sessão (efeito termina com o processo [HIPÓTESE]); **tampa aberta** e carregador ligado, como no Linux. Conferir em CP9 que a solicitação aparece em `powercfg /requests`. |
| **Plano de energia / modo de energia** | [HIPÓTESE] mudar entre "equilibrado" e "desempenho" altera frequência e turbo, como o perfil `balanced` no Linux. | Plano ativo (`powercfg /getactivescheme`), modo de energia, alimentação AC (`GetSystemPowerStatus` [PENDENTE]). | Usar o **mesmo** plano em calibração e sessões; não editar valores avançados. |
| **Resource Saver** | [FATO] No WSL 2 ele "only pauses the Docker Engine inside the `docker-desktop` WSL distribution … does not reduce Docker's memory utilization"; "If you have any WSL integration enabled, Docker Desktop treats that as ongoing activity and won't enter Resource Saver mode"; padrão 5 min; desativável em **Settings > Resources** (https://docs.docker.com/desktop/use-desktop/resource-saver/). A tabela de Settings lista o controle para "Mac, Linux, Windows Hyper-V"; o comportamento com **Docker VMM no Windows** é [PENDENTE]. | Declaração da operadora + cópia do `settings-store.json` (`autoPauseTimeoutSeconds` e a chave de ativação [PENDENTE]). | Desativado nos dois backends (como a D12 do Linux). Reversível pela interface. |
| **Atualização automática do Docker Desktop** | [FATO] Opções "Automatically check for updates" (ligada por padrão) e "Always download updates" (desligada por padrão) (https://docs.docker.com/desktop/settings-and-maintenance/settings/). | Versão (`docker version`, `docker desktop version`) no início e no fim de cada sessão. | Fixar a versão da campanha (W1); manter "Always download updates" desligado; não aceitar atualização até o fim das sessões. |
| **`.wslconfig`** | [FATO] Controla CPU (`processors`), memória (`memory`, padrão "50% of total memory on Windows") e swap (`swap`, padrão "25% of memory size on Windows rounded up to the nearest GB") de **toda** a VM do WSL 2; `vmIdleTimeout` padrão 60000 ms; em `[experimental]`, `autoMemoryReclaim` com padrão **`dropCache`** ("cached memory will be reclaimed immediately"); mudanças exigem a VM parada ("8 second rule", `wsl --shutdown`) (https://learn.microsoft.com/windows/wsl/wsl-config). | Cópia do arquivo + SHA-256 no início de cada sessão; dentro da VM, `nproc`, `MemTotal` e `SwapTotal`. | Para igualar ao W-DVMM (4 vCPU, ~4 GiB, 1 GiB de swap [RELATADO]): `[wsl2] processors=4, memory=4GB, swap=1GB` [PROPOSTA]. Reversível guardando uma cópia do arquivo original. `autoMemoryReclaim`: decisão W3. |
| **Distribuição `Ubuntu` do WSL** | [HIPÓTESE] Se estiver rodando, divide a mesma VM e os mesmos limites do `.wslconfig` com o Docker no W-WSL2; no W-DVMM seria uma segunda VM. | `wsl -l -v` no início e no fim de cada rodada/sessão. | Mantê-la parada (`wsl --terminate Ubuntu` é reversível); nunca `--unregister`. Se estiver `Running` no pré-voo oficial, FAIL. |
| **Integração WSL do Docker Desktop** | [FATO] Impede o Resource Saver de entrar (acima). | Configuração em **Settings > Resources > WSL integration**. | Desligada nos dois backends [PROPOSTA], para não carregar a `Ubuntu`. |
| **Outros hipervisores / VMs** | [HIPÓTESE] Hyper-V, VirtualBox ou WSL de terceiros concorrem pelo hipervisor. | Lista de processos e serviços (pré-voo). | Nada aberto além do terminal, como no Linux. |
| **Aplicativos em segundo plano e notificações** (OneDrive, navegador, Teams…) | [HIPÓTESE] | Top 15 processos por CPU e memória no início/fim (equivalente a `capturar_processos`). | Fechar antes; pré-voo oficial com FAIL para a lista de aplicativos pesados (como no Linux). |
| **Arquivo de paginação** | [FATO] Ver acima. | Tamanho e uso (`Win32_PageFileUsage` [PENDENTE], `swap_memory()`). | **Nunca desativar nem redimensionar.** |
| **Temperatura e frequência** | [HIPÓTESE] Como no Linux (D22), não haverá amostrador térmico. | — | Limitação declarada. |

---

## 6. Protocolo Windows: decisões que precisam de aprovação

Na redação original desta seção (15/12/2026) nenhuma decisão estava tomada:
todas eram **[PROPOSTA]**. O estado atual de cada uma, decidido pela autora,
está em [DECISOES_WINDOWS.md](DECISOES_WINDOWS.md); a tabela abaixo fica como
registro das propostas. O protocolo
Windows será escrito em `protocolo/windows/`, **congelado e etiquetado
(tag) antes de qualquer dado oficial**, como foi feito no Linux; mudanças
depois disso entram como emenda declarada, sem apagar o texto.

| ID | Decisão | Proposta inicial | De onde vem |
|---|---|---|---|
| W1 | Versão do Docker Desktop | Uma única versão para toda a campanha, ≥ 4.101.0 (Docker VMM GA). A 4.99.0 [RELATADO] tinha o Docker VMM em Beta. | Notas de versão |
| W2 | Configuração das VMs | 4 vCPU, 4 GiB, 1 GiB de swap nos dois backends: Settings > Resources (W-DVMM) e `.wslconfig` (W-WSL2). Conferir de dentro da VM. | Seção 4.1 |
| W3 | Devolução de memória ao Windows | (i) deixar o padrão dos dois (Docker VMM devolve memória; WSL 2 `autoMemoryReclaim=dropCache`) e tratá-lo como parte do backend; ou (ii) `autoMemoryReclaim=disabled` no WSL. Recomendação: (i), registrando, porque é o uso real; a análise de RAM ganha uma ressalva forte. | Seção 3/5 |
| W4 | Métrica de swap/pagefile no gate | Trocar `pswpin/pswpout` por Δ uso do pagefile (KiB); `Pages Input/Output` só se a definição for confirmada. | Seção 3.4 |
| W5 | Gate por backend | K = 8 baselines de 60 s **por backend Windows**, regra v1 (máx × 1,25 + folga; mín × 0,90; 0 reprovações no LOO), reboot limpo antes de cada baseline, mesma identidade de código. Arquivos em `config/windows/limiares_W-DVMM.json` e `…_W-WSL2.json` (pasta nova). | Protocolo Sysbench, seção 2 |
| W6 | Validação retrospectiva do gate | Gravar de propósito um baseline "sujo" (ex.: navegador aberto) e mostrar que o gate o reprova. | `checagem_retrospectiva_gate.py` |
| W7 | Níveis de N | Escolher **a partir de pilotos de capacidade no Windows** (1 rodada por N, sem calibração), com os mesmos critérios de parada do Linux (freios de memória, falhas de infraestrutura ≠ capacidade). Ponto de partida a testar: Sysbench 1, 4, 16, 64; Redis 1, 4, 16, 32. Registrar em `protocolo/windows/niveis_*.json` + `.sha256`. | Emenda 3 e DR2 |
| W8 | Sessões e ordem | 4 sessões por benchmark (2 por backend), ABBA ou BAAB sorteada uma vez, A = W-DVMM, B = W-WSL2; 15 blocos por sessão; 30 rodadas válidas por backend × N. | D14, DR |
| W9 | Coletor | psutil 7.2.2 fixado por hash (recomendado) ou ctypes puro. | Seção 3.3 |
| W10 | Sementes | Novas sementes mestras, uma por benchmark, escolhidas e comitadas **antes** do sorteio (por exemplo, Sysbench `S_W = 20270201` e Redis `R_W = 20270301` — valores só ilustrativos). Sessão k: S+k; continuações S+10+k; blocos extras S+20+k. | D19 |
| W11 | Critérios de validade | Os mesmos do Linux (janela 11–70 completa; critérios 1–9 do Redis; limpeza confirmada; coletor com código 0; nenhum sinal), mais: backend conferido no início **e no fim** da sessão; versão do Docker Desktop igual no início e no fim; `Ubuntu` parada; nenhum reinício do Windows durante a sessão (uptime). | Protocolos |
| W12 | Defender, Update e indexação | Nada desligado; atualizações pausadas pela interface; varredura completa antes; dados fora de pastas indexadas. Exclusões do Defender: não usar (recomendado) ou usar só na pasta de dados, com registro. | Seção 5 |
| W13 | Reinicialização | Reboot do Windows antes de cada sessão oficial e de cada K=8, depois checklist + espera de 300 s + pré-voo oficial (como D18/Redis). | D18 |
| W14 | Parada segura | Um único Ctrl+C na janela da sessão (ou `CTRL_BREAK_EVENT` enviado pelo lançador), nunca fechar a janela. Teste real em CP8. | D23 |
| W15 | Imagens | Usar os **mesmos IDs** de imagem nos dois backends via `docker save`/`docker load` com manifesto (`redis_imagens.py`, `manifesto_imagens.py`); não reconstruir o Sysbench. | DR, seção 4.1 |
| W16 | Fim de linha e Python | Clonar com `core.autocrlf=false`; conferir SHA-256 dos arquivos congelados; Python 3.14.x de 64 bits com `PYTHONUTF8=1`; registrar a versão. | Seção 1 |
| W17 | O que muda na análise | Mesmo plano (média, DP, mediana, IC 95% bootstrap com semente fixa, diferença com IC, Welch secundário, Holm por métrica, sessão como bloco, ABBA). Diferença = W-DVMM − W-WSL2, relativa a W-WSL2 [PROPOSTA de referência]. RAM e swap do host só **descritivas**, com a ressalva de W3. Nenhuma tabela ou figura Windows × Linux. | D20, PLANO_ANALISE_REDIS |
| W18 | Kernels diferentes | Registrar `KernelVersion` de cada backend e discutir como ameaça à validade (o efeito medido é "backend + kernel", não só o hipervisor). | Escopo |

---

## 7. Plano de implementação da Etapa B

> **Ordem atualizada em 29/12/2026:** a autora pôs primeiro o kit mínimo de
> pilotos do Sysbench. A ordem e a numeração de checkpoints em vigor estão em
> [ETAPA_B_PILOTOS.md](ETAPA_B_PILOTOS.md) (CP1 = troca de backend, CP2 = smoke
> test). A lista abaixo continua como plano dos módulos restantes; os CP1–CP10
> da seção 7.3 passam a ser numerados de novo quando forem detalhados.

### 7.1 Ordem dos módulos (todos novos) [PROPOSTA]

1. `requirements-windows.txt` (psutil 7.2.2 com `--hash`) e
   `scripts/windows/__init__.py`.
2. `scripts/windows/plataforma_win.py` — chamadas finas ao sistema
   (psutil, ctypes `SetThreadExecutionState`, `EfficiencyClass`, `wsl.exe`,
   `powercfg`, leitura do `settings-store.json`), **todas injetáveis** para teste.
3. `scripts/windows/host_monitor_win.py` — coletor (mesmo laço e mesmas colunas
   do Linux quando comparáveis; protocolo pai↔filho com thread + `Event` em vez
   de `select`; `CREATE_NEW_PROCESS_GROUP` no Windows; funciona também no Linux
   com um leitor simulado, para teste).
4. `scripts/windows/ambiente_win.py` — captura do ambiente e pré-voo
   (PASS/WARN/FAIL), incluindo seção 5.
5. `scripts/windows/backend_win.py` — evidências da seção 4.2 e decisão.
6. `scripts/windows/calibrar_host_win.py` — carga conhecida de CPU (afinidade
   fixada) e de RAM, para o CP3.
7. `scripts/windows/orquestrador_win.py` — Sysbench: reutiliza `orchestrator`
   (cronograma, barreira, validação, SHA256SUMS) e `baseline` (janelas, gate).
8. `scripts/windows/calibracao_win.py` — K=8 e regra v1 para `W-*`.
9. `scripts/windows/redis_sessao_win.py` — subclasse de `RodadaRedis` +
   sessão; freio do host com a RAM disponível do Windows.
10. `scripts/windows/lancar_win.py` — lançador (sem suspensão, log, PID, parada
    com um único sinal).
11. `scripts/windows/analise_win.py` — rótulos `W-*` sobre as funções
    estatísticas existentes.
12. `protocolo/windows/PROTOCOLO_WINDOWS.md`, `roteiro_windows.md`, níveis e
    sorteio — depois dos pilotos, antes da tag de congelamento.

### 7.2 Estratégia de testes com dados simulados

- `tests/windows/` (ou `tests/test_win_*.py`) com `unittest`, como a suíte atual,
  rodando **no Linux** (nuvem/CI) e **no Windows**.
- Leitores do sistema injetados: sequências fixas de tempos de CPU, memória e
  pagefile → conferir `cpu_total_pct`, `cpuN_pct`, deltas inválidos, prazos
  pulados, amostra final.
- Comparação com o Linux: para um mesmo par de amostras simuladas, a fórmula
  Windows deve dar o mesmo resultado que `host_monitor.calcular_metricas` quando
  os tempos são equivalentes (idle ↔ idle+iowait).
- O `host.csv` simulado do Windows passa por `baseline.resumir_janela`,
  `avaliar_suficiencia` e `avaliar_gate_sessao` sem alteração desses módulos.
- Saídas reais gravadas nos checkpoints (`wsl -l -v`, `docker info`,
  `settings-store.json`, lista de processos) viram **fixtures** anonimizadas
  para testar `backend_win.py`.
- Teste de "não alteração": SHA-256 dos arquivos congelados igual ao registrado
  (`redis_sessao.SHA256_CODIGO_CONGELADO` e calibrações).
- A suíte Linux continua passando sem mudança
  (`python3 -B -W error::ResourceWarning -m unittest discover -s tests -q`).

### 7.3 Checkpoints de validação no notebook Windows

Cada checkpoint dura **15 a 30 minutos**, é feito com o notebook na tomada e só
com o terminal aberto, e gera uma pasta `evidencias/windows/CPx_<data>/` com
tudo o que foi impresso (copiar a saída inteira, não só o resumo). Os comandos
de PowerShell abaixo existem hoje; os `python -m scripts.windows.…` só
existirão depois da Etapa B. **Saída esperada** marcada [HIPÓTESE] é o que se
espera ver, não algo já confirmado.

**CP0 — Leitura do ambiente, sem benchmark (20–30 min)**

Detalhado em [CHECKPOINT_CP0_AMBIENTE.md](CHECKPOINT_CP0_AMBIENTE.md):
comandos PowerShell exatos (somente leitura), saída esperada e critério de
aceite. Substitui a versão resumida que estava aqui; a clonagem do repositório
com `core.autocrlf=false` passa a ser preparação, fora do CP0.

**CP1 — Importação e testes no Windows (15 min)**

```powershell
$env:PYTHONUTF8 = "1"
py -3.14 -m venv .venv; .\.venv\Scripts\pip install --require-hashes -r requirements-windows.txt
.\.venv\Scripts\python -B -c "import scripts.orchestrator, scripts.baseline, scripts.redis_prototipo; print('ok')"
.\.venv\Scripts\python -B -W error::ResourceWarning -m unittest discover -s tests/windows -q
```

Esperado: `ok` [HIPÓTESE]; todos os testes Windows passam. **Aceite:** zero
falhas; se a importação falhar, anotar o módulo e o erro.

**CP2 — Coletor ocioso, 5 min (20 min)**

```powershell
.\.venv\Scripts\python -B -m scripts.windows.calibrar_host_win ocioso --segundos 300 --saida ..\evidencias\CP2
```

Esperado [HIPÓTESE]: ~300 amostras; maior intervalo < 2 s; 0 prazos pulados;
12 colunas `cpuN_pct`; CPU total ociosa baixa; `time.get_clock_info`
registrado; RAM disponível do psutil igual à do ctypes (`GetPerformanceInfo`)
na mesma amostra. **Aceite:** ≥ 295 amostras, nenhuma amostra inválida, custo
do coletor < 1 % de uma CPU, diferença psutil × ctypes < 1 %.

**CP3 — Coletor com carga conhecida (25 min)**

```powershell
.\.venv\Scripts\python -B -m scripts.windows.calibrar_host_win carga --cpu-logica 0 --segundos 16 --ram-mib 512 --saida ..\evidencias\CP3
```

Repetir com uma CPU lógica de cada tipo (`EfficiencyClass` diferente).
Esperado [HIPÓTESE]: a CPU fixada perto de 100 %; CPU total subindo ≈ 1/12
(~8 p.p.); queda da RAM disponível ≈ 512 MiB enquanto a memória está tocada,
e volta depois. **Aceite:** CPU fixada ≥ 90 %; aumento da CPU total entre 6 e
11 p.p.; queda de RAM entre 400 e 650 MiB; mapa lógico → `EfficiencyClass`
registrado.

**CP4 — Evidência do backend W-WSL2 (20 min)**

Com **WSL 2** selecionado em Settings > General > Virtual Machine Manager:

```powershell
wsl -l -v
docker info --format "{{.OperatingSystem}}|{{.KernelVersion}}|{{.NCPU}}|{{.MemTotal}}|{{.ServerVersion}}"
docker context show
Get-CimInstance Win32_Process | Select-Object ProcessId,Name,ExecutablePath,CommandLine | Export-Csv ..\evidencias\CP4_processos.csv -NoTypeInformation
Get-Content $env:USERPROFILE\.wslconfig
docker run --rm --pull never --network none ubuntu:24.04 sh -c "nproc; grep -E 'MemTotal|SwapTotal' /proc/meminfo"
Copy-Item "$env:APPDATA\Docker\settings-store.json" ..\evidencias\settings-store_CP4_WSL2.json
```

Esperado [HIPÓTESE]: `docker-desktop` Running; `KernelVersion` do WSL;
`nproc` = 4, `MemTotal` ≈ 4 GiB, `SwapTotal` ≈ 1 GiB se o `.wslconfig` estiver
como W2. **Aceite:** valores anotados; nome do contexto anotado; chave do VMM
no `settings-store.json` identificada (diferença com CP5).

**CP5 — Troca para W-DVMM e mesma evidência (30 min)**

Settings > General > Virtual Machine Manager > **Docker VMM** > Apply &
restart; anotar se pediu reinício do Windows e quanto tempo levou. Settings >
Resources > Advanced: CPU 4, memória 4 GB, swap 1 GB. Repetir os comandos do
CP4 (com sufixo `CP5`), mais `docker image ls`.
Esperado [VERIFICADO na documentação]: imagens do WSL 2 **não** aparecem.
**Aceite:** diferença objetiva entre CP4 e CP5 em pelo menos três evidências
da seção 4.2; `nproc` = 4 e `MemTotal` ≈ 4 GiB.

**CP6 — Imagens iguais nos dois backends (20 min)**

```powershell
.\.venv\Scripts\python -B -m scripts.redis_imagens carregar --manifesto <pasta>\manifesto_imagens_redis.json
.\.venv\Scripts\python -B -m scripts.redis_imagens conferir --manifesto <pasta>\manifesto_imagens_redis.json
docker load -i <pasta>\dockervmm-benchmark_1.0.tar; docker image inspect --format "{{.Id}}" dockervmm-benchmark:1.0
```

Em cada backend. **Aceite:** `conferir` sai com código 0 nos dois; ID do
Sysbench igual nos dois.

**CP7 — Uma rodada Sysbench piloto em cada backend (25 min)**

```powershell
.\.venv\Scripts\python -B -m scripts.windows.orquestrador_win --backend W-WSL2 --categoria piloto --niveis 4 --repeticoes 1
```

Esperado [HIPÓTESE]: 4 workers liberados pela barreira; janela 11–70 completa;
`host.csv` e `eventos_host.csv` gerados; limpeza confirmada. Repetir com
`W-DVMM`. **Aceite:** `valida: true` e verificador independente OK nos dois.

**CP8 — Rodada Redis N=1 e parada com Ctrl+C (30 min)**

Rodar uma rodada Redis piloto N=1 em um backend; em seguida iniciar outra e dar
**um** Ctrl+C durante a medição. **Aceite:** primeira rodada válida; na segunda,
`sinal_recebido` registrado, nada sobra em `docker ps -a`, `docker volume ls` e
`docker network ls` com o rótulo da rodada.

**CP9 — Sessão sem ninguém no teclado (30 min)**

```powershell
.\.venv\Scripts\python -B -m scripts.windows.lancar_win --backend W-WSL2 --categoria piloto --niveis 1 4 --repeticoes 3
powercfg /requests
```

Não tocar no notebook durante ~25 min (tela pode apagar). **Aceite:**
`powercfg /requests` mostra a solicitação do processo [HIPÓTESE]; todas as
rodadas concluídas; `uptime` sem reinício; nenhum intervalo do coletor ≥ 2 s
fora do esperado.

**CP10 — Fotografia do ambiente e pré-voo (15 min)**

```powershell
.\.venv\Scripts\python -B -m scripts.windows.ambiente_win --modo oficial --resource-saver inativo
```

**Aceite:** relatório com plano de energia, AC, Defender, atualizações
pendentes/pausadas, indexação, `wsl -l -v`, `.wslconfig`, versão do Docker
Desktop, top-15 processos; cada item `ok` ou `indisponivel` com motivo, nunca
silencioso.

### 7.4 O fluxo poderá rodar sem alguém no teclado?

**Em princípio sim**, como no Linux (sessão lançada e deixada sozinha), se o
CP9 passar. O que pode impedir:

1. **Reinício ou atualização do Windows** durante a sessão (mitigação:
   atualizar antes e pausar).
2. **Suspensão** por tampa fechada, bateria crítica ou política que a API não
   cubra ([PENDENTE] sobre a tampa).
3. **Atualização ou diálogo do Docker Desktop** (atualização, aviso de
   compartilhamento de pasta no Docker VMM, troca automática de engine).
4. **Logoff/bloqueio da sessão do usuário**: o Docker Desktop roda na sessão do
   usuário [HIPÓTESE: bloquear a tela não para o Docker; CP9].
5. **Janela de console fechada por engano** (mata o processo sem limpeza).
6. **Prompts do UAC** (o fluxo não deve precisar de administrador).
7. **Troca de backend**: continua manual (seção 4.3); por isso cada sessão
   usa um backend só.

---

## 8. Riscos metodológicos e perguntas em aberto

### 8.1 Os 5 maiores riscos (em ordem)

1. **Recursos da VM não equivalentes.** No W-WSL2 os limites vêm do
   `.wslconfig` e a VM é compartilhada com o WSL; no W-DVMM vêm de Settings >
   Resources e a VM é exclusiva. Se 4 vCPU / 4 GiB / 1 GiB não forem
   conferidos de dentro da VM em toda sessão, a diferença medida pode ser de
   configuração, não de backend.
2. **Devolução de memória ao Windows mascarando a RAM do host.** O Docker VMM
   devolve memória ociosa e o WSL 2 recupera cache (`autoMemoryReclaim`,
   padrão `dropCache`). A "queda de RAM" e o efeito de rodada anterior
   (`n_anterior`) podem refletir a política de devolução, com dinâmicas
   diferentes entre os backends. A RAM disponível do Windows também é outro
   conceito que a do Linux.
3. **Kernel e pilha diferentes por backend.** WSL 2 usa o kernel da Microsoft;
   o Docker VMM, outro kernel. Qualquer diferença é "backend + kernel +
   hipervisor (Windows Hypervisor Platform × utilitário do WSL)", impossível
   de separar com este desenho.
4. **Ruído do Windows** (Defender, Update, indexação, telemetria,
   aplicativos da Microsoft Store) mais difícil de silenciar do que no Linux,
   sem desligar proteções. Por isso o gate recalibrado por backend e o
   baseline "sujo" (W6) são essenciais.
5. **Instrumentação nova não validada.** Coletor, conferência do backend e
   parada segura são código novo, numa plataforma com menos experiência
   acumulada no projeto; sem os checkpoints CP2–CP3 e CP7–CP9, um erro de medida pode
   passar despercebido. Soma-se o risco de CRLF quebrar as identidades de
   código.

### 8.2 Perguntas para a autora

Respostas registradas em [DECISOES_WINDOWS.md](DECISOES_WINDOWS.md) em
23/12/2026; as perguntas ficam aqui como registro de origem.

1. Qual versão do Docker Desktop será fixada (W1)? Manter a 4.99.0 [RELATADO],
   com Docker VMM ainda Beta, ou subir para ≥ 4.101.0?
2. Qual é a edição e a build do Windows (Home/Pro, 10/11)? Algumas chaves do
   `.wslconfig` são "Only available on Windows 11".
3. A instalação do Docker Desktop é por usuário ou para todos os usuários? (Muda
   quem liga o Windows Hypervisor Platform.)
4. Deixar a devolução de memória no padrão (W3-i) ou desligar no WSL (W3-ii)?
5. Aceitar uma dependência nova (psutil fixado por hash) ou exigir ctypes puro
   (W9)?
6. Exclusão do Defender na pasta de dados: nunca, ou só ela (W12)?
7. Qual backend será a referência da diferença relativa: W-WSL2 (padrão do
   Docker Desktop no Windows) ou W-DVMM?
8. As imagens do Windows devem ter os **mesmos IDs** das campanhas Linux
   (carregar os mesmos tar) ou basta serem iguais entre os dois backends do
   Windows?
9. Quanto tempo de máquina existe para os pilotos de capacidade e para as 8
   sessões (Sysbench + Redis), considerando reboots e K=8 por backend?
10. A distribuição `Ubuntu` pode ser mantida parada durante toda a campanha?

### 8.3 Itens [PENDENTE]

- Nome da chave do VMM no `settings-store.json` e se editá-lo com o Docker
  Desktop parado é suportado.
- Nome do processo do Docker VMM no Windows; texto do `KernelVersion` em cada
  backend; nome do contexto Docker no Windows.
- Se a troca de VMM às vezes exige reinício do Windows (além do caso do
  Windows Hypervisor Platform).
- Comportamento do Resource Saver com Docker VMM no Windows.
- Se `SetThreadExecutionState` cobre o fechamento da tampa (a página não diz).
- Definição oficial de `\Memory\Pages Input/sec` e `Pages Output/sec`; se o
  `typeperf` aceita nomes em inglês num Windows em português.
- Páginas oficiais de `powercfg`, `Get-MpComputerStatus`/`Get-MpPreference`,
  pausa do Windows Update, `Win32_PageFileUsage` e do serviço de indexação
  (não acessíveis nesta etapa).
- Resolução efetiva do relógio monotônico no notebook.

## 9. Ambiente informado e calendário [PROPOSTA]

### 9.1 Ambiente [VERIFICADO pela usuária]

Windows 11 Home Single Language, build 26300 (se é build Insider:
[PENDENTE]); Docker Desktop 4.99.0 instalado só para o usuário (HKCU), motor
29.9.3; WSL com `Ubuntu` parada e `docker-desktop` em WSL 2. Detalhes e
decisões em [DECISOES_WINDOWS.md](DECISOES_WINDOWS.md); conferência por
leitura no CP0.

Consequências para o desenho:

- **Windows Home e instalação por usuário:** o Docker VMM é suportado nos dois
  casos ("it's available on Windows Home and in per-user installations"), mas
  numa instalação por usuário "an administrator needs to enable Windows
  Hypervisor Platform if it isn't on already" e depois reiniciar o Windows
  [VERIFICADO: https://docs.docker.com/desktop/features/vmm/]. O CP0 (bloco
  10) lê o estado desse recurso.
- **Build 26300:** se for uma build do programa Insider, o sistema pode receber
  builds novas com mais frequência do que o canal comum [HIPÓTESE]. Isso
  reforça W12 (atualizações pausadas durante a campanha) e exige registrar a
  build no início e no fim de cada sessão (W11).
- **Atualização do Docker Desktop (W1):** a versão instalada (4.99.0) tem o
  Docker VMM em Beta; depois da atualização, o motor também muda e precisa ser
  registrado de novo.

### 9.2 Calendário por noite

Restrições da autora: coleta só de 00h a 08h (~8 h); presença só às ~23h50
(reboot, login, lançamento) e para trocar o backend; uso normal do notebook
durante o dia.

**Duração de referência** (medida no Linux; no Windows é [HIPÓTESE] até os
pilotos): sessão Sysbench de 2h12 a 2h15 e sessão Redis de 2h28 a 2h34
(`resultados/sysbench/RELATORIO_SYSBENCH.md` e
`resultados/redis/RELATORIO_REDIS.md`, tabelas de sessões), mais ~15 min de
checklist, espera de 300 s, pré-voo e baseline de sessão para cada uma.

**Uma noite = um backend = as duas sessões (Sysbench e Redis):**

| Horário | O que acontece | Presença |
|---|---|---|
| ~23h50 | Conferir o backend (trocado durante o dia, se for noite de troca); reboot; login; esperar o Docker Desktop; lançar o script da noite. | Sim |
| ~00h00–00h15 | Checklist automático, espera de 300 s, pré-voo oficial, baseline de sessão de 60 s e gate. | Não |
| ~00h15–02h45 | 1ª sessão da noite. | Não |
| ~02h45–03h00 | Transição: ver 9.3 (reboot sem presença é [PENDENTE]). Espera de 300 s, pré-voo e gate de novo. | Não |
| ~03h00–05h35 | 2ª sessão da noite. | Não |
| ~05h35–08h00 | Folga (~2h25) para um Windows mais lento ou uma continuação curta. | Não |

Regras propostas:

- O lançador **não inicia** a 2ª sessão se o término previsto (início + maior
  duração observada nos pilotos + 15 min) passar de **07h30**; a sessão vira
  continuação numa noite de reserva (semente S+10+k, W10).
- Nenhuma sessão é interrompida às 08h00 por horário; se a autora precisar do
  notebook, uma parada com um único Ctrl+C (W14) gera uma sessão interrompida,
  tratada como no Linux (continuação).

**Ordem das noites e dos benchmarks** (depende de W8, EM ABERTO):

| Noite | Backend (sequência sorteada; exemplo ABBA, A = W-DVMM) | Ordem na noite |
|---|---|---|
| 1 | A (W-DVMM) | Sysbench → Redis |
| 2 | B (W-WSL2) | Sysbench → Redis |
| 3 | B (W-WSL2) | Redis → Sysbench |
| 4 | A (W-DVMM) | Redis → Sysbench |
| 5–6 | Reserva (continuações e blocos extras) | — |

Assim cada backend tem uma noite com cada ordem, e o efeito "1ª × 2ª sessão da
noite" fica equilibrado entre backends. Diferença em relação ao Linux: a
sequência ABBA/BAAB passa a ser **uma só para os dois benchmarks** (as noites),
em vez de um sorteio por benchmark. Trocas de backend: só antes das noites 2 e
4 (feitas pela autora durante o dia ou às 23h50, sempre seguidas do reboot).

**Preparação antes das noites oficiais:**

| Etapa | Quando | Presença |
|---|---|---|
| CP0 (leitura do ambiente) | Dia, ~30 min | Sim |
| Etapa B + CP1–CP8 | Dias, 15–30 min cada | Sim |
| CP9 (sem teclado) como "noite de ensaio" | 1 noite | Só às 23h50 |
| Pilotos de capacidade (W7) | 2 noites (uma por backend, Sysbench e Redis) | Só às 23h50 |
| Escolha dos níveis, protocolo Windows escrito, congelado e etiquetado | Dia | Sim |
| K = 8 por backend (W5) | Bloco diurno (9.4) | Sim |
| Aprovação das calibrações pela autora | Dia | Sim |
| Noites oficiais 1–4 (+ reserva) | 4 a 6 noites | Só às 23h50 |

### 9.3 Login automático depois do reboot — [PENDENTE]

Necessário para: reboot entre as duas sessões da noite (W13) e K=8 sem
presença. O Docker Desktop roda na sessão do usuário, então, sem login, não há
motor [HIPÓTESE].

O que a documentação diz [VERIFICADO]:

- O login automático do Windows (`AutoAdminLogon`) grava a senha no registro;
  na configuração manual "the password is stored in the registry in plain
  text", e a Microsoft o descreve como "a security risk", recomendado só para
  computador fisicamente seguro
  (https://learn.microsoft.com/troubleshoot/windows-server/user-profiles-and-logon/turn-on-automatic-logon).
- A ferramenta Sysinternals **Autologon** guarda a senha cifrada como "LSA
  secret", mas "a user with administrative rights can easily retrieve and
  decrypt it"; desativa-se com **Disable** ou segurando Shift no boot
  (https://learn.microsoft.com/sysinternals/downloads/autologon).

O que falta saber [PENDENTE]:

- Se funciona nesta conta (conta Microsoft × local, PIN/Windows Hello, opção
  "permitir só Windows Hello"), no Windows 11 Home build 26300.
- Se a autora aceita o risco (senha recuperável por administrador; acesso
  físico ao notebook sem senha durante a campanha).
- Como agendar o reboot entre as sessões sem deixar a máquina num estado
  inesperado (tarefa agendada + lançamento automático no login).

Alternativa sem login automático [PROPOSTA]: **um reboot por noite**, antes da
1ª sessão; entre as sessões, sem reboot, repetir checklist, espera de 300 s,
pré-voo e gate de baseline. Isso **diverge de W13** (aprovada) para a 2ª
sessão de cada noite; se for adotada, a autora registra a divergência como
decisão antes do congelamento, e a análise passa a ter "posição na noite" como
fator de checagem (sessão 1ª × 2ª), já equilibrado pela ordem da tabela de 9.2.
Para o K=8, sem login automático a autora fica presente no bloco diurno.

### 9.4 Bloco diurno dos baselines K = 8

W5 e W13 exigem reboot limpo antes de **cada** baseline. Estimativa por
baseline [HIPÓTESE]: reboot e login ~5 min, Docker Desktop pronto ~2 min,
espera de 300 s, pré-voo ~1 min, baseline de 60 s → **~14 min**. Para 8
baselines: **~1h50 por backend**, com a autora presente para os 8 logins (a
menos que o login automático de 9.3 seja aceito).

Proposta: um bloco diurno por backend (por exemplo, duas manhãs, ou uma manhã
e uma tarde do mesmo dia com a troca de backend no meio, seguida de reboot),
com o notebook **sem uso** durante o bloco. O K=8 só começa depois do código
congelado e antes da 1ª noite oficial; o baseline "sujo" de W6 é gravado no
mesmo bloco, ao final, e não entra na calibração.

---


## Apêndice A — Fontes consultadas (15/12/2026)

| URL publicada | Lida no arquivo-fonte oficial |
|---|---|
| https://docs.docker.com/desktop/features/vmm/ | `docker/docs`: `content/manuals/desktop/features/vmm/_index.md` |
| https://docs.docker.com/desktop/settings-and-maintenance/settings/ | `docker/docs`: `content/manuals/desktop/settings-and-maintenance/settings.md` |
| https://docs.docker.com/desktop/features/wsl/ | `docker/docs`: `content/manuals/desktop/features/wsl/_index.md` |
| https://docs.docker.com/desktop/use-desktop/resource-saver/ | `docker/docs`: `content/manuals/desktop/use-desktop/resource-saver.md` |
| https://docs.docker.com/desktop/features/desktop-cli/ | `docker/docs`: `content/manuals/desktop/features/desktop-cli.md` |
| https://docs.docker.com/desktop/release-notes/ | `docker/docs`: `content/manuals/desktop/release-notes.md` |
| https://learn.microsoft.com/windows/wsl/wsl-config | `MicrosoftDocs/WSL`: `WSL/wsl-config.md` |
| https://learn.microsoft.com/windows/wsl/basic-commands | `MicrosoftDocs/WSL`: `WSL/basic-commands.md` |
| https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes | `MicrosoftDocs/sdk-api`: `sdk-api-src/content/processthreadsapi/nf-processthreadsapi-getsystemtimes.md` |
| https://learn.microsoft.com/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex | `MicrosoftDocs/sdk-api`: `…/sysinfoapi/ns-sysinfoapi-memorystatusex.md` |
| https://learn.microsoft.com/windows/win32/api/psapi/ns-psapi-performance_information | `MicrosoftDocs/sdk-api`: `…/psapi/ns-psapi-performance_information.md` |
| https://learn.microsoft.com/windows/win32/api/pdh/nf-pdh-pdhaddenglishcounterw | `MicrosoftDocs/sdk-api`: `…/pdh/nf-pdh-pdhaddenglishcounterw.md` |
| https://learn.microsoft.com/windows/win32/api/winternl/nf-winternl-ntquerysysteminformation | `MicrosoftDocs/sdk-api`: `…/winternl/nf-winternl-ntquerysysteminformation.md` |
| https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-processor_relationship | `MicrosoftDocs/sdk-api`: `…/winnt/ns-winnt-processor_relationship.md` |
| https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate | `MicrosoftDocs/sdk-api`: `…/winbase/nf-winbase-setthreadexecutionstate.md` |
| https://learn.microsoft.com/windows-server/administration/windows-commands/typeperf | `MicrosoftDocs/windowsserverdocs`: `WindowsServerDocs/administration/windows-commands/typeperf.md` |
| https://learn.microsoft.com/powershell/module/microsoft.powershell.diagnostics/get-counter | `MicrosoftDocs/PowerShell-Docs`: `reference/7.5/Microsoft.PowerShell.Diagnostics/Get-Counter.md` |
| https://learn.microsoft.com/troubleshoot/windows-client/performance/how-to-determine-the-appropriate-page-file-size-for-64-bit-versions-of-windows | `MicrosoftDocs/SupportArticles-docs`: `support/windows-client/performance/…` |
| https://docs.python.org/3/library/select.html, `subprocess.html`, `time.html`, `os.html`, `signal.html` | `python/cpython`: `Doc/library/*.rst` (ramo `main`) |
| https://psutil.readthedocs.io/en/latest/ | `psutil-7.2.2.tar.gz` do PyPI: `docs/index.rst`, `psutil/_pswindows.py`, `psutil/arch/windows/cpu.c`, `mem.c` |
| https://pypi.org/project/psutil/7.2.2/ | PyPI (lido diretamente) e `pip download --platform win_amd64` |
| https://learn.microsoft.com/troubleshoot/windows-server/user-profiles-and-logon/turn-on-automatic-logon (lida em 23/12/2026) | `MicrosoftDocs/SupportArticles-docs`: `support/windows-server/user-profiles-and-logon/turn-on-automatic-logon.md` |
| https://learn.microsoft.com/sysinternals/downloads/autologon (lida em 23/12/2026) | `MicrosoftDocs/sysinternals`: `sysinternals/downloads/autologon.md` |
