#!/usr/bin/env bash
# Campanha Redis — BLOCO RD: checklist, captura só de leitura, imagens, espera de 300 s, preflight e lançamento da sessão Redis (ou continuação/extras). [PROPOSTA]
# Uso: bash ~/campanha_blocos_redis/bloco_RD.sh K   |   K continuacao   |   K extra X
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos_redis confere este arquivo, que é idêntico
# a protocolo/blocos_redis/bloco_RD.sh do branch redis.
BLOCO=RD
set -u

REPO="${REPO_REDIS:-$HOME/docker-vmm-redis}"
LOGS="$HOME/campanha_logs"
BLOCOS="$HOME/campanha_blocos_redis"
IMAGENS="$HOME/campanha_redis_imagens"
MANIFESTO="$IMAGENS/manifesto_imagens_redis.json"
INICIO="$(date +%Y%m%d_%H%M%S)"
ETAPA="início"
RESUMO=()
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

worktree_limpa() {
  [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]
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

nome_no_docker_desktop() {
  case "$1" in L-DVMM) echo "Docker VMM" ;; L-QEMU) echo "QEMU" ;; *) echo "?" ;; esac
}

conferir_branch() {
  local ramo
  ramo="$(git -C "$REPO" rev-parse --abbrev-ref HEAD)"
  if [[ "$ramo" != redis ]]; then
    pare "o repositório está no branch '$ramo'; a campanha Redis roda no branch redis"
    return 1
  fi
}

captura_leitura_redis() {
  etapa "Captura do ambiente, só leitura (Redis)"
  CAPTURA="$LOGS/ambiente_redis_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
  {
    printf 'capturado_em=%s backend_declarado=%s bloco=%s\n' "$(date --iso-8601=seconds)" "$BACKEND" "$BLOCO"
    printf '\n== Python ==\n'; python3 --version
    printf '\n== git ==\n'; git -C "$REPO" rev-parse HEAD; git -C "$REPO" rev-parse --abbrev-ref HEAD
    printf '\n== Docker version ==\n'; docker version
    printf '\n== Docker info ==\n'
    docker info | grep -E '^( Server Version| Operating System| Kernel Version| OSType| Architecture| CPUs| Total Memory):'
    printf '\n== Kernel do host ==\n'; uname -a
    printf '\n== Módulos KVM/VirtualBox ==\n'; lsmod | grep -E 'kvm|vbox' || printf 'nenhum\n'
    printf '\n== Perfil de energia ==\n'; powerprofilesctl get
    printf '\n== Governors ==\n'; cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null | sort | uniq -c
    printf '\n== intel_pstate no_turbo ==\n'; cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null || printf 'indisponível\n'
    printf '\n== Imagens Redis ==\n'
    docker image inspect --format 'Ref={{index .RepoTags 0}} Id={{.Id}}' redis:8.2.11-bookworm docker-vmm-memtier:2.5.1
  } >"$CAPTURA" 2>&1
  grep -E 'Server Version|Operating System|CPUs|^Ref=' "$CAPTURA"
  if ! grep -q 'Operating System: Docker Desktop' "$CAPTURA" \
     || ! grep -q 'CPUs: 4$' "$CAPTURA" || [[ "$(grep -c '^Ref=.* Id=sha256:' "$CAPTURA")" != 2 ]]; then
    pare "captura incompleta (esperado Docker Desktop, CPUs: 4 e as duas imagens Redis); arquivo: $CAPTURA"
    return 1
  fi
  nota "captura só de leitura: $CAPTURA"
}

imagens_redis() {
  # Primeiro backend: cria o tar e o manifesto. Depois: confere e, se faltar, carrega o tar.
  etapa "Imagens Redis iguais nos dois backends (manifesto)"
  local saida codigo
  if [[ ! -f "$MANIFESTO" ]]; then
    confirmar "Não há manifesto em $IMAGENS. Este é o PRIMEIRO backend e as imagens já estão prontas?" \
      || { pare "manifesto de imagens ausente; veja a seção de imagens do roteiro Redis"; return 1; }
    saida="$(cd "$REPO" && python3 -B -m scripts.redis_imagens salvar --pasta "$IMAGENS" 2>&1)"
    codigo=$?
    printf '%s\n' "$saida"
    if ((codigo != 0)); then pare "redis_imagens salvar falhou (código $codigo)"; return 1; fi
    nota "imagens salvas: $(sed -n 's/^tar SHA-256: //p' <<<"$saida" | cut -c1-16)… em $IMAGENS"
  fi
  saida="$(cd "$REPO" && python3 -B -m scripts.redis_imagens conferir --manifesto "$MANIFESTO" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida"
  if ((codigo != 0)) && grep -q 'AUSENTE' <<<"$saida" && ! grep -qE 'DIFERENTE|ID diferente' <<<"$saida"; then
    printf 'Imagens ausentes neste backend: carregando o tar conferido.\n'
    saida="$(cd "$REPO" && python3 -B -m scripts.redis_imagens carregar --manifesto "$MANIFESTO" 2>&1)"
    codigo=$?
    printf '%s\n' "$saida"
  fi
  if ((codigo != 0)); then
    pare "as imagens Redis não conferem com o manifesto (veja acima); não troque imagem sem o revisor"
    return 1
  fi
  nota "imagens Redis conferem com o manifesto ($MANIFESTO)"
}

lancar_redis() {
  # Uso: lancar_redis ROTULO argumentos-do-launcher...  (sempre a partir de $LOGS)
  local rotulo="$1" saida
  shift
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_redis.sh" "$@" 2>&1)"; then
    printf '%s\n' "$saida"
    pare "o launcher Redis recusou o comando"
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

contar_recursos_redis() {
  # Imprime "containers volumes redes" com o rótulo dvmm.redis.tentativa.
  local tipo saida contagens=()
  for tipo in "ps -aq" "volume ls -q" "network ls -q"; do
    # shellcheck disable=SC2086
    saida="$(docker $tipo --filter label=dvmm.redis.tentativa 2>&1)" || { printf 'ERRO'; return 1; }
    contagens+=("$(printf '%s' "$saida" | grep -c . || true)")
  done
  printf '%s %s %s' "${contagens[@]}"
}

sem_recursos_redis() {
  local recursos
  recursos="$(contar_recursos_redis)"
  if [[ "$recursos" != "0 0 0" ]]; then
    pare "há recursos Redis do experimento (containers volumes redes = $recursos); não remova à mão"
    return 1
  fi
}

carregar_decisoes_redis() {
  # Sorteio ABBA/BAAB com a semente Redis escolhida pela Sarah e níveis registrados.
  local sorteio="$REPO/protocolo/sorteio_sessoes_redis.json" niveis="$REPO/protocolo/niveis_redis.json"
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet sorteio_sessoes_redis.json.sha256) >/dev/null 2>&1; then
    pare "sorteio Redis ausente ou SHA-256 divergente (protocolo/sorteio_sessoes_redis.json)"
    return 1
  fi
  if ! (cd "$REPO/protocolo" && sha256sum -c --quiet niveis_redis.json.sha256) >/dev/null 2>&1; then
    pare "níveis Redis ausentes ou SHA-256 divergente (protocolo/niveis_redis.json)"
    return 1
  fi
  R="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' "$sorteio")"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' "$sorteio")"
  SHA_SORTEIO="$(sha256sum "$sorteio" | cut -d' ' -f1)"
  mapfile -t NIVEIS < <(python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["niveis"], sep="\n")' "$niveis")
  if [[ ! "$R" =~ ^[0-9]+$ || ( "$ORDEM" != ABBA && "$ORDEM" != BAAB ) || ${#NIVEIS[@]} -lt 1 ]]; then
    pare "decisões Redis inesperadas: R=$R ORDEM=$ORDEM NIVEIS=${NIVEIS[*]}"
    return 1
  fi
  if [[ "$R" == 20261206 ]]; then
    pare "a semente Redis é igual à do Sysbench (20261206); a Sarah deve escolher uma semente própria"
    return 1
  fi
}

backend_sessao() {
  case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac
}

ler_sessao() {
  if [[ ! "${1:-}" =~ ^[1-4]$ ]]; then
    pare "informe o número da sessão Redis (1 a 4), por exemplo: bash $0 1"
    return 1
  fi
  K="$1"
  BACKEND="$(backend_sessao "$K")"
  printf 'Sessão Redis %s de %s: backend %s (%s no Docker Desktop); R=%s; níveis %s\n' \
    "$K" "$ORDEM" "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")" "$R" "${NIVEIS[*]}"
}

pasta_da_sessao_redis() {
  # Imprime a pasta oficial Redis cujo sessao_id é $1 (só se houver exatamente uma),
  # ignorando tentativas bloqueadas pelo gate do baseline de sessão.
  python3 - "$REPO/dados/oficial/redis" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
achadas = []
for conf in sorted(base.glob("*/configuracao_sessao.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") != alvo:
        continue
    try:
        status = json.loads((conf.parent / "resultado_sessao.json").read_text(encoding="utf-8")).get("status")
    except (OSError, ValueError):
        status = None
    # Tentativa bloqueada pelo gate (1ª reprovação, DR6) não tem rodadas: não conta.
    if status != "bloqueado_por_gate_baseline":
        achadas.append(conf.parent)
if len(achadas) == 1:
    print(achadas[0])
sys.exit(0 if len(achadas) == 1 else 1)
PY
}

tentativas_gate_redis() {
  # Imprime "G O" para o sessao_id $1: G = tentativas bloqueadas pelo gate do baseline de
  # sessão (60 s); O = outras pastas (sessão que passou do gate ou terminou de outro jeito).
  python3 - "$REPO/dados/oficial/redis" "$1" <<'PY'
import json, sys
from pathlib import Path
base, alvo = Path(sys.argv[1]), sys.argv[2]
gate = outras = 0
for conf in sorted(base.glob("*/configuracao_sessao.json")) if base.is_dir() else []:
    try:
        d = json.loads(conf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if (d.get("sessao") or {}).get("sessao_id") != alvo:
        continue
    try:
        status = json.loads((conf.parent / "resultado_sessao.json").read_text(encoding="utf-8")).get("status")
    except (OSError, ValueError):
        status = None
    if status == "bloqueado_por_gate_baseline":
        gate += 1
    else:
        outras += 1
print(gate, outras)
PY
}

conferir_reboot_depois_da_tentativa_bloqueada() {
  # D18 na nova tentativa (DR6): o boot atual tem de ser POSTERIOR ao lançamento bloqueado.
  local boot bloqueada
  if [[ -z "${1:-}" || ! -f "$1" ]]; then
    pare "não achei o arquivo de lançamento da tentativa bloqueada pelo gate (${1:-vazio}); sem ele não dá para conferir o reboot (D18): avise o revisor"
    return 1
  fi
  boot="$(date -d "$(uptime -s)" +%s 2>/dev/null)" || boot=""
  bloqueada="$(stat -c %Y "$1" 2>/dev/null)" || bloqueada=""
  if [[ ! "$boot" =~ ^[0-9]+$ || ! "$bloqueada" =~ ^[0-9]+$ ]]; then
    pare "não consegui conferir o reboot depois da tentativa bloqueada (uptime -s / $1)"
    return 1
  fi
  if ((boot <= bloqueada)); then
    pare "sem reboot depois da tentativa bloqueada pelo gate (boot $(date -d "@$boot" '+%d/%m %H:%M'), tentativa $(date -d "@$bloqueada" '+%d/%m %H:%M')): faça o reboot (D18) e rode de novo"
    return 1
  fi
  nota "reboot conferido depois da tentativa bloqueada (boot $(date -d "@$boot" '+%d/%m/%Y %H:%M %z'))"
}

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

blocos_restantes_redis() {
  # Mesma regra do Sysbench (D21b): o último bloco iniciado só conta como
  # concluído se todas as suas rodadas forem válidas; restantes = 15 - concluídos.
  python3 -B - "$1" "${#NIVEIS[@]}" <<'PY'
import json, re, sys
from pathlib import Path
pasta, por_bloco = Path(sys.argv[1]), int(sys.argv[2])
padrao = re.compile(r"^rodada_b(?P<b>\d+)_p\d+_N\d+$")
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
print(15 - concluidos)
PY
}

preparar_modo() {
  # Define ROTULO, SESSAO_ID, REPETICOES, SEMENTE, ORIGEM conforme o modo.
  MODO="${1:-sessao}"
  case "$MODO" in
    sessao)
      if compgen -G "$LOGS/redis-sessao-${K}_*_lancamento.txt" >/dev/null; then
        # DR6 (06/12/2026): 1 reprovação do gate permite UMA nova tentativa (depois de
        # reboot); 2 reprovações seguidas = PARE, nova decisão com emenda.
        local gate outras
        read -r gate outras < <(tentativas_gate_redis "redis-sessao-$K")
        if ((gate >= 2)); then
          pare "o baseline de sessão de 60 s reprovou 2 vezes seguidas na sessão Redis $K: PARE; nova decisão com emenda (sem recalibração silenciosa)"
          return 1
        fi
        if ((gate != 1 || outras != 0)); then
          pare "a sessão Redis $K já foi lançada antes; não relance (só continuação ou extras)"
          return 1
        fi
        nota "sessão Redis $K: 2ª tentativa depois de 1 reprovação do gate do baseline de sessão (DR6)"
        RETENTATIVA_GATE=1
        LANCAMENTO_BLOQUEADO="$(compgen -G "$LOGS/redis-sessao-${K}_*_lancamento.txt" | sort | tail -n 1)"
      fi
      ROTULO="redis-sessao-$K"; SESSAO_ID="redis-sessao-$K"; REPETICOES=15; SEMENTE=$((R + K))
      ORIGEM="protocolo/sorteio_sessoes_redis.json SHA256=$SHA_SORTEIO"
      ;;
    continuacao)
      local pasta kc
      if ! compgen -G "$LOGS/redis-sessao-${K}_*_lancamento.txt" >/dev/null; then
        pare "não há lançamento da sessão Redis $K para continuar"
        return 1
      fi
      if compgen -G "$LOGS/redis-continuacao-*-sessao-${K}_*_lancamento.txt" >/dev/null; then
        pare "a sessão Redis $K já teve uma continuação; não lance outra (avise o revisor)"
        return 1
      fi
      if ! pasta="$(pasta_da_sessao_redis "redis-sessao-$K")"; then
        pare "não achei uma única pasta oficial Redis com sessao_id redis-sessao-$K"
        return 1
      fi
      REPETICOES="$(blocos_restantes_redis "$pasta")"
      if [[ ! "$REPETICOES" =~ ^[0-9]+$ ]] || ((REPETICOES < 1 || REPETICOES > 15)); then
        pare "blocos restantes fora de 1-15: $REPETICOES"
        return 1
      fi
      kc=$(( $(compgen -G "$LOGS/redis-continuacao-*_lancamento.txt" | wc -l) + 1 ))
      ROTULO="redis-continuacao-${kc}-sessao-$K"; SESSAO_ID="redis-sessao-$K-continuacao-$kc"
      SEMENTE=$((R + 10 + kc))
      ORIGEM="protocolo/sorteio_sessoes_redis.json SHA256=$SHA_SORTEIO; continuação de $pasta"
      ;;
    extra)
      local x="${2:-}" ke feitos
      if [[ ! "$x" =~ ^[1-3]$ ]]; then pare "uso: bash $0 $K extra X (X = 1 a 3 blocos)"; return 1; fi
      if [[ "$(ultima_posicao_do_backend "$BACKEND")" != "$K" ]]; then
        pare "extras só na última sessão de $BACKEND (posição $(ultima_posicao_do_backend "$BACKEND"))"
        return 1
      fi
      feitos="$(awk '{s += $1} END {print s + 0}' "$LOGS/extras_redis_${BACKEND}.txt" 2>/dev/null || echo 0)"
      if ((feitos + x > 3)); then
        pare "passaria de 3 blocos extras Redis em $BACKEND (já feitos: $feitos)"
        return 1
      fi
      ke=$(( $(compgen -G "$LOGS/redis-extra-*_lancamento.txt" | wc -l) + 1 ))
      ROTULO="redis-extra-${BACKEND}-$ke"; SESSAO_ID="redis-extra-$BACKEND-$ke"; REPETICOES="$x"
      SEMENTE=$((R + 20 + ke))
      ORIGEM="protocolo/sorteio_sessoes_redis.json SHA256=$SHA_SORTEIO; blocos extras"
      ;;
    *)
      pare "modo desconhecido '$MODO' (use: K, K continuacao ou K extra X)"
      return 1
      ;;
  esac
  printf 'Modo %s: sessao_id=%s, %s blocos (%s rodadas), semente %s\n' \
    "$MODO" "$SESSAO_ID" "$REPETICOES" "$((REPETICOES * ${#NIVEIS[@]}))" "$SEMENTE"
  if [[ "$MODO" != sessao ]]; then
    confirmar "O revisor autorizou esta $MODO?" || { pare "sem autorização do revisor"; return 1; }
  fi
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  conferir_branch || return 1
  carregar_decisoes_redis || return 1
  ler_sessao "${1:-}" || return 1

  etapa "Conferências antes de começar"
  preparar_modo "${2:-sessao}" "${3:-}" || return 1
  if [[ ! -f "$REPO/config/limiares_${BACKEND}.json" ]]; then
    pare "$BACKEND sem calibração aprovada: config/limiares_${BACKEND}.json ausente (ver DR6 no protocolo)"
    return 1
  fi
  if [[ ! -f "$MANIFESTO" ]]; then
    pare "manifesto de imagens ausente ($MANIFESTO); rode antes o BLOCO RP"
    return 1
  fi
  confirmar "Reboot feito, Docker Desktop 'running' com $(nome_no_docker_desktop "$BACKEND") selecionado?" \
    || { pare "Docker Desktop não confirmado pela operadora"; return 1; }
  confirmar "Carregador ligado, tampa ABERTA, Resource Saver INATIVO e print salvo em $LOGS/prints?" \
    || { pare "condições manuais não confirmadas"; return 1; }
  nota "$SESSAO_ID ($ORDEM, posição $K): $BACKEND, níveis ${NIVEIS[*]}, $REPETICOES blocos, semente $SEMENTE"
  if [[ "${RETENTATIVA_GATE:-0}" == 1 ]]; then
    # Nova tentativa depois do gate: checklist COMPLETO como numa sessão nova (abaixo:
    # checklist, imagens, captura, 300 s, preflight), mais reboot conferido e mitigação
    # de tela obrigatória.
    conferir_reboot_depois_da_tentativa_bloqueada "$LANCAMENTO_BLOQUEADO" || return 1
    if [[ ! -f "$LOGS/mitigacao_tela.txt" ]]; then
      pare "a nova tentativa depois do gate exige a mitigação de tela (crie $LOGS/mitigacao_tela.txt depois de aplicá-la)"
      return 1
    fi
  fi

  checklist || return 1
  imagens_redis || return 1
  captura_leitura_redis || return 1
  sem_recursos_redis || return 1
  espera_assentamento || return 1
  preflight || return 1

  etapa "Lançar $SESSAO_ID"
  if ! worktree_limpa; then pare "worktree suja antes do lançamento"; return 1; fi
  lancar_redis "$ROTULO" --backend "$BACKEND" --categoria oficial --resource-saver inativo \
    --sessao-id "$SESSAO_ID" --sequencia "$ORDEM" --posicao-sessao "$K" \
    --origem-sorteio "$ORIGEM" --niveis "${NIVEIS[@]}" --repeticoes "$REPETICOES" \
    --semente "$SEMENTE" --manifesto-imagens "$MANIFESTO" || return 1
  if [[ "$MODO" == extra ]]; then printf '%s\n' "$REPETICOES" >>"$LOGS/extras_redis_${BACKEND}.txt"; fi
  printf 'K=%s\nMODO=%s\nROTULO=%s\nSESSAO_ID=%s\nBACKEND=%s\nREPETICOES=%s\nSEMENTE=%s\nPID=%s\nLOG=%s\nLANCAMENTO=%s\n' \
    "$K" "$MODO" "$ROTULO" "$SESSAO_ID" "$BACKEND" "$REPETICOES" "$SEMENTE" \
    "$PID_ATUAL" "$LOG_ATUAL" "$LANCAMENTO" >"$LOGS/ultimo_lancamento_redis.txt"
  nota "lançada: PID $PID_ATUAL; log $LOG_ATUAL"

  etapa "Conferência dos primeiros 2 min (baseline de sessão e gate)"
  sleep 120
  tail -n 5 "$LOG_ATUAL"
  if grep -q 'bloqueada pelo gate de baseline' "$LOG_ATUAL"; then
    if [[ "$MODO" == sessao ]] && read -r gate_k _ < <(tentativas_gate_redis "$SESSAO_ID") && ((gate_k == 1)); then
      pare "o gate do baseline de sessão REPROVOU (1ª vez) na sessão Redis $K. Depois do ok do revisor: reboot, checklist e rode de novo: bash ~/campanha_blocos_redis/bloco_RD.sh $K (uma única nova tentativa; na 2ª reprovação, PARE com emenda)"
    else
      pare "o gate do baseline de sessão REPROVOU de novo: PARE; nova decisão com emenda (sem recalibração silenciosa)"
    fi
    return 1
  fi
  if ! kill -0 "$PID_ATUAL" 2>/dev/null || grep -qE 'bloqueada|bloqueado|recusado|^ERRO' "$LOG_ATUAL"; then
    pare "a sessão parou nos primeiros 2 min (gate, conferência ou erro); veja $LOG_ATUAL"
    return 1
  fi
  nota "passou do baseline de sessão; rodando ($(date +%H:%M))"

  local soma=0 n
  for n in "${NIVEIS[@]}"; do soma=$((soma + 135 + 5 * n)); done
  printf '\nPID: %s\n' "$PID_ATUAL"
  printf 'Parar só se precisar: UM único  kill -INT -- -%s  e esperar a limpeza.\n' "$PID_ATUAL"
  printf 'Acompanhar no máximo a cada 15-20 min:  tail -n 5 %s\n' "$LOG_ATUAL"
  printf 'Fim previsto [ESTIMATIVA, refazer com o piloto]: ~%s min a partir do lançamento.\n' \
    "$((REPETICOES * soma / 60 + 3))"
  concluido "não toque no notebook; quando o processo terminar: bash ~/campanha_blocos_redis/bloco_RE.sh $K"
}

principal "$@"
