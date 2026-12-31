# Checkpoint CP3 — smoke test do kit de pilotos Redis (N = 1 e Ctrl+C)

Terceiro checkpoint da Etapa B reordenada, depois do CP1
([CHECKPOINT_CP1_TROCA_BACKEND.md](CHECKPOINT_CP1_TROCA_BACKEND.md)) e do CP2
([CHECKPOINT_CP2_SMOKE.md](CHECKPOINT_CP2_SMOKE.md)). Roda **uma** rodada
Redis com **N = 1** par (2 containers) pelo kit de pilotos no backend atual
(W-WSL2) e depois interrompe uma segunda execução com **um** Ctrl+C. Confere
coletor, pré-carga RESP no Windows, cópia de arquivos, barreira, auditoria
(critérios 1–9), limpeza e parada segura. **Não é piloto de capacidade nem
dado oficial.** O kit está descrito em [PILOTOS_REDIS.md](PILOTOS_REDIS.md).

- **Tempo estimado:** 20 a 25 minutos (duas execuções de ~3 min, mais
  conferências).
- **Quem executa:** a autora, na tomada, tampa aberta (W19), só o PowerShell e
  o Docker Desktop abertos, sem usar o notebook durante as rodadas.
- **Pré-requisitos:** CP1 e CP2 aceitos; Docker Desktop **4.103.0**; `.venv`
  com Python 3.14.10 e psutil 7.2.2; as duas imagens Redis carregadas no
  W-WSL2 ([PILOTOS_REDIS.md](PILOTOS_REDIS.md), seção 3).
- **Saída:** `%USERPROFILE%\evidencias_windows\CP3_<data>_<hora>\` com a
  transcrição, os logs e as pastas `PILOTO_redis_W-WSL2_*` criadas pelo kit.

**Saída esperada** marcada [HIPÓTESE] é o que se espera ver, não um fato
conferido.

## Pré-requisito: correção do coletor (30/12/2026)

O CP3 só deve ser feito com o commit que traz a correção do coletor
(`scripts/windows/coletor_win.py`, contadores por CPU que voltam ou não
avançam). Antes dela, uma única CPU lógica com contador menor que na leitura
anterior marcava a amostra inteira como inválida; a suficiência amostral
reprova, e o kit Redis invalida a rodada por falha de instrumentação, sem
relação com o Redis. Conferir em R0 que `git rev-parse HEAD` é desse commit ou
posterior. Em cada rodada, `host.csv` passa a ter as colunas
`cpus_delta_negativo`, `cpus_sem_avanco` e `maior_regressao_cpu_s`, e a pasta
da rodada tem `cpu_processos.json` (CPU por processo, duas leituras).

## R0. Pasta, versão e testes no Windows

Na raiz do clone:

```powershell
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\CP3_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
git rev-parse HEAD
git config --get core.autocrlf
docker version --format "{{.Server.Platform.Name}} | engine {{.Server.Version}}"
docker context ls
.\.venv\Scripts\python -B -W error::ResourceWarning -m unittest tests.test_windows_piloto_redis tests.test_windows_processos tests.test_windows_energia tests.test_windows_latencia -v 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "testes.txt")
```

Esperado: o hash do commit da branch `windows`; `Docker Desktop 4.103.0 (…)`;
uma linha `desktop-linux` em `docker context ls` (nome confirmado no CP0);
`Ran 65 tests … OK` (42 até 28ff3c4; 53 em 26d6f38; 61 em ea08e4a). Antes de R2, conferir que tela e suspensão na tomada estão
em **Nunca** e o notebook na tomada: o kit recusa começar (código 2, `FALHA:`)
se não estiverem.
Se algum teste falhar no Windows, **parar** e copiar `testes.txt`.

## R1. Imagens no W-WSL2

```powershell
docker image inspect redis:8.2.11-bookworm --format "{{.Id}} {{.Os}}/{{.Architecture}}"
docker image inspect docker-vmm-memtier:2.5.1 --format "{{.Id}} {{.Os}}/{{.Architecture}}"
```

Esperado: `sha256:bb302517211721bf85ae3152b663c848a7cb36e79b02d69239ce20b5ddce95be linux/amd64`
e `sha256:9478d004829e33c682272b82c8380b6098447b842de7f05dfaf7cbc728ade865 linux/amd64`
(os IDs das campanhas Linux). Se faltar alguma, seguir
[PILOTOS_REDIS.md](PILOTOS_REDIS.md), seção 3. Se os IDs forem **diferentes**,
acrescentar `--aceitar-imagem-diferente` em R2 e R4 (fica registrado).

## R2. Uma rodada N = 1

```powershell
.\.venv\Scripts\python -B -m scripts.windows.piloto_redis_win --backend W-WSL2 --niveis 1 --destino $cp 2>&1 |
  Tee-Object -FilePath (Join-Path $cp "r2_n1.log")
$LASTEXITCODE
```

Esperado [HIPÓTESE], em ~2,5 a 3,5 minutos:

```
PILOTO DE CAPACIDADE REDIS: NÃO É DADO OFICIAL. …
Rodada piloto Redis 1/1: N=1 pares (2 containers)
  N=1: valida | GET/s agregado = <número>
  N=1: tentadas=1 válidas=1 falhas de infraestrutura=0 VM livre mín=<x>% …
Pasta do piloto: C:\Users\…\CP3_…\PILOTO_redis_W-WSL2_…
0
```

Se aparecer `FALHA: …` antes da rodada (backend, versão ≠ 4.103.0, contexto,
imagens), o código é `2` e nada foi criado no Docker; anotar a mensagem.

## R3. Conferência da rodada N = 1

```powershell
$p = Get-ChildItem $cp -Directory -Filter "PILOTO_redis_*" | Sort-Object Name | Select-Object -Last 1
$r = Join-Path $p.FullName "piloto_pos01_N1"
.\.venv\Scripts\python -B -c "import json,sys,pathlib; r=json.loads((pathlib.Path(sys.argv[1])/'resultado_rodada.json').read_text(encoding='utf-8')); h=r['host']; print(json.dumps({'status': r['status'], 'valida': r['valida'], 'categorias': r['categorias_falha'], 'erros_limpeza': r['erros_limpeza'], 'falhas_instrumentacao': r['falhas_instrumentacao'], 'sobreposicao_ms': (r.get('janela_vm') or {}).get('sobreposicao_ms'), 'variacao_offset_vm_ms': r.get('variacao_offset_vm_ms'), 'get_s': ((r.get('metricas') or {}).get('throughput') or {}).get('get_s_redis_agregado'), 'get_em_voo': ((r.get('metricas') or {}).get('throughput') or {}).get('get_em_voo_por_par'), 'suf_baseline': h['suficiencia_baseline'], 'suf_carga': (h['suficiencia_carga'] or {}).get('estado'), 'suf_recuperacao': h['suficiencia_recuperacao'], 'vm_pos_preparo': r.get('memoria_vm_pos_preparo'), 'memtotal_dif': r.get('memtotal_diferenca_docker_info'), 'leitura_aquecimento_ok': r.get('leitura_aquecimento_ok'), 'imagens': {k: v['id'] for k, v in (r.get('imagens') or {}).items()}}, indent=1, ensure_ascii=False))" $r
Get-Content (Join-Path $r "par-1\pre-carga.log")
Get-ChildItem (Join-Path $r "par-1") | Select-Object Name, Length | Format-Table -AutoSize
Get-Content (Join-Path $r "limpeza.json") -TotalCount 40
docker ps -a --filter "label=dvmm.redis.tentativa" --format "{{.ID}} {{.Names}}"
docker network ls --filter "name=dvmm-redis" --format "{{.Name}}"
docker volume ls --filter "name=dvmm-redis" --format "{{.Name}}"
```

Esperado:

- `status` `valida`, `valida` `true`, `categorias` `[]`, `erros_limpeza` `[]`,
  `falhas_instrumentacao` `[]`;
- `sobreposicao_ms` ≥ 59000 (com N = 1, a própria duração da medição,
  ~60000), `variacao_offset_vm_ms` ≤ 50;
- `get_s` > 0 e `get_em_voo` entre 0 e 16;
- `suf_baseline`, `suf_carga` e `suf_recuperacao` `true`;
- `vm_pos_preparo` com `memtotal_kib` e `memavailable_kib`, e `memtotal_dif`
  ≤ 0,01;
- `pre-carga.log` com `errors: 0, replies: 10000` (confirma que a pré-carga
  RESP em bytes funciona no Windows);
- em `par-1\`: `pronto.json`, `aquecimento.json`, `medicao.json`,
  `aquecimento-estado.json`, `medicao-estado.json`, os CSV de falhas, os
  `.hgrm`, `metricas.json`, `servidor.log`, `cliente.log` e os
  `*-estado-docker.json` (confirma o `docker cp` com caminho do Windows);
- as três consultas do Docker **vazias**.

## R4. Parada segura com um único Ctrl+C (W14)

Sem `Tee-Object` (o pipeline do PowerShell pode encerrar antes de a limpeza
terminar [HIPÓTESE]); a saída fica na transcrição e nos arquivos do kit:

```powershell
.\.venv\Scripts\python -B -m scripts.windows.piloto_redis_win --backend W-WSL2 --niveis 1,4 --destino $cp
```

Quando aparecer `Rodada piloto Redis 1/2: N=1 pares (2 containers)`, esperar
~60 s (a rodada estará no aquecimento ou na medição) e apertar **Ctrl+C uma
única vez**. Não fechar a janela. Depois:

```powershell
$LASTEXITCODE
$p = Get-ChildItem $cp -Directory -Filter "PILOTO_redis_*" | Sort-Object Name | Select-Object -Last 1
.\.venv\Scripts\python -B -c "import json,sys,pathlib; p=pathlib.Path(sys.argv[1]); s=json.loads((p/'sessao_piloto.json').read_text(encoding='utf-8')); r=json.loads((p/'piloto_pos01_N1'/'resultado_rodada.json').read_text(encoding='utf-8')); print(json.dumps({'parada': s['parada'], 'rodadas': len(s['rodadas']), 'status': r['status'], 'interrupcao': r.get('interrupcao'), 'erros_limpeza': r['erros_limpeza']}, indent=1, ensure_ascii=False))" $p.FullName
docker ps -a --filter "label=dvmm.redis.tentativa" --format "{{.ID}} {{.Names}}"
docker network ls --filter "name=dvmm-redis" --format "{{.Name}}"
docker volume ls --filter "name=dvmm-redis" --format "{{.Name}}"
```

Esperado [HIPÓTESE]: a mensagem `Parada segura: rodada limpa, nenhum N seguinte
será iniciado.`, código `130`, `parada.motivo` = `parada segura
(Ctrl+C/CTRL_BREAK)`, nenhuma rodada `N=4` (`rodadas` = 0: a rodada
interrompida só aparece em `piloto_pos01_N1\resultado_rodada.json`), `status` `interrompida`, `interrupcao` `SIGINT`,
`erros_limpeza` `[]`, e as três consultas do Docker vazias.

## R5. Fechar

```powershell
Stop-Transcript
Get-ChildItem $cp -Recurse -File | Where-Object Name -ne "SHA256SUMS.txt" |
  Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $($_.Path.Substring($cp.Length+1))" } |
  Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
```

## Critério de aceite

| # | Critério |
|---|---|
| 1 | `tests.test_windows_piloto_redis` passa no Windows (R0). |
| 2 | Versão do Docker Desktop 4.103.0, contexto existente, backend conferido no início e no fim (`mesmo_backend_e_versao` `true`). |
| 3 | As duas imagens existem no W-WSL2, com os IDs registrados (iguais ao Linux ou diferença aceita pela autora e registrada). |
| 4 | Rodada N = 1 **válida** pelos critérios 1–9 (R3), com código de saída 0. |
| 5 | Pré-carga com `errors: 0, replies: 10000` e todos os arquivos do cliente copiados para `par-1\`. |
| 6 | Coletor: suficiência `true` no baseline, na carga e na recuperação; código 0. |
| 7 | Nada sobra no Docker depois da rodada (R3) e depois do Ctrl+C (R4). |
| 8 | Ctrl+C único: código 130, rodada `interrompida` com `erros_limpeza` vazio, sem N seguinte. |

Com 1 a 8 aceitos, seguir para os pilotos ([PILOTOS_REDIS.md](PILOTOS_REDIS.md),
seção 4). Se 4 ou 5 falharem, copiar a pasta inteira para análise antes de
qualquer piloto; a causa provável está em `resultado_rodada.json`
(`erro_execucao` ou `erro_validacao`) e em `par-1\pre-carga.log`.
