#!/usr/bin/env bash
# uso: checagem_linux.sh "rotulo do ambiente"
docker context use desktop-linux >/dev/null 2>&1
{
  echo "##### CHECAGEM-LINUX: ${1:-sem rotulo} | $(date '+%F %T') #####"
  echo "contexto docker: $(docker context show)"
  free -m
  docker info --format 'SO: {{.OperatingSystem}} | Kernel: {{.KernelVersion}} | CPUs: {{.NCPU}} | Memoria(bytes): {{.MemTotal}}'
  docker run --rm ubuntu:24.04 sh -c "grep -E 'MemTotal|SwapTotal' /proc/meminfo; nproc"
  echo "--- QEMU rodando? (-smp = CPUs, -m = memoria em MiB) ---"
  pgrep -a qemu | grep -oE -- '-(smp|m) [0-9]+' || echo "(nenhum processo qemu)"
  ~/docker-vmm/scripts/quem_usa_kvm.sh
} 2>&1 | tee -a ~/docker-vmm/logs/checagens_linux.txt
