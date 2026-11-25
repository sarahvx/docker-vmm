#!/usr/bin/env bash
# Observação de processos/FDs KVM. NÃO identifica oficialmente o backend.
set -u
printf '===== PROCESSOS DE VIRTUALIZAÇÃO %s =====\n' "$(date -Is)"
seen=0
for pid in $(pgrep -f 'qemu-system-[^ ]*|/opt/docker-desktop/bin/com\.docker\.sailor' 2>/dev/null); do
  [[ -r "/proc/$pid/cmdline" ]] || continue
  cmd=$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null) || continue
  executable=$(readlink -f "/proc/$pid/exe" 2>/dev/null) || continue
  case "$executable" in
    */qemu-system-*|*/com.docker.sailor) ;;
    *) continue ;;
  esac
  count=0
  readable=0
  if [[ -r "/proc/$pid/fd" ]]; then
    readable=1
    for fd in /proc/"$pid"/fd/*; do
      [[ -L "$fd" ]] || continue
      target=$(readlink "$fd" 2>/dev/null) || continue

      if [[ "$target" == /dev/kvm* || "$target" == anon_inode:kvm* ]]; then
        ((count+=1))
      fi
    done
  fi
  seen=1
  if (( readable )); then
    printf 'PID %s | %d fds KVM | %s\n' "$pid" "$count" "${cmd:0:260}"
  else
    printf 'PID %s | fds KVM sem permissão | %s\n' "$pid" "${cmd:0:260}"
  fi
done
(( seen )) || echo '(nenhum processo correspondente observado)'
