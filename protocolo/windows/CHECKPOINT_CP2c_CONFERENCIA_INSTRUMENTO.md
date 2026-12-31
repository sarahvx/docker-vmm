# Checkpoint CP2c — conferências de instrumento (relógio da VM e RAM do host)

Checkpoint da Etapa B, depois do CP2b e antes da calibração K=8 e de qualquer
dado oficial. **Só leitura; não é piloto nem dado oficial.** Confere dois
instrumentos de que os kits dependem:

- **(a) relógio da VM** × relógio monotônico do host, com o desvio em ppm. Os
  kits medem janelas, durações e o alinhamento entre containers com o relógio
  da VM (Sysbench: `T_START` e relatórios de 1 s; Redis: `inicio_epoch_ns` e
  `sobreposicao_ms`), e as janelas do host com o monotônico do Windows;
- **(b) RAM disponível do Windows** lida pelo psutil (freios de 2048/1024 MiB e
  `host_livre_min_pct_carga`) × uma segunda fonte do Windows.

Ferramenta: `scripts/windows/conferencia_instrumento_win.py`.

- **Tempo estimado:** ~35 minutos (4 medições de 5 min, mais preparo e a troca
  de backend do CP1).
- **Quem executa:** a autora, na tomada, tampa aberta, tela e suspensão em
  Nunca (W19), só o PowerShell e o Docker Desktop abertos, **sem usar o
  notebook** durante cada medição.
- **Roteiro de execução:** [ROTEIRO_CP2c_REPOUSO_REDIS_DVMM.md](ROTEIRO_CP2c_REPOUSO_REDIS_DVMM.md)
  (junto com o repouso do diagnóstico e a repetição do piloto Redis no W-DVMM).
- **Pré-requisitos:** CP1, CP2 e CP2b aceitos; imagem `dockervmm-benchmark:1.0`
  nos dois backends com o ID do Linux; commit desta branch com o script.
- **Saída:** `%USERPROFILE%\evidencias_windows\CP2c_<data>_<hora>\`; dentro dela,
  uma pasta `CP2c_<rotulo>_<data>_<hora>` por medição (`amostras.jsonl`,
  `resumo.json`, `SHA256SUMS`). Nada vai para o repositório.

## Como a medição funciona

**(a) Relógio.** Um container mínimo (`dockervmm-benchmark:1.0`,
`--network none`, `--memory 32m`, `--pull never`, rótulo `cp2c=1`) imprime a
cada ~1 s `T <date +%s.%N> <uptime>`:

- `date +%s.%N` é o relógio de parede da VM (CLOCK_REALTIME);
- `/proc/uptime` é o CLOCK_BOOTTIME da VM, com resolução de 10 ms.

O host carimba cada linha com `time.monotonic_ns()` ao lê-la do pipe do
`docker run`. A reta de mínimos quadrados (relógio da VM × monotônico do host)
dá o **desvio em ppm** = (inclinação − 1) × 10⁶, com erro-padrão. Os resíduos
medem o **jitter do método** (atraso do pipe), e um degrau entre leituras
seguidas é um **salto** do relógio. O relógio de parede do host contra o
monotônico do host fica como controle, sem critério.

**(b) RAM.** No mesmo tique, em sequência:

- `psutil.virtual_memory().available`. No psutil 7.x, ele vem de
  `GetPerformanceInfo.PhysicalAvailable`, código-fonte `psutil/arch/windows/mem.c`
  [VERIFICADO na 7.1.3; HIPÓTESE para a 7.2.2 fixada em W9].
- `GlobalMemoryStatusEx.ullAvailPhys`, outra API do Windows.
- PDH `\Memory\Available Bytes`, o contador de desempenho, pelo nome em inglês.
- `GetPerformanceInfo` lido direto, como conferência de identidade com o psutil
  (sem critério).

## E0. Pasta, versão e testes

```powershell
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\CP2c_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
git rev-parse HEAD
.\.venv\Scripts\python -B -W error::ResourceWarning -m unittest tests.test_windows_conferencia_instrumento -v 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "testes.txt")
```

Esperado: o hash do commit e `Ran 12 tests … OK`.

## E1. Backend atual (começar pelo W-WSL2)

```powershell
$rot = "W-WSL2"     # no E2: "W-DVMM"
docker info --format "{{.NCPU}} CPUs | {{.OperatingSystem}}"
docker ps -aq
```

Esperado: `4 CPUs | Docker Desktop` e nenhum container.

### E1.1 Repouso (5 min)

```powershell
Start-Sleep -Seconds 30
.\.venv\Scripts\python -B -m scripts.windows.conferencia_instrumento_win --rotulo "${rot}_repouso" --duracao-s 300 --destino $cp
```

### E1.2 Quatro containers Sysbench (5 min)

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

O container do relógio é encerrado pelo script com `docker kill`, e `--rm` o
remove. Se o script for interrompido, use
`docker kill (docker ps -q --filter label=cp2c=1)`.

## E2. Mesmas medições no W-DVMM

Trocar para o Docker VMM (CP1, T2), conferir `NCPU=4` e a imagem, e repetir
E1 com `$rot = "W-DVMM"`.

## E3. Resumo e fechamento

```powershell
Get-ChildItem $cp -Directory -Filter "CP2c_*_*" | Sort-Object Name | ForEach-Object {
  $r = Get-Content (Join-Path $_.FullName "resumo.json") -Raw | ConvertFrom-Json
  [pscustomobject]@{ rotulo = $r.rotulo; amostras = $r.amostras
    ppm_realtime = $r.relogio.vm_realtime_x_host_monotonico.desvio_ppm
    ep_ppm = $r.relogio.vm_realtime_x_host_monotonico.erro_padrao_ppm
    ppm_uptime = $r.relogio.vm_uptime_x_host_monotonico.desvio_ppm
    jitter_p99_ms = $r.relogio.vm_realtime_x_host_monotonico.jitter_p99_ms
    saltos = ($r.relogio.vm_realtime_x_host_monotonico.saltos_ms -join ";")
    ram_gms_mediana = $r.memoria.psutil_x_globalmemorystatusex.mediana_abs_mib
    ram_pdh_mediana = $r.memoria.psutil_x_pdh_available_bytes.mediana_abs_mib
    ram_pdh_p95 = $r.memoria.psutil_x_pdh_available_bytes.p95_abs_mib
    metodo_ok = $r.avaliacao.metodo_ok; relogio_ok = $r.avaliacao.relogio_ok; ram_ok = $r.avaliacao.ram_ok }
} | Format-Table -AutoSize | Tee-Object -FilePath (Join-Path $cp "tabela.txt")
Stop-Transcript
Get-ChildItem $cp -Recurse -File | Where-Object Name -ne "SHA256SUMS.txt" |
  Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $($_.Path.Substring($cp.Length+1))" } |
  Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
```

## Critério de aceite — definido antes dos dados (APROVADO pela autora, DECISOES_WINDOWS.md, 12.1)

Os limiares estão no código (`LIMITES` em `conferencia_instrumento_win.py`) e
neste texto, com os mesmos valores. Não mudam depois de ver as medições.
[RELATADO] A autora aprovou os limites **como escritos**, antes de executar o
CP2c. A única correção posterior foi de texto: a justificativa de A1 citava
16 GiB; o host tem 12.596.011.008 bytes, e os percentuais foram recalculados
(os limites em MiB não mudaram).

**Condições da execução**, todas obrigatórias:

| # | Critério |
|---|---|
| C1 | `tests.test_windows_conferencia_instrumento` passa no Windows (E0). |
| C2 | As 4 medições existem: repouso e N4 × W-WSL2 e W-DVMM, cada uma com `resumo.json`. |
| C3 | Containers: `docker wait` = 0, e nada com o rótulo `cp2c=1` sobrou. |
| C4 | Na tomada, tela e suspensão em Nunca, sem uso do notebook. |

**Validade do método.** Se falhar, a medição é **inconclusiva**: repetir uma
vez e, se falhar de novo, registrar. Não conta como reprovação do relógio.

| # | Critério | Limite |
|---|---|---|
| M1 | Amostras na medição | ≥ 290 (de ~300) |
| M2 | Jitter: p99 do resíduo absoluto, relógio de parede da VM | ≤ 25 ms |

**(a) Relógio da VM**, em cada medição, para o relógio de parede e o uptime da VM:

| # | Critério | Limite | Por quê |
|---|---|---|---|
| R1 | Desvio em módulo | ≤ 100 ppm | 100 ppm = 6 ms numa janela de 60 s, ou 0,01 % na taxa; abaixo da resolução de 1 s dos relatórios do Sysbench e da diferença entre sessões vista no Linux (0,3 a 2,6 %). |
| R2 | Saltos entre leituras seguidas | nenhum > 50 ms | Um salto do relógio de parede dentro de uma rodada distorce `T_START`, `inicio_epoch_ns` e `sobreposicao_ms`. |
| R3 | Desvio com 4 containers − desvio em repouso, mesmo backend | ≤ 50 ppm em módulo | A carga não pode mudar o relógio da VM. |

**(b) RAM disponível do Windows**, em cada medição:

| # | Critério | Limite | Por quê |
|---|---|---|---|
| A1 | psutil × GlobalMemoryStatusEx | mediana da diferença absoluta ≤ 16 MiB e p95 ≤ 64 MiB | Os freios usam 2048 e 1024 MiB: 64 MiB é 3,1 % do freio de 2048 MiB e 6,25 % do de 1024 MiB. RAM do host: 12.596.011.008 bytes (12.012,5 MiB, ~11,73 GiB); 16 MiB é 0,13 % e 64 MiB é 0,53 % dela. |
| A2 | psutil × PDH `\Memory\Available Bytes` | os mesmos limites | Segunda fonte independente da API. |

A segunda fonte é lida logo depois do psutil, no mesmo tique. Uma diferença
pequena pode ser memória que mudou nesse intervalo, e a mediana a absorve.

**Resultado:**

- **Aceito**: C1–C4, M1–M2, R1–R3 e A1–A2 nos dois backends.
- **Relógio reprovado** (R1, R2 ou R3): as medidas feitas com o relógio da VM
  não podem ser alinhadas às do host abaixo da diferença medida. A autora decide,
  antes da calibração, se os kits passam a medir janelas pelo host.
- **RAM reprovada** (A1 ou A2): os freios e `host_livre_min_pct_carga` ficam sob
  suspeita. A autora decide a fonte de RAM do host antes da calibração.
- **Inconclusivo** (M1 ou M2 depois de uma repetição): registrar e decidir pela
  autora.

Limites conhecidos:

- **Resolução do uptime:** com 300 leituras em 5 min, o erro-padrão esperado do
  desvio fica em poucos ppm [HIPÓTESE; o teste simulado com 3 ms de jitter dá
  < 5 ppm].
- **Sem relógio externo:** o CP2c não usa NTP nem nenhum relógio de referência;
  confere a VM contra o host, não contra o tempo real.

## Registro da execução (30/12/2026)

[RELATADO pela autora] **CP2c ACEITO nos dois backends**, pasta
`%USERPROFILE%\evidencias_windows\ROTEIRO_20261230_214018` (roteiro
combinado).

| Backend | Desvio do relógio de parede da VM, repouso (ppm) | Com 4 containers (ppm) | Diferença N4 − repouso (R3) |
|---|---|---|---|
| W-WSL2 | 2,907 | 0,533 | −2,374 |
| W-DVMM | 4,107 | −16,723 | −20,830 |

- **Saltos:** nenhum.
- **RAM:** psutil × GlobalMemoryStatusEx e × PDH com p95 da diferença de até
  0,16 MiB; o limite de A1/A2 é 64 MiB.
- **R1 e R3:** todos os desvios estão bem abaixo de 100 ppm, e as diferenças
  com carga abaixo de 50 ppm.
  - O W-DVMM com carga mostrou a maior variação (−20,8 ppm), equivalente a
    ~1,25 ms numa janela de 60 s.
  - [HIPÓTESE] O relógio da VM do Docker VMM é mais sensível à carga do que o
    da VM do WSL 2; o efeito é muito menor que a resolução de 1 s dos
    relatórios do Sysbench.
- **CPU externa dos repousos do roteiro** (A e B): W-WSL2 0,113 e 0,091;
  W-DVMM 0,123 e 0,078 CPU lógica. Com eles a autora fixou L
  (DECISOES_WINDOWS.md, 13.2).
