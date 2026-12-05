#!/usr/bin/env bash
set -euo pipefail

backend="${1:-}"
case "$backend" in
    L-DVMM|L-QEMU) ;;
    *)
        printf 'Uso: %s <L-DVMM|L-QEMU>\n' "$0" >&2
        exit 2
        ;;
esac

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
arquivo="config/limiares_${backend}.json"
if [[ ! -f "$repo_root/$arquivo" ]]; then
    printf 'Arquivo de calibração ausente: %s\n' "$repo_root/$arquivo" >&2
    exit 1
fi

cd "$repo_root"
git add -- "$arquivo"
git commit -m "calibracao-baseline($backend): registrar limiares v1" -- "$arquivo"
