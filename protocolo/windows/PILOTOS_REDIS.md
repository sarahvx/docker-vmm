# Pilotos de capacidade do Redis no Windows

Segunda parte da Etapa B reordenada (a primeira, do Sysbench, está em
[ETAPA_B_PILOTOS.md](ETAPA_B_PILOTOS.md)). Esta nota descreve o kit mínimo de
pilotos do Redis, como obter as imagens e os comandos dos pilotos em cada
backend. O smoke test que vem antes está em
[CHECKPOINT_CP3_SMOKE_REDIS.md](CHECKPOINT_CP3_SMOKE_REDIS.md).

**Saída esperada** marcada [HIPÓTESE] é o que se espera ver, não um fato
conferido.

## 1. O que é o piloto Redis aqui

- **Não é dado oficial:** sem protocolo congelado, gate, K=8, semente, reboot
  antes nem janela noturna. Serve à decisão **W7** (níveis de N do Redis).
- **Pares N = 1, 4, 16, 32** (2, 8, 32 e 64 containers), **uma rodada por N**,
  em ordem crescente, num backend por execução (W-WSL2 e depois W-DVMM).
- **Carga igual à do Linux** (reaproveitada por importação): servidor
  `redis:8.2.11-bookworm` sem persistência, 10.000 chaves de 256 bytes
  pré-carregadas via RESP; cliente `docker-vmm-memtier:2.5.1`
  ([`docker/Dockerfile.memtier`](../../docker/Dockerfile.memtier)), **só GET**,
  1 thread × 16 conexões, pipeline 1; rede bridge interna; aquecimento de 10 s
  e medição de 60 s liberados por arquivo no volume compartilhado.
- **Critérios de validade 1–9** de `protocolo/redis/PROTOCOLO_REDIS.md`, seção
  5, sem mudança: 1–5 e 7 pela auditoria e pela limpeza do protótipo Linux; 6
  pelo coletor Windows (suficiência no baseline, carga e recuperação; código
  0); 8 pela parada segura; 9 pelos freios.
- **Escalada:** depois de cada N, `redis_capacidade.avaliar_nivel` do Linux,
  com **1** rodada esperada: sobe só se a rodada for válida, a VM tiver pelo
  menos 20 % livre no pico (leitura do aquecimento validada ou menor leitura
  ociosa − 3 p.p.) e a projeção para o N seguinte ficar em pelo menos 25 %.
  Falha de infraestrutura (Docker) **para** a escalada sem contar como
  capacidade ("não avaliado"); a reposição fica para decisão da autora.
- **Saída:** `%USERPROFILE%\evidencias_windows\pilotos\PILOTO_redis_<backend>_<data>_<hora>\`
  (fora do repositório; `--destino` dentro de `resultados/` ou `dados/` é
  recusado), com `PILOTO_NAO_OFICIAL.txt`.

## 2. Kit (arquivo novo `scripts/windows/piloto_redis_win.py`)

| Parte | Origem |
|---|---|
| Rodada (rede, pré-carga, barreira, fases, `finalizar`, `auditar`) | `redis_prototipo.RodadaRedis`, por subclasse `RodadaRedisWin` |
| Coletor do host (psutil, 1 Hz, relógio monotônico) | `scripts/windows/coletor_win.py` (o mesmo do Sysbench) |
| Pré-voo | `RodadaRedisWin.pre_voo`: `docker info` (Docker Desktop, linux, 4 vCPU) e as duas imagens (ID, `linux/amd64`), sem `/proc` do host |
| Conferência de backend e versão | `scripts/windows/backend_win.py`, no início e no fim, mais versão **exatamente 4.103.0** (W1; `--versao-docker-desktop`) |
| Freios da VM (15 % livre a cada 8 servidores, pós-preparo, aquecimento, entre fases; MemTotal ±1 %) | `redis_sessao` (`memoria_vm`, `conferir_memoria_vm`, `conferir_memtotal_vm`) |
| Freio do host antes da rodada (2 GiB disponíveis) | mesmo limite do Linux, lido do Windows (psutil) |
| Freio do host durante a carga (< 1024 MiB → containers mortos) | `VigiaRamHost` do kit do Sysbench |
| Parada segura (um Ctrl+C) | `ParadaSegura` do kit do Sysbench; a rodada é limpa pelo `finalizar()` do protótipo |
| Métricas, CSV, RAM do host por fase | `redis_sessao` (`metricas_rodada`, `linha_csv`, `ram_host_rodada`, `pico_memoria_host`) |

Duas adaptações só valem enquanto o piloto roda (nenhum arquivo do Linux é
alterado; os valores voltam no fim):

- `redis_prototipo.capturar_janela` passa a ser `capturar_janela_win`, porque o
  resumo do Linux exige `pswpin/pswpout` numéricos e no Windows eles ficam
  vazios (W4).
- `redis_prototipo.CONTEXTO` passa a ser o de `--contexto` (padrão
  `desktop-linux`, o nome usado no Linux; conferido com `docker context
  inspect` antes de começar).

Uma correção por subclasse: `RodadaRedisWin.preparar_servidor` envia a
pré-carga RESP em **bytes**. O `docker()` do protótipo usa `text=True`; no
Windows o stdin em modo texto troca `\n` por `\r\n` ao escrever, e o `\r\n` do
RESP viraria `\r\r\n` (pré-carga quebrada) [VERIFICADO no código do
`subprocess` do CPython: `TextIOWrapper` com `newline=None` no stdin;
comportamento no Windows a confirmar no CP3].

Pontos a confirmar no CP3 [HIPÓTESE]: `docker container cp` com caminho
`C:\…` do Windows (cópia do `redis_cliente.py` e dos resultados); scripts
Python de várias linhas passados como argumento a `docker exec … python3 -c`.

Testes: `tests/test_windows_piloto_redis.py` (Docker, contadores e rodadas
simulados).

## 3. Imagens nos dois backends (W15)

O Docker VMM e o WSL 2 têm armazenamentos separados: as duas imagens
precisam ser carregadas **em cada backend**.

### 3.1 Do pacote arquivado das campanhas Linux — acesso [PENDENTE]

O tar `imagens_redis.tar` e o `manifesto_imagens_redis.json` (com o
`.sha256`) estão dentro de `campanha_redis_imagens.tar.gz`, no pacote
`arquivo_campanha_redis_20261208/`, fora do Git (`REPRODUCAO.md`, seções 4 e
11). Se a autora tiver acesso ao pacote:

```powershell
$pacote = "<pasta>\arquivo_campanha_redis_20261208"          # cópia local do pacote
$img = Join-Path $env:USERPROFILE "evidencias_windows\imagens_redis"
New-Item -ItemType Directory -Path $img -Force | Out-Null
Set-Location $pacote
Get-Content SHA256SUMS | ForEach-Object {
  $h, $f = $_ -split '\s+', 2; $f = $f.TrimStart('*')
  $a = (Get-FileHash $f -Algorithm SHA256).Hash.ToLower()
  "{0}  {1}" -f $(if ($a -eq $h) { "OK" } else { "FALHOU" }), $f
}
tar -xzf campanha_redis_imagens.tar.gz -C $img
Get-ChildItem $img -Recurse -Include imagens_redis.tar, manifesto_imagens_redis.json* | Select-Object FullName, Length
```

Esperado: todas as linhas `OK`; `imagens_redis.tar`,
`manifesto_imagens_redis.json` e `manifesto_imagens_redis.json.sha256` na
pasta extraída (o caminho interno do pacote é [PENDENTE]). Depois, **em cada
backend** (na raiz do clone, com o `.venv`):

```powershell
$env:PYTHONUTF8 = "1"
$man = (Get-ChildItem $img -Recurse -Filter manifesto_imagens_redis.json | Select-Object -First 1).FullName
.\.venv\Scripts\python -B -m scripts.redis_imagens carregar --manifesto $man
.\.venv\Scripts\python -B -m scripts.redis_imagens conferir --manifesto $man
$LASTEXITCODE
```

Esperado: `redis: OK sha256:bb3025…95be`, `memtier: OK sha256:9478d0…e865` e
código `0`. O `redis_imagens.py` confere o SHA-256 do tar antes do
`docker load` e usa o contexto `desktop-linux` [HIPÓTESE: o mesmo nome no
Windows; ver CP1]. Trocar o backend (CP1, T2/T5) e repetir os dois comandos.

### 3.2 Alternativas, se o pacote não estiver acessível

- **Linux do mesmo notebook (dual boot):** se as imagens ainda existirem no
  Docker Desktop do Linux, `python3 -B -m scripts.redis_imagens salvar --pasta
  <pasta>` gera o tar e o manifesto com os mesmos IDs; copiar para o Windows e
  seguir 3.1 a partir do `carregar`.
- **Obter de novo:** `docker pull redis:8.2.11-bookworm` e
  `docker build -t docker-vmm-memtier:2.5.1 -f Dockerfile.memtier <contexto-com-o-deb>`
  (`REPRODUCAO.md`, seção 4). Os IDs tendem a ser **diferentes** dos do Linux:
  o piloto só roda com `--aceitar-imagem-diferente`, e os IDs ficam gravados
  em `sessao_piloto.json` (`imagens.ids`, `desvio_imagens`). Aceitável só em
  piloto, por decisão da autora.

## 4. Comandos dos pilotos (depois do CP3 aceito)

Notebook na tomada, tampa aberta, plano de energia fixo (W19), só o
PowerShell e o Docker Desktop abertos, sem usar o notebook durante as rodadas.
Tempo estimado por backend [HIPÓTESE]: 25 a 45 minutos (a criação e a
pré-carga são sequenciais e crescem com N).

### 4.1 Janela A — transcrição e piloto (W-WSL2)

```powershell
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\PILOTO_REDIS_W-WSL2_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
git rev-parse HEAD
docker version --format "{{.Server.Platform.Name}} | engine {{.Server.Version}}"
docker info --format "Kernel={{.KernelVersion}} NCPU={{.NCPU}} MemTotal={{.MemTotal}}"
wsl -l -v
.\.venv\Scripts\python -B -m scripts.windows.piloto_redis_win --backend W-WSL2 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "piloto_redis_W-WSL2.log")
docker ps -a --filter "label=dvmm.redis.tentativa" --format "{{.ID}} {{.Names}}"
docker network ls --filter "name=dvmm-redis" --format "{{.Name}}"
docker volume ls --filter "name=dvmm-redis" --format "{{.Name}}"
Stop-Transcript
```

### 4.2 Janela B — medição por dentro da VM (ao mesmo tempo)

Abrir **antes** de lançar o piloto e deixar rodando até ele terminar; parar
com Ctrl+C **nesta** janela (não na A). Um container mínimo, sem rede e sem o
rótulo das rodadas (a limpeza do piloto não o toca), lê a cada 5 s o
`/proc/meminfo` e o `/proc/loadavg` da VM:

```powershell
$cp = (Get-ChildItem (Join-Path $env:USERPROFILE "evidencias_windows") -Directory -Filter "PILOTO_REDIS_W-WSL2_*" | Sort-Object Name | Select-Object -Last 1).FullName
docker run --rm --name dvmm-observador-vm --network none --memory 32m --entrypoint sh redis:8.2.11-bookworm -c 'while true; do echo T $(date +%s.%N); grep -e MemTotal -e MemAvailable -e SwapTotal -e SwapFree /proc/meminfo; echo LOAD $(cat /proc/loadavg); sleep 5; done' |
  Tee-Object -FilePath (Join-Path $cp "vm_dentro_W-WSL2.txt")
```

Depois do Ctrl+C:

```powershell
docker ps -a --filter "name=dvmm-observador-vm" --format "{{.ID}} {{.Status}}"
```

O script do `sh` vai entre aspas **simples** para o PowerShell não interpretar
`$(...)`. Esperado no arquivo: blocos `T <epoch>`, `MemTotal`, `MemAvailable`,
`SwapTotal`, `SwapFree`, `LOAD …` a cada 5 s. Depois do Ctrl+C, a consulta
acima deve sair vazia (o `--rm` remove o observador). O observador é uma carga
pequena e constante nos dois backends [HIPÓTESE: desprezível; fica
registrado]. Ele **não** decide validade nem freio: os freios continuam sendo
os do kit.

### 4.3 W-DVMM

Trocar para o Docker VMM (CP1, T2), conferir `NCPU=4` e as imagens (seção 3)
e repetir 4.1 e 4.2 trocando **todas** as ocorrências de `W-WSL2` por
`W-DVMM` (nome da pasta, `--backend`, nomes dos arquivos). O `wsl -l -v`
continua no registro.

### 4.4 O que conferir depois de cada backend

```powershell
$p = Get-ChildItem (Join-Path $env:USERPROFILE "evidencias_windows\pilotos") -Directory -Filter "PILOTO_redis_*" | Sort-Object Name | Select-Object -Last 1
.\.venv\Scripts\python -B -c "import json,sys,pathlib; s=json.loads((pathlib.Path(sys.argv[1])/'sessao_piloto.json').read_text(encoding='utf-8')); print(json.dumps({'backend': s['backend_inicio']['backend_inferido'], 'versao': s['backend_inicio']['docker_desktop_versao'], 'mesmo_backend_e_versao': s['mesmo_backend_e_versao'], 'ids': s['imagens']['ids'], 'iguais_linux': s['imagens']['iguais_ao_linux'], 'rodadas': s['rodadas'], 'decisoes': [{'n': d['n'], 'codigo': d['codigo'], 'mensagens': d['mensagens']} for d in s['decisoes']], 'parada': s['parada']}, indent=1, ensure_ascii=False))" $p.FullName
Import-Csv (Join-Path $p.FullName "rodadas.csv") | Select-Object n, valida, status, get_s_redis_agregado, p99_ms_agregado, sobreposicao_ms, vm_memavailable_kib_pos_preparo, host_livre_min_pct_carga, duracao_rodada_s | Format-Table -AutoSize
```

Os níveis do Redis são **decisão da autora** (W7), a partir dos dois pilotos.
