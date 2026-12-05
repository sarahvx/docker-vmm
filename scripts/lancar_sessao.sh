#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
log_file="$PWD/lancamento_$(date +%Y%m%d_%H%M%S_%N).log"

nohup env --default-signal=INT setsid systemd-inhibit \
    --what=sleep:idle:handle-lid-switch \
    --why="dvmm sessao" \
    python3 "$repo_root/scripts/orchestrator.py" "$@" \
    >"$log_file" 2>&1 </dev/null &
pid=$!

printf 'PID: %s\n' "$pid"
printf 'Acompanhar: tail -f %q\n' "$log_file"
printf 'Parar com segurança: kill -INT %s\n' "$pid"
