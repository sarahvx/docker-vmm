# Checkpoint CP2 — smoke test do kit de pilotos (1 rodada, N = 1)

Segundo checkpoint da Etapa B reordenada ([ETAPA_B_PILOTOS.md](ETAPA_B_PILOTOS.md)).
Roda **uma** rodada Sysbench com **N = 1** pelo kit de pilotos, no backend
atual (W-WSL2 depois do CP1), e confere que coletor, barreira, leitura dos
logs, freios, limpeza e parada segura funcionam no Windows. **Não é piloto de
capacidade nem dado oficial.**

- **Tempo estimado:** 15 a 20 minutos (duas execuções curtas de ~3 min cada).
- **Quem executa:** a autora, na tomada, tampa aberta (W19), só o PowerShell e
  o Docker Desktop abertos, sem usar o notebook durante as rodadas.
- **Pré-requisitos:** CP1 aceito; `.venv` com Python 3.14.10 e psutil 7.2.2;
  imagem `dockervmm-benchmark:1.0` carregada **no backend atual** (ver S1).
- **Saída:** `%USERPROFILE%\evidencias_windows\CP2_<data>_<hora>\` (transcrição) e
  as pastas `PILOTO_sysbench_W-WSL2_<data>_<hora>` criadas pelo kit dentro dela.

**Saída esperada** marcada [HIPÓTESE] é o que se espera ver, não um fato
conferido.

## S0. Pasta e testes no Windows

Na raiz do clone:

```powershell
$cp = Join-Path $env:USERPROFILE ("evidencias_windows\CP2_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $cp -Force | Out-Null
Start-Transcript -Path (Join-Path $cp "transcricao.txt")
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
git rev-parse HEAD
.\.venv\Scripts\python -B -W error::ResourceWarning -m unittest tests.test_windows_piloto -v
```

Esperado: o hash do commit da branch `windows` e `Ran 47 tests … OK` (19 até o
commit 1426bcb; 32 em 967905c e 28ff3c4; 42 com os códigos de saída; 45 com o
método de CPU aprovado e a checagem de notebook limpo; 47 com a invalidação
por CPU externa e por amostragem insuficiente). Esses
testes usam Docker simulado e um coletor real com leitor simulado; se algum
falhar no Windows, **parar** e copiar a saída.

## S1. Imagem no backend atual (W15)

```powershell
docker image inspect dockervmm-benchmark:1.0 --format "{{.Id}}"
```

- Esperado: `sha256:398307c0d1278fa1f03cc20413190a10cc5039f6d9a50f0ab0883b8255b285f5`
  (o ID das campanhas Linux).
- Se a imagem **não existir**: carregar o tar (W15). O tar do Sysbench ainda
  **não está registrado** ([DECISOES_WINDOWS.md](DECISOES_WINDOWS.md), seção 3):
  ```powershell
  docker load -i <caminho>\dockervmm-benchmark_1.0.tar
  docker image inspect dockervmm-benchmark:1.0 --format "{{.Id}}"
  ```
- Se o ID for **diferente** (por exemplo, imagem reconstruída com
  `docker build -t dockervmm-benchmark:1.0 docker/`), o kit recusa a rodada,
  a menos que se use `--aceitar-imagem-diferente`; isso fica registrado em
  `sessao_piloto.json` e é aceitável **só** em piloto, por decisão da autora.

Lembrete: o Docker VMM e o WSL 2 têm armazenamentos de imagens separados; a
imagem precisa ser carregada **nos dois** antes dos pilotos.

## S2. Uma rodada N = 1

```powershell
.\.venv\Scripts\python -B -m scripts.windows.piloto_sysbench_win --backend W-WSL2 --niveis 1 --destino $cp
$LASTEXITCODE
```

Esperado [HIPÓTESE], em ~2,5 a 3 minutos:

```
PILOTO DE CAPACIDADE: NÃO É DADO OFICIAL. …
Rodada piloto 1/1: N=1
  1 containers criados; esperando a barreira.
  Barreira liberada; carga de 72 s.
  N=1: ok_tecnico | eps agregado (diagnóstico) = <número>
Pasta do piloto: C:\Users\…\CP2_…\PILOTO_sysbench_W-WSL2_…
0
```

Se aparecer `FALHA: …` antes da rodada (backend, versão, NCPU, Ubuntu, imagem),
o código de saída é `2` e nada foi criado no Docker; anotar a mensagem.

## S3. Conferência da pasta

```powershell
$p = Get-ChildItem $cp -Directory -Filter "PILOTO_sysbench_*" | Sort-Object Name | Select-Object -Last 1
Get-ChildItem $p.FullName -Recurse -File | Select-Object FullName,Length | Format-Table -AutoSize
.\.venv\Scripts\python -B -c "import json,sys,pathlib; p=pathlib.Path(sys.argv[1]); s=json.loads((p/'sessao_piloto.json').read_text(encoding='utf-8')); r=json.loads(next(p.glob('piloto_pos01_N1/resultado_rodada.json')).read_text(encoding='utf-8')); print(json.dumps({'backend_inicio_ok': s['backend_inicio']['ok'], 'inferido': s['backend_inicio']['backend_inferido'], 'versao': s['backend_inicio']['docker_desktop_versao'], 'mesmo_backend_e_versao': s['mesmo_backend_e_versao'], 'imagem_igual_linux': s['imagem']['igual_ao_linux'], 'status': r['status'], 'valida': r['valida'], 'limpeza': r['limpeza_confirmada'], 'coletor': r['codigo_coletor'], 'suficiencia_carga': r['suficiencia_amostral_host']['estado'], 'mem_vm_pct': r['memoria_vm_antes_soltura']['pct_disponivel'], 'parada': s['parada']}, indent=1))" $p.FullName
Get-Content (Join-Path $p.FullName "piloto_pos01_N1\containers.csv")
docker ps -a --filter "label=dvmm.rodada" --format "{{.ID}} {{.Names}}"
docker volume ls --filter "name=dvmm_piloto" --format "{{.Name}}"
```

Esperado: `status` `ok_tecnico`, `valida` `true`, `limpeza` `true`,
`coletor` `0`, `suficiencia_carga` `true`, `parada` `null`,
`relatorios_janela` = `60` no `containers.csv`, e as duas últimas linhas
**vazias** (nada sobrou no Docker). A pasta contém `PILOTO_NAO_OFICIAL.txt`,
`sessao_piloto.json`, `backend_inicio_evidencias.json`,
`backend_fim_evidencias.json`, `settings-store_inicio.json`, `SHA256SUMS` e,
em `piloto_pos01_N1\`, `host.csv`, `eventos_host.csv`, `estado_coletor.json`,
`container_001.log`, `containers.csv`, `throughput_janela.csv`,
`resultado_rodada.json`.

## S4. Parada segura com um único Ctrl+C (W14)

```powershell
.\.venv\Scripts\python -B -m scripts.windows.piloto_sysbench_win --backend W-WSL2 --niveis 1,4 --destino $cp
```

Quando aparecer `Barreira liberada; carga de 72 s.`, esperar ~10 s e apertar
**Ctrl+C uma única vez** (não fechar a janela). Depois:

```powershell
$LASTEXITCODE
docker ps -a --filter "label=dvmm.rodada" --format "{{.ID}} {{.Names}}"
docker volume ls --filter "name=dvmm_piloto" --format "{{.Name}}"
```

Esperado [HIPÓTESE]: a mensagem `Parada segura: rodada limpa, nenhum N seguinte
será iniciado.`, código `130`, nenhuma rodada `N=4` iniciada, as duas
consultas vazias, e `sessao_piloto.json` com `parada.motivo` = `parada segura
(Ctrl+C/CTRL_BREAK)` e `resultado_rodada.json` com `status` `interrompida` e
`limpeza_confirmada` `true`.

## S5. Fechar

```powershell
Stop-Transcript
Get-ChildItem $cp -Recurse -File | Where-Object Name -ne "SHA256SUMS.txt" |
  Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $($_.Path.Substring($cp.Length+1))" } |
  Set-Content (Join-Path $cp "SHA256SUMS.txt") -Encoding ascii
```

## Critério de aceite

| # | Critério |
|---|---|
| 1 | `tests.test_windows_piloto` passa no Windows (S0). |
| 2 | A imagem existe no backend e o ID foi registrado (igual ao Linux, ou diferença aceita e registrada pela autora). |
| 3 | A rodada N = 1 termina com código 0, `status` `ok_tecnico`, `valida` `true`, janela 11..70 completa (60 relatórios). |
| 4 | Coletor: código 0 e suficiência da janela de carga `true` (amostras a ~1 s, sem prazo pulado). |
| 5 | Backend conferido no início e no fim, com a mesma versão (`mesmo_backend_e_versao` `true`). |
| 6 | Nada sobra no Docker depois da rodada (S3) e depois do Ctrl+C (S4). |
| 7 | Ctrl+C único: código 130, rodada `interrompida` com limpeza confirmada, sem N seguinte. |

Com 1 a 7 aceitos, o kit está pronto para os pilotos de capacidade
(1, 4, 16, 64 em cada backend). Se 3 ou 4 falharem, copiar a pasta inteira
para análise antes de qualquer piloto.
