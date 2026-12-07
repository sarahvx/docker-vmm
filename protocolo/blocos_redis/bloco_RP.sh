#!/usr/bin/env bash
# Campanha Redis — BLOCO RP: piloto de capacidade num backend. N cresce 1, 2, 4, ... 32 pares
# (2N containers), 2 rodadas por N, e para no primeiro N reprovado ou no freio; depois +3
# rodadas nos 2 maiores N aprovados e 64 pares como nível exploratório (1 rodada). [PROPOSTA]
# Uso: bash ~/campanha_blocos_redis/bloco_RP.sh L-DVMM   (ou L-QEMU)
# Continuação depois de FALHA DE INFRAESTRUTURA no N0 (reboot antes; o piloto anterior
# fica intacto e suas rodadas continuam como tentativas):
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
# Rodada 8: aprovação e projeção pela memória da VM. A aprovação usa o menor % livre entre
# pós-preparo, MEIO DO AQUECIMENTO (memtier do aquecimento ativos) e entre-fases; a
# projeção usa só a leitura do aquecimento (o pico). Sem a leitura do aquecimento em
# alguma rodada: nível não aprovado e não sobe. O host (host.csv) fica só como registro.
VM_LIVRE_MIN_PCT=20
VM_LIVRE_PROJETADA_MIN_PCT=25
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
  # Lê o resultado da sessão do nível $1 e imprime uma linha; retorna 0 só se aprovado.
  # Uso: avaliar_nivel N PROXIMO_N RODADAS_ESPERADAS
  # Códigos: 0 aprovado; 1 reprovado (ou freio de memória do driver); 3 sessão anormal
  # (inclui freio cego); 4 aprovado, mas o freio por projeção impede o próximo N;
  # 5 não avaliado: falha de infraestrutura (Docker: prazo esgotado ou erro), não capacidade.
  python3 -B - "$PASTA_NIVEL" "$1" "${3:-$RODADAS_POR_NIVEL}" "$VM_LIVRE_MIN_PCT" \
    "${PASTA_ANTERIOR:-}" "${2:-0}" "$VM_LIVRE_PROJETADA_MIN_PCT" <<'PY'
import json, sys
from pathlib import Path
pasta, n, esperadas, livre_min = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
anterior, proximo, projetada_min = sys.argv[5], int(sys.argv[6]), float(sys.argv[7])

def pct(m):
    m = m or {}
    if m.get("memtotal_kib") and m.get("memavailable_kib") is not None:
        return 100 * m["memavailable_kib"] / m["memtotal_kib"]
    return None

def livre_rodada(r):
    # Menor % livre da VM na rodada; None (fail-closed) sem a leitura do aquecimento.
    aquecimento = pct(r.get("memoria_vm_aquecimento"))
    if aquecimento is None:
        return None
    outras = [pct(r.get(c)) for c in ("memoria_vm_pos_preparo", "memoria_vm_entre_fases")]
    return min([aquecimento] + [v for v in outras if v is not None])

def pico_vm(pasta_sessao):
    # Menor % livre da VM no MEIO DO AQUECIMENTO entre as rodadas do nível (o pico);
    # None se faltar em alguma rodada.
    valores = []
    for arquivo in sorted(Path(pasta_sessao).glob("rodada_*/resultado_rodada.json")):
        r = json.loads(arquivo.read_text(encoding="utf-8"))
        livre = pct(r.get("memoria_vm_aquecimento"))
        if livre is None:
            return None
        valores.append((livre, r["n"]))
    return min(valores) if valores else None

def infraestrutura(r):
    # Prazo de um comando docker esgotado ou erro do Docker; rodadas gravadas antes
    # dessa classificação (07/12) trazem o TimeoutExpired como falha_workload.
    return not r.get("valida") and (
        "falha_infraestrutura" in (r.get("categorias_falha") or []) or bool(r.get("falha_docker"))
        or str(r.get("erro_execucao") or "").startswith("TimeoutExpired"))

resultado = json.loads((pasta / "resultado_sessao.json").read_text(encoding="utf-8"))
rodadas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(pasta.glob("rodada_*/resultado_rodada.json"))]
validas = sum(bool(r.get("valida")) for r in rodadas)
invalidas = [r for r in rodadas if not r.get("valida")]
avaliadas = [r for r in rodadas if not infraestrutura(r)]
livres = [v for v in map(livre_rodada, avaliadas) if v is not None]
host = [(r.get("memoria_host_carga") or {}).get("livre_min_pct_carga") for r in rodadas]
host = [v for v in host if v is not None]
margens = [(r.get("tempos_leitura_aquecimento") or {}).get("margem_s") for r in rodadas]
margens = [v for v in margens if v is not None]
duracoes = [r.get("duracao_rodada_s") or 0 for r in rodadas]
motivos = sorted({("[falha de infraestrutura] " if infraestrutura(r) else "")
                  + (r.get("erro_validacao") or r.get("erro_execucao") or "")[:90] for r in invalidas} - {""})
print(f"N={n}: status={resultado.get('status')} válidas={validas}/{len(rodadas)} "
      f"VM livre mín={min(livres):.0f}% " if livres else f"N={n}: status={resultado.get('status')} válidas={validas}/{len(rodadas)} VM livre mín=? ",
      end="")
print(f"duração média={sum(duracoes) / max(len(duracoes), 1):.0f} s"
      + (f" host livre mín na carga (registro)={min(host):.0f}%" if host else "")
      + (f" margem mín da leitura no aquecimento={min(margens):.2f} s" if margens else "")
      + (f" motivos: {'; '.join(motivos)}" if motivos else ""))
if len(livres) != len(avaliadas):
    print(f"N={n}: sem a leitura da VM no meio do aquecimento em alguma rodada: nível NÃO aprovado")
if resultado.get("status") == "freio_cego":
    print(f"N={n}: FREIO CEGO: o /proc/meminfo do container não bate com o docker info")
    sys.exit(3)
freio_docker = [r for r in invalidas if infraestrutura(r) and r.get("freio_memoria")]
if resultado.get("status") == "freio_memoria" and freio_docker:
    print(f"N={n}: o freio agiu porque a leitura da VM falhou no Docker (prazo esgotado ou erro): "
          "FALHA DE INFRAESTRUTURA, não capacidade")
    sys.exit(5)
if resultado.get("status") == "freio_memoria":
    print(f"N={n}: FREIO DE MEMÓRIA do driver ({resultado.get('etapa')}): a escalada para aqui")
    sys.exit(1)
if resultado.get("status") not in ("concluida", "concluida_com_invalidas"):
    sys.exit(3)
if (invalidas and all(map(infraestrutura, invalidas))
        and len(livres) == len(avaliadas) and (not livres or min(livres) >= livre_min)):
    print(f"N={n}: {len(invalidas)} rodada(s) com FALHA DE INFRAESTRUTURA (Docker: prazo esgotado ou "
          "erro do daemon), não capacidade: nível NÃO avaliado")
    sys.exit(5)
ok = validas == len(rodadas) == esperadas == len(livres) and min(livres) >= livre_min
if not ok:
    sys.exit(1)
# Freio por projeção: consumo por par da VM no PICO (meio do aquecimento) entre o nível
# anterior e este, extrapolado em linha reta até o próximo N. Sem o pico, não sobe.
atual = pico_vm(pasta)
if proximo and atual is None:
    print(f"N={n}: sem a leitura da VM no meio do aquecimento: FREIO, não sobe para N={proximo}")
    sys.exit(4)
antes = pico_vm(anterior) if anterior else None
if proximo and atual and antes and atual[1] > antes[1]:
    por_par = (antes[0] - atual[0]) / (atual[1] - antes[1])
    projetada = atual[0] - por_par * (proximo - atual[1])
    print(f"N={n}: VM livre no pico (aquecimento) projetada para N={proximo}: {projetada:.0f}% "
          f"({por_par:.2f} p.p. por par; freio abaixo de {projetada_min:.0f}%)")
    if projetada < projetada_min:
        sys.exit(4)
sys.exit(0)
PY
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

conferir_piloto_anterior() {
  # A continuação só vale se o piloto anterior lançou N0, parou nele e nunca foi continuado.
  local prefixo="$LOGS/piloto_redis_${BACKEND}" indice proximo=""
  if [[ ! -s "${prefixo}_pastas.txt" ]]; then
    pare "continuação sem piloto anterior de $BACKEND (${prefixo}_pastas.txt ausente ou vazio)"
    return 1
  fi
  if ! compgen -G "${prefixo}_N${N0}_2*_lancamento.txt" >/dev/null; then
    pare "o piloto anterior de $BACKEND não lançou N=$N0; a continuação começa no N em que ele parou"
    return 1
  fi
  for indice in "${!NIVEIS_PILOTO[@]}"; do
    if ((NIVEIS_PILOTO[indice] == N0)); then proximo="${NIVEIS_PILOTO[$((indice + 1))]:-}"; fi
  done
  if [[ -n "$proximo" ]] && compgen -G "${prefixo}_N${proximo}_2*_lancamento.txt" >/dev/null; then
    pare "o piloto anterior de $BACKEND já passou do N=$N0 (lançou N=$proximo): não há o que continuar"
    return 1
  fi
  if compgen -G "${prefixo}_continuacao_*lancamento.txt" >/dev/null; then
    pare "a continuação do piloto de $BACKEND já foi lançada antes; não repita sem o revisor"
    return 1
  fi
}

pasta_do_nivel() {
  # Uso: pasta_do_nivel ARQUIVO_DE_PASTAS N. Imprime a 1ª pasta da lista com rodadas de N.
  local pasta
  while IFS= read -r pasta; do
    if compgen -G "$pasta/rodada_*_N$2" >/dev/null; then printf '%s' "$pasta"; return 0; fi
  done <"$1"
  return 1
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
    # Arquivos novos: os logs, as pastas e a tabela do piloto anterior não são tocados.
    ARQ_PASTAS="$LOGS/piloto_redis_${BACKEND}_continuacao_pastas.txt"
    ROTULO="piloto_redis_${BACKEND}_continuacao"
    sufixo_resumo="_continuacao"
    printf 'CONTINUAÇÃO do piloto de %s a partir de N=%s. O piloto anterior fica intacto:\n' "$BACKEND" "$N0"
    printf 'as rodadas dele (inclusive a da falha de infraestrutura) continuam como tentativas.\n'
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

  local n m ja codigo indice proximo aprovado_max=0 aprovados=() codigo_32=1 inicio=0 feitos=() infra_n=""
  PASTA_ANTERIOR=""
  if [[ "$MODO" == continuacao ]]; then
    # Os N abaixo de N0 foram aprovados no piloto anterior (a escalada só sobe com aprovação).
    for indice in "${!NIVEIS_PILOTO[@]}"; do
      n="${NIVEIS_PILOTO[$indice]}"
      if ((n == N0)); then inicio="$indice"; break; fi
      aprovados+=("$n")
      aprovado_max="$n"
      if compgen -G "$LOGS/piloto_redis_${BACKEND}_N${n}_extras_2*_lancamento.txt" >/dev/null; then
        feitos+=("$n")
      fi
    done
    if ! PASTA_ANTERIOR="$(pasta_do_nivel "$LOGS/piloto_redis_${BACKEND}_pastas.txt" "$aprovado_max")"; then
      pare "não achei a pasta do N=$aprovado_max do piloto anterior (projeção do freio)"
      return 1
    fi
    nota "do piloto anterior: N aprovados ${aprovados[*]}; rodadas extras já feitas em ${feitos[*]:-nenhum}"
  fi
  # Fase 1: escalada, 2 rodadas por N, até o primeiro reprovado ou o freio.
  for indice in "${!NIVEIS_PILOTO[@]}"; do
    ((indice >= inicio)) || continue
    n="${NIVEIS_PILOTO[$indice]}"
    proximo="${NIVEIS_PILOTO[$((indice + 1))]:-$N_EXPLORATORIO}"
    rodar_nivel "$n" "$RODADAS_POR_NIVEL" "${ROTULO}_N${n}" || return 1
    avaliar_nivel "$n" "$proximo" "$RODADAS_POR_NIVEL"
    codigo=$?
    if ((codigo == 3)); then
      pare "a sessão do N=$n não terminou normalmente (Docker sem resposta, limpeza, interrupção ou freio cego); veja $PASTA_NIVEL"
      return 1
    fi
    if ((codigo == 5)); then
      infra_n="$n"
      nota "N=$n NÃO avaliado: FALHA DE INFRAESTRUTURA (Docker: prazo esgotado ou erro do daemon), não capacidade; a escalada para aqui (detalhes acima)"
      break
    fi
    if ((codigo != 0 && codigo != 4)); then
      nota "N=$n reprovado no piloto: capacidade atingida (detalhes acima)"
      break
    fi
    aprovado_max="$n"
    aprovados+=("$n")
    if ((n == 32)); then codigo_32="$codigo"; fi
    if ((codigo == 4)); then
      nota "N=$n aprovado, mas o FREIO DE MEMÓRIA (projeção) impede o N=$proximo: a escalada para aqui"
      break
    fi
    nota "N=$n aprovado ($RODADAS_POR_NIVEL/$RODADAS_POR_NIVEL válidas, VM com folga)"
    PASTA_ANTERIOR="$PASTA_NIVEL"
  done

  # Fase 2: +3 rodadas nos 2 maiores N aprovados (5 no total), do menor para o maior.
  # Na continuação, os N que já tiveram as extras no piloto anterior não repetem.
  local extras=("${aprovados[@]: -2}")
  for n in "${extras[@]}"; do
    ja=0
    for m in "${feitos[@]}"; do
      if ((m == n)); then ja=1; fi
    done
    if ((ja)); then
      nota "N=$n: rodadas extras já feitas no piloto anterior"
      continue
    fi
    rodar_nivel "$n" "$RODADAS_EXTRAS" "${ROTULO}_N${n}_extras" || return 1
    avaliar_nivel "$n" 0 "$RODADAS_EXTRAS"
    codigo=$?
    if ((codigo == 3)); then
      pare "a sessão extra do N=$n não terminou normalmente; veja $PASTA_NIVEL"
      return 1
    fi
    if ((codigo == 5)); then
      nota "N=$n: FALHA DE INFRAESTRUTURA nas rodadas extras (Docker), não capacidade; N não aprovado por enquanto"
      if ((n == 32)); then codigo_32=1; fi
    elif ((codigo != 0)); then
      nota "N=$n REPROVADO nas rodadas extras (o N só é aprovado com as 5 rodadas válidas)"
      if ((n == 32)); then codigo_32=1; fi
    else
      nota "N=$n: rodadas extras válidas ($((RODADAS_POR_NIVEL + RODADAS_EXTRAS)) no total)"
    fi
  done

  # Fase 3: 64 pares, EXPLORATÓRIO (fora do desenho oficial), 1 rodada, por último.
  if ((aprovado_max == 32 && codigo_32 == 0)); then
    rodar_nivel "$N_EXPLORATORIO" 1 "${ROTULO}_N${N_EXPLORATORIO}_exploratorio" || return 1
    avaliar_nivel "$N_EXPLORATORIO" 0 1
    codigo=$?
    if ((codigo == 3)); then
      pare "a sessão EXPLORATÓRIA de N=$N_EXPLORATORIO não terminou normalmente; veja $PASTA_NIVEL"
      return 1
    fi
    nota "N=$N_EXPLORATORIO EXPLORATÓRIO (fora do desenho oficial): $([[ $codigo == 0 ]] && echo válida || { [[ $codigo == 5 ]] && echo 'inválida (falha de infraestrutura)' || echo inválida; })"
  else
    nota "N=$N_EXPLORATORIO exploratório NÃO rodado (exige N=32 aprovado com as 5 rodadas e sem freio por projeção)"
  fi

  etapa "Resumo do piloto de capacidade"
  # A tabela junta o piloto e a continuação (se houver) dos dois backends.
  local todas=() arquivo outro
  for arquivo in "$LOGS"/piloto_redis_{L-DVMM,L-QEMU}{,_continuacao}_pastas.txt; do
    if [[ -f "$arquivo" ]]; then mapfile -t -O "${#todas[@]}" todas <"$arquivo"; fi
  done
  outro="$LOGS/piloto_redis_$([[ "$BACKEND" == L-DVMM ]] && echo L-QEMU || echo L-DVMM)_pastas.txt"
  (cd "$REPO" && python3 -B -m scripts.redis_capacidade "${todas[@]}" \
    --conjuntos 1,2,4,8 1,4,16 1,4,16,32 1,2,4,8,16 1,2,4,8,16,32 \
    --json "$LOGS/piloto_redis_capacidade_$(date +%Y%m%d_%H%M%S).json") \
    | tee "$LOGS/piloto_redis_resumo_${BACKEND}${sufixo_resumo}.txt"
  nota "maior N aprovado em $BACKEND: $aprovado_max (tabela em $LOGS/piloto_redis_resumo_${BACKEND}${sufixo_resumo}.txt)"
  if [[ -n "$infra_n" && "$MODO" == continuacao ]]; then
    concluido "NOVA falha de infraestrutura em N=$infra_n: mande a saída ao revisor (uma 2ª continuação não está prevista)."
  elif [[ -n "$infra_n" ]]; then
    concluido "falha de infraestrutura em N=$infra_n: mande a saída ao revisor. Para continuar (reboot antes): bash $BLOCOS/bloco_RP.sh $BACKEND continuacao $infra_n"
  elif [[ -f "$outro" ]]; then
    concluido "mande a TABELA ao revisor. A Sarah escolhe os níveis (protocolo/niveis_redis.json) e a semente do sorteio Redis."
  else
    concluido "mande a TABELA ao revisor. Depois: trocar o backend antes do reboot e rodar o piloto no outro backend."
  fi
}

principal "$@"
