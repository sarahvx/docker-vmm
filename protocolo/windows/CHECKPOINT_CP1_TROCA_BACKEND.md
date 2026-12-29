# Checkpoint CP1 — troca para o Docker VMM e volta ao WSL 2 (sem benchmark)

Primeiro checkpoint da Etapa B reordenada para os pilotos
([ETAPA_B_PILOTOS.md](ETAPA_B_PILOTOS.md)). Ele confere os pré-requisitos do
Docker VMM, faz a troca W-WSL2 → W-DVMM → W-WSL2 pela interface gráfica e
registra, em cada backend, o `KernelVersion`, os processos da VM e a
configuração. Não roda container de carga nem benchmark.

- **Tempo estimado:** 30 a 40 minutos (mais um reboot, se o recurso
  Windows Hypervisor Platform estiver desligado).
- **Quem executa:** a autora, no notebook, **na tomada, tampa aberta** (W19), só
  o PowerShell e o Docker Desktop abertos.
- **Pré-requisitos:** CP0 feito; Docker Desktop **≥ 4.101.0** (W1, atualizado em
  29/12/2026) com a atualização automática desligada; clone do repositório na
  branch `windows`; Python 3.14.10 (W16) com o ambiente `.venv` do bloco P4.
- **Saída:** `%USERPROFILE%\evidencias_windows\CP1_<data>_<hora>\` com a
  transcrição, três "fotos" (`WSL2_antes`, `DVMM`, `WSL2_volta`) e
  `SHA256SUMS.txt`.

**Saída esperada** marcada [HIPÓTESE] é o que se espera ver, não um fato
conferido.

## Parte P — pré-requisitos

### P1. Pasta de evidências (PowerShell normal)

```powershell
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\CP1_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
$env:WSL_UTF8 = "1"; $env:PYTHONUTF8 = "1"
Get-Date -Format o
docker version --format "{{.Server.Platform.Name}} | engine {{.Server.Version}}"
```

Esperado: `Docker Desktop 4.1xx.y (nnnnnn) | engine …`, com versão ≥ 4.101.0.
Se for menor, **parar** (W1).

### P2. Recursos do Windows para o Docker VMM (PowerShell **como administrador**)

```powershell
Get-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform | Select-Object FeatureName,State
Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform | Select-Object FeatureName,State
```

Esperado: `VirtualMachinePlatform  Enabled` (o WSL 2 já funciona).
`HypervisorPlatform` pode estar `Disabled`: a documentação diz que, numa
instalação por usuário, "an administrator needs to enable Windows Hypervisor
Platform" e depois reiniciar o Windows
[VERIFICADO: https://docs.docker.com/desktop/features/vmm/]. Só nesse caso:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
```

Responder **N** a um eventual pedido de reinício imediato, fechar o Docker
Desktop, reiniciar o Windows pelo menu Iniciar, refazer P1 (nova pasta) e
conferir de novo que `HypervisorPlatform` está `Enabled`.

### P3. Limites da VM no WSL 2 (W2) — antes da primeira foto

O W-WSL2 precisa de 4 vCPU, 4 GiB e 1 GiB de swap, definidos no `.wslconfig`.

```powershell
$wslcfg = Join-Path $env:USERPROFILE ".wslconfig"
if (Test-Path $wslcfg) { Copy-Item $wslcfg (Join-Path $cp "wslconfig_original.txt"); Get-Content $wslcfg } else { "sem .wslconfig" }
```

- Se **não existir**:
  ```powershell
  Set-Content -Path $wslcfg -Encoding ascii -Value "[wsl2]`r`nprocessors=4`r`nmemory=4GB`r`nswap=1GB"
  ```
- Se **existir**, abrir com `notepad $wslcfg` e, na seção `[wsl2]`, deixar
  `processors=4`, `memory=4GB`, `swap=1GB`, sem apagar outras linhas.

Aplicar: sair do Docker Desktop (ícone da bandeja > Quit Docker Desktop), depois

```powershell
wsl --shutdown
Start-Sleep -Seconds 10
wsl -l -v
```

Esperado: todas as distribuições em `Stopped`. Abrir o Docker Desktop de novo e
esperar o motor:

```powershell
docker desktop status
docker info --format "NCPU={{.NCPU}} MemTotal={{.MemTotal}} Kernel={{.KernelVersion}}"
```

Esperado: `NCPU=4`, `MemTotal` um pouco abaixo de 4 GiB (≈ 4.1e9 bytes ou menos)
[HIPÓTESE].

### P4. Ambiente Python (uma vez)

Na raiz do clone:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python --version
.\.venv\Scripts\python -m pip install --require-hashes -r scripts\windows\requirements-windows.txt
.\.venv\Scripts\python -c "import psutil; print(psutil.__version__)"
```

Esperado: `Python 3.14.10` e `7.2.2`. Se o pip recusar o hash, **parar** e
copiar a mensagem inteira.

## Parte F — a "foto" de um backend

Colar a função uma vez por janela de PowerShell (ela só lê):

```powershell
function Foto([string]$nome) {
  $d = Join-Path $cp $nome; New-Item -ItemType Directory -Path $d -Force | Out-Null
  docker desktop status                         *> (Join-Path $d "desktop_status.txt")
  docker version --format "{{json .}}"          *> (Join-Path $d "docker_version.json")
  docker info --format "{{json .}}"             *> (Join-Path $d "docker_info.json")
  docker context show                           *> (Join-Path $d "docker_context.txt")
  docker image ls --digests --no-trunc          *> (Join-Path $d "docker_images.txt")
  wsl -l -v                                     *> (Join-Path $d "wsl_lista.txt")
  Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CommandLine,WorkingSetSize |
    Export-Csv (Join-Path $d "processos.csv") -NoTypeInformation -Encoding utf8
  Copy-Item "$env:APPDATA\Docker\settings-store.json" (Join-Path $d "settings-store.json") -ErrorAction Continue
  .\.venv\Scripts\python -B -c "import json; from scripts.windows import backend_win as b; e=b.coletar_evidencias(); print(json.dumps({'inferido': b.inferir_backend(e), 'kernel': (e['docker_info'] or {}).get('KernelVersion'), 'versao': e['docker_desktop_versao'], 'wsl': e['wsl'], 'processos': e['processos']}, indent=1, ensure_ascii=False))" *> (Join-Path $d "backend_win.json")
  docker info --format "Kernel={{.KernelVersion}} NCPU={{.NCPU}} MemTotal={{.MemTotal}} OS={{.OperatingSystem}}"
  wsl -l -v
  Get-Content (Join-Path $d "backend_win.json") -TotalCount 6
}
```

## Parte T — troca e volta

### T1. Foto no WSL 2 (backend atual)

```powershell
Foto "WSL2_antes"
```

Esperado [HIPÓTESE]: `Kernel=…microsoft-standard-WSL2`, `NCPU=4`,
`docker-desktop  Running  2`, `Ubuntu  Stopped  2`, `"inferido": "W-WSL2"`.

### T2. Trocar para o Docker VMM (interface gráfica)

1. Docker Desktop > **Settings** > **General** > **Virtual Machine Manager** >
   **Docker VMM** > **Apply & restart**.
2. Quando o motor voltar: **Settings** > **Resources** > **Advanced**: CPU
   limit **4**, Memory limit **4 GB**, Swap **1 GB** > **Apply & restart** (W2).
3. No PowerShell:

```powershell
docker desktop status
Foto "DVMM"
```

Esperado [HIPÓTESE]: `Kernel=` **sem** `microsoft` (kernel do Docker),
`NCPU=4`, `docker-desktop` em `Stopped` ou ausente, `"inferido": "W-DVMM"`;
`docker_images.txt` **vazio** (cada VMM tem as próprias imagens: "Images,
containers, and volumes that you create with one VMM aren't available in
another" [VERIFICADO: https://docs.docker.com/desktop/features/vmm/]).

### T3. Nome do processo da VM do Docker VMM

```powershell
$a = Import-Csv (Join-Path $cp "WSL2_antes\processos.csv")
$b = Import-Csv (Join-Path $cp "DVMM\processos.csv")
Compare-Object ($a.Name | Sort-Object -Unique) ($b.Name | Sort-Object -Unique) | Format-Table -AutoSize
$b | Where-Object { $_.Name -match 'vmmem|vmwp|docker|krun|qemu|hyper|vm' } |
  Sort-Object {[int64]$_.WorkingSetSize} -Descending |
  Select-Object Name,ProcessId,ExecutablePath,@{n='MiB';e={[math]::Round([int64]$_.WorkingSetSize/1MB)}} | Format-Table -AutoSize
```

Esperado: `=>` marca processos que só existem no Docker VMM e `<=` os que só
existem no WSL 2. O nome do processo da VM do Docker VMM **não está
documentado** [PENDENTE]; anotar o nome, o caminho do executável e a memória
do maior candidato. No WSL 2 espera-se `vmmem` ou `vmmemWSL` [HIPÓTESE].

### T4. Diferença no `settings-store.json`

```powershell
.\.venv\Scripts\python -B -c "import json,sys; a=json.load(open(sys.argv[1],encoding='utf-8-sig')); b=json.load(open(sys.argv[2],encoding='utf-8-sig')); [print(k, '|', a.get(k), '->', b.get(k)) for k in sorted(set(a)|set(b)) if a.get(k)!=b.get(k)]" "$cp\WSL2_antes\settings-store.json" "$cp\DVMM\settings-store.json"
```

Esperado: pelo menos uma chave que muda com o VMM (nome [PENDENTE]) e as
chaves de recursos do passo T2.2.

### T5. Voltar ao WSL 2

Docker Desktop > **Settings** > **General** > **Virtual Machine Manager** >
**WSL 2** > **Apply & restart**. Depois:

```powershell
docker desktop status
Foto "WSL2_volta"
docker image ls
```

Esperado: igual a T1 (kernel, `NCPU=4`, `"inferido": "W-WSL2"`), com as imagens
do WSL 2 de volta, e a mesma versão do Docker Desktop.

### T6. Fechar

```powershell
Stop-Transcript
Get-ChildItem $cp -Recurse -File | Where-Object Name -ne "SHA256SUMS.txt" |
  Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $($_.Path.Substring($cp.Length+1))" } |
  Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
```

## Critério de aceite

| # | Critério | Onde conferir |
|---|---|---|
| 1 | O motor respondeu nos três momentos (WSL 2, Docker VMM, WSL 2 de novo). | `desktop_status.txt` e `docker_info.json` das três fotos |
| 2 | Mesma versão do Docker Desktop, ≥ 4.101.0, nas três fotos. | `backend_win.json` → `versao` |
| 3 | `NCPU = 4` e `MemTotal` perto de 4 GiB nos dois backends (W2). | linha `Kernel=… NCPU=… MemTotal=…` |
| 4 | `KernelVersion` registrado nos dois backends e **diferente** entre eles (W18). | `docker_info.json` |
| 5 | Processo da VM do Docker VMM identificado (nome, caminho, memória) e ausente no WSL 2. | T3 |
| 6 | `inferido` correto nas três fotos (`W-WSL2`, `W-DVMM`, `W-WSL2`). | `backend_win.json` |
| 7 | `Ubuntu` em `Stopped` nas três fotos (W11). | `wsl_lista.txt` |

Se o critério 6 falhar mas os outros passarem, a regra de
`scripts/windows/backend_win.py` (marcada [HIPÓTESE]) é corrigida com os
valores reais **antes** dos pilotos; enquanto isso, o piloto só roda com
`--aceitar-backend-inconclusivo` se a regra não decidir, e **não roda** se
indicar o backend errado. Se 1, 2, 3 ou 7 falharem, **não** seguir para o CP2.

Anotar no fim da transcrição: versão do Docker Desktop, os dois
`KernelVersion`, o nome do processo da VM do Docker VMM e a chave do
`settings-store.json` que muda com o VMM.
