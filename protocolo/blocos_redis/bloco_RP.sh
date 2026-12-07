#!/usr/bin/env bash
# Campanha Redis — BLOCO RP: piloto de capacidade num backend. N cresce 1, 2, 4, ... 32 pares
# (2N containers), 2 rodadas por N, e para no primeiro N reprovado ou no freio; depois +3
# rodadas nos 2 maiores N aprovados e 64 pares como nível exploratório (1 rodada). [PROPOSTA]
# Uso: bash ~/campanha_blocos_redis/bloco_RP.sh L-DVMM   (ou L-QEMU)
# Falha de infraestrutura (Docker) não é capacidade: a rodada é excluída e reposta, até
# 2 reposições por nível em cada execução; aprovação = rodadas válidas suficientes e
# nenhuma reprovação (VM abaixo do limite, projeção, freio por % livre, outra inválida).
# Continuação no N0 em que a execução anterior parou (reboot antes; tudo o que foi
# rodado antes fica intacto e conta: as válidas e as tentativas que falharam):
#      bash ~/campanha_blocos_redis/bloco_RP.sh L-QEMU continuacao 4
# Rode num terminal comum, com bash (não cole no terminal). Não edite:
# o SHA256SUMS de ~/campanha_blocos_redis confere este arquivo, que é idêntico
# a protocolo/blocos_redis/bloco_RP.sh do branch redis.
BLOCO=RP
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

# Rodada 4 (06/12): teto de 32 pares (64 containers, o teto do Sysbench oficial).
NIVEIS_PILOTO=(1 2 4 8 16 32)
RODADAS_POR_NIVEL=2
RODADAS_EXTRAS=3      # nos 2 maiores N aprovados: 2 + 3 = 5 rodadas (dispersão do skew)
N_EXPLORATORIO=64     # 128 containers: 1 rodada, por último, fora do desenho oficial
# Aprovação e projeção pela memória da VM (limites 20 % e 25 % e a folga sem a leitura do
# aquecimento ficam em scripts/redis_capacidade.py, avaliar_nivel). O host fica só como registro.
MAX_REPOSICOES=2      # = redis_capacidade.MAX_REPOSICOES (o teste confere)
# Curva de retorno da RAM do host: recuperação de 120 s (em vez de 30 s) nas rodadas
# de 16 e 32 pares, inclusive as extras. As sessões oficiais continuam com 30 s.
RECUPERACAO_CURVA_S=120
NIVEIS_CURVA=(16 32)

recuperacao_do_nivel() {
  local n="$1" m
  for m in "${NIVEIS_CURVA[@]}"; do
    if ((n == m)); then printf '%s' "$RECUPERACAO_CURVA_S"; return 0; fi
  done
  printf '30'
}

rodar_nivel() {
  # Uso: rodar_nivel N RODADAS ROTULO. Lança, espera e deixa a pasta em PASTA_NIVEL.
  local n="$1" rodadas="$2" rotulo="$3" limite recuperacao
  recuperacao="$(recuperacao_do_nivel "$n")"
  etapa "Piloto N=$n ($((2 * n)) containers), $rodadas rodada(s), recuperação de $recuperacao s [$rotulo]. Não toque no notebook."
  sem_recursos_redis || return 1
  if ! worktree_limpa; then pare "worktree suja antes do N=$n"; return 1; fi
  lancar_redis "$rotulo" --backend "$BACKEND" --categoria piloto \
    --resource-saver inativo --niveis "$n" --repeticoes "$rodadas" --ordem-fixa \
    --recuperacao-s "$recuperacao" --manifesto-imagens "$MANIFESTO" || return 1
  limite=$((1800 + 60 * n + rodadas * (recuperacao - 30)))
  if ! esperar_fim "$PID_ATUAL" "$limite"; then
    pare "o piloto N=$n ainda roda depois de $((limite / 60)) min; NÃO mande sinal; avise o revisor"
    return 1
  fi
  tail -n 6 "$LOG_ATUAL"
  PASTA_NIVEL="$(sed -n 's/^Arquivos em: //p' "$LOG_ATUAL" | tail -n 1)"
  if [[ -z "$PASTA_NIVEL" || ! -d "$PASTA_NIVEL" ]]; then
    pare "não achei a pasta da sessão do N=$n no log $LOG_ATUAL"
    return 1
  fi
  printf '%s\n' "$PASTA_NIVEL" >>"$ARQ_PASTAS"
  sem_recursos_redis || return 1
}

ler_backend() {
  case "${1:-}" in
    L-DVMM|L-QEMU) BACKEND="$1" ;;
    *) pare "informe o backend: bash $0 L-DVMM (ou L-QEMU)"; return 1 ;;
  esac
  printf 'Piloto de capacidade Redis em %s (%s no Docker Desktop)\n' "$BACKEND" "$(nome_no_docker_desktop "$BACKEND")"
}

avaliar_nivel() {
  # Uso: avaliar_nivel N ANTERIOR PROXIMO ESPERADAS [PASTA_DA_SESSAO]
  # Decide com TODAS as tentativas do backend (piloto e continuações); imprime as linhas e
  # deixa a contagem em RESULTADO. Códigos: 0 aprovado; 4 aprovado, mas a projeção freia o
  # próximo N; 1 reprovado; 3 sessão anormal (inclui freio cego); 5 faltam rodadas válidas.
  local n="$1" anterior="$2" proximo="$3" esperadas="$4" sessao="${5:-}" arquivo saida codigo pastas=()
  for arquivo in "$LOGS/piloto_redis_${BACKEND}_pastas.txt" "$LOGS/piloto_redis_${BACKEND}_continuacao"*_pastas.txt; do
    if [[ -f "$arquivo" ]]; then mapfile -t -O "${#pastas[@]}" pastas <"$arquivo"; fi
  done
  saida="$(cd "$REPO" && python3 -B -m scripts.redis_capacidade --avaliar-nivel "$n" \
    --backend "$BACKEND" --esperadas "$esperadas" --anterior "$anterior" --proximo "$proximo" \
    ${sessao:+--sessao "$sessao"} "${pastas[@]}" 2>&1)"
  codigo=$?
  printf '%s\n' "$saida" | grep -v '^RESULTADO ' || true
  RESULTADO="$(grep '^RESULTADO ' <<<"$saida" | tail -n 1)"
  return "$codigo"
}

valor() { sed -n "s/.* $1=\([0-9]*\).*/\1/p" <<<" $RESULTADO"; }

nivel() {
  # Uso: nivel N ANTERIOR PROXIMO ALVO ROTULO. Avalia o N com o que já foi rodado (todas
  # as execuções) e roda só o que falta para ALVO válidas. Falha de infraestrutura é
  # excluída e reposta: nesta chamada, no máximo o que faltava no início + MAX_REPOSICOES.
  # Retorna o código de avaliar_nivel (5 = reposições esgotadas); 2 = PARE já emitido.
  local n="$1" anterior="$2" proximo="$3" alvo="$4" rotulo="$5" sessao="" codigo
  local orcamento="" lancadas=0 rodadas
  while :; do
    avaliar_nivel "$n" "$anterior" "$proximo" "$alvo" "$sessao"
    codigo=$?
    if [[ -z "$RESULTADO" ]]; then
      pare "a avaliação do N=$n não devolveu resultado (código $codigo; veja a saída acima)"
      return 2
    fi
    ((codigo == 5)) || return "$codigo"
    if [[ -z "$orcamento" ]]; then orcamento=$(($(valor faltam) + MAX_REPOSICOES)); fi
    rodadas=$(valor faltam)
    if ((rodadas > orcamento - lancadas)); then rodadas=$((orcamento - lancadas)); fi
    ((rodadas > 0)) || return 5
    if ((lancadas > 0 || $(valor tentadas) > 0)); then
      printf 'N=%s: %s rodada(s) para completar %s válidas (as já feitas contam; falha de infraestrutura é reposta)\n' "$n" "$rodadas" "$alvo"
    fi
    lancadas=$((lancadas + rodadas))
    rodar_nivel "$n" "$rodadas" "$rotulo" || return 2
    sessao="$PASTA_NIVEL"
    rotulo="${5}_reposicao"
  done
}

ler_modo() {
  # Uso: ler_modo [continuacao N0]. Sem argumentos: piloto normal.
  MODO=normal
  N0=""
  case "${1:-}" in
    "") return 0 ;;
    continuacao)
      local m
      for m in "${NIVEIS_PILOTO[@]:1}"; do
        if [[ "${2:-}" == "$m" ]]; then MODO=continuacao; N0="$m"; return 0; fi
      done
      pare "continuação: informe o N em que o piloto parou (um de ${NIVEIS_PILOTO[*]:1}), por exemplo: bash $0 $BACKEND continuacao 4"
      return 1 ;;
    *)
      pare "modo desconhecido '$1' (use: bash $0 $BACKEND   ou   bash $0 $BACKEND continuacao N0)"
      return 1 ;;
  esac
}

lancado_antes() {
  # Uso: lancado_antes N. Alguma execução anterior (piloto ou continuação) lançou o N?
  local prefixo="$LOGS/piloto_redis_${BACKEND}"
  compgen -G "${prefixo}_N$1_*lancamento.txt" >/dev/null \
    || compgen -G "${prefixo}_continuacao*_N$1_*lancamento.txt" >/dev/null
}

conferir_piloto_anterior() {
  # A continuação começa no N em que a última execução parou: N0 lançado antes, o
  # seguinte nunca. Pode haver mais de uma continuação; cada uma tem os seus arquivos.
  local prefixo="$LOGS/piloto_redis_${BACKEND}" indice proximo=""
  if [[ ! -s "${prefixo}_pastas.txt" ]]; then
    pare "continuação sem piloto anterior de $BACKEND (${prefixo}_pastas.txt ausente ou vazio)"
    return 1
  fi
  if ! lancado_antes "$N0"; then
    pare "nenhuma execução anterior de $BACKEND lançou N=$N0; a continuação começa no N em que ela parou"
    return 1
  fi
  for indice in "${!NIVEIS_PILOTO[@]}"; do
    if ((NIVEIS_PILOTO[indice] == N0)); then proximo="${NIVEIS_PILOTO[$((indice + 1))]:-}"; fi
  done
  if [[ -n "$proximo" ]] && lancado_antes "$proximo"; then
    pare "uma execução anterior de $BACKEND já passou do N=$N0 (lançou N=$proximo): não há o que continuar"
    return 1
  fi
}

principal() {
  cd "$REPO" || { pare "não achei $REPO"; return 1; }
  conferir_blocos || return 1
  ler_backend "${1:-}" || return 1
  ler_modo "${@:2}" || return 1
  ARQ_PASTAS="$LOGS/piloto_redis_${BACKEND}_pastas.txt"
  ROTULO="piloto_redis_${BACKEND}"
  local sufixo_resumo=""

  etapa "Conferências antes de começar"
  conferir_branch || return 1
  if [[ "$MODO" == continuacao ]]; then
    conferir_piloto_anterior || return 1
    # Arquivos novos (continuacao, continuacao2, ...): nada das execuções anteriores é tocado.
    local k=1 nome=continuacao
    while compgen -G "$LOGS/piloto_redis_${BACKEND}_${nome}_*" >/dev/null; do
      k=$((k + 1))
      nome="continuacao$k"
    done
    ARQ_PASTAS="$LOGS/piloto_redis_${BACKEND}_${nome}_pastas.txt"
    ROTULO="piloto_redis_${BACKEND}_${nome}"
    sufixo_resumo="_${nome}"
    printf 'CONTINUAÇÃO %s do piloto de %s a partir de N=%s. As execuções anteriores ficam intactas:\n' "$k" "$BACKEND" "$N0"
    printf 'as rodadas válidas delas contam, e as que falharam continuam como tentativas.\n'
  elif compgen -G "$LOGS/piloto_redis_${BACKEND}_N*_lancamento.txt" >/dev/null; then
    pare "o piloto Redis de $BACKEND já foi lançado antes; não repita sem o revisor"
    return 1
  fi
  if [[ ! -f "$LOGS/mitigacao_tela.txt" ]]; then
    pare "a mitigação de tela é obrigatória no BLOCO RP (como no BLOCO P): aplique os 3 gsettings do roteiro do Sysbench (seção 6.1) e crie $LOGS/mitigacao_tela.txt"
    return 1
  fi
  confirmar "O Docker Desktop está aberto, 'running', com $(nome_no_docker_desktop "$BACKEND") selecionado (reboot feito)?" \
    || { pare "Docker Desktop não confirmado pela operadora"; return 1; }
  confirmar "Carregador ligado, tampa ABERTA, Resource Saver INATIVO e print salvo em $LOGS/prints?" \
    || { pare "condições manuais não confirmadas"; return 1; }
  if [[ "$MODO" == continuacao ]]; then
    nota "CONTINUAÇÃO do piloto de capacidade Redis em $BACKEND a partir de N=$N0; condições manuais confirmadas"
  else
    nota "piloto de capacidade Redis em $BACKEND; condições manuais confirmadas"
  fi

  checklist || return 1
  imagens_redis || return 1
  captura_leitura_redis || return 1
  sem_recursos_redis || return 1
  espera_assentamento || return 1
  preflight || return 1

  local n codigo indice proximo aprovado_max=0 aprovados=() codigo_32=1 inicio=0 infra_n=""
  if [[ "$MODO" == continuacao ]]; then
    # Os N abaixo de N0 foram aprovados antes (a escalada só sobe com aprovação).
    for indice in "${!NIVEIS_PILOTO[@]}"; do
      n="${NIVEIS_PILOTO[$indice]}"
      if ((n == N0)); then inicio="$indice"; break; fi
      aprovados+=("$n")
      aprovado_max="$n"
    done
    nota "das execuções anteriores: N aprovados ${aprovados[*]}; as rodadas de N=$N0 já feitas contam"
  fi
  # Fase 1: escalada, 2 válidas por N, até o primeiro reprovado ou o freio.
  for indice in "${!NIVEIS_PILOTO[@]}"; do
    ((indice >= inicio)) || continue
    n="${NIVEIS_PILOTO[$indice]}"
    proximo="${NIVEIS_PILOTO[$((indice + 1))]:-$N_EXPLORATORIO}"
    nivel "$n" "$aprovado_max" "$proximo" "$RODADAS_POR_NIVEL" "${ROTULO}_N${n}"
    codigo=$?
    case "$codigo" in
      0|4) ;;
      1) nota "N=$n reprovado no piloto: capacidade atingida ou rodada inválida que não é de infraestrutura (detalhes acima)"
         break ;;
      5) infra_n="$n"
         nota "N=$n NÃO avaliado: FALHA DE INFRAESTRUTURA (Docker) também nas reposições (até $MAX_REPOSICOES); não é capacidade; a escalada para aqui"
         break ;;
      2) return 1 ;;
      3) pare "a sessão do N=$n não terminou normalmente (Docker sem resposta, limpeza, interrupção ou freio cego); veja $PASTA_NIVEL"
         return 1 ;;
      *) pare "a avaliação do N=$n devolveu o código $codigo"
         return 1 ;;
    esac
    aprovado_max="$n"
    aprovados+=("$n")
    if ((n == 32)); then codigo_32="$codigo"; fi
    if ((codigo == 4)); then
      nota "N=$n aprovado, mas o FREIO DE MEMÓRIA (projeção) impede o N=$proximo: a escalada para aqui"
      break
    fi
    nota "N=$n aprovado ($(valor validas) válidas; $(valor infra) falha(s) de infraestrutura excluída(s); VM com folga)"
  done

  # Fase 2: 5 válidas nos 2 maiores N aprovados (+3 rodadas), do menor para o maior.
  # Conta o que já foi rodado: N que já tem as 5 não roda de novo.
  local extras=("${aprovados[@]: -2}")
  for n in "${extras[@]}"; do
    nivel "$n" 0 0 "$((RODADAS_POR_NIVEL + RODADAS_EXTRAS))" "${ROTULO}_N${n}_extras"
    codigo=$?
    case "$codigo" in
      0) nota "N=$n: $(valor validas) rodadas válidas no total ($(valor infra) falha(s) de infraestrutura excluída(s))" ;;
      5) nota "N=$n: FALHA DE INFRAESTRUTURA também nas reposições das extras (Docker), não capacidade; N não aprovado por enquanto"
         if ((n == 32)); then codigo_32=1; fi ;;
      1) nota "N=$n REPROVADO nas rodadas extras (o N só é aprovado com as 5 rodadas válidas)"
         if ((n == 32)); then codigo_32=1; fi ;;
      2) return 1 ;;
      *) pare "a sessão extra do N=$n não terminou normalmente (código $codigo); veja $PASTA_NIVEL"
         return 1 ;;
    esac
  done

  # Fase 3: 64 pares, EXPLORATÓRIO (fora do desenho oficial), 1 rodada, por último.
  if ((aprovado_max == 32 && codigo_32 == 0)); then
    nivel "$N_EXPLORATORIO" 0 0 1 "${ROTULO}_N${N_EXPLORATORIO}_exploratorio"
    codigo=$?
    case "$codigo" in
      2) return 1 ;;
      3) pare "a sessão EXPLORATÓRIA de N=$N_EXPLORATORIO não terminou normalmente; veja $PASTA_NIVEL"
         return 1 ;;
    esac
    nota "N=$N_EXPLORATORIO EXPLORATÓRIO (fora do desenho oficial): $([[ $codigo == 0 ]] && echo válida || { [[ $codigo == 5 ]] && echo 'não avaliado (falha de infraestrutura)' || echo inválida; })"
  else
    nota "N=$N_EXPLORATORIO exploratório NÃO rodado (exige N=32 aprovado com as 5 rodadas e sem freio por projeção)"
  fi

  etapa "Resumo do piloto de capacidade"
  # A tabela junta o piloto e as continuações (se houver) dos dois backends.
  local todas=() arquivo outro
  for arquivo in "$LOGS"/piloto_redis_L-*_pastas.txt; do
    if [[ -f "$arquivo" ]]; then mapfile -t -O "${#todas[@]}" todas <"$arquivo"; fi
  done
  outro="$LOGS/piloto_redis_$([[ "$BACKEND" == L-DVMM ]] && echo L-QEMU || echo L-DVMM)_pastas.txt"
  (cd "$REPO" && python3 -B -m scripts.redis_capacidade "${todas[@]}" \
    --conjuntos 1,2,4,8 1,4,16 1,4,16,32 1,2,4,8,16 1,2,4,8,16,32 \
    --json "$LOGS/piloto_redis_capacidade_$(date +%Y%m%d_%H%M%S).json") \
    | tee "$LOGS/piloto_redis_resumo_${BACKEND}${sufixo_resumo}.txt"
  nota "maior N aprovado em $BACKEND: $aprovado_max (tabela em $LOGS/piloto_redis_resumo_${BACKEND}${sufixo_resumo}.txt)"
  if [[ -n "$infra_n" ]]; then
    concluido "falha de infraestrutura persistente em N=$infra_n (reposições esgotadas): mande a saída ao revisor. Para continuar (reboot antes; o que já foi rodado conta): bash $BLOCOS/bloco_RP.sh $BACKEND continuacao $infra_n"
  elif [[ -f "$outro" ]]; then
    concluido "mande a TABELA ao revisor. A Sarah escolhe os níveis (protocolo/niveis_redis.json) e a semente do sorteio Redis."
  else
    concluido "mande a TABELA ao revisor. Depois: trocar o backend antes do reboot e rodar o piloto no outro backend."
  fi
}

principal "$@"
