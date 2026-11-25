#!/usr/bin/env bash
# Validação diagnóstica — NÃO executa experimentos definitivos.
set -Eeuo pipefail
BASE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$BASE/logs"
LABEL="${1:-Linux - backend não especificado}"
{
  printf '\n===== CHECAGEM LINUX: %s | %s =====\n' "$LABEL" "$(date -Is)"
  printf 'contexto: '
  docker context show
  free -m
  docker info --format 'SO: {{.OperatingSystem}} | Kernel: {{.KernelVersion}} | CPUs: {{.NCPU}} | Memoria(bytes): {{.MemTotal}}'
  docker run --rm --network none ubuntu:24.04 sh -c "grep -E 'MemTotal|SwapTotal' /proc/meminfo; nproc"
  "$BASE/scripts/validation/inspect_kvm_usage.sh"
} 2>&1 | tee -a "$BASE/logs/checagens_linux.txt"
