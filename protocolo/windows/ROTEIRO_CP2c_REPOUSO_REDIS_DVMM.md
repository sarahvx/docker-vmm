# Roteiro combinado — CP2c, repousos limpos e repetição do piloto Redis no W-DVMM

Um só roteiro, com **uma troca de backend**, começando no W-WSL2. Ele junta:

1. o **CP2c**, a conferência de instrumento: relógio da VM e RAM do host
   ([CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md](CHECKPOINT_CP2c_CONFERENCIA_INSTRUMENTO.md),
   critérios aprovados);
2. os **repousos limpos** do diagnóstico de CPU, agora com a CPU externa, que
   são a base de L e do limite do notebook limpo (DECISOES_WINDOWS.md, 10.3 e
   12.4);
3. a **repetição do piloto Redis no W-DVMM** como diagnóstico. O piloto
   original (28ff3c4) fica registrado como está
   ([PILOTOS_REDIS_RESULTADOS.md](PILOTOS_REDIS_RESULTADOS.md)).

Nada aqui é dado oficial.

- **Tempo estimado:** ~2 h 15 min [HIPÓTESE].
  - W-WSL2: ~30 min (2 repousos de 2 min, 2 medições do CP2c de 5 min).
  - Troca de backend: ~10 min.
  - W-DVMM: ~30 min, mais 25 a 45 min do piloto Redis.
- **Condições:** na tomada, tampa aberta, tela e suspensão em Nunca (W19), só
  o PowerShell e o Docker Desktop abertos. **Não usar o notebook** do início
  ao fim. Se algo atrapalhar (atualização, notificação, programa em segundo
  plano), anotar a hora na transcrição e repetir aquele passo.
- **Pré-requisitos:**
  - commit desta branch com o coletor do método aprovado e a checagem de
    notebook limpo;
  - imagens `dockervmm-benchmark:1.0`, `redis:8.2.11-bookworm` e memtier nos
    dois backends, com os IDs do Linux;
  - **todo `docker run` com `--pull never`**.
- **Saída:** uma pasta `%USERPROFILE%\evidencias_windows\ROTEIRO_<data>_<hora>`
  com tudo; nada vai para o repositório.

## 0. Preparo (W-WSL2 ativo)

```powershell
git pull --ff-only
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\ROTEIRO_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
git rev-parse HEAD
.\.venv\Scripts\python -B -W error::ResourceWarning -m unittest tests.test_windows_conferencia_instrumento tests.test_windows_diagnostico_cpu tests.test_windows_processos tests.test_windows_piloto_redis tests.test_windows_energia tests.test_windows_latencia -v 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "testes.txt")
powercfg /query SCHEME_CURRENT SUB_VIDEO VIDEOIDLE | Select-String "Índice|Index"
powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE | Select-String "Índice|Index"
```

Esperado:

- o hash do commit e `OK` nos testes;
- nas linhas de índice de energia, `0x00000000` em AC.

## 1. Bloco W-WSL2

```powershell
$rot = "W-WSL2"
docker info --format "{{.NCPU}} CPUs | {{.OperatingSystem}} | {{.KernelVersion}}"
docker ps -aq
```

Esperado:

- `4 CPUs | Docker Desktop | …microsoft…`;
- **nenhum** container. Se houver algum, parar e registrar.

### 1.1 Repouso limpo A (2 min, diagnóstico com CPU externa)

```powershell
Start-Sleep -Seconds 30
.\.venv\Scripts\python -B -m scripts.windows.diagnostico_cpu_win --rotulo "${rot}_repouso_A" --duracao-s 120 --destino $cp
```

### 1.2 CP2c em repouso (5 min)

```powershell
Start-Sleep -Seconds 30
.\.venv\Scripts\python -B -m scripts.windows.conferencia_instrumento_win --rotulo "${rot}_repouso" --duracao-s 300 --destino $cp
```

### 1.3 CP2c com 4 containers (5 min)

```powershell
1..4 | ForEach-Object { docker run -d --rm --pull never --label cp2c=1 --network none --entrypoint sysbench dockervmm-benchmark:1.0 cpu --threads=1 --cpu-max-prime=10000 --time=330 --events=0 run }
Start-Sleep -Seconds 10
.\.venv\Scripts\python -B -m scripts.windows.conferencia_instrumento_win --rotulo "${rot}_N4" --duracao-s 300 --destino $cp
docker ps -q --filter label=cp2c=1 | ForEach-Object { docker wait $_ }
docker ps -aq --filter label=cp2c=1
```

Esperado:

- os `docker wait` imprimem `0`;
- o último comando não imprime nada.

### 1.4 Repouso limpo B (2 min)

Espera de 60 s para a CPU do host voltar depois dos containers:

```powershell
Start-Sleep -Seconds 60
.\.venv\Scripts\python -B -m scripts.windows.diagnostico_cpu_win --rotulo "${rot}_repouso_B" --duracao-s 120 --destino $cp
```

## 2. Troca única para o Docker VMM

1. Seguir o CP1, passo T2: **Docker VMM** e os recursos de 4 CPUs, 4 GB de
   memória e 1 GB de swap (W2).
2. Esperar o motor e conferir:

```powershell
$rot = "W-DVMM"
docker info --format "{{.NCPU}} CPUs | {{.OperatingSystem}} | {{.KernelVersion}}"
docker image inspect --format "{{.Id}}" dockervmm-benchmark:1.0 redis:8.2.11-bookworm
docker ps -aq
Start-Sleep -Seconds 120
```

Esperado:

- `4 CPUs`, com o kernel **sem** `microsoft`;
- os IDs do Linux;
- nenhum container.

Os 120 s deixam o Windows assentar depois do reinício do motor.

## 3. Bloco W-DVMM

Repetir **1.1 a 1.4** com `$rot = "W-DVMM"`, na mesma ordem.

### 3.5 Repetição do piloto Redis no W-DVMM (diagnóstico)

É o kit atual, que grava a CPU externa por rodada e faz a checagem de notebook
limpo antes de começar. Níveis padrão: 1, 4, 16 e 32 pares.

```powershell
docker run --rm --pull never --network none --entrypoint sh redis:8.2.11-bookworm -c 'date +%s.%N; grep -e MemTotal -e MemAvailable -e SwapTotal -e SwapFree /proc/meminfo; cat /proc/loadavg' |
  Tee-Object -FilePath (Join-Path $cp "vm_antes_redis.txt")
.\.venv\Scripts\python -B -m scripts.windows.piloto_redis_win --backend W-DVMM 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "piloto_redis_W-DVMM_diagnostico.log")
"codigo_saida=$LASTEXITCODE" | Tee-Object -FilePath (Join-Path $cp "piloto_redis_codigo.txt")
docker run --rm --pull never --network none --entrypoint sh redis:8.2.11-bookworm -c 'date +%s.%N; grep -e MemTotal -e MemAvailable -e SwapTotal -e SwapFree /proc/meminfo; cat /proc/loadavg' |
  Tee-Object -FilePath (Join-Path $cp "vm_depois_redis.txt")
docker ps -a --filter "label=dvmm.redis.tentativa" --format "{{.ID}} {{.Names}}"
docker network ls --filter "name=dvmm-redis" --format "{{.Name}}"
docker volume ls --filter "name=dvmm-redis" --format "{{.Name}}"
```

Esperado:

- **`codigo_saida`**:
  - **0**: as rodadas terminaram válidas;
  - **2**: pré-condição; por exemplo, a mensagem
    `notebook não está limpo: CPU externa …` traz os 3 maiores externos na
    tela;
  - os demais códigos estão em `codigos_saida_win.py`.
- **Recusa por notebook sujo:** não insistir. Fechar o que apareceu, esperar
  e rodar de novo **uma vez**, registrando as duas tentativas.
- **Limpeza:** os três últimos comandos não imprimem nada.

A pasta do piloto fica em `%USERPROFILE%\evidencias_windows\` com o nome
`PILOTO_redis_W-DVMM_<data>_<hora>`, o destino padrão do kit.

## 4. Resumo e fechamento

```powershell
"--- CPU externa dos repousos (diagnóstico) ---"
Get-ChildItem $cp -Directory -Filter "DIAG_*repouso_*" | Sort-Object Name | ForEach-Object {
  $r = Get-Content (Join-Path $_.FullName "resumo.json") -Raw | ConvertFrom-Json
  [pscustomobject]@{ rotulo = $r.rotulo
    cpu_externa = $r.cpu_processos.cpu_externa_cpus_logicas
    backend = $r.cpu_processos.cpu_por_categoria.backend
    top_externos = (($r.cpu_processos.top_externos | ForEach-Object { "$($_.nome)=$($_.cpus_logicas)" }) -join "; ") }
} | Format-Table -AutoSize -Wrap | Tee-Object -FilePath (Join-Path $cp "repousos_cpu_externa.txt")
"--- CP2c ---"
Get-ChildItem $cp -Directory -Filter "CP2c_*" | Sort-Object Name | ForEach-Object {
  $r = Get-Content (Join-Path $_.FullName "resumo.json") -Raw | ConvertFrom-Json
  [pscustomobject]@{ rotulo = $r.rotulo; amostras = $r.amostras
    ppm_realtime = $r.relogio.vm_realtime_x_host_monotonico.desvio_ppm
    ppm_uptime = $r.relogio.vm_uptime_x_host_monotonico.desvio_ppm
    jitter_p99_ms = $r.relogio.vm_realtime_x_host_monotonico.jitter_p99_ms
    saltos = ($r.relogio.vm_realtime_x_host_monotonico.saltos_ms -join ";")
    ram_gms_mediana = $r.memoria.psutil_x_globalmemorystatusex.mediana_abs_mib
    ram_pdh_mediana = $r.memoria.psutil_x_pdh_available_bytes.mediana_abs_mib
    ram_pdh_p95 = $r.memoria.psutil_x_pdh_available_bytes.p95_abs_mib
    metodo_ok = $r.avaliacao.metodo_ok; relogio_ok = $r.avaliacao.relogio_ok; ram_ok = $r.avaliacao.ram_ok }
} | Format-Table -AutoSize | Tee-Object -FilePath (Join-Path $cp "cp2c_tabela.txt")
Stop-Transcript
Get-ChildItem $cp -Recurse -File | Where-Object Name -ne "SHA256SUMS.txt" |
  Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $($_.Path.Substring($cp.Length+1))" } |
  Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
```

O critério R3 do CP2c (repouso × N4 no mesmo backend) é a diferença das
colunas `ppm_realtime` das duas linhas do backend; a autora confere na tabela.

O motor fica no **Docker VMM** ao final. Voltar ao WSL 2 (CP1, T4) só quando
for necessário.

## 5. O que registrar depois

- **CP2c:** a tabela, aceito ou não pelos critérios aprovados, nos dois
  backends.
- **Repousos limpos:** a CPU externa dos 4 repousos (A e B × 2 backends) e os
  maiores externos. Com eles, a autora fixa L e o limite do notebook limpo
  (DECISOES_WINDOWS.md, 10.3 e 12.4), **sem olhar a vazão**.
- **Piloto Redis W-DVMM (diagnóstico)** em PILOTOS_REDIS_RESULTADOS.md, como
  repetição, ao lado do original:
  - GET/s, válida;
  - RAM livre mínima do host e sobreposição;
  - p50/p99;
  - CPU externa por rodada;
  - código de saída e commit.
