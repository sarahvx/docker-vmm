# Decisões do protocolo Windows

Registro das decisões do estudo no Windows (W-DVMM × W-WSL2). As decisões do
protocolo Windows são tomadas **somente pela autora**. Os dados e o código das
campanhas Linux (L-DVMM × L-QEMU) continuam creditados ao trabalho original
feito em grupo; nada aqui altera aqueles documentos.

As propostas estão descritas em
[DESENHO_PORTABILIDADE_WINDOWS.md](DESENHO_PORTABILIDADE_WINDOWS.md), seção 6.
Registro feito em 23/12/2026, **antes** de qualquer código da Etapa B, piloto,
calibração ou dado oficial. Este arquivo ainda **não** é o protocolo congelado:
o protocolo Windows será escrito, congelado e etiquetado (tag) antes dos dados
oficiais, e qualquer mudança depois disso entrará como emenda declarada.

## Estados

| Estado | Significado |
|---|---|
| **APROVADA** | Proposta do desenho aprovada pela autora. |
| **AGUARDA CONFIRMAÇÃO** | Direção escolhida pela autora; falta confirmar um detalhe antes de valer (nenhuma decisão está neste estado desde 29/12/2026). |
| **[PENDENTE]** | Depende de uma informação ainda não conferida. |
| **EM ABERTO** | Continua como [PROPOSTA] do desenho; não foi decidida. |

## 1. Ambiente informado pela autora

[VERIFICADO pela usuária] em 23/12/2026; será reconferido, só por leitura, no
checkpoint CP0 ([CHECKPOINT_CP0_AMBIENTE.md](CHECKPOINT_CP0_AMBIENTE.md)).

| Item | Valor |
|---|---|
| Sistema | Windows 11 Home Single Language, build 26300 |
| Canal Insider | [PENDENTE] Não se sabe se a build 26300 é de um canal Insider. |
| Docker Desktop | 4.99.0, instalado só para o usuário (registro em HKCU); atualizado em 29/12/2026 para a estável mais recente ≥ 4.101.0 (W1), versão a registrar no CP1 |
| Docker Engine (motor) | 29.9.3 (antes da atualização de 29/12/2026) |
| WSL | Distribuição `Ubuntu` parada; `docker-desktop` em WSL 2 |
| Tempo de máquina | Janela noturna de 00h a 08h (~8 h) por noite |
| Presença da autora | Só às ~23h50 (reboot, login, lançamento) e para trocar o backend; usa o notebook durante o dia, entre as sessões |

## 2. Decisões

| ID | Decisão | Estado | Observação |
|---|---|---|---|
| W1 | Atualizar o Docker Desktop para a versão estável mais recente que seja ≥ 4.101.0 (Docker VMM "generally available"), fixar essa versão para toda a campanha e desligar a atualização automática ("Automatically check for updates" e "Always download updates"). | **APROVADA** (confirmada pela autora em 29/12/2026) | Atualização feita em 29/12/2026. [PENDENTE] Versão exata e motor novo: registrar no CP1 (passo P1); o registro 4.99.0 / motor 29.9.3 vale só para antes da atualização. |
| W2 | VM com 4 vCPU, 4 GiB e 1 GiB de swap nos dois backends: Settings > Resources (W-DVMM) e `.wslconfig` com `[wsl2] processors=4, memory=4GB, swap=1GB` (W-WSL2), conferidos de dentro da VM em toda sessão. | **APROVADA** | Guardar uma cópia do `.wslconfig` original antes de mudar. |
| W3 | Devolução de memória ao Windows: opção (i) — manter o padrão dos dois backends (Docker VMM devolve memória ociosa; WSL 2 com `autoMemoryReclaim` no padrão) e tratá-lo como parte do backend, registrando a configuração. | **APROVADA** | A análise de RAM leva a ressalva do desenho (seção 3.4 e risco 2). |
| W4 | No gate, a métrica de swap passa a ser a variação do uso do arquivo de paginação (KiB); `Pages Input/Output` só entram se a definição oficial for confirmada. As colunas `pswp*` não são preenchidas com zero. | **APROVADA** | |
| W5 | Gate por backend Windows: K = 8 baselines de 60 s, regra v1 (máx × 1,25 + folga; mín × 0,90; 0 reprovações no leave-one-out), reboot limpo antes de cada baseline, mesma identidade de código; arquivos em `config/windows/limiares_W-DVMM.json` e `config/windows/limiares_W-WSL2.json`. | **APROVADA** | A aprovação de cada calibração é da autora. |
| W6 | Validação retrospectiva do gate com um baseline "sujo" gravado de propósito (ex.: navegador aberto), que o gate deve reprovar. | **APROVADA** | |
| W7 | Níveis de N do Sysbench e do Redis, escolhidos a partir de pilotos de capacidade no Windows. | **APROVADA**: Redis N = 1, 4, 16, 32 pares (seção 10.4); Sysbench N = 1, 4, 16, 64 (seção 12.1) | Ponto de partida a testar: Sysbench 1, 4, 16, 64; Redis 1, 4, 16, 32. |
| W8 | Sessões e ordem (ABBA/BAAB, 15 blocos, 30 rodadas válidas por backend × N). | EM ABERTO | O calendário noturno do desenho (seção 9) propõe uma única sequência de noites para os dois benchmarks; isso faz parte desta decisão. |
| W9 | Coletor com psutil 7.2.2 fixado por hash (wheel `psutil-7.2.2-cp37-abi3-win_amd64.whl`, SHA-256 `eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988`), lendo tempos brutos; conferência cruzada com ctypes (`GetSystemTimes`, `GetPerformanceInfo`) nos checkpoints. | **APROVADA** | |
| W10 | Novas sementes mestras, uma por benchmark, escolhidas e comitadas antes do sorteio; sessão k: S+k; continuações: S+10+k; blocos extras: S+20+k. | **APROVADA** (método) | [PENDENTE] Os valores das sementes ainda não foram escolhidos; os do desenho eram só ilustrativos. |
| W11 | Critérios de validade iguais aos do Linux, mais: backend conferido no início e no fim da sessão; mesma versão do Docker Desktop no início e no fim; `Ubuntu` parada; nenhum reinício do Windows durante a sessão. | **APROVADA** | |
| W12 | Defender, Windows Update e indexação: nada é desligado; **sem exclusão do Defender** (nem na pasta de dados); atualizações pausadas pela interface durante a campanha; varredura completa antes; dados fora de pastas indexadas. | **APROVADA** | |
| W13 | Reboot do Windows antes de cada sessão oficial e de cada K=8, seguido de checklist, espera de 300 s e pré-voo oficial. | **APROVADA** | Com a autora presente só às 23h50, a 2ª sessão da noite não tem reboot sem login automático: ver desenho, seção 9.3 ([PENDENTE]). |
| W14 | Parada segura com um único Ctrl+C (ou `CTRL_BREAK_EVENT` do lançador), nunca fechando a janela; teste real no checkpoint CP8. | **APROVADA** | |
| W15 | Imagens: usar os **mesmos tar das campanhas Linux** (`docker load`), com os IDs conferidos por manifesto nos dois backends; não reconstruir. | **APROVADA** | Disponibilidade dos tar: ver seção 3. |
| W16 | Python **3.14.10** no Windows, com `PYTHONUTF8=1`. | **APROVADA** (29/12/2026) | Ver seção 4. |
| W17 | Mesmo plano de análise do Linux (média, DP, mediana, IC 95% bootstrap com semente fixa, diferença com IC, Welch secundário, Holm por métrica, sessão como bloco); diferença = W-DVMM − W-WSL2, relativa a W-WSL2; RAM e swap do host só descritivas; nenhuma tabela ou figura Windows × Linux. | **APROVADA** | |
| W18 | Registrar o `KernelVersion` de cada backend e discutir a diferença de kernel como ameaça à validade. | EM ABERTO | |
| W19 | Notebook **na tomada**, **plano de energia fixo e registrado** (o mesmo na calibração, nos pilotos e nas sessões) e **tampa aberta** durante toda coleta. | **APROVADA** | Registro no CP0 e em todo pré-voo. Decisão nova, sem número anterior no desenho. |

## 3. W15 — onde estão os tar das campanhas Linux

Conferido no repositório (sem acesso aos pacotes de dados, que ficam fora do
Git):

| Imagem | ID usado no Linux | Tar | Estado |
|---|---|---|---|
| `redis:8.2.11-bookworm` | `sha256:bb302517211721bf85ae3152b663c848a7cb36e79b02d69239ce20b5ddce95be` | `imagens_redis.tar` + `manifesto_imagens_redis.json`, dentro de `campanha_redis_imagens.tar.gz` do pacote `arquivo_campanha_redis_20261208/` (`REPRODUCAO.md`, seções 4 e 11) | Registrado. [PENDENTE] Confirmar que o pacote está acessível no Windows e que o `SHA256SUMS` dele confere. |
| `docker-vmm-memtier:2.5.1` | `sha256:9478d004829e33c682272b82c8380b6098447b842de7f05dfaf7cbc728ade865` | No mesmo tar do Redis | Idem. |
| `dockervmm-benchmark:1.0` (Sysbench) | `sha256:398307c0d1278fa1f03cc20413190a10cc5039f6d9a50f0ab0883b8255b285f5` | **Nenhum tar registrado.** O pacote do Sysbench guarda só os manifestos da imagem (IDs e camadas). | **[PENDENTE]** Possível origem: a imagem ainda presente no Docker Desktop do Linux (mesmo notebook, dual boot); se o ID bater, fazer `docker save` lá e registrar o SHA-256 do tar. Se a imagem não existir mais, a autora decide entre reconstruir (outro ID) e registrar como desvio. |

## 4. W16 — versão do Python

- No Linux, os relatórios registram **Python 3.14.4** (`REPRODUCAO.md`, seção 2;
  também nas calibrações em `config/limiares_*.json`).
- No Windows a autora aceitou **Python 3.14.10** (29/12/2026): mesma série
  3.14 do Linux, versão de correção diferente. As versões não precisam ser
  iguais, porque não há comparação Windows × Linux; a mesma série reduz
  diferenças de comportamento do código reaproveitado.
- O ambiente `.venv` é criado com `py -3.14` e confere `Python 3.14.10` no CP1
  (passo P4); `PYTHONUTF8=1` em todas as execuções.
- A wheel do psutil fixada em W9 é `cp37-abi3`, que vale para o 3.14.

## 5. Atualização de 29/12/2026

- W1 confirmada pela autora; atualização do Docker Desktop feita no mesmo dia.
- W16 decidida: Python 3.14.10.
- A autora decidiu rodar **pilotos de capacidade** do Sysbench em 30/12/2026,
  antes do resto da Etapa B. Pilotos não são oficiais e não exigem protocolo
  congelado nem gate. Ordem e kit: [ETAPA_B_PILOTOS.md](ETAPA_B_PILOTOS.md).
- [RELATADO pela autora] `HypervisorPlatform` foi ligado por ela no início do
  CP1, em 29/12/2026, seguido de reinício (pelas transcrições: `Disabled` às
  11:46:48, ligado após 11:47:45, reinício às 11:50:59). O CP0 foi feito com
  ele desligado. A partir do CP1 fica ligado nos dois backends e não será
  desligado.

## 6. Espera do Windows no piloto de 30/12/2026 — propostas para W11 e W19

[RELATADO pela autora] No piloto Sysbench W-WSL2 de 30/12/2026 o Windows
entrou em espera moderna durante as rodadas N=16 e N=64 (log System,
Kernel-Power **506** às 11:43:23 e **507** às 12:05:24, hora local), e a rodada
N=16 saiu `valida=true`. O kit não olhava energia nem eventos de espera. Esse
piloto não serve para W7 nas rodadas atingidas.

| ID | Proposta | Estado |
|---|---|---|
| W19 (complemento) | Na tomada, **"Desligar a tela" = Nunca** (`SUB_VIDEO VIDEOIDLE` = 0) e **"Suspender" = Nunca** (`SUB_SLEEP STANDBYIDLE` = 0) no esquema ativo, durante toda coleta (pilotos, K=8, sessões). Os kits **só conferem** com `powercfg /query` e a bateria com psutil e **recusam começar** se algum valor na tomada ≠ 0 ou se o notebook estiver na bateria (ou com estado da tomada desconhecido); nada é alterado pelo programa. A mudança das opções é feita pela autora, nas Configurações do Windows, e registrada. | **[PROPOSTA]** |
| W11 (complemento) | Critério de validade adicional: ao fim de cada rodada, consultar no log System os eventos Kernel-Power **42** (entrada em suspensão), **107** (retorno), **506** (entrada na espera moderna) e **507** (saída), desde 24 h antes do início da rodada; a rodada **não é válida** se algum intervalo de espera tocar qualquer parte dela, inclusive um que começou antes dela; se a consulta falhar, a rodada fica **não validada**. Os eventos ficam no JSON da rodada (`espera_windows.json`, `resultado_rodada.json`) e no `sessao_piloto.json`. Espera é falha de **ambiente**: não conta como capacidade (no Redis, o N fica "não avaliado"). | **[PROPOSTA]** |

Observações:

- `SetThreadExecutionState(ES_SYSTEM_REQUIRED)`, usado pelos kits, não impede
  que a tela desligue por inatividade; em máquinas com espera moderna, o
  desligamento da tela pode levar à espera [HIPÓTESE coerente com os eventos de
  30/12]. Por isso a proposta exige tela em Nunca, não só suspensão.
- A leitura do log System por usuário comum e o formato da saída de
  `powercfg /query` traduzida (os dois últimos valores `0x…` = tomada e
  bateria) são [HIPÓTESE] a confirmar na primeira execução; se falharem, o kit
  recusa começar ou deixa a rodada não validada.
- Implementado nos kits Sysbench e Redis (`scripts/windows/energia_win.py`),
  aguardando a decisão da autora sobre estas propostas.

## 7. Interferência externa no host e Manutenção Automática — propostas

[RELATADO pela autora] Piloto Sysbench W-DVMM de 30/12/2026, N=16: 9.375 eps
com o host em 6,1 CPUs lógicas equivalentes (W-WSL2: 4,1) e atividade do
Instalador de Módulos do Windows; três repetições deram 10.508, 10.612 e
10.501 eps. A rodada saiu `valida=true`. Registro completo:
[PILOTOS_SYSBENCH_RESULTADOS.md](PILOTOS_SYSBENCH_RESULTADOS.md).

### 7.1 Critério objetivo de interferência externa — [PROPOSTA]

Princípios:

1. **Só uso do host, nunca a vazão.** O critério não olha eps, GET/s, latência
   nem a diferença entre repetições. Uma rodada não é descartada por ter
   vazão baixa, e não é mantida por ter vazão "normal".
2. **Fixado antes dos dados oficiais.** Os limiares são escritos neste arquivo
   e aprovados pela autora depois dos pilotos e da calibração K=8 e **antes**
   da primeira sessão oficial; não mudam depois de ver dados oficiais.
3. **Igual nos dois backends.** O mesmo critério, os mesmos limiares e a mesma
   lista de processos, em W-DVMM e em W-WSL2.

Medidas (já gravadas pelos kits a partir deste commit, duas leituras por
rodada, no início e no fim da janela de carga, em `cpu_processos.json`):

- **CPU do backend:** soma, em CPUs lógicas, dos processos da VM do backend em
  uso [HIPÓTESE sobre os nomes, a confirmar no Windows com o próprio
  `cpu_processos.json`: `vmmem`/`vmmemWSL` no W-WSL2; o processo da VM do
  Docker VMM no W-DVMM] e dos processos do kit e do Docker Desktop
  (`python.exe` do kit, `docker.exe`, `com.docker.*`, `Docker Desktop.exe`).
  A lista fechada de nomes é parte da decisão.
- **CPU externa:** soma, em CPUs lógicas, de todos os outros processos na
  janela.
- **Processos de manutenção conhecidos:** `TiWorker.exe` e
  `TrustedInstaller.exe` (Instalador de Módulos do Windows), `MoUsoCoreWorker.exe`
  e `usocoreworker.exe` (Windows Update), `MsMpEng.exe` e `MpCmdRun.exe`
  (Defender), `SearchIndexer.exe`, `CompatTelRunner.exe`, `defrag.exe`.

Regra (limiares em aberto, a fixar pela autora com base nos pilotos e na
calibração K=8, nunca na vazão):

- a rodada tem **interferência externa** se, na janela de carga,
  (a) a CPU externa média for maior que **X** CPU lógica, **ou**
  (b) qualquer processo de manutenção conhecido usar mais que **Y** CPU
  lógica, **ou**
  (c) a leitura de processos falhar (rodada **não validada**, como na consulta
  de espera do Windows).
- sugestão de partida para a discussão [PROPOSTA, não decidida]: X = 0,5 e
  Y = 0,1 CPU lógica; ou X = maior CPU externa vista na calibração K=8 + 0,25.
- rodada com interferência = **inválida por ambiente**, com o mesmo destino das
  outras falhas de ambiente (não conta como capacidade; repetida no fim do
  bloco, conforme a regra de repetição que a autora decidir).
- [RELATADO] A diferença entre 6,1 e 4,1 CPUs lógicas não separa, sozinha,
  interferência externa e custo próprio do backend (o W-DVMM pode gastar mais
  CPU no host para a mesma carga). Por isso o critério usa CPU **por
  processo**, e não o total do host.

Ainda não aplicado pelos kits: hoje eles só gravam as leituras; a decisão de
invalidar entra quando a autora fixar X, Y e a lista de nomes.

### 7.2 Manutenção Automática do Windows na janela 00h–08h — decidido na seção 13.1

O que diz a documentação oficial (Microsoft Learn, *Automatic maintenance
(Task Scheduler)*,
<https://learn.microsoft.com/windows/win32/taskschd/task-maintenence>):

- as tarefas de manutenção são oportunistas e rodam "quando a máquina está
  ociosa e na tomada"; se o usuário está usando o computador, o sistema adia a
  manutenção, e suspende a que estiver rodando quando o usuário volta;
- tarefas marcadas como críticas não são suspensas;
- tarefa que perdeu o prazo (*deadline*) roda na janela de manutenção e o
  agendador **estende a janela além de 1 hora** até concluí-la;
- existe ainda o horário diário de manutenção (*maintenance hour*), em que a
  máquina pode até sair da espera para manutenção; ele é configurado em
  Painel de Controle > Sistema e Segurança > Segurança e Manutenção >
  Manutenção Automática.

Consequência para a coleta [HIPÓTESE]: uma sessão longa sem uso de teclado e
mouse, na tomada, é justamente o caso "ociosa e na tomada"; nas pausas de
baseline e recuperação a manutenção pode começar e continuar durante a rodada
seguinte (ela é suspensa pela volta do usuário, não pela carga). A atividade
do Instalador de Módulos (`TiWorker.exe`) vista em 30/12 é compatível com isso
ou com o Windows Update. O horário padrão da manutenção diária no Windows 11
desta máquina não foi conferido [PENDENTE: ler na tela da Manutenção
Automática e registrar no pré-voo].

Proposta (a autora decide; o kit só lê, não altera nada):

1. **Antes de cada sessão** (não na janela 00h–08h): instalar as atualizações
   pendentes, reiniciar se pedido, e rodar "Iniciar manutenção" na tela da
   Manutenção Automática até ela terminar; registrar o horário de término.
2. **Horário diário fora da coleta:** mudar "Executar tarefas de manutenção
   diariamente às" para um horário fora de 00h–08h e desmarcar "Permitir que a
   manutenção agendada desperte o computador", igual nos dois backends e
   registrado no CP de ambiente. Não desligar a Manutenção Automática por
   registro ou política (mudança grande no sistema; fora do escopo do estudo).
3. **Windows Update:** "Pausar atualizações" durante o período das sessões,
   com a data registrada.
4. **Detecção, não só prevenção:** como a manutenção pode rodar mesmo assim
   (tarefas críticas, prazos perdidos), vale o critério 7.1: processo de
   manutenção acima de Y na janela = rodada inválida por ambiente.
5. **Registro por sessão** (a fazer nos kits, só leitura) [PROPOSTA]: o log
   `Microsoft-Windows-TaskScheduler/Maintenance` e eventos de instalação do
   Windows Update na janela da sessão, gravados como os eventos de espera
   (seção 6).

## 8. Medição de CPU do host: ressalva, causa provável e propostas

### 8.1 Ressalva sobre a correção do coletor 967905c

A correção do coletor do commit 967905c (delta negativo por CPU cortado em
zero; amostra inválida só se o conjunto das CPUs não avança) vale **só para
pilotos de capacidade**, **não para a campanha** (calibração K=8 e sessões
oficiais).

[RELATADO pela autora] Nos dados reais dos pilotos de 30/12/2026, o tempo
ocioso por CPU lógica recuou de **0,016 a 3,375 s** entre leituras de 1 s (não
milissegundos, como supunha o teste do commit 967905c); em N=1, **35 de 72** e
**27 de 72** amostras tiveram recuo. Zerar o delta tira o recuo do denominador
(user + system + idle) e pode **inflar** o uso de CPU; se o contador volta na
leitura seguinte, o salto para cima pode também **reduzir** o uso. Os valores
de CPU do host dos pilotos (6,1 e 4,1 CPUs lógicas) são **provisórios**.

Além disso, o psutil calcula `system = KernelTime - IdleTime` (o tempo de kernel
do Windows inclui o ocioso; `psutil/arch/windows/cpu.c`), então um recuo só do
Idle também infla `system`.

### 8.2 Causa provável [HIPÓTESE, com fontes]

Com o WSL 2 e o Docker VMM, o Windows roda como **partição raiz** do Hyper-V
(`HypervisorPlatform` ligado desde o CP1; seção 5). Na partição raiz, as CPUs
lógicas que o Windows enxerga são processadores virtuais da raiz, agendados
pelo hipervisor, e o Windows não controla os temporizadores do hardware:

- T. Voellm (Microsoft), *Hyper-V: Clocks lie… which performance counters can
  you trust?*: os contadores de porcentagem fora dos conjuntos "Hyper-V
  Hypervisor" têm distorção de relógio na partição raiz —
  <https://learn.microsoft.com/en-us/archive/blogs/tvoellm/hyper-v-clocks-lie-which-performance-counters-can-you-trust>;
- C. Huffman (Microsoft), *Use the Hyper-V counters for CPU measurement* e *Do
  not use Task Manager in Hyper-V for processor measurements*: com convidados
  a 100 %, a raiz mostrava ~1 % por CPU; medir com `Hyper-V Hypervisor Logical
  Processor(*)\% Total Run Time` —
  <https://learn.microsoft.com/en-us/archive/blogs/clint_huffman/use-the-hyper-v-counters-for-cpu-measurement>;
- T. Voellm, *Hyper-V performance counters, part three* (conjunto Hyper-V
  Hypervisor Logical Processor) —
  <https://learn.microsoft.com/en-us/archive/blogs/tvoellm/hyper-v-performance-counters-part-three-of-many-hyper-v-hypervisor-logical-processors-counter-set>;
- o psutil documenta que os tempos de CPU podem diminuir no Windows e corta os
  deltas negativos em zero (`psutil/__init__.py`, `_cpu_times_deltas`).

São textos de blog arquivado da Microsoft, de versões antigas do Hyper-V; que
valham para o Windows 11 desta máquina é [HIPÓTESE] a conferir no **CP2b**
([CHECKPOINT_CP2b_DIAGNOSTICO_CPU.md](CHECKPOINT_CP2b_DIAGNOSTICO_CPU.md)),
que compara NtQuerySystemInformation, GetSystemTimes, psutil e PDH (incluindo
os contadores do hipervisor) no mesmo instante. Consequência possível: a CPU
que a VM usa pode não aparecer (ou aparecer distorcida) nos contadores comuns
do Windows.

### 8.3 Método de ocupação — APROVADO, com hipervisor em paralelo (seção 11)

**Proposto:** ocupação (CPUs lógicas) = Δ(user + system) / Δt monotônico,
somado sobre as CPUs (em %: dividir por Δt × CPUs lógicas). O denominador é o
relógio, não `user + system + idle`, e não há corte em zero.
**Atual (967905c, só pilotos):** Σ(user + system) / Σ(user + system + idle) ×
CPUs, com deltas negativos cortados em zero.

Viés por simulação (`scripts/windows/ocupacao_cpu_win.py`, `tabela_vies()`,
semente fixa, 600 leituras de 1 s, 12 CPUs lógicas, recuos de 0,016 a 3,4 s com
probabilidade 0,05 por CPU e leitura → ~47 % das amostras com algum recuo,
perto dos 35/72 = 49 % de N=1). Viés da média por amostra, em CPUs lógicas:

| Caso (real) | Modelo do erro | Atual (corte em 0) | Proposto |
|---|---|---|---|
| repouso (0,36) | recuo volta, só idle | **+1,153** | +0,007 |
| repouso (0,36) | recuo volta, idle e kernel | −0,018 | 0,000 |
| repouso (0,36) | recuo fica, só idle | **+1,330** | **+1,666** |
| repouso (0,36) | recuo fica, idle e kernel | +0,021 | 0,000 |
| N=1 (4,24) | recuo volta, só idle | +0,383 | +0,007 |
| N=1 (4,24) | recuo volta, idle e kernel | −0,250 | 0,000 |
| N=1 (4,24) | recuo fica, só idle | +0,863 | **+1,433** |
| N=1 (4,24) | recuo fica, idle e kernel | +0,148 | 0,000 |
| carga (6,40) | recuo volta, só idle | +0,012 | +0,007 |
| carga (6,40) | recuo volta, idle e kernel | **−0,399** | 0,000 |
| carga (6,40) | recuo fica, só idle | +0,623 | **+1,329** |
| carga (6,40) | recuo fica, idle e kernel | +0,156 | 0,000 |

Leitura: o corte em zero tem viés de −0,40 a +1,33 CPU lógica, com sinal que
depende do modelo do erro, inclusive em repouso. O proposto não tem viés em
três dos quatro modelos; no modelo "recuo fica, só no idle" (o contador perde
tempo ocioso de vez e o kernel não), nenhum método feito com esses contadores
serve, e a referência teria de ser o hipervisor. Qual modelo vale nesta máquina
é o que o CP2b mostra (recuo do kernel junto com o idle; janela inteira contra
a média por amostra; comparação com `% Total Run Time`). O método da campanha
é decidido pela autora com o CP2b, pelas regras escritas nele antes dos dados.

### 8.4 Sysbench também invalidar por amostragem insuficiente — APROVADO e implementado (seção 13.1)

Hoje o kit Redis invalida a rodada com amostragem do host insuficiente (baseline,
janela de carga ou recuperação) e o kit Sysbench só registra. Proposta: o kit
Sysbench passa a invalidar pelo mesmo critério (`avaliar_suficiencia`), **depois**
de corrigida a medição de CPU (8.3 decidida após o CP2b). Antes disso, a regra
invalidaria rodadas por defeito do instrumento. Não implementado.

### 8.5 Imagens Redis no W-DVMM

[RELATADO pela autora, 30/12/2026] As imagens Redis foram carregadas no W-DVMM
com os **mesmos IDs do Linux** (W15). Falta o registro do W-WSL2.

## 9. Latência do Redis no Windows

### 9.1 Defeito herdado e correção no kit Windows

[RELATADO pela autora] No piloto Redis W-DVMM (N = 1, 4, 16, 32, todas
válidas), a latência saiu `confiavel = False` em todas as rodadas. É o mesmo
defeito da campanha Linux ([RELATORIO_REDIS.md](../../resultados/redis/RELATORIO_REDIS.md),
seções 7.6 e 8.4): `redis_latencia.escolher_arquivo` lê
`medicao-latencia_GET_command_run_1.hgrm`, que no memtier 2.5.1 é um log de
intervalos com histogramas compactados, e não a tabela de percentis.

Correção **só no kit Windows** (`scripts/windows/latencia_win.py`;
`scripts/redis_latencia.py` e os demais arquivos do Linux não mudam): lê a
tabela `medicao-latencia_GET_command_run_1.txt` com as funções existentes de
`redis_latencia` (`ler_hgrm`, `contagens`, `somar`, `percentil`,
`faixa_resolucao`), mantém as conferências por par contra o p50/p99 do JSON do
memtier e contra o `ops_get`, e usa a folga de 0,0055 ms do recálculo
exploratório do Linux (`scripts/analise_redis_exploratoria.py`, `latencia_txt`;
o `.txt` tem 2 casas e o JSON 3). Se uma conferência falha, só a latência fica
não confiável; a rodada e o throughput continuam válidos (como no Linux).

Pilotos já feitos: `scripts/windows/recalcular_latencia_win.py` recalcula em
modo somente leitura, numa pasta nova ao lado da do piloto, com o SHA-256 de
cada arquivo lido; os originais não mudam.

### 9.2 p99 agregado como métrica secundária planejada — APROVADA (seção 11)

No estudo Windows, o **p99 agregado da latência GET** (histogramas `.txt` dos
pares somados; percentil da distribuição somada; método da seção 9.1) passa a
ser **métrica secundária planejada**, definida antes dos dados oficiais, com as
conferências da seção 9.1 como condição para a latência da rodada entrar na
análise. O p50 agregado, a mediana dos p99 por par e o pior p99 entre pares
ficam como descritivos. A latência é de loop fechado (sem correção de omissão
coordenada), como no Linux.

**No Linux, a latência continua exploratória** (resultado pré-registrado "sem
resultado", seção 7.6 do relatório; recálculo da seção 8.4 não substitui o
pré-registro). Esta proposta não muda nada do Linux.

Pendências antes de congelar: conferir num piloto Windows recalculado que todos
os pares passam nas conferências; e checar que a grade de 0,01 ms do `.txt` é
fina o bastante para o N=1 (no Linux, a diferença do p99 em N=1 ficou abaixo da
grade e não foi interpretada).

## 10. CPU externa, critério de interferência e W7 do Redis

### 10.1 Defeito no total de CPU por processo

[VERIFICADO no código] O `processos_win` (commits 967905c a 26d6f38) somava o
pid 0, "System Idle Process", cujo "tempo de CPU" é o tempo **ocioso** das CPUs
lógicas. Por isso `cpus_logicas_total` dava sempre ~12 (o número de CPUs
lógicas) e não servia para nada. Os valores **por processo** gravados nesses
commits continuam válidos (exceto a linha do pid 0). Corrigido: o pid 0 fica
fora do total e do ranking.

### 10.2 CPU externa por rodada

Gravada por rodada pelos dois kits (`cpu_processos.json` e `sessao_piloto.json`,
`cpu_externa_cpus_logicas`), a partir das duas leituras de CPU por processo
(início e fim da janela de carga): soma do tempo de CPU na janela de todos os
processos, **menos**:

- o pid 0 (ocioso);
- o **backend**: `com.docker.*` (inclui `com.docker.sailor` e
  `com.docker.backend`) e `vmmemWSL`;
- o **kit** (o processo Python que roda o kit e os filhos diretos dele, como
  os `docker.exe` que ele lança);
- o **coletor** do host;

dividida pela duração da janela, em CPUs lógicas. [PROPOSTA] Lista de nomes do
backend a fechar pela autora: hoje `Docker Desktop.exe` (interface), `vmmem`,
`wslservice.exe` e `wslhost.exe` contam como **externos**.

Limites: um processo que começa e termina dentro da janela não aparece em
nenhuma das duas leituras; o tempo por processo do Windows na partição raiz do
Hyper-V pode ter a mesma distorção da seção 8.2 [HIPÓTESE, CP2b].

### 10.3 Critério de interferência pela CPU externa — APROVADO com L = 0,5 (seção 13.2)

Complementa a seção 7.1 (que fica com X = este limite e com a lista de
processos de manutenção como informação):

- **regra:** a rodada é **inválida por ambiente** se a CPU externa média na
  janela de carga passar de **L** CPUs lógicas; leitura de processos com erro =
  rodada **não validada**;
- **um único L** para W-DVMM e W-WSL2, fixado **antes dos dados oficiais**,
  **sem olhar a vazão** (nem eps, nem GET/s, nem p99);
- **de onde vem L:** dos **repousos limpos** — medições do CP2b em repouso,
  que a partir deste commit gravam a CPU externa (duas leituras de processos,
  início e fim); "limpo" = na tomada, tela e suspensão em Nunca, sem uso do
  notebook, sem atualização ou manutenção em andamento (seção 7.2);
- **sugestão de cálculo:** L = máx(**0,5**; 2 × a maior CPU externa média entre
  os repousos limpos dos dois backends), arredondado para cima em 0,05 CPU
  lógica;
- **valor provisório sugerido, até haver repousos limpos medidos:
  L = 0,5 CPU lógica** (~4 % das 12 CPUs lógicas). Por quê: o repouso de um
  Windows sem uso costuma ficar bem abaixo disso [HIPÓTESE, a confirmar no
  CP2b]; o piso evita que um repouso excepcionalmente quieto produza um limite
  que invalide rodadas por ruído normal (antivírus, serviços). Não usa nenhum
  dado de vazão. Para referência (não para fixar L): nos pilotos Redis W-DVMM,
  o `msedgewebview2.exe` sozinho gastou 1,896 / 1,692 / 0,089 / 2,811 CPUs
  lógicas em N = 1 / 4 / 16 / 32;
- até a autora aprovar, os kits **só gravam** a CPU externa; nenhuma rodada é
  invalidada por ela.

### 10.4 W7 do Redis — aprovada

[RELATADO pela autora] **W7 do Redis aprovada: N = 1, 4, 16, 32 pares**, a
partir dos pilotos de capacidade de 30/12/2026 nos dois backends
([PILOTOS_REDIS_RESULTADOS.md](PILOTOS_REDIS_RESULTADOS.md)). A repetição do
piloto W-DVMM como diagnóstico (seção 10.5) não muda essa decisão.

### 10.5 Imagens e `--pull never`

- Os IDs das imagens Redis no **W-WSL2** ficam confirmados pela lógica do kit
  (commit 28ff3c4): sem `--aceitar-imagem-diferente`, imagem ausente ou com ID
  diferente do Linux (`IDS_LINUX`) é pré-condição e o kit sai com código 2
  antes de qualquer rodada; o piloto W-WSL2 saiu com 0. Logo:
  `redis:8.2.11-bookworm` = `sha256:bb302517…95be` e memtier =
  `sha256:9478d004…e865`, os mesmos do Linux e do W-DVMM (seção 8.5).
- Todo `docker run` dos documentos Windows usa **`--pull never`**: se a imagem
  não estiver no backend, o comando falha em vez de baixar do Docker Hub uma
  imagem com a mesma tag e talvez outro ID.

## 11. Aprovações da autora (30/12/2026)

[RELATADO pela autora] Aprovadas:

1. **p99 agregado da latência GET como métrica secundária planejada no
   Windows** (seção 9.2): passa de [PROPOSTA] a **APROVADA**. Método da seção
   9.1 (tabela `.txt`, histogramas somados, conferências contra o JSON do
   memtier e o `ops_get`, folga 0,0055 ms). No Linux, a latência continua
   exploratória.
2. **Método de CPU do host proposto** (seção 8.3): ocupação = Δ(user + system)
   / Δt monotônico, sem corte em zero, passa a **APROVADO**, **com os
   contadores do hipervisor registrados em paralelo**
   (`Hyper-V Hypervisor Logical Processor(*)\% Total Run Time`, seção 8.2).
   A correção 967905c (corte em zero) continua valendo só para pilotos.
   [PENDENTE] Implementar o método aprovado e a leitura paralela do hipervisor
   no coletor dos kits antes da calibração K=8; o CP2b continua sendo a
   conferência dos dois no equipamento.

Continuam em [PROPOSTA]: critério de interferência pela CPU externa e valor de
L (seção 10.3), lista de nomes do backend (10.2), Manutenção Automática (7.2),
Sysbench invalidar por amostragem insuficiente (8.4), critérios do CP2c.

Pilotos Redis: latência recalculada (26d6f38), confiável nas 8 rodadas dos dois
backends, em [PILOTOS_REDIS_RESULTADOS.md](PILOTOS_REDIS_RESULTADOS.md).

## 12. CP2b registrado, método de CPU no coletor, notebook limpo e caminho até a campanha

### 12.1 Aprovações da autora

[RELATADO pela autora] Aprovados:

- **W7 do Sysbench: N = 1, 4, 16, 64**, a partir dos pilotos de capacidade
  ([PILOTOS_SYSBENCH_RESULTADOS.md](PILOTOS_SYSBENCH_RESULTADOS.md)). Com o
  Redis (10.4), W7 fica fechada.
- **Limites do CP2c como escritos**
  ([CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md](CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md)).
  Correção de texto em A1: a RAM do host é 12.596.011.008 bytes (~11,73 GiB),
  não 16 GiB; 16 MiB e 64 MiB são 0,13 % e 0,53 % dela.

### 12.2 CP2b aceito

[RELATADO] CP2b aceito em 30/12/2026 (`CP2b_20261230_154411`). A tabela e a
leitura estão no registro do checkpoint
([CHECKPOINT_CP2b_DIAGNOSTICO_CPU.md](CHECKPOINT_CP2b_DIAGNOSTICO_CPU.md)).

- O PDH comum foi reprovado.
- A execução `CP2b_20261230_151026` foi descartada: o repouso deu 2,93 CPUs
  lógicas, por um programa em segundo plano.

### 12.3 Método aprovado no coletor (8.3 e 11)

Implementado em `scripts/windows/coletor_win.py` [VERIFICADO em testes
simulados; PENDENTE conferência no Windows]:

- **Ocupação:** `cpu_total_pct` = 100 · ΣΔ(user+system) / (Δt monotônico ·
  CPUs), sem corte em zero.
  - `cpu<i>_pct` = 100 · Δ(user+system) / Δt, por CPU lógica.
  - `cpu_logicas_equivalentes` = ΣΔ(user+system) / Δt.
  - Uma amostra isolada pode sair abaixo de 0 % ou acima de 100 %; o recuo se
    compensa na janela, cuja média é a que se usa.
- **Hipervisor em paralelo:** coluna `hv_cpu_logicas` = soma de
  `\Hyper-V Hypervisor Logical Processor(*)\% Total Run Time` / 100.
  - Fica vazia se o contador não existir, e isso não derruba o coletor.
  - A média da janela vai no resumo (`hv_cpu_logicas`), ao lado de
    `cpu_logicas_equivalentes`.
- **Suficiência sem idle:**
  - `deltas_invalidos` só marca Δt não positivo (`intervalo`).
  - RAM e pagefile inconsistentes continuam invalidando a amostra.
  - Cadência, tolerância e quantidade mínima de amostras são as mesmas
    (`baseline.avaliar_suficiencia`, sem mudança).
  - O corte em zero de 967905c **sai** do coletor.
  - `cpus_delta_negativo`, `cpus_sem_avanco` e `maior_regressao_cpu_s` ficam
    como auditoria.

### 12.4 Checagem de notebook limpo — limite APROVADO, L = 0,5 (seção 13.2)

Antes de qualquer rodada, nos dois kits, depois das demais pré-condições:

1. 60 s de repouso entre duas leituras de CPU por processo;
2. a CPU externa (10.2) e os 10 maiores processos, com a categoria de cada um,
   vão para `sessao_piloto.json` (`notebook_limpo`) e para a tela;
3. o kit **recusa** começar (código 2, pré-condição) se a CPU externa passar de
   **0,5 CPU lógica** (~4 % das 12), ou se a leitura falhar.

O limite de 0,5 é provisório e igual ao valor provisório de L (10.3). Os dois
são revistos com a CPU externa dos repousos limpos do roteiro combinado.
Motivo: a execução descartada do CP2b (2,93 CPUs em repouso) teria sido
recusada.

### 12.5 Caminho até a campanha (ordem; nada disto implementado)

1. **Roteiro combinado**
   ([ROTEIRO_CP2c_REPOUSO_REDIS_DVMM.md](ROTEIRO_CP2c_REPOUSO_REDIS_DVMM.md)):
   CP2c, repousos limpos com CPU externa e repetição diagnóstica do piloto
   Redis no W-DVMM.
2. **Decisões da autora** com esses dados:
   - L e o limite do notebook limpo (10.3, 12.4);
   - a lista de nomes do backend (10.2);
   - a Manutenção Automática (7.2);
   - se o Sysbench invalida por amostragem insuficiente (8.4);
   - o resultado do CP2c.
3. **Calibração K = 8 e gate de baseline Windows:**
   - K = 8 rodadas por nível e backend, para o desvio entre rodadas;
   - o gate de baseline do host (CPU externa, RAM, energia) que libera cada
     sessão;
   - os limiares fixados antes dos dados oficiais.
4. **Sorteio:** ordem dos backends, dos níveis e dos blocos, com semente
   registrada e plano gravado antes da primeira sessão.
5. **Executor de sessão Windows:**
   - roda um bloco do plano num backend;
   - aplica as pré-condições (energia, notebook limpo, backend, imagens);
   - grava a sessão no formato oficial, sem o rótulo de piloto.
6. **Continuação:** retomar um plano interrompido a partir da última rodada
   válida, sem repetir nem pular rodadas, registrando a interrupção.
7. **Verificação:** um verificador somente leitura da campanha que confere
   SHA256, completude do plano, validade de cada rodada, backend e versão por
   sessão, e os códigos de saída.
8. **Protocolo congelado:** documento final do protocolo Windows com as
   decisões fechadas e o commit e a tag do código usado; só então os dados
   oficiais.

## 13. Aprovações de 31/12/2026, CP2c aceito, L e calibração K=8

### 13.1 Aprovações da autora

[RELATADO pela autora] Aprovados:

1. **Sysbench também invalida por amostragem insuficiente** (8.4), agora que
   a medição foi corrigida (12.3).
   - Implementado em `piloto_sysbench_win.py`: suficiência do host ≠ `True`
     na janela de carga deixa a rodada inválida, com status
     `invalida_amostragem_host` e `motivo_invalidade`.
   - A regra de suficiência é a mesma do Linux: cadência e quantidade mínima,
     sem afrouxar.
2. **Manutenção Automática e atualizações fora da janela 00h–08h, sem
   desligar nada** (7.2).
   - Atualizações e "Iniciar manutenção" são feitos **antes** de cada sessão,
     fora da janela de coleta, e o horário de término é registrado.
   - Nenhum serviço, tarefa ou proteção do Windows é desativado.
   - O critério de interferência (13.2) cobre o que ainda rodar durante a
     coleta.
3. **`Docker Desktop.exe` conta como backend**, não como externo (10.2).
   - Implementado em `processos_win.NOMES_BACKEND`.
   - `vmmem`, `wslservice.exe` e `wslhost.exe` continuam externos.

### 13.2 CP2c aceito e L aprovado

- **CP2c aceito** nos dois backends (`ROTEIRO_20261230_214018`). Os números
  estão no registro do checkpoint
  ([CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md](CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md)).
- **CPU externa dos repousos limpos** (A/B): W-WSL2 0,113 / 0,091; W-DVMM
  0,123 / 0,078 CPU lógica.
- **L = 0,5 CPU lógica, APROVADO, igual nos dois backends**, pela regra da
  seção 10.3: o maior entre 0,5 e 2 × 0,123 = 0,246. Vale para:
  - **notebook limpo** (12.4): recusa a sessão acima de L;
  - **invalidar a rodada** (10.3): CPU externa média na janela de carga
    acima de L deixa a rodada inválida.
    - Leitura de processos ausente ou com erro deixa a rodada **não
      validada**.
    - Nunca se olha a vazão.
- **Implementado nos dois kits** (`processos_win.avaliar_cpu_externa`):
  - o campo `interferencia_externa` (estado, CPU externa, limite e motivo com
    os 3 maiores externos) vai para `resultado_rodada.json` e
    `sessao_piloto.json`;
  - **Sysbench:** status `invalida_interferencia_externa` ou
    `nao_validada_cpu_externa`, com `motivo_invalidade`; a escalada para;
  - **Redis:** categoria de falha `interferencia_externa` ou
    `cpu_externa_nao_verificada`, com o motivo em `motivo`. Como a espera do
    Windows, é ambiente e não capacidade: o N fica "não avaliado" e a escalada
    para.
  - O código de saída fica 3 (rodada inválida).

### 13.3 Calibração K=8 e gate (W5, W6)

Implementados em `scripts/windows/calibracao_win.py` [VERIFICADO em testes
simulados; PENDENTE no Windows], pela regra v1 da seção 2 do
PROTOCOLO_SYSBENCH.md, com o método de CPU aprovado. Roteiro:
[ROTEIRO_CALIBRACAO_K8_WINDOWS.md](ROTEIRO_CALIBRACAO_K8_WINDOWS.md).

- **`baseline`:** um comando por baseline, depois de cada reboot.
  - Ele **retoma** de onde parou e mostra "baseline k de 8".
  - Recusa (código 2, sem medir) se:
    - faltam menos de 300 s desde o boot (W13);
    - o boot já tem um baseline (W5);
    - a identidade de código mudou;
    - energia ou backend estão errados;
    - há algum container;
    - o notebook não está limpo (L).
  - Um baseline inválido (coletor ≠ 0, amostragem insuficiente, espera do
    Windows, host.csv ausente) vai para `falhas/` e não conta (código 3).
- **Métricas:**
  - média e desvio da CPU total e média da CPU lógica mais ocupada, pelo
    método aprovado;
  - RAM disponível mínima;
  - crescimento do uso do pagefile na janela (W4).
  - O hipervisor e as CPUs lógicas equivalentes ficam registrados por
    baseline, **sem limite**.
- **Regra v1:**
  - limite superior = máximo × 1,25 + folga: CPU +1,0 p.p.; pagefile
    +400 KiB, conversão das 100 páginas de 4 KiB do Linux;
  - RAM: mínimo × 0,90;
  - aprovação só com 0 reprovações no leave-one-out;
  - 8 boots distintos e a mesma identidade de código, que cobre os SHA-256 de
    calibracao_win, coletor_win, diagnostico_cpu_win, processos_win,
    baseline e host_monitor, mais o Python.
- **`propor`:** só escreve em `config/windows/propostas/` (`.json` e
  `.sha256`) e mostra a tabela de revisão.
- **`retrospectiva` (W6):** o gate aplicado ao baseline sujo (`baseline
  --sujo`, que não conta) tem de **reprovar**. Funciona com a proposta, antes
  da aprovação, ou com os limiares aprovados.
- **`aprovar`:** separado e só pela autora (`--aprovador`).
  - Exige SHA-256 da proposta conferido, K = 8 e LOO 0, e worktree limpa.
  - Grava `config/windows/limiares_<backend>.json` e não sobrescreve sem
    `--substituir`.
- **Gate:**
  - `carregar_calibracao_win` devolve `nao_calibrado` se faltar a aprovação,
    o SHA-256 divergir ou o conteúdo ativo tiver sido editado;
  - `avaliar_gate_win` reprova por métrica ou por amostragem insuficiente;
  - `conferir_codigo_da_calibracao` exige o mesmo coletor e o mesmo resumo
    da calibração.
- **Nenhum limiar foi gerado em `config/`:** os testes usam pasta temporária.

### 13.4 Correções

O docstring de `coletor_win.py` (linha 38) tinha `\H` e `\%` sem escape e
gerava `SyntaxWarning` ao carregar o coletor como `-m`. Corrigido com barras
duplas.
