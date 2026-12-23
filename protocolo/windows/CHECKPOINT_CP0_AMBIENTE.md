# Checkpoint CP0 — leitura do ambiente Windows (sem benchmark)

Primeiro checkpoint da seção 7.3 de
[DESENHO_PORTABILIDADE_WINDOWS.md](DESENHO_PORTABILIDADE_WINDOWS.md). Ele
**só lê** o estado do notebook e grava o que foi lido numa pasta de evidências.
Não cria container, não roda benchmark, não muda nenhuma configuração do
Windows, do Docker Desktop ou do WSL.

- **Tempo estimado:** 20 a 30 minutos.
- **Quem executa:** a autora, no notebook, na tomada, com a tampa aberta e só o
  PowerShell aberto.
- **Pré-requisitos:** Docker Desktop aberto e com o motor rodando (ícone sem
  "starting"); clone do repositório na branch `windows` (opcional, só para o
  bloco 9).
- **Saída:** pasta `%USERPROFILE%\evidencias_windows\CP0_<data>_<hora>` com a
  transcrição completa, cópias de arquivos de configuração e um
  `SHA256SUMS.txt`.

## O que este checkpoint não faz

Nenhum comando abaixo começa com `Set-`, `Enable-`, `Disable-`, `Remove-`,
`Stop-`, `Restart-`, `wsl --shutdown`, `wsl --terminate`, `docker run`,
`docker rm` ou `docker desktop restart`. Se algum comando pedir confirmação
para **mudar** algo, responda "não" e anote.

## Comandos

Abrir o **PowerShell normal** (sem "Executar como administrador") e colar os
blocos na ordem. O bloco 10 é o único que pede uma janela de administrador; ele
também só lê.

### Bloco 0 — pasta de evidências e transcrição

```powershell
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\CP0_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
$env:WSL_UTF8 = "1"
Get-Date -Format o
```

### Bloco 1 — Windows e canal de atualização

```powershell
Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber, OSArchitecture, LastBootUpTime | Format-List
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion" | Select-Object ProductName, EditionID, DisplayVersion, CurrentBuild, UBR, BuildLabEx | Format-List
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\WindowsSelfHost\Applicability" -ErrorAction SilentlyContinue | Select-Object BranchName, ContentType, Ring | Format-List
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\WindowsSelfHost\UI\Selection" -ErrorAction SilentlyContinue | Format-List
```

### Bloco 2 — processador, memória e arquivo de paginação

```powershell
Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer, Model, TotalPhysicalMemory, NumberOfLogicalProcessors, AutomaticManagedPagefile, HypervisorPresent | Format-List
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed | Format-List
Get-CimInstance Win32_PageFileUsage | Select-Object Name, AllocatedBaseSize, CurrentUsage, PeakUsage | Format-List
Get-CimInstance Win32_OperatingSystem | Select-Object TotalVisibleMemorySize, FreePhysicalMemory, TotalVirtualMemorySize, FreeVirtualMemory | Format-List
```

### Bloco 3 — energia, tampa e bateria

```powershell
powercfg /getactivescheme
powercfg /list
powercfg /a
powercfg /query SCHEME_CURRENT SUB_BUTTONS LIDACTION
powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE
Get-CimInstance Win32_Battery | Select-Object Name, BatteryStatus, EstimatedChargeRemaining | Format-List
```

### Bloco 4 — Docker Desktop e motor

```powershell
docker desktop version
docker desktop status
docker version --format "cliente={{.Client.Version}} motor={{.Server.Version}}"
docker context ls
docker context show
docker info --format "OperatingSystem={{.OperatingSystem}} | OSType={{.OSType}} | KernelVersion={{.KernelVersion}} | NCPU={{.NCPU}} | MemTotal={{.MemTotal}} | ServerVersion={{.ServerVersion}}"
docker image ls --digests --no-trunc
Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "Docker Desktop*" } | Select-Object DisplayName, DisplayVersion, InstallLocation | Format-List
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "Docker Desktop*" } | Select-Object DisplayName, DisplayVersion, InstallLocation | Format-List
Copy-Item (Join-Path $env:APPDATA "Docker\settings-store.json") (Join-Path $cp "settings-store.json")
Get-FileHash (Join-Path $cp "settings-store.json") -Algorithm SHA256
```

### Bloco 5 — WSL

```powershell
wsl --version
wsl --status
wsl -l -v
$wslconfig = Join-Path $env:USERPROFILE ".wslconfig"
Test-Path $wslconfig
if (Test-Path $wslconfig) { Copy-Item $wslconfig (Join-Path $cp "wslconfig.txt"); Get-Content $wslconfig }
```

### Bloco 6 — processos ligados à virtualização e top 15

```powershell
Get-Process | Where-Object { $_.ProcessName -match "vmmem|vmwp|vmcompute|docker|wsl|krun|hypervisor" } | Select-Object ProcessName, Id, StartTime, WorkingSet64, Path | Format-Table -AutoSize -Wrap
Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, Name, ExecutablePath, CommandLine | Export-Csv (Join-Path $cp "processos.csv") -NoTypeInformation -Encoding UTF8
Get-Process | Sort-Object CPU -Descending | Select-Object -First 15 ProcessName, Id, CPU, WorkingSet64 | Format-Table -AutoSize
Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 15 ProcessName, Id, CPU, WorkingSet64 | Format-Table -AutoSize
```

### Bloco 7 — Defender, Windows Update e indexação

```powershell
Get-MpComputerStatus | Select-Object AMServiceEnabled, RealTimeProtectionEnabled, IsTamperProtected, AntivirusSignatureLastUpdated, QuickScanEndTime, FullScanEndTime | Format-List
Get-MpPreference | Select-Object ScanScheduleDay, ScanScheduleTime, ScanScheduleQuickScanTime, ExclusionPath | Format-List
Get-Service WSearch, wuauserv, UsoSvc, WinDefend -ErrorAction SilentlyContinue | Select-Object Name, Status, StartType | Format-Table -AutoSize
Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 10 HotFixID, Description, InstalledOn | Format-Table -AutoSize
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings" -ErrorAction SilentlyContinue | Select-Object PauseUpdatesExpiryTime, ActiveHoursStart, ActiveHoursEnd | Format-List
Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"
```

### Bloco 8 — Python e Git

```powershell
py -0p
python --version
git --version
git config --show-origin --get-all core.autocrlf
```

### Bloco 9 — integridade do código congelado (só se o clone já existir)

Trocar `C:\caminho\docker-vmm` pelo caminho do clone. Não faz `pull` nem
`checkout`: só lê.

```powershell
$repo = "C:\caminho\docker-vmm"
git -C $repo rev-parse --abbrev-ref HEAD
git -C $repo rev-parse HEAD
git -C $repo status --porcelain
git -C $repo ls-files --eol scripts/host_monitor.py scripts/baseline.py
Get-FileHash (Join-Path $repo "scripts\host_monitor.py"), (Join-Path $repo "scripts\baseline.py") -Algorithm SHA256 | Format-List
```

### Bloco 10 — recursos do Windows (janela de administrador, só leitura)

Abrir **outra** janela do PowerShell com "Executar como administrador" e rodar
(sem transcrição; copie a saída para `recursos_windows.txt` na pasta do CP0):

```powershell
Get-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform | Select-Object FeatureName, State
Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform | Select-Object FeatureName, State
Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux | Select-Object FeatureName, State
powercfg /requests
```

### Bloco 11 — encerrar e gerar os hashes

De volta à janela normal:

```powershell
Get-Date -Format o
Stop-Transcript
Get-ChildItem $cp -File | Where-Object Name -ne "SHA256SUMS.txt" | Get-FileHash -Algorithm SHA256 | ForEach-Object { "{0}  {1}" -f $_.Hash.ToLower(), (Split-Path $_.Path -Leaf) } | Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
Get-Content (Join-Path $cp "SHA256SUMS.txt")
```

## Saída esperada

Valores marcados [VERIFICADO pela usuária] vêm de
[DECISOES_WINDOWS.md](DECISOES_WINDOWS.md), seção 1. Os demais são [HIPÓTESE]:
o CP0 existe justamente para conferi-los.

| Bloco | Esperado |
|---|---|
| 1 | `Caption` = Microsoft Windows 11 Home Single Language; `BuildNumber`/`CurrentBuild` = 26300 [VERIFICADO pela usuária]. O `ProductName` do registro pode dizer "Windows 10" mesmo no Windows 11 [HIPÓTESE]; vale o `Caption`. As chaves `WindowsSelfHost` existirem com `BranchName`/`Ring` preenchidos indica inscrição no programa Insider [HIPÓTESE]; se não existirem, o comando não mostra nada. |
| 2 | i7-1255U, 10 núcleos, 12 processadores lógicos; ~11 GiB visíveis; arquivo de paginação presente e gerenciado [HIPÓTESE]. |
| 3 | Um plano ativo (GUID + nome); ação da tampa e tempo de suspensão na tomada anotados; `BatteryStatus` = 2 quando na tomada [HIPÓTESE]. |
| 4 | Docker Desktop 4.99.0, motor 29.9.3 [VERIFICADO pela usuária]; registro de desinstalação em **HKCU**, nada em HKLM [VERIFICADO pela usuária]; `OperatingSystem=Docker Desktop`, `OSType=linux`; `KernelVersion` e nome do contexto anotados ([PENDENTE] no desenho). |
| 5 | `docker-desktop` em `Running`, versão 2; `Ubuntu` em `Stopped` [VERIFICADO pela usuária]; versão do WSL anotada; `.wslconfig` existente ou não (anotar). |
| 6 | Processos da VM do backend ativo anotados (o nome é [PENDENTE] no desenho); `processos.csv` gravado. |
| 7 | `RealTimeProtectionEnabled = True`; estado de pausa das atualizações e reinício pendente anotados; serviços listados. `ExclusionPath` pode aparecer vazio ou como "N/A" sem administrador [HIPÓTESE]. |
| 8 | Lista de Pythons instalados (para W16) e configuração `core.autocrlf` com a origem. |
| 9 | Branch `windows`; `status --porcelain` vazio; `ls-files --eol` com `w/lf` [HIPÓTESE, exige `core.autocrlf=false` no clone]; SHA-256 `09B9968D0B464B5AB4E77F6E3DF50CD6E897CB3F3D4E313CC9DF8B2B77DABD03` (host_monitor.py) e `35563D56ED5F0F896C85A44B0EBCB395B8CE09C282A63CEED1F284F5A352C837` (baseline.py). |
| 10 | `HypervisorPlatform` e `VirtualMachinePlatform` com `State` anotado (o Docker VMM exige os dois ligados); `powercfg /requests` sem solicitações inesperadas. |
| 11 | `SHA256SUMS.txt` com uma linha por arquivo da pasta. |

## Critério de aceite

O CP0 é **aceito** quando todas as condições abaixo valem:

1. Todos os blocos foram executados e a pasta contém `transcricao.txt`,
   `settings-store.json`, `processos.csv`, `recursos_windows.txt`,
   `SHA256SUMS.txt` (e `wslconfig.txt`, se o arquivo existir).
2. Nenhum comando mudou o ambiente (nenhum aviso de alteração; o Docker
   Desktop continua no mesmo backend e a `Ubuntu` continua parada).
3. Os valores [VERIFICADO pela usuária] batem com a saída: Windows 11 Home
   Single Language build 26300; Docker Desktop 4.99.0 por usuário; motor
   29.9.3; `Ubuntu` parada; `docker-desktop` em WSL 2. Se algum não bater, o
   valor lido prevalece e é registrado como divergência.
4. Cada item [PENDENTE] lido aqui recebe um valor ou a anotação "não
   disponível": canal Insider, `KernelVersion`, nome do contexto, nome do
   processo da VM, versão do Python, estado do Windows Hypervisor Platform.
5. Se o bloco 9 foi feito: os dois SHA-256 são **iguais** aos congelados. Se
   forem diferentes, o CP0 **não** é aceito para esse item (provável conversão
   de fim de linha) e o clone deve ser refeito com `core.autocrlf=false` antes
   da Etapa B.

O CP0 **não** decide nada sobre o protocolo; ele só alimenta as decisões
[PENDENTE] (W1, W16 e o canal Insider) com valores lidos na máquina.
