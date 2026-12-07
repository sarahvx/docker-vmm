#!/usr/bin/env bash
# Campanha Redis — BLOCO RE: confere o fim da sessão Redis K, a integridade, a limpeza e as contagens por condição, e diz o próximo passo. [PROPOSTA]
# Uso: bash ~/campanha_blocos_redis/bloco_RE.sh K
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos_redis confere este arquivo, que é idêntico
# a protocolo/blocos_redis/bloco_RE.sh do branch redis.
BLOCO=RE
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

ultima_posicao_do_backend() {
  local i ultima=0
  for i in 1 2 3 4; do [[ "$(backend_sessao "$i")" == "$1" ]] && ultima="$i"; done
  printf '%s' "$ultima"
}

contagens_redis() {
  # Soma as rodadas válidas por N em todas as pastas oficiais Redis do backend $1.
  # Saída: linhas "N validas tentadas"; código 2 se alguma condição tiver mais de 10% inválidas.
  python3 -B - "$REPO/dados/oficial/redis" "$1" <<'PY'
import json, sys
from pathlib import Path
base, backend = Path(sys.argv[1]), sys.argv[2]
por_n = {}
for conf in sorted(base.glob("*/configuracao_sessao.json")) if base.is_dir() else []:
    d = json.loads(conf.read_text(encoding="utf-8"))
    if d.get("backend_declarado") != backend:
        continue
    for r in conf.parent.glob("rodada_*/resultado_rodada.json"):
        rodada = json.loads(r.read_text(encoding="utf-8"))
        c = por_n.setdefault(rodada["n"], [0, 0])
        c[0] += bool(rodada.get("valida"))
        c[1] += 1
excesso = False
for n, (validas, tentadas) in sorted(por_n.items()):
    print(n, validas, tentadas)
    excesso |= (tentadas - validas) > 0.10 * tentadas
sys.exit(2 if excesso else 0)
PY
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  conferir_branch || return 1
  carregar_decisoes_redis || return 1
  ler_sessao "${1:-}" || return 1

  etapa "Fim da sessão Redis"
  local ultimo="$LOGS/ultimo_lancamento_redis.txt" pid log pasta status linha
  if [[ ! -f "$ultimo" ]] || ! grep -qx "K=$K" "$ultimo"; then
    pare "o último lançamento Redis registrado não é da sessão $K ($ultimo)"
    return 1
  fi
  pid="$(sed -n 's/^PID=//p' "$ultimo")"; log="$(sed -n 's/^LOG=//p' "$ultimo")"
  if kill -0 "$pid" 2>/dev/null; then
    pare "a sessão ainda está rodando (PID $pid); espere terminar, não mande sinal"
    return 1
  fi
  tail -n 4 "$log"
  pasta="$(sed -n 's/^Arquivos em: //p' "$log" | tail -n 1)"
  if [[ -z "$pasta" || ! -d "$pasta" ]]; then pare "não achei a pasta da sessão no log $log"; return 1; fi
  if ! (cd "$pasta" && sha256sum -c --quiet SHA256SUMS); then
    pare "SHA256SUMS da sessão não confere: $pasta"
    return 1
  fi
  nota "SHA256SUMS confere: $pasta"
  sem_recursos_redis || return 1
  nota "nenhum container, volume ou rede Redis sobrou"
  status="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["status"], d["rodadas_validas"], d["rodadas_tentadas"], d.get("etapa"))' "$pasta/resultado_sessao.json")"
  nota "resultado: $status (status válidas tentadas etapa)"

  etapa "Contagem por condição ($BACKEND, todas as sessões Redis oficiais)"
  local saida codigo faltam=0 n validas tentadas
  saida="$(contagens_redis "$BACKEND")"
  codigo=$?
  while read -r n validas tentadas; do
    printf '  N=%s: %s válidas de %s tentadas\n' "$n" "$validas" "$tentadas"
    ((30 - validas > faltam)) && faltam=$((30 - validas))
  done <<<"$saida"
  if ((codigo == 2)); then
    pare "alguma condição de $BACKEND passou de 10% de rodadas inválidas: parar e investigar com o revisor"
    return 1
  fi
  nota "contagens de $BACKEND: $(tr '\n' ';' <<<"$saida")"

  case "${status%% *}" in
    concluida|concluida_com_invalidas) ;;
    freio_memoria|freio_cego)
      pare "o FREIO DE MEMÓRIA encerrou a sessão (memória do host ou da VM abaixo do limite); não continue sem o revisor"
      return 1 ;;
    *)
      concluido "sessão incompleta (${status%% *}). Mande este resumo ao revisor; com o ok: reboot no mesmo backend e bash ~/campanha_blocos_redis/bloco_RD.sh $K continuacao"
      return 0
      ;;
  esac
  if [[ "$(ultima_posicao_do_backend "$BACKEND")" == "$K" ]] && ((faltam > 0)); then
    concluido "faltam até $faltam rodadas válidas numa condição de $BACKEND. Com o ok do revisor: reboot e bash ~/campanha_blocos_redis/bloco_RD.sh $K extra $(( faltam > 3 ? 3 : faltam ))"
    return 0
  fi
  if ((K < 4)); then
    local proximo
    proximo="$(backend_sessao $((K + 1)))"
    if [[ "$proximo" != "$BACKEND" ]]; then
      concluido "trocar o Docker Desktop para $(nome_no_docker_desktop "$proximo") ANTES do reboot; depois bash ~/campanha_blocos_redis/bloco_RD.sh $((K + 1))"
    else
      concluido "reboot (mesmo backend) e bash ~/campanha_blocos_redis/bloco_RD.sh $((K + 1))"
    fi
  else
    concluido "campanha Redis encerrada. Mande este resumo ao revisor; não apague nada."
  fi
}

principal "$@"
