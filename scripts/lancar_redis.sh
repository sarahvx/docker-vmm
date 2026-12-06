#!/usr/bin/env bash
# Launcher da sessão Redis: igual ao lancar_sessao.sh do Sysbench, mas chama
# "python3 -B -m scripts.redis_sessao" a partir da raiz do repositório.
# O log fica na pasta de onde o launcher foi chamado (use ~/campanha_logs).
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
log_file="$PWD/lancamento_redis_$(date +%Y%m%d_%H%M%S_%N).log"

argumentos=("$@")
backend=""
backend_count=0
while (($#)); do
    case "$1" in
        --backend)
            if (($# < 2)); then
                printf 'ERRO: --backend exige L-DVMM ou L-QEMU.\n' >&2
                exit 2
            fi
            backend="$2"
            backend_count=$((backend_count + 1))
            shift 2
            ;;
        --backend=*)
            backend="${1#*=}"
            backend_count=$((backend_count + 1))
            shift
            ;;
        *)
            shift
            ;;
    esac
done
set -- "${argumentos[@]}"

if ((backend_count != 1)) || [[ "$backend" != "L-DVMM" && "$backend" != "L-QEMU" ]]; then
    printf 'ERRO: informe exatamente um --backend {L-DVMM,L-QEMU}.\n' >&2
    exit 2
fi

cd "$repo_root"
nohup env --default-signal=INT setsid systemd-inhibit \
    --what=sleep:idle:handle-lid-switch \
    --why="dvmm sessao redis" \
    python3 -B -m scripts.redis_sessao "$@" \
    >"$log_file" 2>&1 </dev/null &
pid=$!

printf 'PID: %s\n' "$pid"
printf 'Acompanhar: tail -f %q\n' "$log_file"
printf 'Parar com segurança: kill -INT -- -%s\n' "$pid"
