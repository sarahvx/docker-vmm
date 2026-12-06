# Roteiro da campanha Sysbench (Linux) — blocos únicos

Versão de 06/12/2026 ~11h40, alinhada ao [PROTOCOLO_SYSBENCH.md](PROTOCOLO_SYSBENCH.md)
(D1–D23 e Emenda 1). Substitui a versão passo a passo deste arquivo (último
commit dela: `9f680ed`) e o [roteiro_operacional_pre_k8.md](roteiro_operacional_pre_k8.md),
que ficam como histórico.

Como usar:

- **BLOCO A** é colado no terminal (não usa `exit`). Os **BLOCOS B a E** (e o
  **BLOCO P**, piloto de capacidade, seção 9.1) são
  arquivos em `~/campanha_blocos/`, idênticos aos textos abaixo. Rode-os com
  `bash ~/campanha_blocos/bloco_X.sh K` num terminal comum. **Não cole** o
  texto de B a E no terminal.
- B a E começam com `cd ~/docker-vmm` e conferem
  `~/campanha_blocos/SHA256SUMS`. Depois disso, cada etapa só roda se a
  anterior passou.
- No primeiro problema, o bloco imprime `PARE no BLOCO X, etapa "…"`, grava
  `~/campanha_logs/PARE_bloco_X_<horário>.txt` e diz o que copiar para o
  revisor. **Não rode o bloco de novo antes da resposta do revisor.**
- Ao terminar, o bloco imprime `BLOCO X CONCLUÍDO`, um resumo de 5 a 10 linhas
  para mandar pelo celular e o próximo passo. O resumo também é salvo em
  `~/campanha_logs/resumo_bloco_X_<horário>.txt`.
- O launcher é sempre chamado de dentro de `~/campanha_logs`. O `.gitignore`
  também ignora `/lancamento_*.log`; as duas proteções valem juntas.
- [ESTIMATIVA] marca tempo previsto, não medido.

## 0. Decisões vigentes

| Decisão | Resumo operacional |
|---|---|
| D17 | `--repeticoes` = número de **blocos**. Sessão oficial (emenda 3): `--niveis 1 4 16 64 --repeticoes 15` (60 rodadas). |
| D18 | Reboot limpo antes de **cada** sessão oficial e de **cada** K=8, seguido de checklist e preflight oficial. |
| D19 | S = 20261206. Sessões 1–4 usam S+1…S+4. |
| D20 | Plano de análise congelado no protocolo. |
| D21 | Só critério técnico invalida rodada. Continuação: semente S+10+k. Blocos extras: até 3 por backend, semente S+20+k. Todas as rodadas válidas entram; todas as tentativas são relatadas. Inválidas acima de 10% numa condição: parar. Último bloco iniciado só conta como concluído se as 4 rodadas (emenda 3) forem válidas. |
| D22 | Frequência e temperatura não são amostradas (limitação declarada). |
| D23 | Parar sempre com **um único** Ctrl+C (primeiro plano) ou **um único** `kill -INT -- -<PID>` (launcher) e esperar a limpeza. Nunca mandar um segundo sinal. |
| Emenda 1a | Depois do Docker Desktop "running": checklist, captura só de leitura e `sleep 300` antes do preflight de todo K=8 e de toda sessão oficial (inclusive continuação e extras). |
| Emenda 1b | O `docker run … --version` da captura fica para depois dos pilotos, junto do manifesto. |
| Emenda 2 | No máximo 2 tentativas de K=8 por backend; mitigação de tela exigida pelo checklist depois de aplicada. |
| Emenda 3 | D24: N = 1, 4, 16, 64; 15 blocos de 4 rodadas por sessão; ABBA. D25: recuperação de 30 s mantida (dados dos pilotos de capacidade). D26: logs e limpeza sem otimização. Ordem: L-QEMU calibrado primeiro, depois a tentativa 2 do L-DVMM, depois a sessão 1. |

## 1. Sorteio — FEITO

- 06/12/2026 ~11h22. O Claude Code executou o sorteio uma vez, com autorização
  explícita da Sarah no Prompt 3.
- Commit `1595086`, com S = 20261206 e **ORDEM = ABBA**.
- SHA-256 de `protocolo/sorteio_sessoes.json`:
  `ca6e47359f84f269b27699c52fad4c32e2f6e12e4ead7b5d6a1a425c3fdca125`.
- Python 3.14.4, registrado em `protocolo/sorteio_sessoes.python.txt`.

| Sessão | Backend | No Docker Desktop | Semente |
|---|---|---|---|
| 1 | L-DVMM | Docker VMM | 20261207 |
| 2 | L-QEMU | QEMU | 20261208 |
| 3 | L-QEMU | QEMU | 20261209 |
| 4 | L-DVMM | Docker VMM | 20261210 |

## 2. Sequência (emenda 3) — [ESTIMATIVA] ~12 h no total

Os pilotos de capacidade (BLOCO P) dos dois backends já foram feitos. A ordem
de preparação mudou: os **dois** backends ficam calibrados antes da sessão 1
(D16 substituída).

| Quando | O que fazer | Tempo |
|---|---|---|
| Trocar para **QEMU** antes do reboot; reboot | `bash ~/campanha_blocos/bloco_B.sh 2` → revisor → `bash ~/campanha_blocos/bloco_C.sh 2` (inclui o piloto L-QEMU de 1 bloco) | ~50 min + revisão |
| Trocar para **Docker VMM** antes do reboot; reboot | `bash ~/campanha_blocos/bloco_B.sh 1 tentativa2` → revisor → `bash ~/campanha_blocos/bloco_C.sh 1` | ~40 min + revisão |
| Reboot | `bash ~/campanha_blocos/bloco_D.sh 1` (sessão 1), e no fim `bloco_E.sh 1` | 10 min + ~2h15 |
| Trocar para **QEMU** antes do reboot; reboot | `bloco_D.sh 2`, e no fim `bloco_E.sh 2` | ~2h30 |
| Reboot | `bloco_D.sh 3`, e no fim `bloco_E.sh 3` (extras L-QEMU, se o E pedir) | ~2h30 |
| Trocar para **Docker VMM** antes do reboot; reboot | `bloco_D.sh 4`, e no fim `bloco_E.sh 4` (extras L-DVMM, se o E pedir) | ~2h25 |

O BLOCO E sempre imprime o próximo passo.

- **Continuação** (D21b, sessão incompleta): só com o ok do revisor. Faça o
  reboot no mesmo backend e rode `bash ~/campanha_blocos/bloco_D.sh K continuacao`.
  O bloco calcula os blocos restantes e a semente S+10+k.
- **Blocos extras** (D21c): só com o ok do revisor. Faça o reboot e rode
  `bash ~/campanha_blocos/bloco_D.sh K extra X`, com K = última sessão do
  backend. O bloco recusa se o total passar de 3 blocos.

## 3. Como trocar o backend no Docker Desktop

Faça a troca sempre **antes** do reboot da sessão que vai usar o novo backend.

1. Abra o Settings do Docker Desktop, na opção de VMM / Virtual Machine.
   Selecione **Docker VMM** (L-DVMM) ou **QEMU** (L-QEMU) e aplique.
   **[PENDENTE]** O Claude Code não conferiu o nome real do menu. Na primeira
   troca, anote o nome e passe ao revisor, para registrar aqui.
2. Espere o Docker Desktop terminar de aplicar. Não rode `docker` para
   conferir. Quem confere é o checklist dos BLOCOS B e D, pelos processos qemu:
   - L-DVMM: nenhum processo qemu;
   - L-QEMU: exatamente um, o `qemu-system-x86_64` do Docker Desktop.

   O orquestrador também confere e recusa a execução se o backend não bater
   com o `--backend` (D15).

## 4. BLOCO A — colar agora, antes do reboot

Ele confere os arquivos dos blocos e o sorteio, e diz se é preciso trocar o
backend. Remove o Claude Desktop se ainda estiver instalado e remove o arquivo
do repositório apt da Anthropic (só se existir; mostra o nome e pede
confirmação). Depois roda `apt update` e confere que o `dpkg -l` não lista
mais o `claude-desktop`. **Não toca em `~/.claude`.**

```bash
bloco_a() {
  local ordem backend acao repos arquivo resposta resumo=()
  printf '\n== BLOCO A: antes do reboot ==\n'
  cd ~/docker-vmm || { printf 'PARE: não achei ~/docker-vmm. Copie esta saída para o revisor.\n'; return 1; }
  if ! (cd ~/campanha_blocos && sha256sum -c --quiet SHA256SUMS); then
    printf 'PARE: os arquivos de ~/campanha_blocos não conferem com o SHA256SUMS. Copie esta saída para o revisor.\n'
    return 1
  fi
  resumo+=("arquivos dos blocos B-E conferidos (SHA256SUMS)")
  if ! (cd protocolo && sha256sum -c --quiet sorteio_sessoes.json.sha256) >/dev/null 2>&1; then
    printf 'PARE: sorteio ausente ou SHA-256 divergente. Copie esta saída para o revisor.\n'
    return 1
  fi
  ordem="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' protocolo/sorteio_sessoes.json)"
  case "$ordem" in
    ABBA) backend=L-DVMM; acao="TROCAR o Docker Desktop para Docker VMM" ;;
    BAAB) backend=L-QEMU; acao="MANTER o QEMU no Docker Desktop (não mude nada)" ;;
    *) printf 'PARE: sequência inesperada no sorteio: %s\n' "$ordem"; return 1 ;;
  esac
  resumo+=("sorteio $ordem: a sessão 1 é $backend")

  printf '\n-- Claude Desktop --\n'
  if dpkg -l | grep -qi claude-desktop; then
    dpkg -l | grep -i claude-desktop
    printf 'Vou remover o pacote (o sudo pede a senha; o apt pede confirmação: responda S).\n'
    if ! sudo apt remove --purge claude-desktop; then
      printf 'PARE: a remoção do claude-desktop falhou. Copie esta saída para o revisor.\n'
      return 1
    fi
    resumo+=("claude-desktop removido com --purge")
  else
    printf 'claude-desktop não aparece no dpkg -l.\n'
    resumo+=("claude-desktop já não estava instalado")
  fi

  printf '\n-- Repositório apt da Anthropic --\n'
  mapfile -t repos < <(grep -l -i -E 'anthropic|claude' /etc/apt/sources.list.d/* 2>/dev/null)
  if ((${#repos[@]} == 0)); then
    printf 'nenhum arquivo em /etc/apt/sources.list.d/ menciona anthropic ou claude.\n'
    resumo+=("nenhum repositório apt da Anthropic")
  fi
  for arquivo in "${repos[@]}"; do
    printf 'Arquivo: %s\n' "$arquivo"
    sed 's/^/    /' "$arquivo"
    read -r -p "Remover este arquivo? [s/N] " resposta
    if [[ "$resposta" != s && "$resposta" != S ]]; then
      printf 'PARE: arquivo mantido por decisão sua. Copie esta saída para o revisor.\n'
      return 1
    fi
    if ! sudo rm -v -- "$arquivo"; then
      printf 'PARE: não consegui remover %s. Copie esta saída para o revisor.\n' "$arquivo"
      return 1
    fi
    resumo+=("removido: $arquivo")
  done

  printf '\n-- apt update --\n'
  if ! sudo apt update; then
    printf 'PARE: apt update falhou. Copie esta saída para o revisor.\n'
    return 1
  fi
  if dpkg -l | grep -i claude-desktop; then
    printf 'PARE: claude-desktop ainda aparece no dpkg -l (linha acima). Copie esta saída para o revisor.\n'
    return 1
  fi
  resumo+=("dpkg -l | grep -i claude-desktop: vazio; ~/.claude não foi tocado")

  printf '\n==================================================\n'
  printf 'BLOCO A CONCLUÍDO (%s)\n' "$(date '+%d/%m %H:%M')"
  printf -- '- %s\n' "${resumo[@]}"
  printf 'Agora, na mão:\n'
  printf '1. %s: Settings do Docker Desktop, opção de VMM / Virtual Machine; aplique e anote o nome real do menu.\n' "$acao"
  printf '2. Feche VS Code, Claude Code, navegador e tudo o mais. Reboot.\n'
  printf '3. Depois do login: abra o Docker Desktop, espere "running", abra UM terminal e rode:\n'
  printf '   bash ~/campanha_blocos/bloco_B.sh 1\n'
  printf '==================================================\n'
}
bloco_a
```

OK se aparecer: `BLOCO A CONCLUÍDO`, com `sorteio ABBA: a sessão 1 é L-DVMM`
e a instrução `TROCAR o Docker Desktop para Docker VMM`.
SE FALHAR: a linha `PARE: …` diz o motivo. Copie a saída para o revisor e não
faça o reboot.

## 5. Arquivos dos blocos

`~/campanha_blocos/` tem 5 arquivos e o `SHA256SUMS`:

```text
9d1fe166e94b54df7065ec229a9947bca7989743b3609491f66150bbced8158c  bloco_B.sh
dd61cfe613859d721e3b9289656bdc2fc9bb536ab9fa0438767d5639205ccbad  bloco_C.sh
c3246c6fc9cd7637ff75e6653fd8e70e1732b0ad8eb9e83a63340904d21dd728  bloco_D.sh
d6199c93c9350272c07da2dce2a5dedae50a9f50f53b00412fb8a2994145f773  bloco_E.sh
2b4877df0d71f8a6341cf4a232c33a53a9471ab7a59cc1b827a370bfcbbb58d6  bloco_P.sh
```

Para conferir à mão: `(cd ~/campanha_blocos && sha256sum -c SHA256SUMS)`.
OK se aparecer: cinco linhas `OK`. SE FALHAR: não rode nenhum bloco; avise o
revisor.

Os testes com stubs ficam em `~/campanha_blocos_testes/`, fora do repositório:
a fonte, `stubs.py`, `teste_blocos.py` e o resultado.

## 6. BLOCO B — `bash ~/campanha_blocos/bloco_B.sh K` (ou `K tentativa2`)

Depois do reboot, com o Docker Desktop aberto e "running" e um só terminal.
K é a sessão que o backend abre: **1** para o L-DVMM e **2** para o L-QEMU no
ABBA.

O bloco faz, em ordem:

1. checklist automático: backend pelos processos qemu, carregador, `balanced`,
   sem suspensão, vboxdrv parado (o próprio bloco roda
   `sudo systemctl stop vboxdrv.service` se estiver ativo), claude-desktop
   ausente, nenhum editor/agente/navegador, `docker info` respondendo e
   worktree limpa;
2. captura só de leitura;
3. `sleep 300`, com contagem a cada 60 s;
4. preflight oficial;
5. K=8 pelo launcher;
6. `calibrar_baseline.py`;
7. impressão da tabela das 6 métricas e do LOO. **Para aqui.**

OK se aparecer: `BLOCO B CONCLUÍDO` e `LOO: 0/8 reprovadas`. Mande a tabela ao
revisor **antes** de aprovar.
SE FALHAR: siga o que o `PARE` diz. Não repita o K=8 sem o revisor: o bloco
recusa se o K=8 daquele backend já foi lançado.

**Tentativa 2 (emenda 2).** Se o LOO reprovar, o bloco grava
`~/campanha_logs/calibracao_reprovada_<backend>_t1.txt` e para. Mande a tabela
ao revisor, investigue a causa, faça o reboot e rode
`bash ~/campanha_blocos/bloco_B.sh K tentativa2`. O bloco só aceita se a
proposta da tentativa 1 do mesmo backend existir, conferir com o `.sha256` e
tiver LOO maior que 0. Ele grava `k8_<backend>_t2_*` e `proposta_<backend>_t2.txt`
sem tocar nos arquivos da tentativa 1. `tentativa3` é recusada. Se a 2ª também
reprovar: PARE a campanha e reavalie com o revisor.

**Mitigação de tela (emenda 2, desligada até a Sarah aplicar).** Enquanto
`~/campanha_logs/mitigacao_tela.txt` não existir, o checklist só avisa. Depois
que o bloco "Mitigação de tela" (seção 6.1) for colado uma vez, todo
checklist (B, C e D, nos dois backends) exige `idle-delay 0`,
`lock-enabled false` e `idle-dim false`.

### 6.1 Mitigação de tela — colar uma vez, se a Sarah aprovar (sem sudo)

```text
mitigacao_tela() {
  local f=~/campanha_logs/mitigacao_tela.txt k
  local chaves=("org.gnome.desktop.session idle-delay" "org.gnome.desktop.screensaver lock-enabled" "org.gnome.settings-daemon.plugins.power idle-dim")
  mkdir -p ~/campanha_logs
  if [[ ! -e "$f" ]]; then
    { printf 'mitigacao_tela (emenda 2) aplicada em %s\nvalores ANTES:\n' "$(date --iso-8601=seconds)"
      for k in "${chaves[@]}"; do printf '  %s = %s\n' "$k" "$(gsettings get $k)"; done; } >"$f"
  fi
  gsettings set org.gnome.desktop.session idle-delay 0
  gsettings set org.gnome.desktop.screensaver lock-enabled false
  gsettings set org.gnome.settings-daemon.plugins.power idle-dim false
  printf 'valores DEPOIS:\n' | tee -a "$f"
  for k in "${chaves[@]}"; do printf '  %s = %s\n' "$k" "$(gsettings get $k)" | tee -a "$f"; done
}
mitigacao_tela
```

OK se aparecer: `valores DEPOIS:` com `uint32 0`, `false` e `false`.
SE FALHAR: copie a saída para o revisor. Para desfazer depois da campanha:
`gsettings reset org.gnome.desktop.session idle-delay`,
`gsettings reset org.gnome.desktop.screensaver lock-enabled` e
`gsettings reset org.gnome.settings-daemon.plugins.power idle-dim`.

```bash
#!/usr/bin/env bash
# Campanha Sysbench (Linux) — BLOCO B: checklist, captura só de leitura, espera de 300 s, preflight, K=8 e tabela da proposta. Para antes da aprovação.
# Uso: bash ~/campanha_blocos/bloco_B.sh K        (K = sessão que este backend abre)
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos confere este arquivo, que é idêntico ao
# bloco do protocolo/roteiro_manual_campanha.md.
BLOCO=B
set -u

REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
BLOCOS="$HOME/campanha_blocos"
INICIO="$(date +%Y%m%d_%H%M%S)"
ETAPA="início"
RESUMO=()
# Emenda 3 (D24): níveis oficiais e blocos por sessão.
NIVEIS_OFICIAIS=(1 4 16 64)
BLOCOS_SESSAO=15
mkdir -p "$LOGS/prints"

etapa() { ETAPA="$*"; printf '\n== [%s] %s ==\n' "$(date +%H:%M:%S)" "$*"; }
nota() { RESUMO+=("$*"); printf 'OK: %s\n' "$*"; }

pare() {
  local arquivo="$LOGS/PARE_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'PARE no BLOCO %s, etapa "%s" (%s)\n' "$BLOCO" "$ETAPA" "$(date '+%d/%m %H:%M:%S')"
    printf 'Motivo: %s\n' "$*"
    if ((${#RESUMO[@]})); then printf 'Já tinha passado:\n'; printf '  - %s\n' "${RESUMO[@]}"; fi
  } | tee "$arquivo"
  printf '\nCopie para o revisor a saída desde a etapa "%s" e o arquivo:\n  %s\n' "$ETAPA" "$arquivo"
  printf 'Não rode este bloco de novo antes da resposta do revisor. Não mande sinais, não apague nada.\n'
}

concluido() {
  local arquivo="$LOGS/resumo_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'BLOCO %s CONCLUÍDO (%s)\n' "$BLOCO" "$(date '+%d/%m %H:%M')"
    printf -- '- %s\n' "${RESUMO[@]}"
    printf 'Próximo: %s\n' "$*"
  } >"$arquivo"
  printf '\n==================================================\n'
  cat "$arquivo"
  printf '==================================================\n(resumo salvo em %s)\n' "$arquivo"
}

confirmar() {
  local resposta
  read -r -p "$1 [s/N] " resposta
  [[ "$resposta" == s || "$resposta" == S ]]
}

conferir_blocos() {
  etapa "Conferir os arquivos dos blocos (SHA256SUMS)"
  if ! (cd "$BLOCOS" && sha256sum -c --quiet SHA256SUMS); then
    pare "SHA256SUMS de $BLOCOS não confere: algum bloco foi alterado"
    return 1
  fi
  printf 'blocos íntegros\n'
}

carregar_sorteio() {
  local arquivo="$REPO/protocolo/sorteio_sessoes.json"
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet sorteio_sessoes.json.sha256) >/dev/null 2>&1; then
    pare "sorteio ausente ou SHA-256 divergente"
    return 1
  fi
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' "$arquivo")"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' "$arquivo")"
  SHA_SORTEIO="$(sha256sum "$arquivo" | cut -d' ' -f1)"
  if [[ "$S" != 20261206 || ( "$ORDEM" != ABBA && "$ORDEM" != BAAB ) ]]; then
    pare "sorteio inesperado: S=$S ORDEM=$ORDEM"
    return 1
  fi
}

backend_sessao() {
  case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac
}

nome_no_docker_desktop() {
  case "$1" in L-DVMM) echo "Docker VMM" ;; L-QEMU) echo "QEMU" ;; *) echo "?" ;; esac
}

ler_sessao() {
  if [[ ! "${1:-}" =~ ^[1-4]$ ]]; then
    pare "informe o número da sessão (1 a 4), por exemplo: bash $0 1"
    return 1
  fi
  K="$1"
  BACKEND="$(backend_sessao "$K")"
  printf 'Sessão %s de %s: backend %s (%s no Docker Desktop); S=%s\n' \
    "$K" "$ORDEM" "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")" "$S"
}

worktree_limpa() {
  [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]
}

proposta_integra() {
  # A proposta existe e o .sha256 dela confere.
  [[ -n "${1:-}" && -f "$1" ]] && (cd "$(dirname "$1")" && sha256sum -c --quiet "$(basename "$1").sha256") >/dev/null 2>&1
}

loo_da_proposta() {
  # Imprime "reprovadas total" do leave-one-out da proposta.
  python3 -c 'import json,sys; l=json.load(open(sys.argv[1]))["leave_one_out"]; print(l["reprovadas"], l["total"])' "$1" 2>/dev/null
}

conferir_mitigacao_tela() {
  # Emenda 2: só vale depois que a operadora aplica a mitigação (o arquivo
  # $LOGS/mitigacao_tela.txt existe). A partir daí, todo checklist a exige.
  [[ -f "$LOGS/mitigacao_tela.txt" ]] || { MITIGACAO="NÃO aplicada"; return 0; }
  local v1 v2 v3
  v1="$(gsettings get org.gnome.desktop.session idle-delay 2>/dev/null)"
  v2="$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null)"
  v3="$(gsettings get org.gnome.settings-daemon.plugins.power idle-dim 2>/dev/null)"
  if [[ "$v1" == "uint32 0" && "$v2" == false && "$v3" == false ]]; then
    MITIGACAO="ativa"
    return 0
  fi
  MITIGACAO="QUEBRADA (idle-delay=$v1 lock-enabled=$v2 idle-dim=$v3)"
  return 1
}

conferir_backend_processos() {
  # L-DVMM: nenhum processo qemu. L-QEMU: exatamente um, o do Docker Desktop.
  local qemus n_qemu
  qemus="$(pgrep -a qemu || true)"
  n_qemu="$(printf '%s' "$qemus" | grep -c . || true)"
  case "$BACKEND" in
    L-DVMM) [[ "$n_qemu" -eq 0 ]] ;;
    L-QEMU) [[ "$n_qemu" -eq 1 && "$qemus" == *qemu-system*docker-desktop* ]] ;;
    *) return 1 ;;
  esac
}

checklist() {
  etapa "Checklist ($BACKEND)"
  local falhas=() valor abertos
  valor="$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -n 1)"
  [[ "$valor" == 1 ]] || falhas+=("carregador não está ligado (online=$valor)")
  valor="$(powerprofilesctl get 2>/dev/null)"
  [[ "$valor" == balanced ]] || falhas+=("perfil de energia '$valor' (esperado balanced)")
  valor="$(gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 2>/dev/null)"
  [[ "$valor" == "'nothing'" ]] || falhas+=("suspensão automática na tomada = $valor (esperado 'nothing')")
  if dpkg -l 2>/dev/null | grep -qi claude-desktop; then
    falhas+=("claude-desktop aparece no dpkg -l (rode o BLOCO A)")
  fi
  if [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" == active ]]; then
    printf 'vboxdrv ativo: vou parar com sudo (pode pedir a sua senha).\n'
    sudo systemctl stop vboxdrv.service || true
  fi
  [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" != active ]] || falhas+=("vboxdrv continua ativo")
  if lsmod | grep -qE '^vbox'; then
    falhas+=("módulo vbox carregado: $(lsmod | grep -E '^vbox' | cut -d' ' -f1 | tr '\n' ' ')")
  fi
  abertos="$(pgrep -a -x -i 'code|code-insiders|cursor|claude|claude-desktop|codex|copilot|firefox|firefox-bin|chrome|chromium|brave|discord|slack|virtualbox|virtualboxvm|vboxsvc|vboxheadless' || true)"
  if [[ -n "$abertos" ]]; then
    falhas+=("programas abertos: $(printf '%s\n' "$abertos" | awk '{print $2}' | sort -u | tr '\n' ' ')")
  fi
  worktree_limpa || falhas+=("worktree suja: $(git -C "$REPO" status --short | head -n 5 | tr '\n' ' ')")
  timeout 60 docker info >/dev/null 2>&1 || falhas+=("o Docker não respondeu ao 'docker info' (Docker Desktop está running?)")
  conferir_backend_processos || falhas+=("processos qemu não batem com $BACKEND: $(pgrep -a qemu | cut -c1-90 | tr '\n' ' ' || true)")
  conferir_mitigacao_tela || falhas+=("mitigação de tela aplicada antes, mas $MITIGACAO (esperado 0, false, false)")
  if [[ "$MITIGACAO" == "NÃO aplicada" ]]; then
    printf 'AVISO: mitigação de tela (emenda 2) NÃO aplicada: a tela pode apagar e bloquear durante a medição.\n'
  fi
  if ((${#falhas[@]})); then
    printf 'FALHOU: %s\n' "${falhas[@]}"
    pare "checklist com ${#falhas[@]} falha(s): $(printf '%s; ' "${falhas[@]}")"
    return 1
  fi
  nota "checklist OK: $BACKEND confirmado pelos processos, carregador, balanced, sem suspensão, vboxdrv parado, sem agentes, worktree limpa; mitigação de tela $MITIGACAO"
}

captura_leitura() {
  etapa "Captura do ambiente, só leitura (emenda 1b)"
  CAPTURA="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
  {
    printf 'capturado_em=%s backend_declarado=%s bloco=%s\n' "$(date --iso-8601=seconds)" "$BACKEND" "$BLOCO"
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
    # index não quebra com campo ausente (a imagem só tem ENTRYPOINT; PARE de 06/12 12:02).
    docker image inspect --format 'Id={{.Id}} Entrypoint={{json (index .Config "Entrypoint")}}' dockervmm-benchmark:1.0
    docker image inspect --format 'Cmd={{json (index .Config "Cmd")}}' dockervmm-benchmark:1.0 || printf 'Cmd=indisponível\n'
  } >"$CAPTURA" 2>&1
  grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$CAPTURA"
  if ! grep -q 'Operating System: Docker Desktop' "$CAPTURA" \
     || ! grep -q 'CPUs: 4$' "$CAPTURA" || ! grep -q '^Id=sha256:' "$CAPTURA"; then
    pare "captura incompleta (esperado Docker Desktop, CPUs: 4 e a imagem); arquivo: $CAPTURA"
    return 1
  fi
  nota "captura só de leitura: $CAPTURA"
}

espera_assentamento() {
  etapa "Espera de assentamento de 300 s (emenda 1a)"
  printf 'NÃO toque no notebook até o preflight começar.\n'
  local restante=300
  while ((restante > 0)); do
    printf '  faltam %3d s (%s)\n' "$restante" "$(date +%H:%M:%S)"
    sleep 60
    restante=$((restante - 60))
  done
  nota "espera de assentamento de 300 s cumprida ($(date +%H:%M))"
}

preflight() {
  etapa "Preflight oficial"
  mkdir -p "$REPO/dados/preflight"
  local destino="$REPO/dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/preflight_ambiente.py --modo oficial \
    --resource-saver inativo --saida "$destino" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || ! grep -q '^Resultado: PASS$' <<<"$saida"; then
    pare "preflight sem PASS (código $codigo); relatório: $destino"
    return 1
  fi
  nota "preflight oficial PASS: $(basename "$destino")"
}

lancar() {
  # Uso: lancar ROTULO argumentos-do-launcher...  (sempre a partir de $LOGS)
  local rotulo="$1" saida
  shift
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "o launcher recusou o comando"
    return 1
  fi
  LANCAMENTO="$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  printf '%s\n' "$saida" | tee "$LANCAMENTO"
  PID_ATUAL="$(sed -n 's/^PID: //p' <<<"$saida")"
  LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' <<<"$saida")"
  if [[ ! "$PID_ATUAL" =~ ^[0-9]+$ || -z "$LOG_ATUAL" ]]; then
    pare "não consegui ler o PID e o log na saída do launcher"
    return 1
  fi
}

esperar_fim() {
  # Uso: esperar_fim PID LIMITE_EM_SEGUNDOS. Só espera; nunca manda sinal.
  local pid="$1" limite="$2" decorrido=0
  while kill -0 "$pid" 2>/dev/null; do
    if ((decorrido >= limite)); then return 1; fi
    sleep 30
    decorrido=$((decorrido + 30))
    if ((decorrido % 600 == 0)); then printf '  ainda rodando (%d min)\n' $((decorrido / 60)); fi
  done
}

contar_recursos() {
  # Imprime "containers volumes redes" com o rótulo dvmm.rodada.
  local tipo saida contagens=()
  for tipo in "ps -aq" "volume ls -q" "network ls -q"; do
    # shellcheck disable=SC2086
    saida="$(docker $tipo --filter label=dvmm.rodada 2>&1)" || { printf 'ERRO'; return 1; }
    contagens+=("$(printf '%s' "$saida" | grep -c . || true)")
  done
  printf '%s %s %s' "${contagens[@]}"
}

pasta_da_sessao() {
  # Imprime a pasta oficial cujo sessao_id é $1 (só se houver exatamente uma).
  python3 - "$REPO/dados/oficial/testes_basicos" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
achadas = []
for conf in sorted(base.glob("*/configuracao_usada.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") == alvo:
        achadas.append(conf.parent)
if len(achadas) == 1:
    print(achadas[0])
sys.exit(0 if len(achadas) == 1 else 1)
PY
}

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

mostrar_tabela() {
  # Tabela das 6 métricas e LOO. Retorna 0 só com K=8 e LOO 0/8.
  python3 - "$1" <<'PY'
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
print(f"Backend {p.get('backend')}  K={len(m)}")
print("Métrica | mínimo | média | máximo | limite | folga")
for nome, chave, campo, sentido in campos:
    v = [item[chave] for item in m]
    folga = lim[campo] - max(v) if sentido == "sup" else min(v) - lim[campo]
    print(f"{nome} | {min(v):.3f} | {sum(v)/len(v):.3f} | {max(v):.3f} | {lim[campo]:.3f} | {folga:.3f}")
loo = p["leave_one_out"]
print(f"LOO: {loo['reprovadas']}/{loo['total']} reprovadas")
sys.exit(0 if len(m) == 8 and loo["reprovadas"] == 0 and loo["total"] == 8 else 1)
PY
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  carregar_sorteio || return 1
  ler_sessao "${1:-}" || return 1
  local tentativa=1 sufixo="" proposta_t1 loo
  case "${2:-}" in
    "") ;;
    tentativa2) tentativa=2; sufixo="_t2" ;;
    *)
      pare "argumento '${2}' inválido. Só existe 'tentativa2': a emenda 2 permite no máximo 2 tentativas de K=8 por backend; depois da 2ª reprovada, PARE e reavalie com o revisor"
      return 1 ;;
  esac

  etapa "Conferências antes de começar (K=8 de $BACKEND, tentativa $tentativa)"
  if [[ -e "$REPO/config/limiares_${BACKEND}.json" ]]; then
    pare "$BACKEND já tem calibração ativa; o BLOCO B não se aplica (vá para o BLOCO D)"
    return 1
  fi
  if ((tentativa == 1)); then
    if [[ -e "$LOGS/proposta_${BACKEND}.txt" ]] || compgen -G "$LOGS/k8_${BACKEND}_*_lancamento.txt" >/dev/null; then
      pare "o K=8 de $BACKEND já foi lançado antes; se ele foi reprovado no LOO, use: bash ~/campanha_blocos/bloco_B.sh $K tentativa2"
      return 1
    fi
  else
    proposta_t1="$(cat "$LOGS/proposta_${BACKEND}.txt" 2>/dev/null)"
    if ! proposta_integra "$proposta_t1"; then
      pare "a tentativa2 exige a tentativa 1 de $BACKEND com a proposta íntegra (proposta_${BACKEND}.txt e o .sha256 dela)"
      return 1
    fi
    loo="$(loo_da_proposta "$proposta_t1")"
    if [[ ! "$loo" =~ ^[0-9]+\ [0-9]+$ ]] || ((${loo%% *} == 0)); then
      pare "a tentativa 1 de $BACKEND não está reprovada no LOO (${loo:-ilegível}): a tentativa2 não se aplica"
      return 1
    fi
    if [[ -e "$LOGS/proposta_${BACKEND}_t2.txt" ]] || compgen -G "$LOGS/k8_${BACKEND}_t2_*_lancamento.txt" >/dev/null; then
      pare "a tentativa 2 de $BACKEND já foi lançada; não existe tentativa 3 (emenda 2): reavalie com o revisor"
      return 1
    fi
    nota "tentativa 2 (emenda 2): a tentativa 1 está reprovada, LOO ${loo%% *}/${loo##* } ($(basename "$proposta_t1"), SHA-256 $(sha256sum "$proposta_t1" | cut -c1-16)…)"
  fi
  confirmar "O Docker Desktop está aberto, 'running', com $(nome_no_docker_desktop "$BACKEND") selecionado?" \
    || { pare "Docker Desktop não confirmado pela operadora"; return 1; }
  confirmar "Carregador ligado, tampa ABERTA, Resource Saver INATIVO e print salvo em $LOGS/prints?" \
    || { pare "condições manuais não confirmadas"; return 1; }
  nota "sessão $K ($ORDEM) abre $BACKEND; condições manuais confirmadas"

  checklist || return 1
  captura_leitura || return 1
  espera_assentamento || return 1
  preflight || return 1

  etapa "K=8: 8 baselines de 60 s, sem containers (~10 min). Não toque no notebook."
  if ! worktree_limpa; then pare "worktree suja antes do K=8"; return 1; fi
  lancar "k8_${BACKEND}${sufixo}" --backend "$BACKEND" --categoria piloto \
    --resource-saver inativo --somente-baseline 8 || return 1
  if ! esperar_fim "$PID_ATUAL" 3600; then
    pare "o K=8 ainda roda depois de 60 min; NÃO mande sinal; espere e avise o revisor"
    return 1
  fi
  tail -n 5 "$LOG_ATUAL"
  PASTA_K8="$(sed -n 's/^Baselines coletados em: //p' "$LOG_ATUAL" | tail -n 1)"
  if [[ -z "$PASTA_K8" || ! -d "$PASTA_K8" ]] || grep -q 'failed with exit status' "$LOG_ATUAL"; then
    pare "o K=8 não terminou bem (veja o log: $LOG_ATUAL)"
    return 1
  fi
  if ! python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("resultado:", d.get("status"), d.get("codigo"), d.get("baselines_coletados")); sys.exit(0 if (d.get("status"), d.get("codigo"), d.get("baselines_coletados")) == ("concluida", 0, 8) else 1)' "$PASTA_K8/resultado_sessao.json"; then
    pare "resultado do K=8 diferente de 'concluida 0 8': $PASTA_K8/resultado_sessao.json"
    return 1
  fi
  nota "K=8 concluído: $PASTA_K8"

  etapa "Proposta de calibração (só escreve em config/propostas/)"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/calibrar_baseline.py --backend "$BACKEND" --diretorio "$PASTA_K8" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  PROPOSTA="$(sed -n 's/^Proposta de calibração salva em: //p' <<<"$saida")"
  if ((codigo != 0)) || [[ ! -f "$PROPOSTA" ]]; then
    pare "calibrar_baseline.py falhou (código $codigo)"
    return 1
  fi
  printf '%s\n' "$PROPOSTA" >"$LOGS/proposta_${BACKEND}${sufixo}.txt"
  nota "proposta: $PROPOSTA (SHA-256 $(sha256sum "$PROPOSTA" | cut -c1-16)…)"

  etapa "Tabela para o revisor (6 métricas + LOO)"
  if ! mostrar_tabela "$PROPOSTA"; then
    {
      printf 'CALIBRAÇÃO REPROVADA (emenda 2): %s, tentativa %s, %s\n' "$BACKEND" "$tentativa" "$(date --iso-8601=seconds)"
      printf 'proposta: %s\nSHA-256: %s\nK=8: %s\nLOO: %s\n' "$PROPOSTA" "$(sha256sum "$PROPOSTA" | cut -d' ' -f1)" "$PASTA_K8" "$(loo_da_proposta "$PROPOSTA")"
      printf 'Dados e proposta preservados; esta proposta nunca será aprovada.\n'
    } >"$LOGS/calibracao_reprovada_${BACKEND}_t${tentativa}.txt"
    if ((tentativa == 1)); then
      pare "calibração REPROVADA (LOO diferente de 0/8 ou K diferente de 8; D2, emenda 2). NÃO aprove. Mande a tabela ao revisor, investigue a causa, faça o reboot e rode: bash ~/campanha_blocos/bloco_B.sh $K tentativa2"
    else
      pare "a 2ª tentativa também foi REPROVADA (emenda 2). PARE a campanha e reavalie com o revisor; não existe tentativa 3"
    fi
    return 1
  fi
  nota "K=8 (tentativa $tentativa) e LOO 0/8; tabela impressa acima"
  concluido "mande a TABELA acima ao revisor. NÃO aprove ainda. Com o ok do revisor: bash ~/campanha_blocos/bloco_C.sh $K"
}

principal "$@"
```

## 7. BLOCO C — `bash ~/campanha_blocos/bloco_C.sh K`

Depois do ok do revisor, no mesmo boot do BLOCO B e com o mesmo K. O bloco usa
a proposta da última tentativa (`proposta_<backend>_t2.txt`, se existir) e
recusa se ela não tiver LOO 0/8 (emenda 2). Depois faz:

1. checklist;
2. aprovação com `--aprovador "Sarah Ferreira"` (nunca `--substituir`);
3. **piloto 1**: Ctrl+C real em primeiro plano. Aperte Ctrl+C **uma vez**
   logo depois de `Todos os 1 na barreira. Soltando...`. O código 130 é o
   esperado, e o bloco continua;
4. **piloto 2**: pelo launcher. O bloco espera o início da carga no log e
   manda **um** `kill -INT -- -PID`;
5. em cada piloto, confere `sinal_recebido SIGINT` e que não sobraram
   containers, volumes ou redes `dvmm`;
6. só no L-QEMU: piloto funcional de 1 bloco com N = 1, 4, 16, 64 (D10, emenda 3);
7. manifesto;
8. `docker run … --version`, anexado à captura. **Para aqui.**

OK se aparecer: `BLOCO C CONCLUÍDO`. O próximo passo é o reboot e o BLOCO D.
SE FALHAR: siga o `PARE`. Nunca mande um segundo sinal.

```bash
#!/usr/bin/env bash
# Campanha Sysbench (Linux) — BLOCO C: aprovação (depois do ok do revisor), pilotos de parada, piloto L-QEMU de 1 bloco (só L-QEMU), manifesto e versão do Sysbench.
# Uso: bash ~/campanha_blocos/bloco_C.sh K        (mesmo K do BLOCO B)
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos confere este arquivo, que é idêntico ao
# bloco do protocolo/roteiro_manual_campanha.md.
BLOCO=C
set -u

REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
BLOCOS="$HOME/campanha_blocos"
INICIO="$(date +%Y%m%d_%H%M%S)"
ETAPA="início"
RESUMO=()
# Emenda 3 (D24): níveis oficiais e blocos por sessão.
NIVEIS_OFICIAIS=(1 4 16 64)
BLOCOS_SESSAO=15
mkdir -p "$LOGS/prints"

etapa() { ETAPA="$*"; printf '\n== [%s] %s ==\n' "$(date +%H:%M:%S)" "$*"; }
nota() { RESUMO+=("$*"); printf 'OK: %s\n' "$*"; }

pare() {
  local arquivo="$LOGS/PARE_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'PARE no BLOCO %s, etapa "%s" (%s)\n' "$BLOCO" "$ETAPA" "$(date '+%d/%m %H:%M:%S')"
    printf 'Motivo: %s\n' "$*"
    if ((${#RESUMO[@]})); then printf 'Já tinha passado:\n'; printf '  - %s\n' "${RESUMO[@]}"; fi
  } | tee "$arquivo"
  printf '\nCopie para o revisor a saída desde a etapa "%s" e o arquivo:\n  %s\n' "$ETAPA" "$arquivo"
  printf 'Não rode este bloco de novo antes da resposta do revisor. Não mande sinais, não apague nada.\n'
}

concluido() {
  local arquivo="$LOGS/resumo_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'BLOCO %s CONCLUÍDO (%s)\n' "$BLOCO" "$(date '+%d/%m %H:%M')"
    printf -- '- %s\n' "${RESUMO[@]}"
    printf 'Próximo: %s\n' "$*"
  } >"$arquivo"
  printf '\n==================================================\n'
  cat "$arquivo"
  printf '==================================================\n(resumo salvo em %s)\n' "$arquivo"
}

confirmar() {
  local resposta
  read -r -p "$1 [s/N] " resposta
  [[ "$resposta" == s || "$resposta" == S ]]
}

conferir_blocos() {
  etapa "Conferir os arquivos dos blocos (SHA256SUMS)"
  if ! (cd "$BLOCOS" && sha256sum -c --quiet SHA256SUMS); then
    pare "SHA256SUMS de $BLOCOS não confere: algum bloco foi alterado"
    return 1
  fi
  printf 'blocos íntegros\n'
}

carregar_sorteio() {
  local arquivo="$REPO/protocolo/sorteio_sessoes.json"
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet sorteio_sessoes.json.sha256) >/dev/null 2>&1; then
    pare "sorteio ausente ou SHA-256 divergente"
    return 1
  fi
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' "$arquivo")"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' "$arquivo")"
  SHA_SORTEIO="$(sha256sum "$arquivo" | cut -d' ' -f1)"
  if [[ "$S" != 20261206 || ( "$ORDEM" != ABBA && "$ORDEM" != BAAB ) ]]; then
    pare "sorteio inesperado: S=$S ORDEM=$ORDEM"
    return 1
  fi
}

backend_sessao() {
  case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac
}

nome_no_docker_desktop() {
  case "$1" in L-DVMM) echo "Docker VMM" ;; L-QEMU) echo "QEMU" ;; *) echo "?" ;; esac
}

ler_sessao() {
  if [[ ! "${1:-}" =~ ^[1-4]$ ]]; then
    pare "informe o número da sessão (1 a 4), por exemplo: bash $0 1"
    return 1
  fi
  K="$1"
  BACKEND="$(backend_sessao "$K")"
  printf 'Sessão %s de %s: backend %s (%s no Docker Desktop); S=%s\n' \
    "$K" "$ORDEM" "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")" "$S"
}

worktree_limpa() {
  [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]
}

proposta_integra() {
  # A proposta existe e o .sha256 dela confere.
  [[ -n "${1:-}" && -f "$1" ]] && (cd "$(dirname "$1")" && sha256sum -c --quiet "$(basename "$1").sha256") >/dev/null 2>&1
}

loo_da_proposta() {
  # Imprime "reprovadas total" do leave-one-out da proposta.
  python3 -c 'import json,sys; l=json.load(open(sys.argv[1]))["leave_one_out"]; print(l["reprovadas"], l["total"])' "$1" 2>/dev/null
}

conferir_mitigacao_tela() {
  # Emenda 2: só vale depois que a operadora aplica a mitigação (o arquivo
  # $LOGS/mitigacao_tela.txt existe). A partir daí, todo checklist a exige.
  [[ -f "$LOGS/mitigacao_tela.txt" ]] || { MITIGACAO="NÃO aplicada"; return 0; }
  local v1 v2 v3
  v1="$(gsettings get org.gnome.desktop.session idle-delay 2>/dev/null)"
  v2="$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null)"
  v3="$(gsettings get org.gnome.settings-daemon.plugins.power idle-dim 2>/dev/null)"
  if [[ "$v1" == "uint32 0" && "$v2" == false && "$v3" == false ]]; then
    MITIGACAO="ativa"
    return 0
  fi
  MITIGACAO="QUEBRADA (idle-delay=$v1 lock-enabled=$v2 idle-dim=$v3)"
  return 1
}

conferir_backend_processos() {
  # L-DVMM: nenhum processo qemu. L-QEMU: exatamente um, o do Docker Desktop.
  local qemus n_qemu
  qemus="$(pgrep -a qemu || true)"
  n_qemu="$(printf '%s' "$qemus" | grep -c . || true)"
  case "$BACKEND" in
    L-DVMM) [[ "$n_qemu" -eq 0 ]] ;;
    L-QEMU) [[ "$n_qemu" -eq 1 && "$qemus" == *qemu-system*docker-desktop* ]] ;;
    *) return 1 ;;
  esac
}

checklist() {
  etapa "Checklist ($BACKEND)"
  local falhas=() valor abertos
  valor="$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -n 1)"
  [[ "$valor" == 1 ]] || falhas+=("carregador não está ligado (online=$valor)")
  valor="$(powerprofilesctl get 2>/dev/null)"
  [[ "$valor" == balanced ]] || falhas+=("perfil de energia '$valor' (esperado balanced)")
  valor="$(gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 2>/dev/null)"
  [[ "$valor" == "'nothing'" ]] || falhas+=("suspensão automática na tomada = $valor (esperado 'nothing')")
  if dpkg -l 2>/dev/null | grep -qi claude-desktop; then
    falhas+=("claude-desktop aparece no dpkg -l (rode o BLOCO A)")
  fi
  if [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" == active ]]; then
    printf 'vboxdrv ativo: vou parar com sudo (pode pedir a sua senha).\n'
    sudo systemctl stop vboxdrv.service || true
  fi
  [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" != active ]] || falhas+=("vboxdrv continua ativo")
  if lsmod | grep -qE '^vbox'; then
    falhas+=("módulo vbox carregado: $(lsmod | grep -E '^vbox' | cut -d' ' -f1 | tr '\n' ' ')")
  fi
  abertos="$(pgrep -a -x -i 'code|code-insiders|cursor|claude|claude-desktop|codex|copilot|firefox|firefox-bin|chrome|chromium|brave|discord|slack|virtualbox|virtualboxvm|vboxsvc|vboxheadless' || true)"
  if [[ -n "$abertos" ]]; then
    falhas+=("programas abertos: $(printf '%s\n' "$abertos" | awk '{print $2}' | sort -u | tr '\n' ' ')")
  fi
  worktree_limpa || falhas+=("worktree suja: $(git -C "$REPO" status --short | head -n 5 | tr '\n' ' ')")
  timeout 60 docker info >/dev/null 2>&1 || falhas+=("o Docker não respondeu ao 'docker info' (Docker Desktop está running?)")
  conferir_backend_processos || falhas+=("processos qemu não batem com $BACKEND: $(pgrep -a qemu | cut -c1-90 | tr '\n' ' ' || true)")
  conferir_mitigacao_tela || falhas+=("mitigação de tela aplicada antes, mas $MITIGACAO (esperado 0, false, false)")
  if [[ "$MITIGACAO" == "NÃO aplicada" ]]; then
    printf 'AVISO: mitigação de tela (emenda 2) NÃO aplicada: a tela pode apagar e bloquear durante a medição.\n'
  fi
  if ((${#falhas[@]})); then
    printf 'FALHOU: %s\n' "${falhas[@]}"
    pare "checklist com ${#falhas[@]} falha(s): $(printf '%s; ' "${falhas[@]}")"
    return 1
  fi
  nota "checklist OK: $BACKEND confirmado pelos processos, carregador, balanced, sem suspensão, vboxdrv parado, sem agentes, worktree limpa; mitigação de tela $MITIGACAO"
}

captura_leitura() {
  etapa "Captura do ambiente, só leitura (emenda 1b)"
  CAPTURA="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
  {
    printf 'capturado_em=%s backend_declarado=%s bloco=%s\n' "$(date --iso-8601=seconds)" "$BACKEND" "$BLOCO"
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
    # index não quebra com campo ausente (a imagem só tem ENTRYPOINT; PARE de 06/12 12:02).
    docker image inspect --format 'Id={{.Id}} Entrypoint={{json (index .Config "Entrypoint")}}' dockervmm-benchmark:1.0
    docker image inspect --format 'Cmd={{json (index .Config "Cmd")}}' dockervmm-benchmark:1.0 || printf 'Cmd=indisponível\n'
  } >"$CAPTURA" 2>&1
  grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$CAPTURA"
  if ! grep -q 'Operating System: Docker Desktop' "$CAPTURA" \
     || ! grep -q 'CPUs: 4$' "$CAPTURA" || ! grep -q '^Id=sha256:' "$CAPTURA"; then
    pare "captura incompleta (esperado Docker Desktop, CPUs: 4 e a imagem); arquivo: $CAPTURA"
    return 1
  fi
  nota "captura só de leitura: $CAPTURA"
}

espera_assentamento() {
  etapa "Espera de assentamento de 300 s (emenda 1a)"
  printf 'NÃO toque no notebook até o preflight começar.\n'
  local restante=300
  while ((restante > 0)); do
    printf '  faltam %3d s (%s)\n' "$restante" "$(date +%H:%M:%S)"
    sleep 60
    restante=$((restante - 60))
  done
  nota "espera de assentamento de 300 s cumprida ($(date +%H:%M))"
}

preflight() {
  etapa "Preflight oficial"
  mkdir -p "$REPO/dados/preflight"
  local destino="$REPO/dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/preflight_ambiente.py --modo oficial \
    --resource-saver inativo --saida "$destino" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || ! grep -q '^Resultado: PASS$' <<<"$saida"; then
    pare "preflight sem PASS (código $codigo); relatório: $destino"
    return 1
  fi
  nota "preflight oficial PASS: $(basename "$destino")"
}

lancar() {
  # Uso: lancar ROTULO argumentos-do-launcher...  (sempre a partir de $LOGS)
  local rotulo="$1" saida
  shift
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "o launcher recusou o comando"
    return 1
  fi
  LANCAMENTO="$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  printf '%s\n' "$saida" | tee "$LANCAMENTO"
  PID_ATUAL="$(sed -n 's/^PID: //p' <<<"$saida")"
  LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' <<<"$saida")"
  if [[ ! "$PID_ATUAL" =~ ^[0-9]+$ || -z "$LOG_ATUAL" ]]; then
    pare "não consegui ler o PID e o log na saída do launcher"
    return 1
  fi
}

esperar_fim() {
  # Uso: esperar_fim PID LIMITE_EM_SEGUNDOS. Só espera; nunca manda sinal.
  local pid="$1" limite="$2" decorrido=0
  while kill -0 "$pid" 2>/dev/null; do
    if ((decorrido >= limite)); then return 1; fi
    sleep 30
    decorrido=$((decorrido + 30))
    if ((decorrido % 600 == 0)); then printf '  ainda rodando (%d min)\n' $((decorrido / 60)); fi
  done
}

contar_recursos() {
  # Imprime "containers volumes redes" com o rótulo dvmm.rodada.
  local tipo saida contagens=()
  for tipo in "ps -aq" "volume ls -q" "network ls -q"; do
    # shellcheck disable=SC2086
    saida="$(docker $tipo --filter label=dvmm.rodada 2>&1)" || { printf 'ERRO'; return 1; }
    contagens+=("$(printf '%s' "$saida" | grep -c . || true)")
  done
  printf '%s %s %s' "${contagens[@]}"
}

pasta_da_sessao() {
  # Imprime a pasta oficial cujo sessao_id é $1 (só se houver exatamente uma).
  python3 - "$REPO/dados/oficial/testes_basicos" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
achadas = []
for conf in sorted(base.glob("*/configuracao_usada.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") == alvo:
        achadas.append(conf.parent)
if len(achadas) == 1:
    print(achadas[0])
sys.exit(0 if len(achadas) == 1 else 1)
PY
}

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

sinal_registrado() {
  # Confere "sinal_recebido SIGINT" no eventos_host.csv da única pasta de piloto
  # criada depois do arquivo-marca $1 (prova de que o SIGINT foi tratado).
  local pastas
  mapfile -t pastas < <(find "$REPO/dados/piloto/testes_basicos" -mindepth 1 -maxdepth 1 -type d -newer "$1" 2>/dev/null)
  ((${#pastas[@]} == 1)) && grep -q '^sessao,sinal_recebido,.*,SIGINT' "${pastas[0]}/eventos_host.csv" 2>/dev/null
}

aprovar() {
  etapa "Aprovação da calibração (decisão humana, depois do ok do revisor)"
  local limiares="$REPO/config/limiares_${BACKEND}.json" sha saida codigo
  sha="$(sha256sum "$PROPOSTA" | cut -d' ' -f1)"
  if [[ -e "$limiares" ]]; then
    if python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get("aprovacao",{}).get("sha256_proposta")==sys.argv[2] else 1)' "$limiares" "$sha"; then
      nota "calibração de $BACKEND já estava aprovada com esta mesma proposta"
      return 0
    fi
    pare "já existe outra calibração ativa de $BACKEND; não use --substituir"
    return 1
  fi
  saida="$(cd "$REPO" && python3 -B scripts/aprovar_calibracao.py "$PROPOSTA" \
    --backend "$BACKEND" --aprovador "Sarah Ferreira" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || ! grep -q '^Calibração aprovada e salva em: ' <<<"$saida"; then
    pare "aprovar_calibracao.py falhou (código $codigo)"
    return 1
  fi
  if ! worktree_limpa; then pare "worktree suja depois da aprovação"; return 1; fi
  nota "calibração aprovada por Sarah Ferreira: $limiares"
}

piloto_ctrl_c() {
  etapa "Piloto 1: Ctrl+C real em primeiro plano (D13)"
  local antes codigo
  antes="$(contar_recursos)" || { pare "docker não respondeu ao contar containers/volumes/redes"; return 1; }
  if [[ "$antes" != "0 0 0" ]]; then
    pare "já existem recursos dvmm antes do piloto (containers volumes redes = $antes); não remova à mão"
    return 1
  fi
  printf '\n>>> O piloto vai começar. Em ~90 s aparece a linha\n'
  printf '>>>     "Todos os 1 na barreira. Soltando..."   (início da carga)\n'
  printf '>>> Logo depois dela, aperte Ctrl+C UMA vez e espere a limpeza.\n'
  printf '>>> NÃO aperte de novo (D23). O código 130 é o esperado.\n\n'
  touch "$LOGS/.marca_piloto1"
  # O trap mantém este bloco vivo quando o Ctrl+C chega também a ele.
  trap 'printf "\n[bloco] Ctrl+C recebido; esperando o orchestrator terminar a limpeza...\n"' INT
  python3 -B scripts/orchestrator.py --backend "$BACKEND" --categoria piloto \
    --resource-saver inativo --niveis 1 --repeticoes 1
  codigo=$?
  trap - INT
  printf '\ncódigo de saída do orchestrator: %s\n' "$codigo"
  if ((codigo != 130)); then
    pare "esperado código 130 (Ctrl+C tratado); veio $codigo"
    return 1
  fi
  if ! sinal_registrado "$LOGS/.marca_piloto1"; then
    pare "o orchestrator não registrou sinal_recebido SIGINT na pasta do piloto"
    return 1
  fi
  if ! confirmar "Você viu 'na barreira. Soltando...' ANTES de apertar Ctrl+C?"; then
    pare "o Ctrl+C veio antes do início da carga; o teste não cobriu a carga"
    return 1
  fi
  if [[ "$(contar_recursos)" != "0 0 0" ]]; then
    pare "sobraram recursos dvmm depois do Ctrl+C (containers volumes redes = $(contar_recursos))"
    return 1
  fi
  nota "Ctrl+C real em primeiro plano: código 130, sinal_recebido registrado, sem containers, volumes ou redes dvmm"
}

piloto_launcher() {
  etapa "Piloto 2: launcher parado com UM kill -INT -- -PID (D23)"
  local espera=0
  touch "$LOGS/.marca_piloto2"
  lancar "piloto_parada_${BACKEND}" --backend "$BACKEND" --categoria piloto \
    --resource-saver inativo --niveis 1 --repeticoes 1 || return 1
  printf 'Esperando o início da carga no log...\n'
  until grep -q 'na barreira. Soltando' "$LOG_ATUAL" 2>/dev/null; do
    if ! kill -0 "$PID_ATUAL" 2>/dev/null; then
      pare "o piloto terminou antes do início da carga (log: $LOG_ATUAL)"
      return 1
    fi
    if ((espera >= 600)); then
      pare "a carga não começou em 10 min; NÃO mande sinal; avise o revisor (PID $PID_ATUAL)"
      return 1
    fi
    sleep 5
    espera=$((espera + 5))
  done
  sleep 10
  ps -o pid,pgid,etime,args -p "$PID_ATUAL"
  printf 'Mandando UM único SIGINT ao grupo %s...\n' "$PID_ATUAL"
  kill -INT -- "-$PID_ATUAL"
  if ! esperar_fim "$PID_ATUAL" 900; then
    pare "o processo segue vivo 15 min depois do sinal; NÃO mande outro sinal"
    return 1
  fi
  tail -n 3 "$LOG_ATUAL"
  if ! grep -q 'INTERROMPIDO: Ctrl+C' "$LOG_ATUAL"; then
    pare "o log não mostra 'INTERROMPIDO: Ctrl+C' ($LOG_ATUAL)"
    return 1
  fi
  if ! sinal_registrado "$LOGS/.marca_piloto2"; then
    pare "o orchestrator não registrou sinal_recebido SIGINT na pasta do piloto 2"
    return 1
  fi
  if pgrep -f '^python3( -B)? ([^ ]*/)?scripts/orchestrator[.]py' >/dev/null; then
    pare "ainda há orchestrator rodando: $(pgrep -a -f '^python3( -B)? ([^ ]*/)?scripts/orchestrator[.]py' | tr '\n' ' ')"
    return 1
  fi
  if systemd-inhibit --list --no-pager 2>/dev/null | grep -q 'dvmm'; then
    pare "ainda há inhibitor dvmm ativo"
    return 1
  fi
  if [[ "$(contar_recursos)" != "0 0 0" ]]; then
    pare "sobraram recursos dvmm (containers volumes redes = $(contar_recursos))"
    return 1
  fi
  nota "launcher + kill -INT -- -PID: parou, sinal_recebido registrado, sem orchestrator, inhibitor, containers, volumes ou redes"
}

piloto_qemu() {
  etapa "Piloto funcional L-QEMU: 1 bloco de N=${NIVEIS_OFICIAIS[*]} (D10 + emenda 3, ~10 min). Não toque no notebook."
  lancar "piloto_qemu" --backend L-QEMU --categoria piloto \
    --resource-saver inativo --niveis "${NIVEIS_OFICIAIS[@]}" --repeticoes 1 || return 1
  if ! esperar_fim "$PID_ATUAL" 3600; then
    pare "o piloto L-QEMU ainda roda depois de 60 min; NÃO mande sinal"
    return 1
  fi
  tail -n 5 "$LOG_ATUAL"
  if ! grep -q '^Teste funcional encerrado' "$LOG_ATUAL" || grep -q 'com FALHA' "$LOG_ATUAL" \
     || grep -q 'failed with exit status' "$LOG_ATUAL"; then
    pare "o piloto L-QEMU não terminou limpo (log: $LOG_ATUAL)"
    return 1
  fi
  nota "piloto L-QEMU (1 bloco de N=${NIVEIS_OFICIAIS[*]}) encerrado sem falhas"
}

manifesto_e_versao() {
  etapa "Manifesto de imagens"
  mkdir -p "$REPO/dados/manifestos"
  local destino="$REPO/dados/manifestos/manifesto_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/manifesto_imagens.py --saida "$destino" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || grep -q 'ERRO' <<<"$saida"; then
    pare "manifesto com erro (código $codigo)"
    return 1
  fi
  nota "manifesto: $(basename "$destino")"

  etapa "Versão do Sysbench (docker run --version, emenda 1b)"
  CAPTURA="$(ls -t "$LOGS"/ambiente_"$BACKEND"_*.txt 2>/dev/null | head -n 1)"
  if [[ ! -f "$CAPTURA" ]]; then pare "não achei a captura de $BACKEND em $LOGS"; return 1; fi
  if ! grep -q 'Entrypoint=.*sysbench' "$CAPTURA"; then
    pare "o Entrypoint da imagem não indica sysbench; não rodei o --version"
    return 1
  fi
  saida="$(docker run --rm dockervmm-benchmark:1.0 --version 2>&1)"
  codigo=$?
  printf '\n== Sysbench --version (depois dos pilotos; %s) ==\n%s\n' "$(date --iso-8601=seconds)" "$saida" >>"$CAPTURA"
  printf '%s\n' "$saida"
  if ((codigo != 0)) || [[ "$saida" != sysbench* ]]; then
    pare "versão do Sysbench não obtida (registrada como falha em $CAPTURA); não presuma 1.0.20"
    return 1
  fi
  nota "$saida (anexado a $(basename "$CAPTURA"))"
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  carregar_sorteio || return 1
  ler_sessao "${1:-}" || return 1

  etapa "Conferências antes de começar"
  # Emenda 2: vale a última tentativa (t2 se existir); ela precisa ter LOO 0/8.
  local marcador="$LOGS/proposta_${BACKEND}.txt" tentativa=1 loo
  if [[ -e "$LOGS/proposta_${BACKEND}_t2.txt" ]]; then marcador="$LOGS/proposta_${BACKEND}_t2.txt"; tentativa=2; fi
  PROPOSTA="$(cat "$marcador" 2>/dev/null)"
  if [[ -z "$PROPOSTA" || ! -f "$PROPOSTA" ]]; then
    pare "não achei a proposta do BLOCO B para $BACKEND"
    return 1
  fi
  if ! (cd "$(dirname "$PROPOSTA")" && sha256sum -c --quiet "$(basename "$PROPOSTA").sha256"); then
    pare "o SHA-256 da proposta não confere: $PROPOSTA"
    return 1
  fi
  loo="$(loo_da_proposta "$PROPOSTA")"
  if [[ "$loo" != "0 8" ]]; then
    pare "a proposta da tentativa $tentativa tem LOO ${loo:-ilegível} (precisa ser 0 8): calibração reprovada, não aprove (D2, emenda 2)"
    return 1
  fi
  printf 'Proposta (tentativa %s, LOO 0/8): %s\n' "$tentativa" "$PROPOSTA"
  confirmar "O revisor aprovou a tabela DESTA proposta?" \
    || { pare "sem o ok do revisor; nada foi feito"; return 1; }
  confirmar "O Docker Desktop continua 'running' com $(nome_no_docker_desktop "$BACKEND") e o Resource Saver INATIVO?" \
    || { pare "Docker Desktop não confirmado pela operadora"; return 1; }

  checklist || return 1
  aprovar || return 1
  piloto_ctrl_c || return 1
  piloto_launcher || return 1
  if [[ "$BACKEND" == L-QEMU ]]; then
    piloto_qemu || return 1
  fi
  manifesto_e_versao || return 1
  concluido "feche tudo, faça o reboot (D18) e depois: bash ~/campanha_blocos/bloco_D.sh $K"
}

principal "$@"
```

## 8. BLOCO D — `bash ~/campanha_blocos/bloco_D.sh K` (ou `K continuacao`, ou `K extra X`)

Depois do reboot, com o Docker Desktop aberto e "running". O bloco faz:

1. checklist;
2. captura só de leitura;
3. `sleep 300`;
4. preflight;
5. worktree limpa;
6. lança a sessão a partir de `~/campanha_logs`, com
   `--niveis 1 4 16 64 --repeticoes 15 --semente S+K`, o `sessao_id`, a
   sequência, a posição e a origem do sorteio;
7. confere os primeiros 2 min (gate) e imprime o PID, o comando de parada e o
   `tail` recomendado.

O bloco recusa se a sessão K já foi lançada antes ou se o backend não tem
calibração.

OK se aparecer: `BLOCO D CONCLUÍDO` e `PID: …`. Não toque no notebook. No
máximo, um `tail -n 5 <log>` a cada 15–20 min.
SE FALHAR: siga o `PARE`.

```bash
#!/usr/bin/env bash
# Campanha Sysbench (Linux) — BLOCO D: checklist, captura só de leitura, espera de 300 s, preflight e lançamento da sessão (ou continuação/extras).
# Uso: bash ~/campanha_blocos/bloco_D.sh K   |   K continuacao   |   K extra X
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos confere este arquivo, que é idêntico ao
# bloco do protocolo/roteiro_manual_campanha.md.
BLOCO=D
set -u

REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
BLOCOS="$HOME/campanha_blocos"
INICIO="$(date +%Y%m%d_%H%M%S)"
ETAPA="início"
RESUMO=()
# Emenda 3 (D24): níveis oficiais e blocos por sessão.
NIVEIS_OFICIAIS=(1 4 16 64)
BLOCOS_SESSAO=15
mkdir -p "$LOGS/prints"

etapa() { ETAPA="$*"; printf '\n== [%s] %s ==\n' "$(date +%H:%M:%S)" "$*"; }
nota() { RESUMO+=("$*"); printf 'OK: %s\n' "$*"; }

pare() {
  local arquivo="$LOGS/PARE_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'PARE no BLOCO %s, etapa "%s" (%s)\n' "$BLOCO" "$ETAPA" "$(date '+%d/%m %H:%M:%S')"
    printf 'Motivo: %s\n' "$*"
    if ((${#RESUMO[@]})); then printf 'Já tinha passado:\n'; printf '  - %s\n' "${RESUMO[@]}"; fi
  } | tee "$arquivo"
  printf '\nCopie para o revisor a saída desde a etapa "%s" e o arquivo:\n  %s\n' "$ETAPA" "$arquivo"
  printf 'Não rode este bloco de novo antes da resposta do revisor. Não mande sinais, não apague nada.\n'
}

concluido() {
  local arquivo="$LOGS/resumo_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'BLOCO %s CONCLUÍDO (%s)\n' "$BLOCO" "$(date '+%d/%m %H:%M')"
    printf -- '- %s\n' "${RESUMO[@]}"
    printf 'Próximo: %s\n' "$*"
  } >"$arquivo"
  printf '\n==================================================\n'
  cat "$arquivo"
  printf '==================================================\n(resumo salvo em %s)\n' "$arquivo"
}

confirmar() {
  local resposta
  read -r -p "$1 [s/N] " resposta
  [[ "$resposta" == s || "$resposta" == S ]]
}

conferir_blocos() {
  etapa "Conferir os arquivos dos blocos (SHA256SUMS)"
  if ! (cd "$BLOCOS" && sha256sum -c --quiet SHA256SUMS); then
    pare "SHA256SUMS de $BLOCOS não confere: algum bloco foi alterado"
    return 1
  fi
  printf 'blocos íntegros\n'
}

carregar_sorteio() {
  local arquivo="$REPO/protocolo/sorteio_sessoes.json"
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet sorteio_sessoes.json.sha256) >/dev/null 2>&1; then
    pare "sorteio ausente ou SHA-256 divergente"
    return 1
  fi
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' "$arquivo")"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' "$arquivo")"
  SHA_SORTEIO="$(sha256sum "$arquivo" | cut -d' ' -f1)"
  if [[ "$S" != 20261206 || ( "$ORDEM" != ABBA && "$ORDEM" != BAAB ) ]]; then
    pare "sorteio inesperado: S=$S ORDEM=$ORDEM"
    return 1
  fi
}

backend_sessao() {
  case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac
}

nome_no_docker_desktop() {
  case "$1" in L-DVMM) echo "Docker VMM" ;; L-QEMU) echo "QEMU" ;; *) echo "?" ;; esac
}

ler_sessao() {
  if [[ ! "${1:-}" =~ ^[1-4]$ ]]; then
    pare "informe o número da sessão (1 a 4), por exemplo: bash $0 1"
    return 1
  fi
  K="$1"
  BACKEND="$(backend_sessao "$K")"
  printf 'Sessão %s de %s: backend %s (%s no Docker Desktop); S=%s\n' \
    "$K" "$ORDEM" "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")" "$S"
}

worktree_limpa() {
  [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]
}

proposta_integra() {
  # A proposta existe e o .sha256 dela confere.
  [[ -n "${1:-}" && -f "$1" ]] && (cd "$(dirname "$1")" && sha256sum -c --quiet "$(basename "$1").sha256") >/dev/null 2>&1
}

loo_da_proposta() {
  # Imprime "reprovadas total" do leave-one-out da proposta.
  python3 -c 'import json,sys; l=json.load(open(sys.argv[1]))["leave_one_out"]; print(l["reprovadas"], l["total"])' "$1" 2>/dev/null
}

conferir_mitigacao_tela() {
  # Emenda 2: só vale depois que a operadora aplica a mitigação (o arquivo
  # $LOGS/mitigacao_tela.txt existe). A partir daí, todo checklist a exige.
  [[ -f "$LOGS/mitigacao_tela.txt" ]] || { MITIGACAO="NÃO aplicada"; return 0; }
  local v1 v2 v3
  v1="$(gsettings get org.gnome.desktop.session idle-delay 2>/dev/null)"
  v2="$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null)"
  v3="$(gsettings get org.gnome.settings-daemon.plugins.power idle-dim 2>/dev/null)"
  if [[ "$v1" == "uint32 0" && "$v2" == false && "$v3" == false ]]; then
    MITIGACAO="ativa"
    return 0
  fi
  MITIGACAO="QUEBRADA (idle-delay=$v1 lock-enabled=$v2 idle-dim=$v3)"
  return 1
}

conferir_backend_processos() {
  # L-DVMM: nenhum processo qemu. L-QEMU: exatamente um, o do Docker Desktop.
  local qemus n_qemu
  qemus="$(pgrep -a qemu || true)"
  n_qemu="$(printf '%s' "$qemus" | grep -c . || true)"
  case "$BACKEND" in
    L-DVMM) [[ "$n_qemu" -eq 0 ]] ;;
    L-QEMU) [[ "$n_qemu" -eq 1 && "$qemus" == *qemu-system*docker-desktop* ]] ;;
    *) return 1 ;;
  esac
}

checklist() {
  etapa "Checklist ($BACKEND)"
  local falhas=() valor abertos
  valor="$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -n 1)"
  [[ "$valor" == 1 ]] || falhas+=("carregador não está ligado (online=$valor)")
  valor="$(powerprofilesctl get 2>/dev/null)"
  [[ "$valor" == balanced ]] || falhas+=("perfil de energia '$valor' (esperado balanced)")
  valor="$(gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 2>/dev/null)"
  [[ "$valor" == "'nothing'" ]] || falhas+=("suspensão automática na tomada = $valor (esperado 'nothing')")
  if dpkg -l 2>/dev/null | grep -qi claude-desktop; then
    falhas+=("claude-desktop aparece no dpkg -l (rode o BLOCO A)")
  fi
  if [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" == active ]]; then
    printf 'vboxdrv ativo: vou parar com sudo (pode pedir a sua senha).\n'
    sudo systemctl stop vboxdrv.service || true
  fi
  [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" != active ]] || falhas+=("vboxdrv continua ativo")
  if lsmod | grep -qE '^vbox'; then
    falhas+=("módulo vbox carregado: $(lsmod | grep -E '^vbox' | cut -d' ' -f1 | tr '\n' ' ')")
  fi
  abertos="$(pgrep -a -x -i 'code|code-insiders|cursor|claude|claude-desktop|codex|copilot|firefox|firefox-bin|chrome|chromium|brave|discord|slack|virtualbox|virtualboxvm|vboxsvc|vboxheadless' || true)"
  if [[ -n "$abertos" ]]; then
    falhas+=("programas abertos: $(printf '%s\n' "$abertos" | awk '{print $2}' | sort -u | tr '\n' ' ')")
  fi
  worktree_limpa || falhas+=("worktree suja: $(git -C "$REPO" status --short | head -n 5 | tr '\n' ' ')")
  timeout 60 docker info >/dev/null 2>&1 || falhas+=("o Docker não respondeu ao 'docker info' (Docker Desktop está running?)")
  conferir_backend_processos || falhas+=("processos qemu não batem com $BACKEND: $(pgrep -a qemu | cut -c1-90 | tr '\n' ' ' || true)")
  conferir_mitigacao_tela || falhas+=("mitigação de tela aplicada antes, mas $MITIGACAO (esperado 0, false, false)")
  if [[ "$MITIGACAO" == "NÃO aplicada" ]]; then
    printf 'AVISO: mitigação de tela (emenda 2) NÃO aplicada: a tela pode apagar e bloquear durante a medição.\n'
  fi
  if ((${#falhas[@]})); then
    printf 'FALHOU: %s\n' "${falhas[@]}"
    pare "checklist com ${#falhas[@]} falha(s): $(printf '%s; ' "${falhas[@]}")"
    return 1
  fi
  nota "checklist OK: $BACKEND confirmado pelos processos, carregador, balanced, sem suspensão, vboxdrv parado, sem agentes, worktree limpa; mitigação de tela $MITIGACAO"
}

captura_leitura() {
  etapa "Captura do ambiente, só leitura (emenda 1b)"
  CAPTURA="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
  {
    printf 'capturado_em=%s backend_declarado=%s bloco=%s\n' "$(date --iso-8601=seconds)" "$BACKEND" "$BLOCO"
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
    # index não quebra com campo ausente (a imagem só tem ENTRYPOINT; PARE de 06/12 12:02).
    docker image inspect --format 'Id={{.Id}} Entrypoint={{json (index .Config "Entrypoint")}}' dockervmm-benchmark:1.0
    docker image inspect --format 'Cmd={{json (index .Config "Cmd")}}' dockervmm-benchmark:1.0 || printf 'Cmd=indisponível\n'
  } >"$CAPTURA" 2>&1
  grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$CAPTURA"
  if ! grep -q 'Operating System: Docker Desktop' "$CAPTURA" \
     || ! grep -q 'CPUs: 4$' "$CAPTURA" || ! grep -q '^Id=sha256:' "$CAPTURA"; then
    pare "captura incompleta (esperado Docker Desktop, CPUs: 4 e a imagem); arquivo: $CAPTURA"
    return 1
  fi
  nota "captura só de leitura: $CAPTURA"
}

espera_assentamento() {
  etapa "Espera de assentamento de 300 s (emenda 1a)"
  printf 'NÃO toque no notebook até o preflight começar.\n'
  local restante=300
  while ((restante > 0)); do
    printf '  faltam %3d s (%s)\n' "$restante" "$(date +%H:%M:%S)"
    sleep 60
    restante=$((restante - 60))
  done
  nota "espera de assentamento de 300 s cumprida ($(date +%H:%M))"
}

preflight() {
  etapa "Preflight oficial"
  mkdir -p "$REPO/dados/preflight"
  local destino="$REPO/dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/preflight_ambiente.py --modo oficial \
    --resource-saver inativo --saida "$destino" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || ! grep -q '^Resultado: PASS$' <<<"$saida"; then
    pare "preflight sem PASS (código $codigo); relatório: $destino"
    return 1
  fi
  nota "preflight oficial PASS: $(basename "$destino")"
}

lancar() {
  # Uso: lancar ROTULO argumentos-do-launcher...  (sempre a partir de $LOGS)
  local rotulo="$1" saida
  shift
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "o launcher recusou o comando"
    return 1
  fi
  LANCAMENTO="$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  printf '%s\n' "$saida" | tee "$LANCAMENTO"
  PID_ATUAL="$(sed -n 's/^PID: //p' <<<"$saida")"
  LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' <<<"$saida")"
  if [[ ! "$PID_ATUAL" =~ ^[0-9]+$ || -z "$LOG_ATUAL" ]]; then
    pare "não consegui ler o PID e o log na saída do launcher"
    return 1
  fi
}

esperar_fim() {
  # Uso: esperar_fim PID LIMITE_EM_SEGUNDOS. Só espera; nunca manda sinal.
  local pid="$1" limite="$2" decorrido=0
  while kill -0 "$pid" 2>/dev/null; do
    if ((decorrido >= limite)); then return 1; fi
    sleep 30
    decorrido=$((decorrido + 30))
    if ((decorrido % 600 == 0)); then printf '  ainda rodando (%d min)\n' $((decorrido / 60)); fi
  done
}

contar_recursos() {
  # Imprime "containers volumes redes" com o rótulo dvmm.rodada.
  local tipo saida contagens=()
  for tipo in "ps -aq" "volume ls -q" "network ls -q"; do
    # shellcheck disable=SC2086
    saida="$(docker $tipo --filter label=dvmm.rodada 2>&1)" || { printf 'ERRO'; return 1; }
    contagens+=("$(printf '%s' "$saida" | grep -c . || true)")
  done
  printf '%s %s %s' "${contagens[@]}"
}

pasta_da_sessao() {
  # Imprime a pasta oficial cujo sessao_id é $1 (só se houver exatamente uma).
  python3 - "$REPO/dados/oficial/testes_basicos" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
achadas = []
for conf in sorted(base.glob("*/configuracao_usada.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") == alvo:
        achadas.append(conf.parent)
if len(achadas) == 1:
    print(achadas[0])
sys.exit(0 if len(achadas) == 1 else 1)
PY
}

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

blocos_restantes() {
  # Regra aprovada (D21b): o último bloco iniciado só conta como concluído se
  # as ${#NIVEIS_OFICIAIS[@]} rodadas dele forem válidas (emenda 3);
  # restantes = $BLOCOS_SESSAO - concluídos.
  python3 -B - "$1" "${#NIVEIS_OFICIAIS[@]}" "$BLOCOS_SESSAO" <<'PY'
import json, re, sys
from pathlib import Path
pasta, por_bloco, total_blocos = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
padrao = re.compile(r"^bloco(?P<b>\d+)_pos\d+_N\d+$")
blocos = {}
for p in (pasta.iterdir() if pasta.is_dir() else []):
    m = padrao.fullmatch(p.name)
    if p.is_dir() and m:
        try:
            valida = json.loads((p / "resultado_rodada.json").read_text(encoding="utf-8")).get("valida") is True
        except (OSError, ValueError):
            valida = False
        blocos.setdefault(int(m["b"]), []).append(valida)
ultimo = max(blocos, default=0)
ultimo_ok = ultimo > 0 and len(blocos[ultimo]) == por_bloco and all(blocos[ultimo])
concluidos = ultimo if ultimo_ok else max(ultimo - 1, 0)
print(f"último bloco iniciado: {ultimo}; rodadas nele: {len(blocos.get(ultimo, []))}; "
      f"todas válidas: {ultimo_ok}; blocos concluídos: {concluidos}", file=sys.stderr)
print(total_blocos - concluidos)
PY
}

preparar_modo() {
  # Define ROTULO, SESSAO_ID, REPETICOES, SEMENTE, ORIGEM conforme o modo.
  MODO="${1:-sessao}"
  case "$MODO" in
    sessao)
      if compgen -G "$LOGS/sessao-${K}_*_lancamento.txt" >/dev/null; then
        pare "a sessão $K já foi lançada antes; não relance (D21: só continuação ou extras)"
        return 1
      fi
      ROTULO="sessao-$K"; SESSAO_ID="sessao-$K"; REPETICOES=$BLOCOS_SESSAO; SEMENTE=$((S + K))
      ORIGEM="protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO"
      ;;
    continuacao)
      local pasta kc
      if ! compgen -G "$LOGS/sessao-${K}_*_lancamento.txt" >/dev/null; then
        pare "não há lançamento da sessão $K para continuar"
        return 1
      fi
      if compgen -G "$LOGS/continuacao-*-sessao-${K}_*_lancamento.txt" >/dev/null; then
        pare "a sessão $K já teve uma continuação; não lance outra (avise o revisor)"
        return 1
      fi
      if ! pasta="$(pasta_da_sessao "sessao-$K")"; then
        pare "não achei uma única pasta oficial com sessao_id sessao-$K"
        return 1
      fi
      REPETICOES="$(blocos_restantes "$pasta")"
      if [[ ! "$REPETICOES" =~ ^[0-9]+$ ]] || ((REPETICOES < 1 || REPETICOES > BLOCOS_SESSAO)); then
        pare "blocos restantes fora de 1-$BLOCOS_SESSAO: $REPETICOES"
        return 1
      fi
      kc=$(( $(compgen -G "$LOGS/continuacao-*_lancamento.txt" | wc -l) + 1 ))
      ROTULO="continuacao-${kc}-sessao-$K"; SESSAO_ID="sessao-$K-continuacao-$kc"
      SEMENTE=$((S + 10 + kc))
      ORIGEM="protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO; continuação D21b de $pasta"
      ;;
    extra)
      local x="${2:-}" ke feitos
      if [[ ! "$x" =~ ^[1-3]$ ]]; then pare "uso: bash $0 $K extra X (X = 1 a 3 blocos)"; return 1; fi
      if [[ "$(ultima_posicao_do_backend "$BACKEND")" != "$K" ]]; then
        pare "extras só na última sessão de $BACKEND (posição $(ultima_posicao_do_backend "$BACKEND"))"
        return 1
      fi
      feitos="$(awk '{s += $1} END {print s + 0}' "$LOGS/extras_${BACKEND}.txt" 2>/dev/null || echo 0)"
      if ((feitos + x > 3)); then
        pare "passaria de 3 blocos extras em $BACKEND (já feitos: $feitos); limite D21c"
        return 1
      fi
      ke=$(( $(compgen -G "$LOGS/extra-*_lancamento.txt" | wc -l) + 1 ))
      ROTULO="extra-${BACKEND}-$ke"; SESSAO_ID="extra-$BACKEND-$ke"; REPETICOES="$x"
      SEMENTE=$((S + 20 + ke))
      ORIGEM="protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO; blocos extras D21c"
      ;;
    *)
      pare "modo desconhecido '$MODO' (use: K, K continuacao ou K extra X)"
      return 1
      ;;
  esac
  printf 'Modo %s: sessao_id=%s, %s blocos (%s rodadas), semente %s\n' \
    "$MODO" "$SESSAO_ID" "$REPETICOES" "$((REPETICOES * ${#NIVEIS_OFICIAIS[@]}))" "$SEMENTE"
  if [[ "$MODO" != sessao ]]; then
    confirmar "O revisor autorizou esta $MODO?" || { pare "sem autorização do revisor"; return 1; }
  fi
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  carregar_sorteio || return 1
  ler_sessao "${1:-}" || return 1

  etapa "Conferências antes de começar"
  preparar_modo "${2:-sessao}" "${3:-}" || return 1
  if [[ ! -f "$REPO/config/limiares_${BACKEND}.json" ]]; then
    pare "$BACKEND não tem calibração aprovada (rode os BLOCOS B e C antes)"
    return 1
  fi
  confirmar "Reboot feito, Docker Desktop 'running' com $(nome_no_docker_desktop "$BACKEND") selecionado?" \
    || { pare "Docker Desktop não confirmado pela operadora"; return 1; }
  confirmar "Carregador ligado, tampa ABERTA, Resource Saver INATIVO e print salvo em $LOGS/prints?" \
    || { pare "condições manuais não confirmadas"; return 1; }
  nota "$SESSAO_ID ($ORDEM, posição $K): $BACKEND, $REPETICOES blocos, semente $SEMENTE"

  checklist || return 1
  captura_leitura || return 1
  espera_assentamento || return 1
  preflight || return 1

  etapa "Lançar $SESSAO_ID"
  if ! worktree_limpa; then pare "worktree suja antes do lançamento"; return 1; fi
  lancar "$ROTULO" --backend "$BACKEND" --categoria oficial --resource-saver inativo \
    --sessao-id "$SESSAO_ID" --sequencia "$ORDEM" --posicao-sessao "$K" \
    --origem-sorteio "$ORIGEM" --niveis "${NIVEIS_OFICIAIS[@]}" --repeticoes "$REPETICOES" \
    --semente "$SEMENTE" || return 1
  if [[ "$MODO" == extra ]]; then printf '%s\n' "$REPETICOES" >>"$LOGS/extras_${BACKEND}.txt"; fi
  printf 'K=%s\nMODO=%s\nROTULO=%s\nSESSAO_ID=%s\nBACKEND=%s\nREPETICOES=%s\nSEMENTE=%s\nPID=%s\nLOG=%s\nLANCAMENTO=%s\n' \
    "$K" "$MODO" "$ROTULO" "$SESSAO_ID" "$BACKEND" "$REPETICOES" "$SEMENTE" \
    "$PID_ATUAL" "$LOG_ATUAL" "$LANCAMENTO" >"$LOGS/ultimo_lancamento.txt"
  nota "lançada: PID $PID_ATUAL; log $LOG_ATUAL"

  etapa "Conferência dos primeiros 2 min (baseline de sessão e gate)"
  sleep 120
  tail -n 5 "$LOG_ATUAL"
  if ! kill -0 "$PID_ATUAL" 2>/dev/null || grep -qE 'Sessão oficial bloqueada|^ERRO' "$LOG_ATUAL"; then
    pare "a sessão parou nos primeiros 2 min (gate, preflight ou erro); veja $LOG_ATUAL"
    return 1
  fi
  nota "passou do baseline de sessão; rodando ($(date +%H:%M))"

  printf '\nPID: %s\n' "$PID_ATUAL"
  printf 'Parar só se precisar: UM único  kill -INT -- -%s  e esperar (D23). Nunca um segundo sinal.\n' "$PID_ATUAL"
  printf 'Acompanhar no máximo a cada 15-20 min:  tail -n 5 %s\n' "$LOG_ATUAL"
  printf 'Fim previsto [ESTIMATIVA]: ~%s min a partir do lançamento.\n' "$((REPETICOES * 7 + 5))"
  concluido "não toque no notebook; quando o processo terminar: bash ~/campanha_blocos/bloco_E.sh $K"
}

principal "$@"
```

## 9. BLOCO E — `bash ~/campanha_blocos/bloco_E.sh K`

Quando a sessão terminar. O bloco:

1. lê `~/campanha_logs/ultimo_lancamento.txt` e recusa se o processo ainda
   roda;
2. acha a pasta pelo `sessao_id`;
3. confere o `resultado_sessao.json`, o número de rodadas e o `SHA256SUMS`;
4. conta as válidas (`valida: true` **e** verificador independente OK) e
   imprime a tabela backend × N com o alerta de 10%;
5. confere que não sobraram containers, volumes ou redes `dvmm` e que a
   worktree está limpa;
6. diz o próximo bloco: D da sessão seguinte, troca de backend com B, C e D,
   continuação (D21b) ou extras (D21c).

OK se aparecer: `BLOCO E CONCLUÍDO` com o próximo passo.
SE FALHAR: siga o `PARE`. Se aparecer `ACIMA DE 10%`, pare (D21e).

```bash
#!/usr/bin/env bash
# Campanha Sysbench (Linux) — BLOCO E: verificação pós-sessão (SHA256SUMS, verificador independente, válidas) e próximo bloco.
# Uso: bash ~/campanha_blocos/bloco_E.sh K        (mesmo K do BLOCO D)
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos confere este arquivo, que é idêntico ao
# bloco do protocolo/roteiro_manual_campanha.md.
BLOCO=E
set -u

REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
BLOCOS="$HOME/campanha_blocos"
INICIO="$(date +%Y%m%d_%H%M%S)"
ETAPA="início"
RESUMO=()
# Emenda 3 (D24): níveis oficiais e blocos por sessão.
NIVEIS_OFICIAIS=(1 4 16 64)
BLOCOS_SESSAO=15
mkdir -p "$LOGS/prints"

etapa() { ETAPA="$*"; printf '\n== [%s] %s ==\n' "$(date +%H:%M:%S)" "$*"; }
nota() { RESUMO+=("$*"); printf 'OK: %s\n' "$*"; }

pare() {
  local arquivo="$LOGS/PARE_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'PARE no BLOCO %s, etapa "%s" (%s)\n' "$BLOCO" "$ETAPA" "$(date '+%d/%m %H:%M:%S')"
    printf 'Motivo: %s\n' "$*"
    if ((${#RESUMO[@]})); then printf 'Já tinha passado:\n'; printf '  - %s\n' "${RESUMO[@]}"; fi
  } | tee "$arquivo"
  printf '\nCopie para o revisor a saída desde a etapa "%s" e o arquivo:\n  %s\n' "$ETAPA" "$arquivo"
  printf 'Não rode este bloco de novo antes da resposta do revisor. Não mande sinais, não apague nada.\n'
}

concluido() {
  local arquivo="$LOGS/resumo_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'BLOCO %s CONCLUÍDO (%s)\n' "$BLOCO" "$(date '+%d/%m %H:%M')"
    printf -- '- %s\n' "${RESUMO[@]}"
    printf 'Próximo: %s\n' "$*"
  } >"$arquivo"
  printf '\n==================================================\n'
  cat "$arquivo"
  printf '==================================================\n(resumo salvo em %s)\n' "$arquivo"
}

confirmar() {
  local resposta
  read -r -p "$1 [s/N] " resposta
  [[ "$resposta" == s || "$resposta" == S ]]
}

conferir_blocos() {
  etapa "Conferir os arquivos dos blocos (SHA256SUMS)"
  if ! (cd "$BLOCOS" && sha256sum -c --quiet SHA256SUMS); then
    pare "SHA256SUMS de $BLOCOS não confere: algum bloco foi alterado"
    return 1
  fi
  printf 'blocos íntegros\n'
}

carregar_sorteio() {
  local arquivo="$REPO/protocolo/sorteio_sessoes.json"
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet sorteio_sessoes.json.sha256) >/dev/null 2>&1; then
    pare "sorteio ausente ou SHA-256 divergente"
    return 1
  fi
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' "$arquivo")"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' "$arquivo")"
  SHA_SORTEIO="$(sha256sum "$arquivo" | cut -d' ' -f1)"
  if [[ "$S" != 20261206 || ( "$ORDEM" != ABBA && "$ORDEM" != BAAB ) ]]; then
    pare "sorteio inesperado: S=$S ORDEM=$ORDEM"
    return 1
  fi
}

backend_sessao() {
  case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac
}

nome_no_docker_desktop() {
  case "$1" in L-DVMM) echo "Docker VMM" ;; L-QEMU) echo "QEMU" ;; *) echo "?" ;; esac
}

ler_sessao() {
  if [[ ! "${1:-}" =~ ^[1-4]$ ]]; then
    pare "informe o número da sessão (1 a 4), por exemplo: bash $0 1"
    return 1
  fi
  K="$1"
  BACKEND="$(backend_sessao "$K")"
  printf 'Sessão %s de %s: backend %s (%s no Docker Desktop); S=%s\n' \
    "$K" "$ORDEM" "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")" "$S"
}

worktree_limpa() {
  [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]
}

proposta_integra() {
  # A proposta existe e o .sha256 dela confere.
  [[ -n "${1:-}" && -f "$1" ]] && (cd "$(dirname "$1")" && sha256sum -c --quiet "$(basename "$1").sha256") >/dev/null 2>&1
}

loo_da_proposta() {
  # Imprime "reprovadas total" do leave-one-out da proposta.
  python3 -c 'import json,sys; l=json.load(open(sys.argv[1]))["leave_one_out"]; print(l["reprovadas"], l["total"])' "$1" 2>/dev/null
}

conferir_mitigacao_tela() {
  # Emenda 2: só vale depois que a operadora aplica a mitigação (o arquivo
  # $LOGS/mitigacao_tela.txt existe). A partir daí, todo checklist a exige.
  [[ -f "$LOGS/mitigacao_tela.txt" ]] || { MITIGACAO="NÃO aplicada"; return 0; }
  local v1 v2 v3
  v1="$(gsettings get org.gnome.desktop.session idle-delay 2>/dev/null)"
  v2="$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null)"
  v3="$(gsettings get org.gnome.settings-daemon.plugins.power idle-dim 2>/dev/null)"
  if [[ "$v1" == "uint32 0" && "$v2" == false && "$v3" == false ]]; then
    MITIGACAO="ativa"
    return 0
  fi
  MITIGACAO="QUEBRADA (idle-delay=$v1 lock-enabled=$v2 idle-dim=$v3)"
  return 1
}

conferir_backend_processos() {
  # L-DVMM: nenhum processo qemu. L-QEMU: exatamente um, o do Docker Desktop.
  local qemus n_qemu
  qemus="$(pgrep -a qemu || true)"
  n_qemu="$(printf '%s' "$qemus" | grep -c . || true)"
  case "$BACKEND" in
    L-DVMM) [[ "$n_qemu" -eq 0 ]] ;;
    L-QEMU) [[ "$n_qemu" -eq 1 && "$qemus" == *qemu-system*docker-desktop* ]] ;;
    *) return 1 ;;
  esac
}

checklist() {
  etapa "Checklist ($BACKEND)"
  local falhas=() valor abertos
  valor="$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -n 1)"
  [[ "$valor" == 1 ]] || falhas+=("carregador não está ligado (online=$valor)")
  valor="$(powerprofilesctl get 2>/dev/null)"
  [[ "$valor" == balanced ]] || falhas+=("perfil de energia '$valor' (esperado balanced)")
  valor="$(gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 2>/dev/null)"
  [[ "$valor" == "'nothing'" ]] || falhas+=("suspensão automática na tomada = $valor (esperado 'nothing')")
  if dpkg -l 2>/dev/null | grep -qi claude-desktop; then
    falhas+=("claude-desktop aparece no dpkg -l (rode o BLOCO A)")
  fi
  if [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" == active ]]; then
    printf 'vboxdrv ativo: vou parar com sudo (pode pedir a sua senha).\n'
    sudo systemctl stop vboxdrv.service || true
  fi
  [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" != active ]] || falhas+=("vboxdrv continua ativo")
  if lsmod | grep -qE '^vbox'; then
    falhas+=("módulo vbox carregado: $(lsmod | grep -E '^vbox' | cut -d' ' -f1 | tr '\n' ' ')")
  fi
  abertos="$(pgrep -a -x -i 'code|code-insiders|cursor|claude|claude-desktop|codex|copilot|firefox|firefox-bin|chrome|chromium|brave|discord|slack|virtualbox|virtualboxvm|vboxsvc|vboxheadless' || true)"
  if [[ -n "$abertos" ]]; then
    falhas+=("programas abertos: $(printf '%s\n' "$abertos" | awk '{print $2}' | sort -u | tr '\n' ' ')")
  fi
  worktree_limpa || falhas+=("worktree suja: $(git -C "$REPO" status --short | head -n 5 | tr '\n' ' ')")
  timeout 60 docker info >/dev/null 2>&1 || falhas+=("o Docker não respondeu ao 'docker info' (Docker Desktop está running?)")
  conferir_backend_processos || falhas+=("processos qemu não batem com $BACKEND: $(pgrep -a qemu | cut -c1-90 | tr '\n' ' ' || true)")
  conferir_mitigacao_tela || falhas+=("mitigação de tela aplicada antes, mas $MITIGACAO (esperado 0, false, false)")
  if [[ "$MITIGACAO" == "NÃO aplicada" ]]; then
    printf 'AVISO: mitigação de tela (emenda 2) NÃO aplicada: a tela pode apagar e bloquear durante a medição.\n'
  fi
  if ((${#falhas[@]})); then
    printf 'FALHOU: %s\n' "${falhas[@]}"
    pare "checklist com ${#falhas[@]} falha(s): $(printf '%s; ' "${falhas[@]}")"
    return 1
  fi
  nota "checklist OK: $BACKEND confirmado pelos processos, carregador, balanced, sem suspensão, vboxdrv parado, sem agentes, worktree limpa; mitigação de tela $MITIGACAO"
}

captura_leitura() {
  etapa "Captura do ambiente, só leitura (emenda 1b)"
  CAPTURA="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
  {
    printf 'capturado_em=%s backend_declarado=%s bloco=%s\n' "$(date --iso-8601=seconds)" "$BACKEND" "$BLOCO"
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
    # index não quebra com campo ausente (a imagem só tem ENTRYPOINT; PARE de 06/12 12:02).
    docker image inspect --format 'Id={{.Id}} Entrypoint={{json (index .Config "Entrypoint")}}' dockervmm-benchmark:1.0
    docker image inspect --format 'Cmd={{json (index .Config "Cmd")}}' dockervmm-benchmark:1.0 || printf 'Cmd=indisponível\n'
  } >"$CAPTURA" 2>&1
  grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$CAPTURA"
  if ! grep -q 'Operating System: Docker Desktop' "$CAPTURA" \
     || ! grep -q 'CPUs: 4$' "$CAPTURA" || ! grep -q '^Id=sha256:' "$CAPTURA"; then
    pare "captura incompleta (esperado Docker Desktop, CPUs: 4 e a imagem); arquivo: $CAPTURA"
    return 1
  fi
  nota "captura só de leitura: $CAPTURA"
}

espera_assentamento() {
  etapa "Espera de assentamento de 300 s (emenda 1a)"
  printf 'NÃO toque no notebook até o preflight começar.\n'
  local restante=300
  while ((restante > 0)); do
    printf '  faltam %3d s (%s)\n' "$restante" "$(date +%H:%M:%S)"
    sleep 60
    restante=$((restante - 60))
  done
  nota "espera de assentamento de 300 s cumprida ($(date +%H:%M))"
}

preflight() {
  etapa "Preflight oficial"
  mkdir -p "$REPO/dados/preflight"
  local destino="$REPO/dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/preflight_ambiente.py --modo oficial \
    --resource-saver inativo --saida "$destino" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || ! grep -q '^Resultado: PASS$' <<<"$saida"; then
    pare "preflight sem PASS (código $codigo); relatório: $destino"
    return 1
  fi
  nota "preflight oficial PASS: $(basename "$destino")"
}

lancar() {
  # Uso: lancar ROTULO argumentos-do-launcher...  (sempre a partir de $LOGS)
  local rotulo="$1" saida
  shift
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "o launcher recusou o comando"
    return 1
  fi
  LANCAMENTO="$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  printf '%s\n' "$saida" | tee "$LANCAMENTO"
  PID_ATUAL="$(sed -n 's/^PID: //p' <<<"$saida")"
  LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' <<<"$saida")"
  if [[ ! "$PID_ATUAL" =~ ^[0-9]+$ || -z "$LOG_ATUAL" ]]; then
    pare "não consegui ler o PID e o log na saída do launcher"
    return 1
  fi
}

esperar_fim() {
  # Uso: esperar_fim PID LIMITE_EM_SEGUNDOS. Só espera; nunca manda sinal.
  local pid="$1" limite="$2" decorrido=0
  while kill -0 "$pid" 2>/dev/null; do
    if ((decorrido >= limite)); then return 1; fi
    sleep 30
    decorrido=$((decorrido + 30))
    if ((decorrido % 600 == 0)); then printf '  ainda rodando (%d min)\n' $((decorrido / 60)); fi
  done
}

contar_recursos() {
  # Imprime "containers volumes redes" com o rótulo dvmm.rodada.
  local tipo saida contagens=()
  for tipo in "ps -aq" "volume ls -q" "network ls -q"; do
    # shellcheck disable=SC2086
    saida="$(docker $tipo --filter label=dvmm.rodada 2>&1)" || { printf 'ERRO'; return 1; }
    contagens+=("$(printf '%s' "$saida" | grep -c . || true)")
  done
  printf '%s %s %s' "${contagens[@]}"
}

pasta_da_sessao() {
  # Imprime a pasta oficial cujo sessao_id é $1 (só se houver exatamente uma).
  python3 - "$REPO/dados/oficial/testes_basicos" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
achadas = []
for conf in sorted(base.glob("*/configuracao_usada.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") == alvo:
        achadas.append(conf.parent)
if len(achadas) == 1:
    print(achadas[0])
sys.exit(0 if len(achadas) == 1 else 1)
PY
}

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

contagem_validas() {
  # Válida = valida:true no orquestrador E verificador independente OK (D21a).
  # Lista as inválidas da sessão, a tabela backend x N de todas as sessões
  # oficiais e, na última linha, "RESUMO <alerta10> <inválidas na sessão> <válidas por N, na ordem de NIVEIS_OFICIAIS>".
  python3 -B - "$REPO" "$1" "$BACKEND" "${NIVEIS_OFICIAIS[@]}" <<'PY'
import json, sys
from collections import Counter
from pathlib import Path
repo, pasta_alvo, backend_alvo = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
niveis = [int(n) for n in sys.argv[4:]]
sys.path.insert(0, str(repo))
from scripts.verificar_agregado_independente import FalhaVerificacao, RE_RODADA, verificar_rodada
base = repo / "dados" / "oficial" / "testes_basicos"
total, validas = Counter(), Counter()
invalidas_alvo = 0
for sessao in sorted(p for p in base.iterdir() if p.is_dir()):
    try:
        conf = json.loads((sessao / "configuracao_usada.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    backend = conf.get("backend_declarado")
    sid = (conf.get("sessao") or {}).get("sessao_id")
    for rodada in sorted(p for p in sessao.iterdir() if p.is_dir() and RE_RODADA.fullmatch(p.name)):
        chave = (backend, int(RE_RODADA.fullmatch(rodada.name)["n"]))
        total[chave] += 1
        try:
            res = json.loads((rodada / "resultado_rodada.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            res = {}
        motivo = None
        if res.get("valida") is not True:
            motivo = f"orquestrador: status={res.get('status')} valida={res.get('valida')}"
        else:
            try:
                verificar_rodada(rodada)
            except FalhaVerificacao as erro:
                motivo = f"verificador: {erro}"
        if motivo:
            if sessao.resolve() == pasta_alvo.resolve():
                invalidas_alvo += 1
                print(f"INVÁLIDA {sid} {rodada.name}: {motivo}")
        else:
            validas[chave] += 1
print("backend | N | rodadas | válidas | inválidas | inválidas %")
alerta = 0
for chave in sorted(total, key=lambda c: (str(c[0]), c[1])):
    inv = total[chave] - validas[chave]
    pct = 100 * inv / total[chave]
    marca = "  <-- ACIMA DE 10% (D21e)" if pct > 10 else ""
    alerta |= pct > 10
    print(f"{chave[0]} | {chave[1]} | {total[chave]} | {validas[chave]} | {inv} | {pct:.1f}{marca}")
print("RESUMO", int(alerta), invalidas_alvo, *(validas[(backend_alvo, n)] for n in niveis))
PY
}

proximo_passo() {
  # Decide o próximo bloco depois de uma sessão completa e sem alerta de 10%.
  local proxima=$((K + 1)) b_prox falta feitos v
  if [[ "$(ultima_posicao_do_backend "$BACKEND")" == "$K" ]]; then
    falta=0
    for v in "${VALIDAS[@]}"; do ((30 - v > falta)) && falta=$((30 - v)); done
    feitos="$(awk '{s += $1} END {print s + 0}' "$LOGS/extras_${BACKEND}.txt" 2>/dev/null || echo 0)"
    if ((falta > 0)); then
      if ((feitos + falta > 3)); then
        PROXIMO="PARE: faltam $falta blocos em $BACKEND e só restam $((3 - feitos)) extras (D21c). Avise o revisor."
        return 1
      fi
      PROXIMO="avise o revisor (faltam rodadas: $TEXTO_VALIDAS de 30). Com o ok: reboot e bash ~/campanha_blocos/bloco_D.sh $K extra $falta"
      return 0
    fi
  fi
  if ((K == 4)); then
    PROXIMO="campanha Sysbench concluída. Avise o revisor (Fase 3: análise)."
    return 0
  fi
  b_prox="$(backend_sessao "$proxima")"
  if [[ "$b_prox" == "$BACKEND" ]]; then
    PROXIMO="sessão $proxima no mesmo backend: reboot (D18) e bash ~/campanha_blocos/bloco_D.sh $proxima"
  elif [[ -f "$REPO/config/limiares_${b_prox}.json" ]]; then
    PROXIMO="troque o Docker Desktop para $(nome_no_docker_desktop "$b_prox") ANTES do reboot; reboot; bash ~/campanha_blocos/bloco_D.sh $proxima"
  else
    PROXIMO="troque o Docker Desktop para $(nome_no_docker_desktop "$b_prox") ANTES do reboot; reboot; bash ~/campanha_blocos/bloco_B.sh $proxima; revisor; bash ~/campanha_blocos/bloco_C.sh $proxima; reboot; bash ~/campanha_blocos/bloco_D.sh $proxima"
  fi
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  carregar_sorteio || return 1
  ler_sessao "${1:-}" || return 1

  etapa "Último lançamento"
  local estado="$LOGS/ultimo_lancamento.txt" campo
  if [[ ! -f "$estado" ]]; then pare "não achei $estado (o BLOCO D não lançou nada?)"; return 1; fi
  for campo in K MODO SESSAO_ID REPETICOES PID LOG; do
    printf -v "E_$campo" '%s' "$(sed -n "s/^$campo=//p" "$estado")"
  done
  printf 'sessao_id=%s modo=%s blocos=%s PID=%s\n' "$E_SESSAO_ID" "$E_MODO" "$E_REPETICOES" "$E_PID"
  if [[ "$E_K" != "$K" ]]; then
    pare "o último lançamento é da posição $E_K, não da $K"
    return 1
  fi
  if kill -0 "$E_PID" 2>/dev/null; then
    pare "a sessão ainda está rodando (PID $E_PID); espere terminar e rode o BLOCO E de novo"
    return 1
  fi
  tail -n 4 "$E_LOG"

  etapa "Pasta, resultado e integridade"
  local pasta status_codigo rodadas esperado completa=1
  if ! pasta="$(pasta_da_sessao "$E_SESSAO_ID")"; then
    pare "não achei uma única pasta oficial com sessao_id $E_SESSAO_ID"
    return 1
  fi
  printf 'Pasta: %s\n' "$pasta"
  status_codigo="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("status"), d.get("codigo"))' "$pasta/resultado_sessao.json" 2>/dev/null)"
  rodadas="$(find "$pasta" -maxdepth 1 -type d -name 'bloco*_pos*_N*' | wc -l)"
  esperado=$((E_REPETICOES * ${#NIVEIS_OFICIAIS[@]}))
  printf 'resultado: %s; rodadas: %s de %s\n' "${status_codigo:-ausente}" "$rodadas" "$esperado"
  if [[ "${status_codigo%% *}" != concluida* || "$rodadas" -ne "$esperado" ]]; then completa=0; fi
  if [[ -f "$pasta/SHA256SUMS" ]]; then
    if ! (cd "$pasta" && sha256sum -c --quiet SHA256SUMS); then
      pare "SHA256SUMS da sessão com falha: $pasta"
      return 1
    fi
    printf 'SHA256SUMS OK\n'
  elif ((completa)); then
    pare "sessão completa sem SHA256SUMS: $pasta"
    return 1
  fi

  etapa "Rodadas válidas (orquestrador + verificador independente)"
  local saida resumo alerta inval_sessao
  if ! saida="$(contagem_validas "$pasta" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "a contagem de válidas falhou"
    return 1
  fi
  printf '%s\n' "$saida" | grep -v '^RESUMO '
  resumo="$(printf '%s\n' "$saida" | sed -n 's/^RESUMO //p')"
  local campos i
  read -r -a campos <<<"$resumo"
  alerta="${campos[0]:-1}"; inval_sessao="${campos[1]:-?}"; VALIDAS=("${campos[@]:2}")
  if ((${#VALIDAS[@]} != ${#NIVEIS_OFICIAIS[@]})); then
    pare "RESUMO da contagem ilegível: '$resumo'"
    return 1
  fi
  TEXTO_VALIDAS=""
  for i in "${!NIVEIS_OFICIAIS[@]}"; do TEXTO_VALIDAS+="${TEXTO_VALIDAS:+ }N${NIVEIS_OFICIAIS[$i]}=${VALIDAS[$i]}"; done
  nota "$E_SESSAO_ID: ${status_codigo:-sem resultado}; $rodadas/$esperado rodadas; $inval_sessao inválida(s) nesta sessão"
  nota "válidas acumuladas em $BACKEND: $TEXTO_VALIDAS (meta 30)"

  etapa "Limpeza e worktree"
  local recursos
  recursos="$(contar_recursos)" || { pare "docker não respondeu"; return 1; }
  if [[ "$recursos" != "0 0 0" ]]; then
    pare "sobraram recursos dvmm (containers volumes redes = $recursos); não remova à mão"
    return 1
  fi
  if ! worktree_limpa; then pare "worktree suja depois da sessão"; return 1; fi
  nota "sem containers, volumes ou redes dvmm; worktree limpa"

  etapa "Próximo passo"
  if ((alerta)); then
    pare "inválidas acima de 10% numa condição (D21e): pare e investigue com o revisor"
    return 1
  fi
  if ((!completa)); then
    if [[ "$E_MODO" == sessao ]]; then
      PROXIMO="sessão incompleta: avise o revisor. Com o ok: reboot no mesmo backend e bash ~/campanha_blocos/bloco_D.sh $K continuacao"
      nota "sessão incompleta: caso de continuação (D21b)"
      concluido "$PROXIMO"
      return 0
    fi
    pare "$E_MODO incompleta; não lance outra (avise o revisor)"
    return 1
  fi
  if ! proximo_passo; then pare "$PROXIMO"; return 1; fi
  concluido "$PROXIMO"
}

principal "$@"
```

## 9.1 BLOCO P — `bash ~/campanha_blocos/bloco_P.sh L-DVMM` ou `L-QEMU`

Piloto de capacidade para o plano de N alto (decisão de 06/12 ~15h; código em
`77a385d`). Não precisa de calibração: na categoria piloto o gate fica
`nao_calibrado` e só é registrado. A mitigação de tela (seção 6.1) é
obrigatória. Ordem: L-DVMM primeiro; depois troca para QEMU, reboot e L-QEMU.

O bloco:

1. confere o `SHA256SUMS` e o backend informado;
2. recusa se `~/campanha_logs/capacidade_<BACKEND>.txt` já existir;
3. pede as duas confirmações manuais, roda o checklist (com a mitigação),
   a espera de 300 s e o preflight oficial;
4. confere que não há containers, volumes ou redes `dvmm.rodada`;
5. lança pelo launcher, um N por vez e em ordem crescente (8, 16, 32, 64 e
   128), `--categoria piloto --niveis N --repeticoes 1`; espera cada um
   terminar (até 30 min, sem mandar sinal) e confere de novo os recursos;
6. para no primeiro N que falhar (rodada inválida, worker sem 60/60, limpeza
   não confirmada ou recursos sobrando);
7. imprime e salva em `~/campanha_logs/capacidade_<BACKEND>.txt` uma tabela
   com uma linha por N: status, workers 60/60, duração da rodada, tempo entre
   o fim da carga e o início da recuperação (logs + limpeza), limpeza ok, skew,
   RAM disponível mínima do host, swap in/out e a CPU total média nos 30 s de
   recuperação comparada com a do baseline de 20 s da rodada.

[ESTIMATIVA] ~25–30 min por backend, com a espera de 300 s.

OK se aparecer: `BLOCO P CONCLUÍDO` e a tabela com 5 linhas.
SE FALHAR: `PARE no BLOCO P`; mande ao revisor a tabela e o `PARE_*.txt`.

```bash
#!/usr/bin/env bash
# Campanha Sysbench (Linux) — BLOCO P: piloto de capacidade sem calibração: checklist, espera de 300 s, preflight e N = 8, 16, 32, 64, 128 (1 rodada cada), parando no primeiro N que falhar.
# Uso: bash ~/campanha_blocos/bloco_P.sh L-DVMM   |   bash ~/campanha_blocos/bloco_P.sh L-QEMU
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos confere este arquivo, que é idêntico ao
# bloco do protocolo/roteiro_manual_campanha.md.
BLOCO=P
set -u

REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
BLOCOS="$HOME/campanha_blocos"
INICIO="$(date +%Y%m%d_%H%M%S)"
ETAPA="início"
RESUMO=()
# Emenda 3 (D24): níveis oficiais e blocos por sessão.
NIVEIS_OFICIAIS=(1 4 16 64)
BLOCOS_SESSAO=15
mkdir -p "$LOGS/prints"

etapa() { ETAPA="$*"; printf '\n== [%s] %s ==\n' "$(date +%H:%M:%S)" "$*"; }
nota() { RESUMO+=("$*"); printf 'OK: %s\n' "$*"; }

pare() {
  local arquivo="$LOGS/PARE_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'PARE no BLOCO %s, etapa "%s" (%s)\n' "$BLOCO" "$ETAPA" "$(date '+%d/%m %H:%M:%S')"
    printf 'Motivo: %s\n' "$*"
    if ((${#RESUMO[@]})); then printf 'Já tinha passado:\n'; printf '  - %s\n' "${RESUMO[@]}"; fi
  } | tee "$arquivo"
  printf '\nCopie para o revisor a saída desde a etapa "%s" e o arquivo:\n  %s\n' "$ETAPA" "$arquivo"
  printf 'Não rode este bloco de novo antes da resposta do revisor. Não mande sinais, não apague nada.\n'
}

concluido() {
  local arquivo="$LOGS/resumo_bloco_${BLOCO}_${INICIO}.txt"
  {
    printf 'BLOCO %s CONCLUÍDO (%s)\n' "$BLOCO" "$(date '+%d/%m %H:%M')"
    printf -- '- %s\n' "${RESUMO[@]}"
    printf 'Próximo: %s\n' "$*"
  } >"$arquivo"
  printf '\n==================================================\n'
  cat "$arquivo"
  printf '==================================================\n(resumo salvo em %s)\n' "$arquivo"
}

confirmar() {
  local resposta
  read -r -p "$1 [s/N] " resposta
  [[ "$resposta" == s || "$resposta" == S ]]
}

conferir_blocos() {
  etapa "Conferir os arquivos dos blocos (SHA256SUMS)"
  if ! (cd "$BLOCOS" && sha256sum -c --quiet SHA256SUMS); then
    pare "SHA256SUMS de $BLOCOS não confere: algum bloco foi alterado"
    return 1
  fi
  printf 'blocos íntegros\n'
}

carregar_sorteio() {
  local arquivo="$REPO/protocolo/sorteio_sessoes.json"
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet sorteio_sessoes.json.sha256) >/dev/null 2>&1; then
    pare "sorteio ausente ou SHA-256 divergente"
    return 1
  fi
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' "$arquivo")"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' "$arquivo")"
  SHA_SORTEIO="$(sha256sum "$arquivo" | cut -d' ' -f1)"
  if [[ "$S" != 20261206 || ( "$ORDEM" != ABBA && "$ORDEM" != BAAB ) ]]; then
    pare "sorteio inesperado: S=$S ORDEM=$ORDEM"
    return 1
  fi
}

backend_sessao() {
  case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac
}

nome_no_docker_desktop() {
  case "$1" in L-DVMM) echo "Docker VMM" ;; L-QEMU) echo "QEMU" ;; *) echo "?" ;; esac
}

ler_sessao() {
  if [[ ! "${1:-}" =~ ^[1-4]$ ]]; then
    pare "informe o número da sessão (1 a 4), por exemplo: bash $0 1"
    return 1
  fi
  K="$1"
  BACKEND="$(backend_sessao "$K")"
  printf 'Sessão %s de %s: backend %s (%s no Docker Desktop); S=%s\n' \
    "$K" "$ORDEM" "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")" "$S"
}

worktree_limpa() {
  [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]
}

proposta_integra() {
  # A proposta existe e o .sha256 dela confere.
  [[ -n "${1:-}" && -f "$1" ]] && (cd "$(dirname "$1")" && sha256sum -c --quiet "$(basename "$1").sha256") >/dev/null 2>&1
}

loo_da_proposta() {
  # Imprime "reprovadas total" do leave-one-out da proposta.
  python3 -c 'import json,sys; l=json.load(open(sys.argv[1]))["leave_one_out"]; print(l["reprovadas"], l["total"])' "$1" 2>/dev/null
}

conferir_mitigacao_tela() {
  # Emenda 2: só vale depois que a operadora aplica a mitigação (o arquivo
  # $LOGS/mitigacao_tela.txt existe). A partir daí, todo checklist a exige.
  [[ -f "$LOGS/mitigacao_tela.txt" ]] || { MITIGACAO="NÃO aplicada"; return 0; }
  local v1 v2 v3
  v1="$(gsettings get org.gnome.desktop.session idle-delay 2>/dev/null)"
  v2="$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null)"
  v3="$(gsettings get org.gnome.settings-daemon.plugins.power idle-dim 2>/dev/null)"
  if [[ "$v1" == "uint32 0" && "$v2" == false && "$v3" == false ]]; then
    MITIGACAO="ativa"
    return 0
  fi
  MITIGACAO="QUEBRADA (idle-delay=$v1 lock-enabled=$v2 idle-dim=$v3)"
  return 1
}

conferir_backend_processos() {
  # L-DVMM: nenhum processo qemu. L-QEMU: exatamente um, o do Docker Desktop.
  local qemus n_qemu
  qemus="$(pgrep -a qemu || true)"
  n_qemu="$(printf '%s' "$qemus" | grep -c . || true)"
  case "$BACKEND" in
    L-DVMM) [[ "$n_qemu" -eq 0 ]] ;;
    L-QEMU) [[ "$n_qemu" -eq 1 && "$qemus" == *qemu-system*docker-desktop* ]] ;;
    *) return 1 ;;
  esac
}

checklist() {
  etapa "Checklist ($BACKEND)"
  local falhas=() valor abertos
  valor="$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -n 1)"
  [[ "$valor" == 1 ]] || falhas+=("carregador não está ligado (online=$valor)")
  valor="$(powerprofilesctl get 2>/dev/null)"
  [[ "$valor" == balanced ]] || falhas+=("perfil de energia '$valor' (esperado balanced)")
  valor="$(gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 2>/dev/null)"
  [[ "$valor" == "'nothing'" ]] || falhas+=("suspensão automática na tomada = $valor (esperado 'nothing')")
  if dpkg -l 2>/dev/null | grep -qi claude-desktop; then
    falhas+=("claude-desktop aparece no dpkg -l (rode o BLOCO A)")
  fi
  if [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" == active ]]; then
    printf 'vboxdrv ativo: vou parar com sudo (pode pedir a sua senha).\n'
    sudo systemctl stop vboxdrv.service || true
  fi
  [[ "$(systemctl is-active vboxdrv.service 2>/dev/null)" != active ]] || falhas+=("vboxdrv continua ativo")
  if lsmod | grep -qE '^vbox'; then
    falhas+=("módulo vbox carregado: $(lsmod | grep -E '^vbox' | cut -d' ' -f1 | tr '\n' ' ')")
  fi
  abertos="$(pgrep -a -x -i 'code|code-insiders|cursor|claude|claude-desktop|codex|copilot|firefox|firefox-bin|chrome|chromium|brave|discord|slack|virtualbox|virtualboxvm|vboxsvc|vboxheadless' || true)"
  if [[ -n "$abertos" ]]; then
    falhas+=("programas abertos: $(printf '%s\n' "$abertos" | awk '{print $2}' | sort -u | tr '\n' ' ')")
  fi
  worktree_limpa || falhas+=("worktree suja: $(git -C "$REPO" status --short | head -n 5 | tr '\n' ' ')")
  timeout 60 docker info >/dev/null 2>&1 || falhas+=("o Docker não respondeu ao 'docker info' (Docker Desktop está running?)")
  conferir_backend_processos || falhas+=("processos qemu não batem com $BACKEND: $(pgrep -a qemu | cut -c1-90 | tr '\n' ' ' || true)")
  conferir_mitigacao_tela || falhas+=("mitigação de tela aplicada antes, mas $MITIGACAO (esperado 0, false, false)")
  if [[ "$MITIGACAO" == "NÃO aplicada" ]]; then
    printf 'AVISO: mitigação de tela (emenda 2) NÃO aplicada: a tela pode apagar e bloquear durante a medição.\n'
  fi
  if ((${#falhas[@]})); then
    printf 'FALHOU: %s\n' "${falhas[@]}"
    pare "checklist com ${#falhas[@]} falha(s): $(printf '%s; ' "${falhas[@]}")"
    return 1
  fi
  nota "checklist OK: $BACKEND confirmado pelos processos, carregador, balanced, sem suspensão, vboxdrv parado, sem agentes, worktree limpa; mitigação de tela $MITIGACAO"
}

captura_leitura() {
  etapa "Captura do ambiente, só leitura (emenda 1b)"
  CAPTURA="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
  {
    printf 'capturado_em=%s backend_declarado=%s bloco=%s\n' "$(date --iso-8601=seconds)" "$BACKEND" "$BLOCO"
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
    # index não quebra com campo ausente (a imagem só tem ENTRYPOINT; PARE de 06/12 12:02).
    docker image inspect --format 'Id={{.Id}} Entrypoint={{json (index .Config "Entrypoint")}}' dockervmm-benchmark:1.0
    docker image inspect --format 'Cmd={{json (index .Config "Cmd")}}' dockervmm-benchmark:1.0 || printf 'Cmd=indisponível\n'
  } >"$CAPTURA" 2>&1
  grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$CAPTURA"
  if ! grep -q 'Operating System: Docker Desktop' "$CAPTURA" \
     || ! grep -q 'CPUs: 4$' "$CAPTURA" || ! grep -q '^Id=sha256:' "$CAPTURA"; then
    pare "captura incompleta (esperado Docker Desktop, CPUs: 4 e a imagem); arquivo: $CAPTURA"
    return 1
  fi
  nota "captura só de leitura: $CAPTURA"
}

espera_assentamento() {
  etapa "Espera de assentamento de 300 s (emenda 1a)"
  printf 'NÃO toque no notebook até o preflight começar.\n'
  local restante=300
  while ((restante > 0)); do
    printf '  faltam %3d s (%s)\n' "$restante" "$(date +%H:%M:%S)"
    sleep 60
    restante=$((restante - 60))
  done
  nota "espera de assentamento de 300 s cumprida ($(date +%H:%M))"
}

preflight() {
  etapa "Preflight oficial"
  mkdir -p "$REPO/dados/preflight"
  local destino="$REPO/dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
  local saida codigo
  saida="$(cd "$REPO" && python3 -B scripts/preflight_ambiente.py --modo oficial \
    --resource-saver inativo --saida "$destino" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) || ! grep -q '^Resultado: PASS$' <<<"$saida"; then
    pare "preflight sem PASS (código $codigo); relatório: $destino"
    return 1
  fi
  nota "preflight oficial PASS: $(basename "$destino")"
}

lancar() {
  # Uso: lancar ROTULO argumentos-do-launcher...  (sempre a partir de $LOGS)
  local rotulo="$1" saida
  shift
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "o launcher recusou o comando"
    return 1
  fi
  LANCAMENTO="$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  printf '%s\n' "$saida" | tee "$LANCAMENTO"
  PID_ATUAL="$(sed -n 's/^PID: //p' <<<"$saida")"
  LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' <<<"$saida")"
  if [[ ! "$PID_ATUAL" =~ ^[0-9]+$ || -z "$LOG_ATUAL" ]]; then
    pare "não consegui ler o PID e o log na saída do launcher"
    return 1
  fi
}

esperar_fim() {
  # Uso: esperar_fim PID LIMITE_EM_SEGUNDOS. Só espera; nunca manda sinal.
  local pid="$1" limite="$2" decorrido=0
  while kill -0 "$pid" 2>/dev/null; do
    if ((decorrido >= limite)); then return 1; fi
    sleep 30
    decorrido=$((decorrido + 30))
    if ((decorrido % 600 == 0)); then printf '  ainda rodando (%d min)\n' $((decorrido / 60)); fi
  done
}

contar_recursos() {
  # Imprime "containers volumes redes" com o rótulo dvmm.rodada.
  local tipo saida contagens=()
  for tipo in "ps -aq" "volume ls -q" "network ls -q"; do
    # shellcheck disable=SC2086
    saida="$(docker $tipo --filter label=dvmm.rodada 2>&1)" || { printf 'ERRO'; return 1; }
    contagens+=("$(printf '%s' "$saida" | grep -c . || true)")
  done
  printf '%s %s %s' "${contagens[@]}"
}

pasta_da_sessao() {
  # Imprime a pasta oficial cujo sessao_id é $1 (só se houver exatamente uma).
  python3 - "$REPO/dados/oficial/testes_basicos" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
achadas = []
for conf in sorted(base.glob("*/configuracao_usada.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") == alvo:
        achadas.append(conf.parent)
if len(achadas) == 1:
    print(achadas[0])
sys.exit(0 if len(achadas) == 1 else 1)
PY
}

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

NIVEIS_CAPACIDADE=(8 16 32 64 128)

linha_capacidade() {
  # Uso: linha_capacidade N PASTA. Imprime uma linha da tabela; retorna 0 só
  # se a rodada for válida, com 60/60 em todos os workers e limpeza confirmada.
  python3 -B - "$1" "$2" <<'PY'
import csv, json, sys
from pathlib import Path
n, pasta = int(sys.argv[1]), Path(sys.argv[2]) if sys.argv[2] else None

def ler(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

def f(v, fmt="{:.1f}"):
    return "?" if v is None else fmt.format(v)

sessao = (ler(pasta / "resultado_sessao.json") if pasta else None) or {}
rodadas = sorted(pasta.glob(f"bloco*_N{n}")) if pasta and pasta.is_dir() else []
if len(rodadas) != 1:
    print(f"{n} | sem rodada (sessão {sessao.get('status', '?')}) | ? | ? | ? | ? | ? | ? | ? | ?")
    sys.exit(1)
r = rodadas[0]
rr = ler(r / "resultado_rodada.json") or {}
try:
    with open(r / "resultados.csv" if (r / "resultados.csv").exists() else pasta / "resultados.csv",
              encoding="utf-8", newline="") as arq:
        linhas = [x for x in csv.DictReader(arq) if x.get("rodada") == r.name]
except OSError:
    linhas = []
completos = sum(1 for x in linhas if x.get("relatorios_janela") == "60"
                and not x.get("intervalos_ausentes") and not x.get("intervalos_duplicados"))
eventos = {}
try:
    with open(r / "eventos_host.csv", encoding="utf-8", newline="") as arq:
        for x in csv.DictReader(arq):
            eventos.setdefault(x["evento"], int(x["epoch_ns"]))
except (OSError, ValueError, KeyError):
    pass
def intervalo(a, b):
    return (eventos[b] - eventos[a]) / 1e9 if a in eventos and b in eventos else None
ram_min, swin, swout = None, 0, 0
try:
    with open(r / "host.csv", encoding="utf-8", newline="") as arq:
        for x in csv.DictReader(arq):
            if x.get("ram_disponivel_kib"):
                v = int(x["ram_disponivel_kib"])
                ram_min = v if ram_min is None else min(ram_min, v)
            swin += int(x.get("pswpin_delta_paginas") or 0)
            swout += int(x.get("pswpout_delta_paginas") or 0)
except (OSError, ValueError):
    ram_min, swin, swout = None, None, None
sinc = ler(r / "sincronizacao.json") or {}
bh = ler(r / "baseline_host.json") or {}
def cpu(chave):
    try:
        return bh[chave]["resumo"]["cpu_pct"]["cpu_total_pct"]["media"]
    except (KeyError, TypeError):
        return None
limpeza = rr.get("limpeza_confirmada")
ok = (rr.get("valida") is True and limpeza is True and completos == n == len(linhas)
      and sessao.get("codigo") == 0)
print(" | ".join([
    str(n),
    f"{rr.get('status', '?')} válida={rr.get('valida')}",
    f"{completos}/{n}",
    f(intervalo("inicio_coleta", "fim_coleta")),
    f(intervalo("janela_carga_fim", "recuperacao_inicio")),
    "sim" if limpeza is True else f"NÃO ({limpeza})",
    f(sinc.get("diferenca_primeiro_ultimo_inicio_ms"), "{:.2f}"),
    f(ram_min / 1024 if ram_min is not None else None, "{:.0f}"),
    f"{f(swin, '{}')}/{f(swout, '{}')}",
    f"{f(cpu('recuperacao'), '{:.2f}')} vs {f(cpu('baseline_rodada'), '{:.2f}')}",
]))
sys.exit(0 if ok else 1)
PY
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  case "${1:-}" in
    L-DVMM|L-QEMU) BACKEND="$1" ;;
    *) pare "informe o backend: bash $0 L-DVMM   ou   bash $0 L-QEMU"; return 1 ;;
  esac
  local saida_tabela="$LOGS/capacidade_${BACKEND}.txt"

  etapa "Conferências antes do piloto de capacidade ($BACKEND, N = ${NIVEIS_CAPACIDADE[*]})"
  if [[ -e "$saida_tabela" ]]; then
    pare "já existe $saida_tabela: o piloto de capacidade de $BACKEND já rodou; não repita sem o revisor"
    return 1
  fi
  if [[ ! -f "$LOGS/mitigacao_tela.txt" ]]; then
    pare "a mitigação de tela é obrigatória no BLOCO P: aplique os 3 gsettings do roteiro (seção 6.1) e crie $LOGS/mitigacao_tela.txt"
    return 1
  fi
  confirmar "O Docker Desktop está aberto, 'running', com $(nome_no_docker_desktop "$BACKEND") selecionado?" \
    || { pare "Docker Desktop não confirmado pela operadora"; return 1; }
  confirmar "Carregador ligado, tampa ABERTA, Resource Saver INATIVO e print salvo em $LOGS/prints?" \
    || { pare "condições manuais não confirmadas"; return 1; }
  nota "piloto de capacidade de $BACKEND (sem calibração; gate registrado como nao_calibrado, não bloqueia o piloto)"

  checklist || return 1
  espera_assentamento || return 1
  preflight || return 1

  local recursos
  recursos="$(contar_recursos)"
  if [[ "$recursos" != "0 0 0" ]]; then
    pare "já havia recursos dvmm.rodada antes do piloto (containers volumes redes = $recursos)"
    return 1
  fi

  local n pasta linha codigo falhou="" tabela=()
  for n in "${NIVEIS_CAPACIDADE[@]}"; do
    etapa "Piloto de capacidade N=$n (60 s de baseline + 1 rodada). Não toque no notebook."
    lancar "capacidade_${BACKEND}_N${n}" --backend "$BACKEND" --categoria piloto \
      --resource-saver inativo --niveis "$n" --repeticoes 1 || { falhou="N=$n: launcher"; break; }
    if ! esperar_fim "$PID_ATUAL" 1800; then
      pare "N=$n ainda roda depois de 30 min; NÃO mande sinal; espere e avise o revisor"
      return 1
    fi
    tail -n 5 "$LOG_ATUAL"
    pasta="$(sed -n 's/^.*Arquivos em: //p' "$LOG_ATUAL" | tail -n 1)"
    linha="$(linha_capacidade "$n" "$pasta")"
    codigo=$?
    recursos="$(contar_recursos)"
    if [[ "$recursos" != "0 0 0" ]]; then
      linha="$linha | SOBRARAM recursos ($recursos)"
      codigo=1
    fi
    tabela+=("$linha")
    printf '%s\n' "$linha"
    if ((codigo != 0)) || grep -q 'failed with exit status' "$LOG_ATUAL"; then
      falhou="N=$n (pasta: ${pasta:-não informada}; log: $LOG_ATUAL)"
      break
    fi
    nota "N=$n OK: $pasta"
  done

  etapa "Tabela de capacidade ($BACKEND)"
  {
    printf 'Piloto de capacidade %s, %s (categoria piloto, 1 rodada por N, sem calibração)\n' "$BACKEND" "$(date --iso-8601=seconds)"
    printf 'N | status | workers 60/60 | duração da rodada (s) | fim da carga até a recuperação: logs+limpeza (s) | limpeza ok | skew (ms) | RAM disp. mín. host (MiB) | swap in/out (páginas) | CPU total média: recuperação 30 s vs baseline 20 s (%%)\n'
    if ((${#tabela[@]})); then printf '%s\n' "${tabela[@]}"; fi
    if [[ -n "$falhou" ]]; then printf 'PAROU em %s\n' "$falhou"; fi
  } | tee "$saida_tabela"
  if [[ -n "$falhou" ]]; then
    pare "piloto de capacidade falhou em $falhou; os N maiores não foram rodados. Mande a tabela ($saida_tabela) ao revisor"
    return 1
  fi
  concluido "mande a tabela ($saida_tabela) ao revisor."
}

principal "$@"
```

## O que fazer se falhar

1. **Pare.** Não relance a mesma sessão e não troque a ordem. As únicas
   reposições previstas são a continuação e os extras, pelo BLOCO D, e só
   depois do ok do revisor.
2. **Preserve tudo:** a pasta em `dados/`, os `lancamento_*.log`,
   `*_lancamento.txt`, `PARE_*.txt` e `resumo_*.txt` em `~/campanha_logs` e os
   prints. Não apague containers nem volumes à mão.
3. Para interromper uma sessão em andamento: **um único**
   `kill -INT -- -<PID>` e espere o processo sumir de `ps -p <PID>`. Nunca
   mande um segundo sinal (D23). O PID está no `ultimo_lancamento.txt` e no
   `*_lancamento.txt` mais recente em `~/campanha_logs`.
4. Mande ao revisor o arquivo `PARE_*.txt` e a saída do bloco.

## Histórico do ambiente

- 06/12/2026 ~17h: pilotos de capacidade feitos nos dois backends; emenda 3
  (D24–D26): N oficiais = 1, 4, 16, 64; recuperação de 30 s mantida; blocos
  C, D e E parametrizados; nova ordem: L-QEMU primeiro, depois a tentativa 2
  do L-DVMM, depois a sessão 1. Código congelado de novo
  (`pre-k8-codigo-congelado-3`).
- 06/12/2026 ~15h: decisão da operadora e do revisor de testar N alto. Ordem
  nova: código mínimo (`77a385d`, níveis até 128) → BLOCO P nos dois backends,
  sem calibração → escolha dos níveis → emenda 3 + tag → calibrações (L-QEMU
  primeiro, depois a tentativa 2 do L-DVMM) → sessão 1. Exceção à regra de
  congelamento aprovada porque não há calibração aprovada.

- 06/12/2026 ~10h30: o app Claude Desktop (Linux beta) estava instalado; o
  Cowork desse app usa VM QEMU/KVM. Em 06/12 ~10h50 o pacote
  `claude-desktop 18.35363.2` ainda aparecia no `dpkg -l`. Em 06/12 ~11h25 o
  Claude Code conferiu **[VERIFICADO]**:
  - `dpkg -l` já não lista `claude-desktop`;
  - nenhum arquivo de `/etc/apt/sources.list.d/` menciona anthropic ou
    claude (o diretório foi modificado às 11h03).

  O BLOCO A confere de novo, e o checklist de B e D recusa se o pacote voltar.
- 06/12/2026 ~11h: Docker Desktop configurado em L-QEMU **[RELATADO]** pela
  Sarah. Como o sorteio deu ABBA, é preciso trocar para Docker VMM antes do
  primeiro reboot.
- 06/12/2026 ~11h25: `vboxdrv.service` ativo e habilitado no boot
  **[VERIFICADO]**. O checklist para o serviço a cada boot.
- 06/12/2026 12:02:45: o `bloco_B.sh 1` (L-DVMM) parou com PARE na captura,
  **antes** da espera de 300 s, do preflight e do K=8; nada foi medido. Causa
  **[VERIFICADO]**: com o Docker 29.9.3, `docker image inspect --format
  '... {{json .Config.Cmd}}'` falha ("map has no entry for key \"Cmd\""),
  porque a imagem `dockervmm-benchmark:1.0` (ID 398307c0d127) só tem
  ENTRYPOINT. Correção operacional, antes de qualquer dado (não muda o
  protocolo): o format passou a usar `index .Config "Cmd"`, que dá `null`
  sem erro, em uma linha separada. As strings e os campos que os blocos B–E
  procuram foram conferidos no código e, onde havia arquivo, contra os dados
  reais de 04–05/12. Os arquivos `PARE_bloco_B_20261206_120232.txt` e
  `ambiente_L-DVMM_20261206_120245.txt` ficam em `~/campanha_logs`. Rodar o
  `bloco_B.sh 1` de novo é permitido (não houve lançamento do K=8).
- 06/12/2026 12:21:51–12:30:21: K=8 do L-DVMM, **tentativa 1: CALIBRAÇÃO
  REPROVADA** (LOO 1/8; emenda 2). Pasta
  `dados/piloto/calibracao/20261206_122151_bbe9a7`; proposta
  `config/propostas/limiares_L-DVMM_20261206T153021Z.json` (SHA-256
  `1ff473a9…dfa82e6ab2`), preservadas e nunca aprovadas. A baseline 1
  (12:21:51–12:22:51) reprovou em CPU média, desvio e CPU lógica mais ocupada:
  pico de 12:22:29 a 12:22:40 nas CPUs 0 e 2 (até 92 %). Causa provável
  **[HIPÓTESE, confiança alta]**: a tela do GNOME escureceu e bloqueou por
  inatividade (`idle-delay` 300 s, `lock-delay` 0, `idle-dim` true). Os
  indícios: o gnome-shell usou ~13,7 % de uma CPU dentro da baseline 1, contra
  ≤ 0,9 % nas outras 7; o journal mostra o gnome-shell e o `update-notifier`
  reagindo às 12:22:28–39; e a sessão foi desbloqueada às 12:34:12. A espera
  de 300 s da emenda 1 tem a mesma duração do `idle-delay`, então o bloqueio
  tende a cair na 1ª baseline de todo K=8 e no baseline de sessão.

## Por que esta forma de parar

Teste de 06/12/2026 com um script inofensivo no mesmo encadeamento do
launcher (`nohup env --default-signal=INT setsid systemd-inhibit … python3`),
systemd 259:

- `kill -INT <PID>`: o PID é o do `systemd-inhibit`, que ignora SIGINT
  (`SigIgn` inclui SIGINT) e não repassa o sinal. O Python não recebeu nada e
  nada terminou.
- `kill -INT -- -<PID>`: o `setsid` torna o PID líder da sessão e do grupo, e o
  sinal vai ao grupo inteiro. O Python recebeu **um** SIGINT, fez a limpeza
  simulada de 4 s, terminou com 130, o `systemd-inhibit` saiu depois dele e não
  ficou processo órfão.

O launcher passou a imprimir `kill -INT -- -<PID>` (commit `d2dd846`). O teste
automático simula o `systemd-inhibit` real.

No BLOCO C, o piloto 1 roda em primeiro plano e o Ctrl+C do terminal chega ao
orquestrador **e** ao próprio bloco. Um `trap` no bloco o mantém vivo
enquanto o orquestrador faz a limpeza e sai com 130. Isso foi testado num
pseudo-terminal com ^C real, com stubs.
