# Protocolo Sysbench Linux — congelado antes da sessão 1

> Versão editorial. O texto congelado antes da coleta está nas tags
> `protocolo-sysbench-congelado` e `protocolo-sysbench-emenda-1/2/3`.

Congelado em 06/12/2026, antes de qualquer K=8 oficial, sorteio ou sessão
oficial (tag `protocolo-sysbench-congelado`). Decisões D1–D23 aprovadas pela
equipe.
Qualquer mudança posterior entra como desvio declarado, num commit próprio,
sem apagar este texto. A operação está em
[roteiro_manual_campanha.md](roteiro_manual_campanha.md).

## 1. Desenho

- **Hardware:** Lenovo IdeaPad 1-15IAU7, i7-1255U (CPUs 0–3 = 2 P-cores com HT;
  4–11 = E-cores), ~11 GiB de RAM, Ubuntu, kernel 7.0.0-44-generic. VM do
  Docker: 4 vCPU, ~4 GiB, 1 GiB de swap.
- **Backends** (escopo Linux definido com a orientação acadêmica em 03/12): L-DVMM (Docker
  Desktop + Docker VMM) e L-QEMU (Docker Desktop + QEMU/KVM). Windows
  congelado e preservado, fora desta campanha.
- **Fator:** N containers simultâneos = 1, 2, 4. **Unidade experimental:** a
  rodada. 30 rodadas válidas por condição (backend × N). Workers e amostras por
  segundo não são repetições.
- **Carga:** Sysbench CPU, imagem `dockervmm-benchmark:1.0` (versão do pacote
  APT não fixada; registrada com `--version`), 1 thread por container,
  `--cpu-max-prime=10000 --events=0 --report-interval=1 --time=72`. Descarta
  [1s]–[10s]; analisa [11s]–[70s] (60 relatórios, selecionados por índice).
  Agregado = soma por índice entre os N workers. Início sincronizado por
  barreira `flock`.
- **Rodada nominal de 125 s:** 20 s de baseline + 3 s + 72 s de carga + 30 s de
  recuperação. Baseline de sessão: 60 s.
- **Coletor do host:** `host_monitor.py` lê `/proc/stat`, `/proc/meminfo` e
  `/proc/vmstat` a cada 1 s, em CSV, com registro de eventos.
- **Sessões:** 4, em ABBA ou BAAB (D14: A = L-DVMM, B = L-QEMU). Cada sessão
  tem 15 blocos completos aleatorizados de N = 1, 2, 4 (45 rodadas, ~1h45).
  2 sessões × 15 = 30 rodadas por condição.
- **D17:** no orquestrador, `--repeticoes` é o número de **blocos**. Sessão
  oficial = `--niveis 1 2 4 --repeticoes 15`. É uma correção do comando para
  bater com o desenho, não uma mudança de desenho. Um roteiro anterior, com
  `--repeticoes 30` (90 rodadas por sessão), estava errado e nunca foi
  executado; ele foi substituído pelo guia de execução e só existe no
  histórico do Git (tag `protocolo-sysbench-congelado`).
- **D19 — sementes:** semente mestra S = 20261206, confirmada pela equipe.
  Sorteio = `random.Random(S).choice(("ABBA","BAAB"))` em
  `scripts/sortear_sessoes.py`, rodado uma única vez; o
  `protocolo/sorteio_sessoes.json`, o sidecar `.sha256` e a versão do Python
  (`sorteio_sessoes.python.txt`) são comitados. Sessões 1–4: S+1…S+4.
  Continuações: S+10+k. Blocos extras: S+20+k (D21).
- **Total Sysbench:** 2 backends × 3 N × 30 = 180 rodadas válidas, mais a
  reserva da D21.

## 2. Calibração e gate (regra v1)

- K=8 baselines de 60 s por backend, com reboot limpo (D18), preflight oficial
  PASS, Resource Saver inativo e o mesmo código (SHA de `host_monitor.py` e
  `baseline.py` registrado e conferido).
- Seis métricas: média da CPU total, desvio da CPU total, média da CPU lógica
  mais ocupada, RAM disponível mínima, swap-in total, swap-out total. Limite
  superior = máximo × 1,25 + folga (CPU +1,0 p.p.; swap +100 páginas). RAM:
  limite inferior = mínimo × 0,90. Aprovação só com 0 reprovações no
  leave-one-out.
- É um gate operacional de sanidade, não um teste estatístico. O LOO é quase
  vazio; a validação real é a checagem retrospectiva do baseline sujo de 04/12
  21:46 (L-DVMM) contra os limites L-DVMM
  (`scripts/checagem_retrospectiva_gate.py`).
- Fluxo: `orchestrator --somente-baseline 8` → `calibrar_baseline.py` (só
  escreve em `config/propostas/`) → revisão humana da tabela →
  `aprovar_calibracao.py --aprovador` (exige worktree limpa; grava
  `config/limiares_<backend>.json`; não sobrescreve sem `--substituir`) → o
  modo oficial carrega e valida. Sem calibração = `nao_calibrado` = modo
  oficial bloqueado depois do baseline de sessão de 60 s e antes de criar
  containers.

## 3. Decisões aprovadas

D1 gate = sanidade operacional; margens mantidas; justificativa
retrospectiva. D2 aprovar só com 0 reprovações no LOO. D3 aprovação explícita
e rastreável. D4 K=8 refeito por backend com identidade de código (o ensaio de
05/12 não vale). D5 preflight oficial antes de cada K=8 e de cada sessão. D6
as 3 sessões de repouso de 5 min do protocolo de 23/11 foram substituídas pelo
K=8 + baselines da campanha (desvio declarado). D7 nenhuma exclusão por
resultado (quedas de EPS são reportadas, não excluídas). D8 swap absoluto não
é métrica (limitação). D9 overhead do coletor medido depois da campanha. D10
L-QEMU: piloto funcional N=1,2,4 ×2 + manifesto antes da 1ª sessão oficial
desse backend. D11 congelamento + checagem automática do SHA de
`host_monitor.py` e `baseline.py`. D12 Resource Saver inativo obrigatório no
oficial. D13 `sinal_recebido` + teste de Ctrl+C real nos dois backends. D14 A
= L-DVMM, B = L-QEMU, semente mestra única. D15 `--backend` obrigatório
(aborta se o backend detectado divergir). D16 preparar só o backend que abre;
o outro é preparado entre sessões, antes da sua 1ª sessão oficial.
D17 `--repeticoes` = número de blocos; sessão = 15 blocos (seção 1). D18
reboot limpo antes de cada sessão oficial e de cada K=8 (seção 4). D19 S =
20261206 (seção 1). D20 plano de análise aprovado e congelado (seção 6). D21
reserva e substituições (seção 5). D22 frequência e temperatura não amostradas
(seção 7). D23 parada com um único sinal (seção 4).

## 4. Ambiente e operação durante as medições

- **D18:** reboot limpo antes de cada sessão oficial (inclusive continuação e
  blocos extras) e antes de cada K=8, seguido de checklist e preflight
  oficial. A troca de backend é feita no Docker Desktop antes do reboot.
- Só um terminal aberto (sem navegador, editores, Discord ou outros
  aplicativos). Um aplicativo de desktop que cria a própria VM QEMU/KVM foi
  desinstalado antes da campanha.
  Nenhuma VM de outro hipervisor: em L-DVMM nenhum processo QEMU; em L-QEMU
  só o QEMU do Docker Desktop. Módulo do VirtualBox descarregado
  (`systemctl stop vboxdrv.service`, reversível). Carregador ligado. Perfil
  de energia igual na calibração e nas sessões (`balanced`, turbo permitido).
- Sem suspensão: o launcher usa `systemd-inhibit`, a tampa fica aberta e a
  suspensão automática na tomada fica desligada. Resource Saver inativo, com
  print antes de cada sessão. Notebook quieto: no máximo `tail -n 5` do log a
  cada 15–20 min. Nunca `swapoff`.
- **D23:** parar sempre com **um único** Ctrl+C (primeiro plano) ou **um
  único** `kill -INT -- -<PID>` (launcher; o PID impresso é o do
  `systemd-inhibit`, que ignora SIGINT) e esperar a limpeza. Nunca mandar um
  segundo sinal: o handler continua ativo durante a limpeza e a
  interromperia. Corrigir o handler fica para depois da campanha.

## 5. Falhas, reserva e substituições (D21)

Categorias: `falha_workload`, `falha_instrumentacao`, `falha_infraestrutura`.

- **(a)** Só critério técnico pré-declarado invalida uma rodada, nunca o
  valor medido. Válida = `valida: true` no orquestrador (janela 11–70
  completa em todos os workers, nenhuma categoria de falha, limpeza
  confirmada, coletor com código 0) **e** verificador independente OK.
- **(b) Sessão interrompida** (saúde do Docker, falha de infraestrutura,
  interrupção): a 1ª falha de saúde do Docker encerra a sessão. A
  "sessão de continuação" é feita no mesmo backend, logo depois, com reboot +
  checklist + preflight, executando só os blocos restantes, com semente
  S+10+k (k = 1, 2, … na ordem em que as continuações ocorrerem). Blocos
  restantes = 15 − blocos concluídos; o último bloco iniciado só conta como
  concluído se as suas 3 rodadas forem válidas.
- **(c) Blocos extras:** se, ao fim das sessões de um backend, alguma
  condição (backend × N) tiver menos de 30 rodadas válidas, executam-se
  blocos completos extras (N=1,2,4) nesse backend, até o máximo de 3 blocos
  (10%), com semente S+20+k.
- **(d)** Todas as rodadas válidas entram na análise, inclusive as que
  passarem de 30. Nenhuma é descartada para "acertar" 30.
- **(e)** Inválidas acima de 10% em qualquer condição: parar, investigar e
  relatar como desvio de protocolo.
- **(f)** Todas as tentativas (válidas, inválidas e interrompidas) são
  reportadas.

## 6. Plano de análise (D20, aprovado e congelado)

- **Métrica primária:** EPS agregado da rodada (média dos 60 agregados de 11 a
  70). Secundária: EPS por worker (agregado/N).
- **RQ3:** CPU total do host (média), CPU por CPU lógica, RAM disponível
  (mínima e média) e deltas de swap na janela de carga (início da carga +10 s
  até +70 s; o alinhamento de ~1 s não está demonstrado), e o delta em relação
  ao baseline da própria rodada.
- **Comparações primárias:** L-DVMM vs L-QEMU dentro de cada N (3 por
  métrica, correção de Holm). **RQ4:** efeito de N dentro de cada backend.
- Relatar média, DP, mediana, IC 95% bootstrap por rodada (semente fixa
  registrada), diferença de médias com IC e diferença relativa em %. Testes
  (Welch; Mann-Whitney como sensibilidade) são secundários.
- **Sessão como bloco:** médias por sessão e checagem do efeito de
  sessão/ordem (sessões 1 e 4 vs 2 e 3). Continuações e blocos extras são
  identificados pelo `sessao_id` e analisados junto com a sessão/backend a que
  pertencem. Modelo misto só exploratório.
- Dados da campanha = pastas `dados/oficial/`. O campo `uso` de
  `configuracao_usada.json` traz o texto legado
  `APENAS_TESTE_FUNCIONAL_NAO_PUBLICAR_COMO_RESULTADO` também no modo oficial;
  o que identifica a campanha é `categoria: "oficial"`.

## 7. Limitações e hipóteses abertas

- Um único notebook; 2 sessões por backend (sessão e backend parcialmente
  confundidos); janela do host não alinhada ao segundo; `systemd-inhibit` não
  protege contra firmware ou bateria crítica; Resource Saver declarado pela
  operadora, não verificado pelo programa; a aprovação da calibração é
  rastreabilidade, não autenticação; a identificação do backend usa processos
  e descritores KVM (consistência, não identificação oficial).
- **D22:** frequência e temperatura da CPU não são amostradas (não existe
  amostrador térmico e ele não será criado nesta campanha). A hipótese
  térmica/de potência para a queda de EPS em ~s51–61 no piloto L-QEMU N=1
  (com o host plano no coletor) continua aberta e só pode ser discutida
  qualitativamente.
- Incidente Docker de 04/12 ("kvm fail entry", com o VirtualBox usando
  `/dev/kvm`): causa relatada pela operadora, consistente com os logs; piloto
  contaminado; não afeta dados oficiais.

## 8. Emenda 1 — declarada antes de qualquer dado (06/12/2026 ~11h20)

Emenda aprovada pela equipe **antes** de qualquer K=8 oficial,
piloto novo ou sessão oficial. O único registro novo desde o congelamento é o
sorteio (commit `1595086`, ORDEM = ABBA). Não é um desvio: nenhum dado foi
coletado sob a regra anterior. O texto das seções 1–7 fica como estava; a tag
`protocolo-sysbench-congelado` não se move. Esta emenda tem a tag local
`protocolo-sysbench-emenda-1`.

- **(a) Espera de assentamento.** Depois que o Docker Desktop fica "running",
  espera-se 300 s fixos (`sleep 300`, sem tocar no notebook) antes do
  preflight oficial de **todo** K=8 e de **toda** sessão oficial, inclusive
  sessões de continuação e blocos extras. Na operação, o bloco executa o
  checklist e a captura só de leitura, depois `sleep 300`, e logo em seguida
  o preflight; assim o intervalo entre o "running" e o preflight é de pelo
  menos 300 s. Motivo: igualar o estado do host entre a calibração e as
  sessões.
- **(b) Container da captura depois dos pilotos.** A parte da captura do
  ambiente que executa container
  (`docker run --rm dockervmm-benchmark:1.0 --version`) sai da preparação
  anterior ao K=8 e passa para **depois** dos pilotos, junto do manifesto de
  imagens. A parte só de leitura (Python, `docker version`, `docker info`,
  `docker image inspect`, `uname`, `lsmod`, perfil de energia, governor,
  `no_turbo`) continua antes do preflight. Assim nenhum container é criado
  entre o reboot e o fim do K=8.
- Esta emenda não muda código. O container de conferência que o próprio
  orquestrador cria no início de cada sessão oficial, depois do baseline de
  sessão, continua como está (código congelado).

## 9. Emenda 2 — tentativas de calibração (06/12/2026 ~12h45, antes de qualquer dado de sessão)

Declarada depois do 1º K=8 do L-DVMM e **antes** de qualquer piloto novo ou
sessão oficial. Não muda as margens nem a regra de aprovação (D1/D2), nem o
código. Tag local: `protocolo-sysbench-emenda-2`.

- **(a) Regra de tentativas.** Se o leave-one-out de um K=8 reprovar (LOO
  diferente de 0/8), a tentativa fica registrada como **calibração
  reprovada**: dados e proposta preservados, nunca aprovados. Em seguida:
  investigar a causa, reboot, K=8 completo de novo. Máximo de **2 tentativas
  por backend**. Se a 2ª reprovar, a campanha para e é reavaliada pela
  equipe. Todas as tentativas são reportadas no TCC.
- **(b) Tentativa 1 do L-DVMM: reprovada.** K=8 de 06/12 12:21:51–12:30:21
  (`dados/piloto/calibracao/20261206_122151_bbe9a7`), proposta
  `config/propostas/limiares_L-DVMM_20261206T153021Z.json` (SHA-256
  `1ff473a9eb448f3e4fc880721ae5b99aa70bfdbc237b22652ec9c7dfa82e6ab2`), LOO
  1/8. Só a baseline 1 reprovou (CPU média, desvio e CPU lógica mais ocupada).
  Causa provável [HIPÓTESE, confiança alta]: o GNOME escureceu e bloqueou a
  tela por inatividade (`idle-delay` 300 s, igual à espera de assentamento da
  emenda 1).
- **(c) Mitigação de tela** (escurecer e bloquear desligados com `gsettings`,
  sem sudo, reversível, com os valores anteriores registrados em
  `~/campanha_logs/mitigacao_tela.txt`). Ela vale a partir do momento em que a
  operadora a aplica, **antes** da tentativa 2 do L-DVMM. Daí em diante, o
  checklist a exige em todo K=8 e em toda sessão, nos dois backends. A
  tentativa 1 do L-DVMM foi feita sem ela; isso fica registrado. Se a
  operadora não aplicar, nenhum bloco a exige, e isso também fica registrado.
- A tentativa usada pelo modo oficial é sempre a última aprovada (LOO 0/8).

## 10. Emenda 3 — N alto, recuperação e nova ordem (06/12/2026 ~17h, antes de qualquer dado oficial)

Declarada depois dos pilotos de capacidade e **antes** de qualquer calibração
aprovada e de qualquer sessão oficial. Decisões da equipe.
Tag local: `protocolo-sysbench-emenda-3`. Código congelado de novo na tag
`pre-k8-codigo-congelado-3`.

### 10.1 Motivo e exceção ao congelamento

- A orientação acadêmica considerou N = 1, 2, 4 pouco e pediu N alto (meta:
  até 128).
- Para testar N > 4 foi preciso mudar o código (o orquestrador só aceitava
  1, 2 e 4). A exceção à regra de congelamento foi aprovada porque **não
  existe calibração aprovada** (a tentativa 1 do L-DVMM foi reprovada, emenda
  2). Commit `77a385d`: N ∈ {1, 2, 4, 8, 16, 32, 64, 128} e cronograma com os
  níveis informados. `host_monitor.py` e `baseline.py` não mudaram.
- **D16 substituída:** os dois backends ficam calibrados e aprovados antes da
  sessão 1. Ordem: L-QEMU (K=8 + aprovação + pilotos), depois a tentativa 2
  do L-DVMM, depois a sessão 1. O sorteio ABBA e as sementes não mudam.

### 10.2 Pilotos de capacidade (categoria piloto, sem calibração, 1 rodada por N)

BLOCO P, 06/12/2026, com a mitigação de tela ativa
(`~/campanha_logs/capacidade_L-DVMM.txt` e `capacidade_L-QEMU.txt`).

| Backend | N | Válida | Workers 60/60 | Duração da rodada (s) | Logs + limpeza (s) | Skew de início (ms) | RAM disp. mín. host (MiB) | Swap in/out |
|---|---|---|---|---|---|---|---|---|
| L-DVMM | 8 | sim | 8/8 | 127,3 | 0,5 | 1,5 | 7851 | 0/0 |
| L-DVMM | 16 | sim | 16/16 | 129,1 | 0,8 | 20,7 | 7723 | 0/0 |
| L-DVMM | 32 | sim | 32/32 | 133,1 | 1,6 | 40,8 | 7370 | 0/0 |
| L-DVMM | 64 | sim | 64/64 | 141,8 | 3,1 | 121,0 | 6881 | 0/0 |
| L-DVMM | 128 | **não** (falha_workload) | 127/128 | 160,3 | 6,1 | 583,7 | 5819 | 0/0 |
| L-QEMU | 8 | sim | 8/8 | 129,2 | 0,7 | 0,8 | 7741 | 0/0 |
| L-QEMU | 16 | sim | 16/16 | 132,3 | 1,0 | 24,7 | 7589 | 0/0 |
| L-QEMU | 32 | sim | 32/32 | 138,9 | 1,9 | 74,6 | 7340 | 0/0 |
| L-QEMU | 64 | sim | 64/64 | 152,5 | 3,7 | 244,0 | 6890 | 0/0 |
| L-QEMU | 128 | sim | 128/128 | 179,1 | 7,7 | 753,6 | 6043 | 0/0 |

- No N=128 do L-DVMM, o worker 16 terminou com código 0, mas o relatório
  `[11s]` faltou e o `[12s]` veio duplicado (também `[13s]`/`[14s]`): a thread
  de relatório do Sysbench atrasou sob disputa. Pela regra pré-declarada, a
  rodada é inválida (janela 11–70 incompleta).
- O skew de início entre o primeiro e o último worker cresce com N (≈0,1–0,25
  s em N=64; ≈0,6–0,75 s em N=128). A janela é por índice de cada worker, não
  por relógio global; o skew é registrado em toda rodada e entra como
  limitação.
- Estes resultados são **exploratórios** (n=1 por backend e N) e não entram
  nas comparações primárias. O N=128 é relatado no TCC só como observação.

### 10.3 D24 — níveis oficiais

- **N = 1, 4, 16, 64.** Cada sessão tem 15 blocos completos aleatorizados de 4
  rodadas (60 rodadas). ABBA mantido. 30 repetições válidas por condição.
- Total: 2 backends × 4 N × 30 = **240 rodadas válidas** (mais a reserva da
  D21, que continua valendo: continuação, até 3 blocos extras por backend,
  parada com mais de 10 % de inválidas). O último bloco iniciado só conta
  como concluído se as 4 rodadas forem válidas.
- Piloto funcional do L-QEMU (D10): 1 bloco com N = 1, 4, 16, 64, porque o
  piloto de capacidade já exercitou o L-QEMU de 8 a 128.
- **Desvio em relação à meta "até 128" (justificativa):**
  - **validade:** o N=128 já teve 1 rodada inválida em 1 tentativa no L-DVMM,
    por perda de relatório, e o skew de início chega a 0,6–0,75 s. O risco de
    passar de 10 % de inválidas (D21e) e de parar a campanha é alto;
  - **tempo:** a rodada de N=128 dura 160–179 s, contra ~126 s em N ≤ 4;
  - a progressão ×4 (1, 4, 16, 64) mantém a cobertura de baixo a alto e
    vai até 16 containers por vCPU.
- **Plano de análise (ajuste da seção 6):**
  - comparações primárias: L-DVMM vs L-QEMU dentro de cada N, **4 por
    métrica**, com correção de Holm (k = 4);
  - **RQ4:** tendência do EPS (e das métricas do host) em N de 1 a 64 dentro
    de cada backend, descritiva, com IC por nível;
  - o resto da seção 6 não muda.

### 10.4 D25 — recuperação decidida pelos dados

Análise só de leitura do `host.csv` das rodadas N = 32, 64 e 128 dos dois
pilotos. Critério: o primeiro segundo, a partir do fim da carga, em que a CPU
total fica ≤ (média do baseline de 20 s da rodada + 0,5 p.p.) por 10 s
seguidos.

| Backend | N | Baseline 20 s (%) | Limite (%) | Início da recuperação (s após o fim da carga) | Retorno sustentado (s após o fim da carga) | Dentro dos 30 s de recuperação | Média dos 30 s (%) |
|---|---|---|---|---|---|---|---|
| L-DVMM | 32 | 1,03 | 1,53 | 1,6 | 3,5 | 1,9 s | 0,91 |
| L-DVMM | 64 | 0,91 | 1,41 | 3,1 | 10,2 | 7,1 s | 2,64 |
| L-DVMM | 128 | 0,83 | 1,33 | 6,1 | 10,8 | 4,7 s | 4,99 |
| L-QEMU | 32 | 0,75 | 1,25 | 1,9 | 14,9 | 13,0 s | 1,62 |
| L-QEMU | 64 | 0,65 | 1,15 | 3,7 | 5,2 | 1,5 s | 1,61 |
| L-QEMU | 128 | 0,71 | 1,21 | 7,7 | 25,6 | 17,9 s | 3,27 |

- A média dos 30 s fica alta em N ≥ 64 porque os 1–5 primeiros segundos
  ainda pegam a cauda da carga (CPU de 30–45 %). Depois disso, a CPU fica no
  nível do baseline, com picos isolados de 1–3,7 % parecidos com os do próprio
  baseline (por isso o L-QEMU N=32 e N=128 demoram mais pelo critério estrito).
- No pior caso de N=64, a CPU volta em 7,1 s dos 30 s. Mesmo no N=128 volta
  dentro da recuperação.
- **Decisão: a recuperação de 30 s é mantida.** `baseline.py` não muda.
- O baseline de 20 s da rodada **não** é comparado com os limites
  calibrados: o código só confere a suficiência das amostras. No modo
  oficial, baseline insuficiente torna **aquela rodada** inválida
  (`falha_instrumentacao`), sem espera nem nova tentativa, e a sessão segue.
  O gate com os limites só vale para o baseline de sessão de 60 s e, se
  reprovar, bloqueia a sessão antes da 1ª rodada.

### 10.5 D26 — logs e limpeza

Nenhuma otimização de logs ou de limpeza nesta campanha (nenhum código novo
arriscado). Os tempos medidos (≤ 3,7 s em N=64) não pedem mudança.

### 10.6 Nova estimativa de tempo [ESTIMATIVA]

- Rodada medida: ~126 s em N=1 e 4; 129–132 s em N=16; 142–153 s em N=64.
  Um bloco leva ~524 s no L-DVMM e ~538 s no L-QEMU.
- Sessão: 15 blocos ≈ 2h11 (L-DVMM) a 2h15 (L-QEMU), mais ~12 min de
  checklist, espera de 300 s, preflight e baseline de sessão: ~2h25 por sessão.
- Campanha: 4 sessões ≈ 9h40, mais a preparação dos dois backends (K=8,
  aprovação e pilotos: ~1h30 sem contar as revisões).
