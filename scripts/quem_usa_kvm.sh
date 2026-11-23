#!/usr/bin/env bash
# quem_usa_kvm.sh - lista os processos que estao usando o KVM (maquinas virtuais).
echo "== $(date '+%F %T') =="
achou=0
for p in /proc/[0-9]*; do
  n=$(ls -l "$p/fd" 2>/dev/null | grep -cE '/dev/kvm|anon_inode:kvm')
  if [ "$n" -gt 0 ]; then
    echo "PID ${p#/proc/} | $n fds KVM | $(tr '\0' ' ' < "$p/cmdline" | cut -c1-110)"
    achou=1
  fi
done
if [ "$achou" -eq 0 ]; then
  echo "Nenhum processo usando KVM agora (o Docker Desktop esta ligado?)."
fi
