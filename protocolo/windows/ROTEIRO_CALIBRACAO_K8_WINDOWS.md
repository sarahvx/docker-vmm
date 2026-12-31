# Roteiro — calibração K=8 e gate de baseline no Windows (W5, W6)

Calibração de **um backend por vez**: 8 baselines de 60 s, cada um depois de
um reboot limpo. Depois vêm a proposta, a checagem do baseline sujo (W6) e a
aprovação pela autora.

- **Regra e ferramenta:** DECISOES_WINDOWS.md, seção 13.3;
  `scripts/windows/calibracao_win.py`.
- **Nada disto é dado oficial.**
- **Saída:**
  - baselines em `%USERPROFILE%\evidencias_windows\calibracao\K8_<backend>\`,
    fora do repositório;
  - a proposta em `config/windows/propostas/`;
  - os limiares aprovados em `config/windows/limiares_<backend>.json`, só
    depois da aprovação.

## Tempo estimado por backend [HIPÓTESE]

| Etapa | Por baseline | × 8 |
|---|---|---|
| Reboot e login | ~3 min | ~24 min |
| Abrir o Docker Desktop, esperar o motor, completar 300 s desde o boot (W13) | ~5 min | ~40 min |
| Comando `baseline`: conferências (~0,5 min) + notebook limpo (1 min) + baseline (1 min) + coletor e consulta de espera (~0,5 min) | ~3 min | ~24 min |
| **Subtotal** | **~11 min** | **~1 h 30 min** |

Mais, por backend:

- baseline sujo do W6 (~5 min);
- `propor` e `retrospectiva` (~5 min);
- margem para uma tentativa recusada ou inválida (~11 min).

**Total por backend: ~1 h 50 min.** Os dois backends, com a troca no meio
(~10 min), dão **~3 h 50 min**. Pode ser feito em dias diferentes: o comando
retoma de onde parou. As únicas condições são a mesma identidade de código e
um boot por baseline.

## Antes de começar (uma vez por backend)

1. Atualizações do Windows instaladas e Manutenção Automática concluída,
   **fora da janela 00h–08h**, sem desligar nada (13.1). Anotar o horário de
   término.
2. Na tomada, tampa aberta, tela e suspensão em **Nunca** (W19).
3. Docker Desktop no backend da calibração, 4 CPUs, 4 GB de memória e 1 GB de
   swap (CP1, T2 ou T4), e **iniciar com o Windows** ligado, para abrir sozinho
   depois de cada reboot [HIPÓTESE: conferir que a opção existe nesta versão;
   senão, abrir à mão].
4. A distribuição **Ubuntu parada**, e nenhum container
   (`docker ps -aq` vazio).
5. Clone **limpo** no commit da calibração. **Não fazer `git pull` no meio do
   K=8:** a identidade de código tem de ser a mesma nos 8 baselines.

```powershell
git status --porcelain     # tem de sair vazio
git rev-parse HEAD
```

## Cada baseline (repetir até "8 de 8")

1. **Reiniciar o Windows:** Iniciar > Ligar/Desligar > Reiniciar.
2. Fazer login e **não abrir nenhum programa** além do PowerShell. Esperar o
   Docker Desktop mostrar o motor em execução.
3. No PowerShell, na raiz do clone:

```powershell
$env:PYTHONUTF8 = "1"; $env:WSL_UTF8 = "1"
$b = "W-WSL2"      # ou "W-DVMM"
wsl -l -v
.\.venv\Scripts\python -B -m scripts.windows.calibracao_win baseline --backend $b
```

4. **Não tocar no notebook** durante o comando: ~3 min, com 60 s de notebook
   limpo e 60 s de baseline.
5. Ler a saída:

| Saída | O que fazer |
|---|---|
| `OK: baseline k de 8 gravado` (código 0) | Próximo: reiniciar. |
| `FALHA: só N s desde o boot` | Esperar e rodar de novo, **sem** reiniciar. |
| `FALHA: este boot já tem um baseline` | Reiniciar. |
| `FALHA: notebook não está limpo` (mostra os 10 maiores processos) | Fechar o que apareceu, reiniciar e repetir. |
| `FALHA: identidade de código diferente` | O código mudou. Voltar ao commit da calibração ou recomeçar o K=8 numa pasta nova. |
| `INVÁLIDO: …` (código 3) | Não conta. Reiniciar e repetir. |

Conferir quantos faltam a qualquer momento:

```powershell
.\.venv\Scripts\python -B -m scripts.windows.calibracao_win estado --backend $b
```

## Baseline sujo (W6), uma vez por backend

Depois de um reboot, com o motor pronto, **abrir o navegador** com um vídeo
tocando (ou outra carga de uso comum), e então:

```powershell
.\.venv\Scripts\python -B -m scripts.windows.calibracao_win baseline --backend $b --sujo
```

Ele não conta no K=8 e não faz a checagem de notebook limpo. Fechar o
navegador e **reiniciar** antes do próximo baseline do K=8.

## Proposta e retrospectiva

```powershell
.\.venv\Scripts\python -B -m scripts.windows.calibracao_win propor --backend $b
$prop = Get-ChildItem config\windows\propostas\limiares_${b}_*.json | Sort-Object Name | Select-Object -Last 1
$sujo = Get-ChildItem "$env:USERPROFILE\evidencias_windows\calibracao\K8_$b\sujo\baseline_sujo_*.json" | Select-Object -Last 1
.\.venv\Scripts\python -B -m scripts.windows.calibracao_win retrospectiva --limiares $prop.FullName --baseline $sujo.FullName
```

Esperado:

- `propor` mostra a tabela dos 8 baselines, os limiares e
  `leave-one-out: 0 de 8 reprovados`, e sai com 0;
- `retrospectiva` mostra `W6: o gate REPROVOU o baseline sujo (esperado).` e
  sai com 0.

Se o LOO reprovar algum baseline, ou o gate não reprovar o sujo, **não
aprovar**: registrar e decidir com a autora.

## Aprovação (separada, só pela autora)

A autora revisa a tabela e a retrospectiva. Depois, com a proposta commitada
(a worktree tem de estar limpa):

```powershell
git add config/windows/propostas
git commit -m "windows: proposta de calibração K=8 $b"
.\.venv\Scripts\python -B -m scripts.windows.calibracao_win aprovar --proposta $prop.FullName --aprovador "Sarah"
git add config/windows/limiares_$b.json
git commit -m "windows: calibração K=8 $b aprovada"
```

O arquivo aprovado guarda:

- o JSON original da proposta e o SHA-256 dele;
- quem aprovou e quando;
- o commit.

Qualquer edição posterior faz o gate voltar a `nao_calibrado`.

## Troca de backend

Calibrar primeiro o W-WSL2 e depois o W-DVMM (CP1, T2), repetindo tudo com
`$b = "W-DVMM"`. A troca pode ser entre dois baselines de backends
diferentes, porque cada backend tem sua pasta e sua contagem.
