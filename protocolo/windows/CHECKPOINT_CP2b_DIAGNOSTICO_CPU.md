# Checkpoint CP2b — diagnóstico da medição de CPU do host

Checkpoint da Etapa B, depois do CP2 e antes da calibração K=8 e de qualquer
dado oficial. **Não é piloto nem dado oficial**: não mede o Sysbench, mede o
**instrumento** (a leitura de CPU do host Windows).

Motivo: nos pilotos de 30/12/2026 o tempo ocioso por CPU lógica recuou de
0,016 a 3,375 s entre leituras de 1 s (N=1: 35 de 72 e 27 de 72 amostras). A
correção do coletor 967905c (corte em zero) vale **só para pilotos**
([DECISOES_WINDOWS.md](DECISOES_WINDOWS.md), seção 8). O CP2b junta os dados
para escolher como medir a CPU do host na campanha.

- **Tempo estimado:** ~25 minutos (3 condições × 2 backends × ~2,5 min, mais a
  troca de backend do CP1).
- **Quem executa:** a autora, na tomada, tampa aberta, tela e suspensão em
  Nunca (W19), só o PowerShell e o Docker Desktop abertos, **sem usar o
  notebook** durante cada medição de 2 min.
- **Pré-requisitos:** CP1 e CP2 aceitos; `.venv` com Python 3.14.10 e psutil
  7.2.2; imagem `dockervmm-benchmark:1.0` nos dois backends com o ID do Linux
  (CP2, S1); commit desta branch com `scripts/windows/diagnostico_cpu_win.py`.
- **Saída:** `%USERPROFILE%\evidencias_windows\CP2b_<data>_<hora>\` (transcrição
  e, dentro dela, uma pasta `DIAG_<rotulo>_<data>_<hora>` por medição, com
  `amostras.jsonl`, `resumo.json`, `cpu_processos.json` e `SHA256SUMS`). Nada vai
  para o repositório. A CPU externa das medições em repouso (`resumo.json`,
  `cpu_processos.cpu_externa_cpus_logicas`) é a base do limite de interferência
  (DECISOES_WINDOWS.md, 10.3).

O que o diagnóstico lê, 1 vez por segundo, uma fonte logo depois da outra (o
espalhamento entre elas fica em `espalhamento_tique_ms`):
NtQuerySystemInformation bruto por CPU (Idle, Kernel, User, DPC, Interrupt),
GetSystemTimes, psutil por CPU e total, e PDH com nomes em inglês: `Processor`,
`Processor Information` e, se existirem, `Hyper-V Hypervisor Logical
Processor`, `Hyper-V Hypervisor Root Virtual Processor` e `Hyper-V Hypervisor
Virtual Processor`. Contador ausente fica em `pdh_ausentes`.

**Saída esperada** marcada [HIPÓTESE] é o que se espera ver, não um fato.

## D0. Pasta, versão e testes

```powershell
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\CP2b_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
git rev-parse HEAD
powercfg /query SCHEME_CURRENT SUB_VIDEO VIDEOIDLE
powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE
Get-CimInstance Win32_ComputerSystem | Select-Object HypervisorPresent, NumberOfLogicalProcessors
.\.venv\Scripts\python -B -W error::ResourceWarning -m unittest tests.test_windows_diagnostico_cpu -v 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "testes.txt")
```

Esperado: o hash do commit; os dois índices **CA** (tomada) `0x00000000`;
`HypervisorPresent = True` [HIPÓTESE: o host roda como partição raiz do
Hyper-V com o WSL 2 e o Docker VMM]; `Ran 9 tests … OK`.

## D1. Medições no backend atual (começar pelo W-WSL2)

Conferir o backend (CP1, T1) e definir o rótulo:

```powershell
$rot = "W-WSL2"     # no D2: "W-DVMM"
docker info --format "{{.NCPU}} CPUs | {{.OperatingSystem}}"
docker ps -aq
```

Esperado: `4 CPUs | Docker Desktop` e **nenhum** container (`docker ps -aq`
vazio). Se houver algum, parar e registrar.

### D1.1 Repouso (2 min)

```powershell
Start-Sleep -Seconds 30
.\.venv\Scripts\python -B -m scripts.windows.diagnostico_cpu_win --rotulo "${rot}_repouso" --duracao-s 120 --destino $cp
```

### D1.2 Um container Sysbench (2 min)

O mesmo comando dos containers do estudo (`sysbench cpu --threads=1
--cpu-max-prime=10000`), sem barreira, com 150 s para cobrir a medição:

```powershell
docker run -d --rm --pull never --label cp2b=1 --network none --entrypoint sysbench dockervmm-benchmark:1.0 cpu --threads=1 --cpu-max-prime=10000 --time=150 --events=0 run
Start-Sleep -Seconds 10
.\.venv\Scripts\python -B -m scripts.windows.diagnostico_cpu_win --rotulo "${rot}_N1" --duracao-s 120 --destino $cp
docker ps -q --filter label=cp2b=1 | ForEach-Object { docker wait $_ }
docker ps -aq --filter label=cp2b=1
```

### D1.3 Quatro containers Sysbench (2 min)

```powershell
1..4 | ForEach-Object { docker run -d --rm --pull never --label cp2b=1 --network none --entrypoint sysbench dockervmm-benchmark:1.0 cpu --threads=1 --cpu-max-prime=10000 --time=150 --events=0 run }
Start-Sleep -Seconds 10
.\.venv\Scripts\python -B -m scripts.windows.diagnostico_cpu_win --rotulo "${rot}_N4" --duracao-s 120 --destino $cp
docker ps -q --filter label=cp2b=1 | ForEach-Object { docker wait $_ }
docker ps -aq --filter label=cp2b=1
```

Esperado em D1.2 e D1.3: os `docker wait` imprimem `0`, e o último comando
não imprime nada (nenhum container sobrou). A medição de 120 s começa 10 s
depois dos containers e termina ~20 s antes do fim deles.

## D2. Mesmas medições no W-DVMM

Trocar para o Docker VMM (CP1, T2), conferir `NCPU=4`, a imagem (CP2, S1) e
repetir D1 inteiro com `$rot = "W-DVMM"`.

## D3. Resumo e fechamento

```powershell
Get-ChildItem $cp -Directory -Filter "DIAG_*" | Sort-Object Name | ForEach-Object {
  $r = Get-Content (Join-Path $_.FullName "resumo.json") -Raw | ConvertFrom-Json
  [pscustomobject]@{ rotulo = $r.rotulo; amostras = $r.amostras
    nt_atual = $r.cpu_ocupada_media_cpus_logicas.nt_atual
    nt_proposto = $r.cpu_ocupada_media_cpus_logicas.nt_proposto
    janela_proposto = $r.janela_inteira.nt_proposto_cpus
    getsystemtimes = $r.cpu_ocupada_media_cpus_logicas.getsystemtimes
    pdh_proc = $r.cpu_ocupada_media_cpus_logicas.pdh_processor_time
    hv_total = $r.cpu_ocupada_media_cpus_logicas.pdh_hv_total_run_time
    recuos_idle = $r.recuos.ntquery.idle.amostras_com_recuo
    recuos_kernel = $r.recuos.ntquery.kernel.amostras_com_recuo
    maior_recuo_idle_s = $r.recuos.ntquery.idle.maior_s }
} | Format-Table -AutoSize | Tee-Object -FilePath (Join-Path $cp "tabela.txt")
Stop-Transcript
Get-ChildItem $cp -Recurse -File | Where-Object Name -ne "SHA256SUMS.txt" |
  Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $($_.Path.Substring($cp.Length+1))" } |
  Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
```

## Critério de aceite

O CP2b é **aceito** (o instrumento foi diagnosticado) quando:

| # | Critério |
|---|---|
| 1 | `tests.test_windows_diagnostico_cpu` passa no Windows (D0). |
| 2 | As 6 medições (repouso, N1, N4 × W-WSL2, W-DVMM) existem, cada uma com 121 amostras e `resumo.json`. |
| 3 | `erros_por_fonte` = 0 para `ntquery`, `getsystemtimes` e `psutil` em todas; PDH sem erro de coleta (contadores do hipervisor podem estar **ausentes**, e isso fica registrado). |
| 4 | `espalhamento_tique_ms.maximo` ≤ 100 ms (as fontes foram lidas praticamente no mesmo instante). |
| 5 | Containers: `docker wait` = 0 e nenhum container `cp2b=1` sobrou, nos dois backends. |
| 6 | Medições feitas na tomada, tela e suspensão em Nunca, sem uso do notebook. |

O aceite **não** depende dos valores de CPU. Com as 6 medições, a autora decide
o método de CPU do host para a campanha, pelas regras abaixo, definidas antes
de ver os dados [PROPOSTA]:

- **Referência:** `pdh_hv_total_run_time` (tempo físico dos processadores
  lógicos, segundo o hipervisor), se existir; senão, nenhuma fonte é referência
  e a decisão fica registrada como sem referência independente.
- **Um método serve** para a campanha se, nos dois backends e nas três
  condições: (a) a média dele fica a no máximo **0,25 CPU lógica** da
  referência; (b) de repouso para N1 e para N4 ele sobe **1 ± 0,3** e
  **4 ± 0,3** CPUs lógicas [HIPÓTESE: cada container ocupa uma vCPU da VM;
  isso também é conferido pela referência]; (c) a média por amostra e o valor
  da janela inteira (`janela_inteira.nt_proposto_cpus`) diferem em no máximo
  0,1 CPU lógica.
- **Leitura dos recuos:** se `recuos.ntquery.kernel` acompanha
  `recuos.ntquery.idle`, o método proposto (seção 8 de DECISOES) não é
  afetado; se só o idle recua e a janela inteira bate com a média, o recuo
  volta na leitura seguinte e o proposto se compensa; se só o idle recua e a
  janela inteira não bate, nenhum método destes contadores serve.
- Se a carga dos containers **não aparece** nas fontes do Windows (sobe ~0 de
  repouso para N4) mas aparece no hipervisor, a CPU da VM não é vista pela
  partição raiz, e a medida de CPU do host deve vir do hipervisor.

## Registro da execução (30/12/2026)

[RELATADO pela autora] **CP2b aceito**, pasta
`%USERPROFILE%\evidencias_windows\CP2b_20261230_154411`, com a versão do
script anterior à gravação da CPU externa (por isso o repouso da CPU externa
é medido de novo no roteiro combinado,
[ROTEIRO_CP2c_REPOUSO_REDIS_DVMM.md](ROTEIRO_CP2c_REPOUSO_REDIS_DVMM.md)).

CPUs lógicas ocupadas, média da janela:

| Backend | Método | Repouso | N1 | N4 |
|---|---|---|---|---|
| W-DVMM | hipervisor (`% Total Run Time`) | 0,1657 | 1,0985 | 4,0773 |
| W-DVMM | proposto, Δ(user+system)/Δt | 0,1259 | 1,0978 | 4,0543 |
| W-WSL2 | hipervisor | 0,3658 | 1,1019 | 4,0949 |
| W-WSL2 | proposto | 0,2983 | 1,0759 | 4,0526 |

- **PDH comum** (`\Processor` / `\Processor Information`): **reprovado**
  [RELATADO].
- **Leitura dos números** (aritmética sobre a tabela, sem nova medição):
  - com carga, o método proposto fica entre 0,1 % e 2,4 % abaixo do hipervisor
    (N4: −0,023 e −0,042 CPU; N1: −0,001 e −0,026 CPU);
  - em repouso, fica 0,040 (W-DVMM) e 0,068 (W-WSL2) CPU abaixo;
  - nos dois métodos, N1 e N4 ficam perto de 1 e 4 CPUs, como esperado de 1 e 4
    containers com uma thread cada.
  A diferença é compatível com o hipervisor contar trabalho da partição raiz
  e da VM que não aparece como tempo de processo do Windows [HIPÓTESE].
- **Descartado:** `CP2b_20261230_151026`. O repouso deu **2,93 CPUs lógicas**,
  por um programa em segundo plano; não é medição de repouso. Fica guardado,
  fora da análise. Esse caso motiva a checagem de notebook limpo
  (DECISOES_WINDOWS.md, 12.4).
