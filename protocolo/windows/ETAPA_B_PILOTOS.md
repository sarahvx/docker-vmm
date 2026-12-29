# Etapa B reordenada — primeiro o kit mínimo de pilotos do Sysbench

Decisão da autora (29/12/2026): rodar **pilotos de capacidade** do Sysbench
em 30/12/2026, antes do resto da Etapa B. Esta nota substitui a **ordem** da
seção 7.1 e a numeração dos checkpoints da seção 7.3 de
[DESENHO_PORTABILIDADE_WINDOWS.md](DESENHO_PORTABILIDADE_WINDOWS.md); o
conteúdo técnico do desenho continua valendo.

## 1. O que é um piloto aqui

- **Não é dado oficial.** Não exige protocolo congelado, gate de baseline,
  calibração K=8, semente, reboot antes (W13) nem a janela noturna.
- Serve só para a decisão **W7** (níveis de N): uma rodada por N, em ordem
  crescente, **1, 4, 16, 64**, em cada backend.
- A escalada **para** no primeiro N que não terminar como `ok_tecnico`
  (freio de memória, falha de barreira/infraestrutura ou workload), como nos
  pilotos do Linux; nada é repetido automaticamente.
- A saída fica fora do repositório e de `resultados/`:
  `%USERPROFILE%\evidencias_windows\pilotos\PILOTO_sysbench_<backend>_<data>_<hora>\`,
  com `PILOTO_NAO_OFICIAL.txt`. O kit recusa `--destino` dentro de
  `resultados/` ou `dados/`.
- Condições de ambiente mantidas mesmo em piloto: W2 (4 vCPU, 4 GiB, 1 GiB de
  swap), W11 (backend e versão conferidos no início e no fim; `Ubuntu`
  parada), W12, W19 (tomada, plano de energia fixo, tampa aberta) e notebook
  sem uso durante as rodadas.

## 2. Kit mínimo (arquivos novos em `scripts/windows/`)

| Arquivo | Função |
|---|---|
| `requirements-windows.txt` | psutil 7.2.2 com hash da wheel `cp37-abi3-win_amd64` (W9). |
| `coletor_win.py` | Coletor do host em processo separado: psutil, 1 Hz em prazos do relógio monotônico, prazos pulados contados sem rajada, amostra final, `estado_coletor.json`. Pipe pai→filho lido por thread (sem `select`); filho em grupo de processos próprio no Windows. Colunas `pswp*` vazias (W4); resumo de janela com o uso do pagefile. |
| `backend_win.py` | Evidências do backend (`docker info`, `docker version`, `docker desktop version`, `docker context show`, `wsl -l -v`, processos, cópia do `settings-store.json`) e conferência: versão ≥ 4.101.0 (W1), `NCPU = 4` (W2), `Ubuntu` parada (W11), backend inferido = declarado. A regra de inferência é [HIPÓTESE] até o CP1. |
| `piloto_sysbench_win.py` | Sessão piloto: uma rodada por N, mesma barreira do Linux (guarda com `flock`, `docker kill` para soltar), janela 11..70, freios de memória, parada segura, `SHA256SUMS`. |

Reaproveitado **sem alteração** do Linux: `orchestrator.py`
(`script_do_container`, `extrair_resultados`, `limpar_rodada`,
`esperar_ate`, `executar_docker`, constantes da carga e da imagem,
`gerar_sha256sums`), `baseline.py` (`avaliar_suficiencia` e auxiliares de
janela) e `host_monitor.py` (`registrar_evento`, `diagnosticar_amostra`).

**Freios** (padrões; ajustáveis por argumento, sempre registrados):

| Momento | Regra | Efeito |
|---|---|---|
| Antes de cada N | RAM disponível do Windows ≥ 2048 MiB (mesmo piso do `calibrar_host.py`) | Escalada para; N não começa. |
| N containers na barreira, antes de soltar | `MemAvailable` da VM ≥ 10 % de `MemTotal` (lido pelo guarda em `/proc/meminfo`) | Rodada `freio_memoria`; a barreira **não** é solta; limpeza. |
| Durante a carga (a cada 2 s) | RAM disponível do Windows ≥ 1024 MiB | Containers mortos; rodada `freio_memoria`; limpeza. |

**Parada segura (W14):** um único Ctrl+C (ou CTRL_BREAK) interrompe a rodada,
limpa só os recursos dela, grava os resumos e não inicia o N seguinte (código
130). Ctrl+C repetidos durante a limpeza só mostram um aviso. Durante a
execução o kit pede ao Windows para não suspender
(`SetThreadExecutionState`), sem mudar o plano de energia.

**Testes:** `tests/test_windows_piloto.py` (dados e Docker simulados, coletor
real com leitor simulado), rodando no Linux e no Windows.

## 3. Ordem nova da Etapa B

| Ordem | Item | Quando |
|---|---|---|
| CP0 | Leitura do ambiente ([CHECKPOINT_CP0_AMBIENTE.md](CHECKPOINT_CP0_AMBIENTE.md)) | Antes ou no início de 30/12 |
| CP1 | Pré-requisitos, troca W-WSL2 → W-DVMM → W-WSL2, processo da VM, `KernelVersion` ([CHECKPOINT_CP1_TROCA_BACKEND.md](CHECKPOINT_CP1_TROCA_BACKEND.md)) | 30/12, ~30–40 min |
| CP2 | Smoke test do kit, 1 rodada N = 1, e Ctrl+C ([CHECKPOINT_CP2_SMOKE.md](CHECKPOINT_CP2_SMOKE.md)) | 30/12, ~15–20 min |
| Pilotos | Sysbench 1, 4, 16, 64 em W-WSL2; troca; o mesmo em W-DVMM | 30/12, ~20–30 min por backend [HIPÓTESE] |
| Depois | Kit de pilotos do Redis; pré-voo completo e gate; calibração K=8; lançador sem teclado; sessão oficial; análise — na ordem da seção 7.1 do desenho | A definir |

Duração por rodada [HIPÓTESE]: 20 s de baseline da rodada + 3 s + criação dos
containers + 72 s de carga + leitura dos logs + limpeza + 30 s de
recuperação ≈ 2,5 min em N = 1 e mais em N = 64 (criação de 64 containers).

### Comandos dos pilotos (depois de CP1 e CP2 aceitos)

```powershell
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
.\.venv\Scripts\python -B -m scripts.windows.piloto_sysbench_win --backend W-WSL2
# trocar para Docker VMM pela interface (CP1, T2), conferir NCPU=4 e a imagem (CP2, S1)
.\.venv\Scripts\python -B -m scripts.windows.piloto_sysbench_win --backend W-DVMM
```

Os níveis escolhidos a partir dos pilotos são **decisão da autora** (W7) e
entram no protocolo Windows antes do congelamento.

## 4. Bloqueios conhecidos para 30/12

- **Imagem do Sysbench (W15):** não há tar registrado; precisa existir nos
  **dois** backends (armazenamentos separados). Opções da autora: `docker save`
  da imagem no Linux (se o ID for o das campanhas) e `docker load` nos dois
  backends; ou reconstruir a partir de `docker/Dockerfile` e rodar os pilotos
  com `--aceitar-imagem-diferente` (registrado; resolve só o piloto).
- **Regra de inferência do backend:** [HIPÓTESE] até o CP1; se o CP1 mostrar
  valores diferentes, a regra é corrigida antes dos pilotos.
- **Nome do processo da VM do Docker VMM:** não documentado; sai do CP1.
