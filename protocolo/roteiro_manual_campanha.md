# Roteiro manual da campanha Sysbench (Linux)

Versão de 06/12/2026. Substitui, para a operação, o
[roteiro_operacional_pre_k8.md](roteiro_operacional_pre_k8.md), que fica como
histórico. Diferenças principais em relação a ele:

- **`--repeticoes 15` por sessão.** No orquestrador, `--repeticoes` é o número
  de blocos, e cada bloco roda N=1, 2 e 4 (`gerar_cronograma`). 15 blocos dão
  45 rodadas por sessão; 2 sessões por backend dão 30 rodadas por condição. O
  roteiro anterior usava 30 blocos, ou seja, 90 rodadas por sessão.
- **Parar o launcher com `kill -INT -- -<PID>`** (o grupo inteiro), não com
  `kill -INT <PID>`. O PID impresso é o do `systemd-inhibit`, que ignora
  SIGINT e não o repassa ao Python. Teste de 06/12 descrito na seção "Por que
  esta forma de parar".
- **O launcher é chamado de fora do repositório** (`~/campanha_logs`), porque
  ele grava `lancamento_*.log` no diretório atual. Na raiz do repositório esse
  arquivo não é ignorado pelo Git, suja a worktree e bloqueia o modo oficial
  (`bloqueado_worktree_sujo`).
- Nenhum bloco usa `exit`. Os blocos usam `if … else … fi` e imprimem `PARE`
  quando algo falha; o terminal continua aberto.

Rótulos: [VERIFICADO] foi conferido no código ou em teste; [PROPOSTA] aguarda o
ok da Sarah; [ESTIMATIVA] é tempo previsto, não medido.

## 0. Antes de começar: o que precisa estar decidido

| Item | Estado |
|---|---|
| Semente mestra S | [PROPOSTA] 20261206; a Sarah confirma ou troca |
| `--repeticoes 15` (15 blocos × 3 níveis = 45 rodadas por sessão) | [PROPOSTA] conforme o desenho; a Sarah confirma |
| Reboot limpo antes de **cada** sessão, inclusive entre duas sessões do mesmo backend | [PROPOSTA]; o mínimo é um reboot a cada troca de backend |
| Protocolo de 1 página ([PROTOCOLO_SYSBENCH.md](PROTOCOLO_SYSBENCH.md)) comitado | Necessário antes da sessão 1 |

## 1. Sorteio (uma única vez) e commit — [ESTIMATIVA] 5 min

Só depois de confirmar S. Rode da raiz do repositório:

```bash
cd ~/docker-vmm
if [[ -e protocolo/sorteio_sessoes.json ]]; then
  printf 'PARE: protocolo/sorteio_sessoes.json já existe; não sortear de novo.\n'
else
  read -r -p "Semente mestra S confirmada pela Sarah: " S
  python3 -B scripts/sortear_sessoes.py --semente "$S" \
    --saida protocolo/sorteio_sessoes.json \
  && python3 -c 'import sys; print(sys.version)' > protocolo/sorteio_sessoes.python.txt \
  && (cd protocolo && sha256sum -c sorteio_sessoes.json.sha256) \
  && cat protocolo/sorteio_sessoes.python.txt
fi
```

OK se aparecer: o JSON com `"sequencia": "ABBA"` ou `"BAAB"`, `SHA-256: …`,
`sorteio_sessoes.json: SUCESSO` (ou `OK`) e a versão do Python.
SE FALHAR: não rode de novo; copie a saída e pare.

Commit do sorteio (três arquivos, nada mais):

```bash
cd ~/docker-vmm
git status --short
git add protocolo/sorteio_sessoes.json protocolo/sorteio_sessoes.json.sha256 protocolo/sorteio_sessoes.python.txt
git diff --cached --stat
git commit -m "docs(protocolo): registrar sorteio das sessões"
git status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `3 files changed` e, na última linha, `0`.
SE FALHAR: não use `git add -A`/`git add .`; copie a saída e pare.

## 2. Carregar variáveis (rode depois de CADA reboot e em todo terminal novo)

```bash
cd ~/docker-vmm
REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
mkdir -p "$LOGS/prints"
if [[ -f protocolo/sorteio_sessoes.json ]] \
   && (cd protocolo && sha256sum -c --quiet sorteio_sessoes.json.sha256); then
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' protocolo/sorteio_sessoes.json)"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' protocolo/sorteio_sessoes.json)"
  SHA_SORTEIO="$(sha256sum protocolo/sorteio_sessoes.json | cut -d' ' -f1)"
  backend_sessao() { case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac; }
  printf 'S=%s ORDEM=%s SHA=%s\n' "$S" "$ORDEM" "$SHA_SORTEIO"
  printf 'Sessão 1=%s 2=%s 3=%s 4=%s\n' "$(backend_sessao 1)" "$(backend_sessao 2)" "$(backend_sessao 3)" "$(backend_sessao 4)"
else
  printf 'PARE: sorteio ausente ou SHA-256 divergente.\n'
fi
lancar_registrado() {
  # Uso: lancar_registrado ROTULO argumentos-do-launcher...
  local rotulo="$1"; shift
  local saida
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@")"; then
    printf 'PARE: o launcher recusou o comando (mensagem acima).\n'
    return 1
  fi
  printf '%s\n' "$saida" | tee "$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  PID_ATUAL="$(printf '%s\n' "$saida" | sed -n 's/^PID: //p')"
  LOG_ATUAL="$(printf '%s\n' "$saida" | sed -n 's/^Acompanhar: tail -f //p')"
  printf '\nIGNORE a linha "Parar com segurança" acima. Para parar use:\n  kill -INT -- -%s\n' "$PID_ATUAL"
}
```

OK se aparecer: `S=… ORDEM=ABBA` (ou `BAAB`) e os backends das 4 sessões.
SE FALHAR: `PARE: sorteio ausente…` antes do passo 1 é esperado; depois dele,
pare e avise o revisor.

Na mesma janela, defina o backend que está sendo preparado agora:

```bash
read -r -p "Backend selecionado no Docker Desktop (L-DVMM/L-QEMU): " BACKEND
case "$BACKEND" in
  L-DVMM|L-QEMU) printf 'BACKEND=%s\n' "$BACKEND" ;;
  *) printf 'PARE: backend inválido; rode este bloco de novo.\n'; BACKEND="" ;;
esac
```

## 3. Ambiente limpo — [ESTIMATIVA] 10 min com o reboot

1. Feche VS Code, Claude Code, Copilot, Codex, navegador, Discord e Claude
   Desktop. [PROPOSTA] Se for troca de backend, troque o backend no Docker
   Desktop **antes** do reboot.
2. Reboot. Depois do login, abra **um** terminal, espere o Docker Desktop
   subir e rode o bloco 2 (carregar variáveis).
3. Rode o checklist:

```bash
printf 'AC online: '; cat /sys/class/power_supply/A*/online 2>/dev/null || printf 'indisponível\n'
printf 'Perfil: '; powerprofilesctl get
printf 'Suspensão automática na tomada: '; gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type
printf 'vboxdrv: '; systemctl is-active vboxdrv.service
lsmod | grep -E '^vbox' || printf 'nenhum módulo vbox carregado\n'
printf -- '--- processos (deve vir vazio ou só itens do sistema):\n'
pgrep -a -f 'code|claude|codex|copilot|VBox' || printf 'nenhum\n'
printf 'git status (deve ser 0): '; git -C "$REPO" status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `1`, `balanced`, `'nothing'`, `inactive` (ou `unknown`),
`nenhum módulo vbox carregado`, nenhum editor/agente na lista e `0`.
SE FALHAR: se `vboxdrv` estiver ativo, rode você mesma
`sudo systemctl stop vboxdrv.service` e repita o checklist. Para a suspensão:
Configurações → Energia → suspensão automática na tomada desligada. Qualquer
outro item: pare.

4. Confira à mão: carregador ligado, tampa **aberta**, Resource Saver
   **inativo** no Docker Desktop. Tire o print e salve em
   `~/campanha_logs/prints/` com backend e horário no nome.

## 4. Captura do ambiente — [ESTIMATIVA] 2 min

Grava fora do repositório. Consulta o Docker (só leitura).

```bash
ARQUIVO_AMBIENTE="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
{
  printf 'capturado_em=%s backend_declarado=%s\n' "$(date --iso-8601=seconds)" "$BACKEND"
  printf '\n== Python ==\n'; python3 --version
  printf '\n== git ==\n'; git -C "$REPO" rev-parse HEAD
  printf '\n== Docker version ==\n'; docker version
  printf '\n== Docker info ==\n'
  docker info | grep -E '^( Server Version| Operating System| Kernel Version| OSType| Architecture| CPUs| Total Memory):'
  printf '\n== Kernel do host ==\n'; uname -a
  printf '\n== Módulos KVM/VirtualBox ==\n'; lsmod | grep -E 'kvm|vbox' || printf 'nenhum\n'
  printf '\n== Perfil de energia ==\n'; powerprofilesctl get
  printf '\n== Governors ==\n'; cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null | sort | uniq -c
  printf '\n== intel_pstate no_turbo ==\n'; cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null || printf 'indisponível\n'
  printf '\n== Imagem ==\n'
  docker image inspect --format 'Id={{.Id}} Entrypoint={{json .Config.Entrypoint}} Cmd={{json .Config.Cmd}}' dockervmm-benchmark:1.0
} >"$ARQUIVO_AMBIENTE" 2>&1
grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$ARQUIVO_AMBIENTE"
printf 'Registro: %s\n' "$ARQUIVO_AMBIENTE"
```

OK se aparecer: `Operating System: Docker Desktop`, `CPUs: 4` e a linha da
imagem.
SE FALHAR: preserve o arquivo e pare; não preencha valor de memória.

Versão do Sysbench (só se a linha `Entrypoint` acima indicar `sysbench`):

```bash
docker run --rm dockervmm-benchmark:1.0 --version >>"$ARQUIVO_AMBIENTE" 2>&1
tail -n 2 "$ARQUIVO_AMBIENTE"
```

OK se aparecer: `sysbench 1.0.x`. SE FALHAR: registre que a versão não foi
obtida; não presuma 1.0.20.

## 5. Preflight oficial — [ESTIMATIVA] 1 min

```bash
cd "$REPO"
mkdir -p dados/preflight
python3 -B scripts/preflight_ambiente.py --modo oficial --resource-saver inativo \
  --saida "dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
```

OK se aparecer: `Resultado: PASS`.
SE FALHAR: `FAIL` = pare, corrija o item apontado (feche o programa, ligue o
carregador) e rode de novo. Guarde o JSON do FAIL (fica em `dados/`).

## 6. K=8, proposta, tabela e aprovação — [ESTIMATIVA] 10–12 min + 10 min de revisão

Só na **primeira** preparação de cada backend. Corre pelo launcher (mesmo
`systemd-inhibit` e mesmo encadeamento das sessões), com log fora do
repositório.

```bash
if [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  lancar_registrado "k8_${BACKEND}" --backend "$BACKEND" --categoria piloto \
    --resource-saver inativo --somente-baseline 8
else
  printf 'PARE: worktree suja.\n'
fi
```

Deixe o notebook quieto. Para esperar sem mexer (Ctrl+C aqui só para a
espera, não o K=8):

```bash
while ps -p "$PID_ATUAL" >/dev/null 2>&1; do sleep 60; done; date '+terminou %H:%M:%S'
tail -n 5 "$LOG_ATUAL"
PASTA_K8="$(sed -n 's/^Baselines coletados em: //p' "$LOG_ATUAL")"
printf 'PASTA_K8=%s\n' "$PASTA_K8"
```

OK se aparecer: `Baselines coletados em: …/dados/piloto/calibracao/…` e
`PASTA_K8` preenchida.
SE FALHAR: não repita o K=8; preserve a pasta e o log e avise o revisor.

Proposta (só escreve em `config/propostas/`):

```bash
cd "$REPO"
python3 -B scripts/calibrar_baseline.py --backend "$BACKEND" --diretorio "$PASTA_K8"
read -r -p "Cole o caminho do JSON da proposta impressa: " PROPOSTA
```

Tabela para a revisão humana:

```bash
python3 - "$PROPOSTA" <<'PY'
import json, sys
from pathlib import Path
p = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
m, lim = p["metricas_por_baseline"], p["limiares_propostos"]
campos = (
    ("CPU total média (%)", "cpu_total_media_pct", "cpu_total_media_pct_max", "sup"),
    ("Desvio CPU total (%)", "cpu_total_desvio_pct", "cpu_total_desvio_pct_max", "sup"),
    ("CPU lógica mais ocupada (%)", "cpu_logica_max_media_pct", "cpu_logica_mais_ocupada_media_pct_max", "sup"),
    ("RAM disponível mínima (KiB)", "ram_disponivel_min_kib", "ram_disponivel_min_kib", "inf"),
    ("pswpin total (páginas)", "pswpin_total", "pswpin_max_paginas", "sup"),
    ("pswpout total (páginas)", "pswpout_total", "pswpout_max_paginas", "sup"),
)
print(f"K={len(m)}")
print("Métrica | mínimo | média | máximo | limite | folga")
for nome, chave, campo, sentido in campos:
    v = [item[chave] for item in m]
    folga = lim[campo] - max(v) if sentido == "sup" else min(v) - lim[campo]
    print(f"{nome} | {min(v):.3f} | {sum(v)/len(v):.3f} | {max(v):.3f} | {lim[campo]:.3f} | {folga:.3f}")
print(f"LOO: {p['leave_one_out']['reprovadas']}/{p['leave_one_out']['total']} reprovadas")
PY
```

OK se aparecer: `K=8`, seis linhas sem valor ausente e `LOO: 0/8 reprovadas`.
SE FALHAR: não aprove; cole a tabela para o revisor.

Aprovação (decisão humana; exige worktree limpa):

```bash
read -r -p "Nome do aprovador responsável: " APROVADOR
python3 -B scripts/aprovar_calibracao.py "$PROPOSTA" --backend "$BACKEND" --aprovador "$APROVADOR"
git -C "$REPO" status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `Calibração aprovada e salva em: …config/limiares_<BACKEND>.json`
e `0`.
SE FALHAR: se disser que já existe calibração ativa, pare; **não** use
`--substituir` (ele cria `config/historico/`, que não é ignorado pelo Git).

## 7. Pilotos de parada — [ESTIMATIVA] 10 min

### 7a. Ctrl+C real em primeiro plano (D13)

Conte os recursos antes:

```bash
printf 'containers dvmm antes: '; docker ps -aq --filter label=dvmm.rodada | wc -l
printf 'volumes dvmm antes: '; docker volume ls -q --filter label=dvmm.rodada | wc -l
```

```bash
cd "$REPO"
python3 -B scripts/orchestrator.py --backend "$BACKEND" --categoria piloto \
  --resource-saver inativo --niveis 1 --repeticoes 1
printf 'código de saída: %s\n' "$?"
```

Espere a rodada começar (o baseline de sessão leva 60 s; depois vêm 20 s de
baseline da rodada e a criação dos containers; [ESTIMATIVA] uns 90 s ao todo)
e aperte **Ctrl+C uma vez**.

OK se aparecer: `INTERROMPIDO: Ctrl+C` e `código de saída: 130`.
SE FALHAR: não aperte Ctrl+C de novo durante a limpeza; espere o prompt e
anote o que apareceu.

### 7b. Piloto curto pelo launcher, parado com o comando validado

```bash
lancar_registrado "piloto_parada_${BACKEND}" --backend "$BACKEND" --categoria piloto \
  --resource-saver inativo --niveis 1 --repeticoes 1
```

Espere uns 90 s, confira que a rodada começou (`tail -n 5 "$LOG_ATUAL"`) e
pare o **grupo**:

```bash
ps -o pid,pgid,etime,args -p "$PID_ATUAL"
kill -INT -- "-$PID_ATUAL"
```

Espere uns 30 s e confira:

```bash
pgrep -a -f 'scripts/orchestrator.py' || printf 'nenhum orchestrator\n'
systemd-inhibit --list --no-pager | grep 'dvmm' || printf 'nenhum inhibitor dvmm\n'
tail -n 3 "$LOG_ATUAL"
printf 'containers dvmm depois: '; docker ps -aq --filter label=dvmm.rodada | wc -l
printf 'volumes dvmm depois: '; docker volume ls -q --filter label=dvmm.rodada | wc -l
```

OK se aparecer: `nenhum orchestrator`, `nenhum inhibitor dvmm`, no log
`INTERROMPIDO: Ctrl+C` e `python3 failed with exit status 130`, e as
contagens de containers e volumes iguais às de **antes** do 7a. A rodada usa
`--network none`, então não há rede da sessão para conferir.
SE FALHAR: não remova nada à mão; anote os nomes
(`docker ps -a --filter label=dvmm.rodada`) e avise o revisor.

## 8. Só para L-QEMU: piloto funcional N=1,2,4 ×2 (D10) — [ESTIMATIVA] 16 min

```bash
if [[ "$BACKEND" == "L-QEMU" ]]; then
  lancar_registrado "piloto_qemu" --backend L-QEMU --categoria piloto \
    --resource-saver inativo --niveis 1 2 4 --repeticoes 2
else
  printf 'Não se aplica a %s.\n' "$BACKEND"
fi
```

```bash
while ps -p "$PID_ATUAL" >/dev/null 2>&1; do sleep 60; done; date '+terminou %H:%M:%S'
tail -n 5 "$LOG_ATUAL"
```

OK se aparecer: `Teste funcional encerrado` sem `ATENCAO: … FALHA`.
SE FALHAR: preserve e avise o revisor antes da sessão L-QEMU.

## 9. Manifesto de imagens — [ESTIMATIVA] 1 min

```bash
cd "$REPO"
mkdir -p dados/manifestos
python3 -B scripts/manifesto_imagens.py --saida "dados/manifestos/manifesto_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
```

OK se aparecer: `Manifesto: …` e `SHA-256: …`, sem `ERRO`.
SE FALHAR: pare.

## 10. Worktree limpa

```bash
git -C "$REPO" status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `0`. SE FALHAR: não lance; mostre `git status --short`.

## 11. Lançar a sessão K — [ESTIMATIVA] 1h45 a 1h50 por sessão

Troque só o número na primeira linha (1, 2, 3 ou 4):

```bash
K=1
BACKEND_K="$(backend_sessao "$K")"
printf 'Sessão %s: backend %s, semente %s, ordem %s\n' "$K" "$BACKEND_K" "$((S + K))" "$ORDEM"
read -r -p "Docker Desktop está em $BACKEND_K, Resource Saver inativo e print salvo? [s/N] " CONFIRMA
if [[ "$CONFIRMA" == s && "$BACKEND_K" == "$BACKEND" \
      && -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  lancar_registrado "sessao-$K" --backend "$BACKEND_K" --categoria oficial \
    --resource-saver inativo --sessao-id "sessao-$K" --sequencia "$ORDEM" \
    --posicao-sessao "$K" \
    --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
    --niveis 1 2 4 --repeticoes 15 --semente "$((S + K))"
else
  printf 'PARE: confirmação negada, backend %s ≠ %s ou worktree suja.\n' "$BACKEND_K" "$BACKEND"
fi
```

OK se aparecer: `PID: …`, `Acompanhar: tail -f …` e a linha
`kill -INT -- -<PID>`. Anote o PID num papel.
SE FALHAR: `PARE` = nada foi lançado; corrija e rode de novo.

### Como acompanhar sem sobrecarga

- Acompanhe pelo celular (relógio). A cada 15–20 min, no máximo:
  `tail -n 5 "$LOG_ATUAL"`. Não use `tail -f`, `htop` nem navegador.
- Nos primeiros 2 min, um único `tail -n 5` para ver que o baseline de sessão
  passou do gate (se aparecer `Sessão oficial bloqueada…`, a sessão parou
  sozinha, sem criar containers).
- Ctrl+C neste terminal **não** atinge a sessão (ela roda em outra sessão de
  processos). Para parar de propósito, só `kill -INT -- -<PID>`.
- Fim: `ps -p "$PID_ATUAL"` não lista mais o processo e o log termina com
  `Teste funcional encerrado. Arquivos em: …`.

## 12. Verificação pós-sessão — [ESTIMATIVA] 5 min

Se o terminal foi reaberto, rode antes o bloco 2 e recupere o log com
`LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' "$(ls -t "$LOGS"/sessao-*_lancamento.txt | head -n 1)")"`.

```bash
cd "$REPO"
PASTA_SESSAO="$(sed -n 's/^Teste funcional encerrado\. Arquivos em: //p' "$LOG_ATUAL")"
printf 'Pasta: %s\n' "$PASTA_SESSAO"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("resultado:", d.get("status"), d.get("codigo"))' "$PASTA_SESSAO/resultado_sessao.json"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))["sessao"]; print("sessao:", d)' "$PASTA_SESSAO/configuracao_usada.json"
printf 'rodadas: '; find "$PASTA_SESSAO" -maxdepth 1 -type d -name 'bloco*_pos*_N*' | wc -l
(cd "$PASTA_SESSAO" && sha256sum -c --quiet SHA256SUMS) && printf 'SHA256SUMS OK\n'
python3 -B scripts/verificar_agregado_independente.py "$PASTA_SESSAO" | tail -n 2
printf 'containers dvmm: '; docker ps -aq --filter label=dvmm.rodada | wc -l
printf 'git status: '; git status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `resultado: concluida 0`, o `sessao_id` e a posição certos,
`rodadas: 45`, `SHA256SUMS OK`, `Verificadas 45 rodadas`, contagem de
containers igual à de antes e `git status: 0`.
SE FALHAR: siga "O que fazer se falhar". Não lance a próxima sessão.

## 13. Troca de backend — [PROPOSTA] com reboot limpo antes do preflight

1. Selecione o outro backend no Docker Desktop e aplique.
2. Volte ao passo 3 (fechar tudo, reboot, bloco 2, defina `BACKEND`,
   checklist, print).
3. Passo 4 (captura) e passo 5 (preflight).
4. Se for a **primeira** vez deste backend (D16): passos 6, 7, 8 (se L-QEMU)
   e 9. Se ele já foi calibrado (sessão 4): pule 6–9.
5. Passos 10 e 11.

[PROPOSTA] Entre duas sessões do mesmo backend (2→3), também reboot + passos
3, 5, 10 e 11, para todas as sessões começarem do mesmo estado.

## Cenário ABBA (A = L-DVMM, B = L-QEMU) — [ESTIMATIVA] ~10 h no total

| Ordem | O que fazer | Tempo estimado |
|---|---|---|
| Preparar L-DVMM | 3, 4, 5, 6, 7, 9, 10 | 50 min |
| Sessão 1 (L-DVMM) | 11 com `K=1`, depois 12 | 1h50 |
| Troca → L-QEMU | 13 completo (inclui 6, 7, 8, 9) | 1h10 |
| Sessão 2 (L-QEMU) | 11 com `K=2`, 12 | 1h50 |
| Sessão 3 (L-QEMU) | [PROPOSTA] reboot, 3, 5, 10; 11 com `K=3`, 12 | 2h |
| Troca → L-DVMM | 13 (pula 6–9) | 15 min |
| Sessão 4 (L-DVMM) | 11 com `K=4`, 12 | 1h50 |

## Cenário BAAB — [ESTIMATIVA] ~10 h no total

| Ordem | O que fazer | Tempo estimado |
|---|---|---|
| Preparar L-QEMU | 3, 4, 5, 6, 7, 8, 9, 10 | 1h05 |
| Sessão 1 (L-QEMU) | 11 com `K=1`, 12 | 1h50 |
| Troca → L-DVMM | 13 completo (inclui 6, 7, 9) | 55 min |
| Sessão 2 (L-DVMM) | 11 com `K=2`, 12 | 1h50 |
| Sessão 3 (L-DVMM) | [PROPOSTA] reboot, 3, 5, 10; 11 com `K=3`, 12 | 2h |
| Troca → L-QEMU | 13 (pula 6–9) | 15 min |
| Sessão 4 (L-QEMU) | 11 com `K=4`, 12 | 1h50 |

O bloco do passo 11 recusa o lançamento se `backend_sessao K` não for o
`BACKEND` preparado; isso impede trocar a ordem do sorteio por engano.

## O que fazer se falhar

1. **Pare.** Não relance, não repita a rodada e não troque a ordem.
2. **Preserve tudo:** a pasta em `dados/`, o `lancamento_*.log` e o
   `*_lancamento.txt` em `~/campanha_logs`, os prints. Não apague containers
   nem volumes à mão.
3. Se precisar interromper uma sessão em andamento: `kill -INT -- -<PID>` uma
   vez e espere a limpeza terminar (o processo some de `ps -p <PID>`). Se o
   terminal foi fechado, o PID está em
   `~/campanha_logs/sessao-<K>_*_lancamento.txt`.
4. Registre: horário, sessão, último `tail -n 20` do log, o
   `resultado_sessao.json` e `docker ps -a --filter label=dvmm.rodada`.
5. **Avise o revisor** antes de qualquer outra ação. A primeira falha de
   saúde do Docker encerra a sessão; a reposição é uma "sessão de continuação"
   declarada, decidida depois.

## Por que esta forma de parar

Teste de 06/12/2026 com um script inofensivo no mesmo encadeamento do
launcher (`nohup env --default-signal=INT setsid systemd-inhibit … python3`),
systemd 259:

- `kill -INT <PID>`: o PID é o do `systemd-inhibit`, que ignora SIGINT
  (`SigIgn` inclui SIGINT) e não repassa o sinal. O Python não recebeu nada,
  nada terminou e o inhibitor continuou ativo.
- `kill -INT -- -<PID>`: como `setsid` torna o PID líder da sessão e do grupo,
  o sinal vai ao grupo inteiro. O Python recebeu **um** SIGINT, fez a limpeza
  simulada de 4 s sem sinal extra, terminou com 130, o `systemd-inhibit` saiu
  depois dele (o bloqueio de suspensão durou a limpeza toda) e não ficou
  processo órfão.

O teste automático do launcher usa um `systemd-inhibit` falso que faz
`exec "$@"`, por isso não detecta essa diferença.
