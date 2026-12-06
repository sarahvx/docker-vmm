# Roteiro manual da campanha Sysbench (Linux)

Versão de 06/12/2026, alinhada ao [PROTOCOLO_SYSBENCH.md](PROTOCOLO_SYSBENCH.md)
congelado (decisões D17–D23). Substitui, para a operação, o
[roteiro_operacional_pre_k8.md](roteiro_operacional_pre_k8.md), que fica como
histórico: ele usava `--repeticoes 30` (90 rodadas por sessão, errado) e
`exit` nos blocos, e nunca foi executado.

Regras de uso:

- Nenhum bloco usa `exit`. Quando algo falha, o bloco imprime `PARE` e o
  terminal continua aberto.
- O launcher é sempre chamado de dentro de `~/campanha_logs`, pela função
  `lancar_registrado` do bloco 2. O `.gitignore` também ignora
  `/lancamento_*.log`; as duas proteções valem juntas.
- [ESTIMATIVA] marca tempo previsto, não medido.

## 0. Decisões vigentes

| Decisão | Resumo operacional |
|---|---|
| D17 | `--repeticoes` = número de **blocos**. Sessão oficial: `--niveis 1 2 4 --repeticoes 15` (45 rodadas). |
| D18 | Reboot limpo antes de **cada** sessão oficial e de **cada** K=8, seguido de checklist e preflight oficial. |
| D19 | S = 20261206. Sessões 1–4 usam S+1…S+4. |
| D20 | Plano de análise congelado no protocolo. |
| D21 | Só critério técnico invalida rodada. Continuação: semente S+10+k. Blocos extras: até 3 por backend, semente S+20+k. Todas as rodadas válidas entram; todas as tentativas são relatadas. Inválidas acima de 10% numa condição: parar. |
| D22 | Frequência e temperatura não são amostradas (limitação declarada). |
| D23 | Parar sempre com **um único** Ctrl+C (primeiro plano) ou **um único** `kill -INT -- -<PID>` (launcher) e esperar a limpeza. Nunca mandar um segundo sinal. |

## 1. Sorteio (uma única vez) e commit — [ESTIMATIVA] 5 min

```bash
cd ~/docker-vmm
if [[ -e protocolo/sorteio_sessoes.json ]]; then
  printf 'PARE: protocolo/sorteio_sessoes.json já existe; não sortear de novo.\n'
elif [[ -n "$(git status --porcelain --untracked-files=normal)" ]]; then
  printf 'PARE: worktree suja antes do sorteio.\n'
  git status --short
else
  python3 -B scripts/sortear_sessoes.py --semente 20261206 \
    --saida protocolo/sorteio_sessoes.json \
  && python3 -c 'import sys; print(sys.version)' > protocolo/sorteio_sessoes.python.txt \
  && (cd protocolo && sha256sum -c sorteio_sessoes.json.sha256) \
  && git add protocolo/sorteio_sessoes.json protocolo/sorteio_sessoes.json.sha256 protocolo/sorteio_sessoes.python.txt \
  && git diff --cached --stat \
  && git commit -q -m "docs(protocolo): registrar sorteio das sessões (S=20261206)" \
  && git log --oneline -1 \
  && printf 'git status (deve ser 0): %s\n' "$(git status --porcelain --untracked-files=normal | wc -l)"
fi
```

OK se aparecer: o JSON com `"semente": 20261206` e `"sequencia": "ABBA"` ou
`"BAAB"`; `SHA-256: …`; `sorteio_sessoes.json: SUCESSO` (ou `OK`);
`3 files changed`; a linha do commit; e `git status (deve ser 0): 0`.
SE FALHAR: não rode de novo e não apague nada. Copie toda a saída e mande ao
revisor. Se o JSON foi criado e o commit falhou, o sorteio **está feito**: só
falta o commit.

## 1b. Selecionar o backend que abre (ANTES do reboot) — [ESTIMATIVA] 3 min

Logo depois do passo 1, ainda antes do primeiro reboot. Só lê o sorteio; não
usa Docker.

```bash
cd ~/docker-vmm
if (cd protocolo && sha256sum -c --quiet sorteio_sessoes.json.sha256) 2>/dev/null; then
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' protocolo/sorteio_sessoes.json)"
  case "$ORDEM" in
    ABBA) printf 'ORDEM=ABBA: a sessão 1 é L-DVMM.\nTROQUE o Docker Desktop para Docker VMM ANTES do reboot.\n' ;;
    BAAB) printf 'ORDEM=BAAB: a sessão 1 é L-QEMU.\nMANTENHA o QEMU no Docker Desktop. Não mude nada.\n' ;;
    *) printf 'PARE: sequência inesperada no sorteio: %s\n' "$ORDEM" ;;
  esac
else
  printf 'PARE: sorteio ausente ou SHA-256 divergente; faça o passo 1 primeiro.\n'
fi
```

OK se aparecer: `ORDEM=ABBA` com `TROQUE…` ou `ORDEM=BAAB` com `MANTENHA…`.
SE FALHAR: `PARE` → não troque nada no Docker Desktop e avise o revisor.

Como trocar (só se a mensagem disser `TROQUE`):

1. Abra o Settings do Docker Desktop, na opção de VMM / Virtual Machine, e
   selecione **Docker VMM** (para L-DVMM) ou **QEMU** (para L-QEMU). Aplique.
   **[PENDENTE]** O caminho exato do menu não foi conferido pelo Claude Code:
   na primeira vez, anote o nome real do menu e da opção e passe ao revisor,
   para registrar aqui.
2. Espere o Docker Desktop terminar de aplicar a mudança. Não rode comandos
   `docker` para conferir agora: a conferência é feita no checklist do passo 3,
   depois do reboot (processos `qemu`), e o orquestrador confere de novo e
   recusa a execução se o backend detectado não bater com o `--backend` (D15).
3. Siga para o passo 3 (reboot).

A mesma regra vale para **toda** troca de backend entre sessões (passo 13):
trocar no Docker Desktop **antes** do reboot daquela sessão.

## 2. Carregar variáveis (depois de CADA reboot e em todo terminal novo)

```bash
cd ~/docker-vmm
REPO="$HOME/docker-vmm"
LOGS="$HOME/campanha_logs"
mkdir -p "$LOGS/prints"
if [[ -f protocolo/sorteio_sessoes.json ]] \
   && (cd protocolo && sha256sum -c --quiet sorteio_sessoes.json.sha256); then
  S="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["semente"])' protocolo/sorteio_sessoes.json)"
  ORDEM="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sequencia"])' protocolo/sorteio_sessoes.json)"
  SHA_SORTEIO="$(sha256sum protocolo/sorteio_sessoes.json | cut -d' ' -f1)"
  backend_sessao() { case "${ORDEM:$(($1 - 1)):1}" in A) echo L-DVMM ;; B) echo L-QEMU ;; *) echo INVALIDO ;; esac; }
  printf 'S=%s ORDEM=%s SHA=%s\n' "$S" "$ORDEM" "$SHA_SORTEIO"
  printf 'Sessão 1=%s 2=%s 3=%s 4=%s\n' "$(backend_sessao 1)" "$(backend_sessao 2)" "$(backend_sessao 3)" "$(backend_sessao 4)"
else
  printf 'PARE: sorteio ausente ou SHA-256 divergente.\n'
fi
lancar_registrado() {
  # Uso: lancar_registrado ROTULO argumentos-do-launcher...
  local rotulo="$1"; shift
  local saida
  if ! saida="$(cd "$LOGS" && "$REPO/scripts/lancar_sessao.sh" "$@")"; then
    printf 'PARE: o launcher recusou o comando (mensagem acima).\n'
    return 1
  fi
  printf '%s\n' "$saida" | tee "$LOGS/${rotulo}_$(date +%Y%m%d_%H%M%S)_lancamento.txt"
  PID_ATUAL="$(printf '%s\n' "$saida" | sed -n 's/^PID: //p')"
  LOG_ATUAL="$(printf '%s\n' "$saida" | sed -n 's/^Acompanhar: tail -f //p')"
  printf '\nAnote o PID %s. Parar: UM único kill -INT -- -%s e esperar (D23).\n' "$PID_ATUAL" "$PID_ATUAL"
}
resumo_validas() {
  # Uso: resumo_validas [BACKEND]   (sem argumento: todos os backends)
  # Lê dados/oficial/testes_basicos sem alterar nada. Válida = valida:true no
  # orquestrador E verificador independente OK.
  python3 -B - "$REPO" "${1:-}" "${2:-$REPO/dados/oficial/testes_basicos}" <<'PY'
import json, sys
from collections import Counter
from pathlib import Path
repo, filtro, base = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
sys.path.insert(0, str(repo))
from scripts.verificar_agregado_independente import FalhaVerificacao, RE_RODADA, verificar_rodada
total, validas, por_sessao = Counter(), Counter(), Counter()
sessoes = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
for sessao in sessoes:
    try:
        conf = json.loads((sessao / "configuracao_usada.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    backend = conf.get("backend_declarado")
    if filtro and backend != filtro:
        continue
    sid = (conf.get("sessao") or {}).get("sessao_id")
    for rodada in sorted(p for p in sessao.iterdir() if p.is_dir() and RE_RODADA.fullmatch(p.name)):
        chave = (backend, int(RE_RODADA.fullmatch(rodada.name)["n"]))
        total[chave] += 1
        try:
            res = json.loads((rodada / "resultado_rodada.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            res = {}
        motivo = None
        if res.get("valida") is not True:
            motivo = f"orquestrador: status={res.get('status')} valida={res.get('valida')}"
        else:
            try:
                verificar_rodada(rodada)
            except FalhaVerificacao as erro:
                motivo = f"verificador: {erro}"
        if motivo:
            print(f"INVÁLIDA {sid} {rodada.name}: {motivo}")
        else:
            validas[chave] += 1
            por_sessao[sid] += 1
for sid, qtd in sorted(por_sessao.items(), key=lambda item: str(item[0])):
    print(f"sessão {sid}: {qtd} válidas")
print("backend | N | rodadas | válidas | inválidas | inválidas %")
for chave in sorted(total, key=str):
    invalidas = total[chave] - validas[chave]
    pct = 100 * invalidas / total[chave]
    alerta = "  <-- ACIMA DE 10%: PARE (D21e)" if pct > 10 else ""
    print(f"{chave[0]} | {chave[1]} | {total[chave]} | {validas[chave]} | {invalidas} | {pct:.1f}{alerta}")
PY
}
blocos_restantes() {
  # Uso: blocos_restantes PASTA_DA_SESSAO_INTERROMPIDA  (imprime o número no fim)
  python3 -B - "$1" <<'PY'
import json, re, sys
from pathlib import Path
pasta = Path(sys.argv[1])
padrao = re.compile(r"^bloco(?P<b>\d+)_pos\d+_N\d+$")
blocos = {}
for p in (pasta.iterdir() if pasta.is_dir() else []):
    m = padrao.fullmatch(p.name)
    if p.is_dir() and m:
        try:
            valida = json.loads((p / "resultado_rodada.json").read_text(encoding="utf-8")).get("valida") is True
        except (OSError, ValueError):
            valida = False
        blocos.setdefault(int(m["b"]), []).append(valida)
ultimo = max(blocos, default=0)
ultimo_ok = ultimo > 0 and len(blocos[ultimo]) == 3 and all(blocos[ultimo])
concluidos = ultimo if ultimo_ok else max(ultimo - 1, 0)
print(f"último bloco iniciado: {ultimo}; rodadas nele: {len(blocos.get(ultimo, []))}; "
      f"todas válidas: {ultimo_ok}; blocos concluídos: {concluidos}", file=sys.stderr)
print(15 - concluidos)
PY
}
```

OK se aparecer: `S=20261206 ORDEM=ABBA` (ou `BAAB`) e os backends das 4
sessões.
SE FALHAR: `PARE: sorteio ausente…` antes do passo 1 é esperado; depois dele,
pare e avise o revisor.

Na mesma janela, defina o backend que está selecionado agora:

```bash
read -r -p "Backend selecionado no Docker Desktop (L-DVMM/L-QEMU): " BACKEND
case "$BACKEND" in
  L-DVMM|L-QEMU) printf 'BACKEND=%s\n' "$BACKEND" ;;
  *) printf 'PARE: backend inválido; rode este bloco de novo.\n'; BACKEND="" ;;
esac
```

## 3. Reboot limpo e checklist (D18) — [ESTIMATIVA] 10 min

Faça isto antes de **cada** K=8 e de **cada** sessão oficial (inclusive
continuação e extras).

1. Se for trocar de backend, troque no Docker Desktop **antes** do reboot
   (como no passo 1b).
2. Feche VS Code, Claude Code, Copilot, Codex, navegador, Discord e Claude
   Desktop. Reboot.
3. Depois do login, abra **um** terminal, espere o Docker Desktop **terminar**
   de subir e rode o bloco 2 (variáveis e `BACKEND`). Se o checklist rodar cedo
   demais, o processo `qemu` do L-QEMU pode ainda não existir: espere e repita.
4. Checklist:

```bash
printf 'AC online: '; cat /sys/class/power_supply/A*/online 2>/dev/null || printf 'indisponível\n'
printf 'Perfil: '; powerprofilesctl get
printf 'Suspensão automática na tomada: '; gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type
printf 'vboxdrv: '; systemctl is-active vboxdrv.service
lsmod | grep -E '^vbox' || printf 'nenhum módulo vbox carregado\n'
printf 'Claude Desktop instalado: '; dpkg -l | grep -i claude-desktop | grep '^ii' || printf 'não\n'
printf -- '--- processos qemu:\n'; pgrep -a qemu || printf 'nenhum\n'
printf -- '--- editores/agentes/VirtualBox:\n'; pgrep -a -f 'code|claude|codex|copilot|VBox' || printf 'nenhum\n'
printf 'git status (deve ser 0): '; git -C "$REPO" status --porcelain --untracked-files=normal | wc -l
printf -- '--- backend esperado: %s\n' "${BACKEND:-VAZIO}"
qemus="$(pgrep -a qemu || true)"
n_qemu="$(printf '%s' "$qemus" | grep -c . || true)"
case "$BACKEND" in
  L-DVMM) if [[ "$n_qemu" -eq 0 ]]; then printf 'BACKEND OK: nenhum qemu (L-DVMM)\n'; else printf 'PARE: há %s processo(s) qemu, mas o BACKEND é L-DVMM\n' "$n_qemu"; fi ;;
  L-QEMU) if [[ "$n_qemu" -eq 1 && "$qemus" == *qemu-system*docker-desktop* ]]; then printf 'BACKEND OK: um qemu do Docker Desktop (L-QEMU)\n'; else printf 'PARE: esperado exatamente 1 qemu do Docker Desktop; há %s\n' "$n_qemu"; fi ;;
  *) printf 'PARE: BACKEND vazio; rode o bloco 2 de novo\n' ;;
esac
```

OK se aparecer:
- `1`, `balanced`, `'nothing'`, `inactive` (ou `unknown`) e
  `nenhum módulo vbox carregado`;
- `Claude Desktop instalado: não` (**obrigatório**; uma linha `rc` no
  `dpkg -l`, só com configuração restante, não conta como instalado);
- em L-DVMM, `nenhum` processo qemu; em L-QEMU, **uma** linha
  `/usr/bin/qemu-system-x86_64 … -m 4084 -smp 4 -kernel /opt/docker-desktop/…`
  e nenhuma outra;
- nenhum editor/agente; `git status (deve ser 0): 0`;
- `BACKEND OK: …` coerente com o backend selecionado. Além disso, o
  orquestrador confere o backend de novo e recusa a execução se ele não bater
  com o `--backend` (D15).

SE FALHAR: `vboxdrv` ativo → rode você mesma `sudo systemctl stop vboxdrv.service`
e repita. Suspensão → Configurações → Energia, desligar a suspensão automática
na tomada. Claude Desktop instalado → desinstale, faça um reboot e repita. Um
segundo processo qemu ou qualquer outro item → pare. `PARE` na conferência do
backend → confira no Docker Desktop qual backend está selecionado; se estava
errado, troque, faça um novo reboot e repita o passo 3 inteiro. Se o Docker
Desktop ainda estava subindo, espere e rode o checklist de novo.

5. Confira à mão: carregador ligado, tampa **aberta**, Resource Saver
   **inativo**. Tire o print e salve em `~/campanha_logs/prints/` com backend e
   horário no nome.
6. Rode o preflight (passo 5).

## 4. Captura do ambiente — [ESTIMATIVA] 2 min

Na primeira preparação de cada backend e a cada troca. Só leitura do Docker.
Fica fora do repositório.

```bash
ARQUIVO_AMBIENTE="$LOGS/ambiente_${BACKEND}_$(date +%Y%m%d_%H%M%S).txt"
{
  printf 'capturado_em=%s backend_declarado=%s\n' "$(date --iso-8601=seconds)" "$BACKEND"
  printf '\n== Python ==\n'; python3 --version
  printf '\n== git ==\n'; git -C "$REPO" rev-parse HEAD
  printf '\n== Docker version ==\n'; docker version
  printf '\n== Docker info ==\n'
  docker info | grep -E '^( Server Version| Operating System| Kernel Version| OSType| Architecture| CPUs| Total Memory):'
  printf '\n== Kernel do host ==\n'; uname -a
  printf '\n== Módulos KVM/VirtualBox ==\n'; lsmod | grep -E 'kvm|vbox' || printf 'nenhum\n'
  printf '\n== Perfil de energia ==\n'; powerprofilesctl get
  printf '\n== Governors ==\n'; cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null | sort | uniq -c
  printf '\n== intel_pstate no_turbo ==\n'; cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null || printf 'indisponível\n'
  printf '\n== Imagem ==\n'
  docker image inspect --format 'Id={{.Id}} Entrypoint={{json .Config.Entrypoint}} Cmd={{json .Config.Cmd}}' dockervmm-benchmark:1.0
} >"$ARQUIVO_AMBIENTE" 2>&1
grep -E 'Server Version|Operating System|CPUs|Entrypoint' "$ARQUIVO_AMBIENTE"
printf 'Registro: %s\n' "$ARQUIVO_AMBIENTE"
```

OK se aparecer: `Operating System: Docker Desktop`, `CPUs: 4` e a linha da
imagem.
SE FALHAR: preserve o arquivo e pare.

Versão do Sysbench (só se a linha `Entrypoint` indicar `sysbench`):

```bash
docker run --rm dockervmm-benchmark:1.0 --version >>"$ARQUIVO_AMBIENTE" 2>&1
tail -n 2 "$ARQUIVO_AMBIENTE"
```

OK se aparecer: `sysbench 1.0.x`. SE FALHAR: registre que a versão não foi
obtida; não presuma 1.0.20.

## 5. Preflight oficial — [ESTIMATIVA] 1 min

```bash
cd "$REPO"
mkdir -p dados/preflight
python3 -B scripts/preflight_ambiente.py --modo oficial --resource-saver inativo \
  --saida "dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
```

OK se aparecer: `Resultado: PASS`.
SE FALHAR: `FAIL` = pare, corrija o item apontado e rode de novo. O JSON do
FAIL fica em `dados/`.

## 6. K=8, proposta, tabela e aprovação — [ESTIMATIVA] 10–12 min + 10 min de revisão

Só na **primeira** preparação de cada backend, logo depois do reboot,
checklist e preflight (D18).

```bash
if [[ -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  lancar_registrado "k8_${BACKEND}" --backend "$BACKEND" --categoria piloto \
    --resource-saver inativo --somente-baseline 8
else
  printf 'PARE: worktree suja.\n'
fi
```

Espere sem mexer (Ctrl+C aqui só interrompe a espera, não o K=8):

```bash
while ps -p "$PID_ATUAL" >/dev/null 2>&1; do sleep 60; done; date '+terminou %H:%M:%S'
tail -n 5 "$LOG_ATUAL"
PASTA_K8="$(sed -n 's/^Baselines coletados em: //p' "$LOG_ATUAL")"
printf 'PASTA_K8=%s\n' "$PASTA_K8"
```

OK se aparecer: `Baselines coletados em: …/dados/piloto/calibracao/…` e
`PASTA_K8` preenchida.
SE FALHAR: não repita o K=8; preserve a pasta e o log e avise o revisor.

Proposta (só escreve em `config/propostas/`):

```bash
cd "$REPO"
python3 -B scripts/calibrar_baseline.py --backend "$BACKEND" --diretorio "$PASTA_K8"
read -r -p "Cole o caminho do JSON da proposta impressa: " PROPOSTA
```

Tabela para a revisão humana:

```bash
python3 - "$PROPOSTA" <<'PY'
import json, sys
from pathlib import Path
p = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
m, lim = p["metricas_por_baseline"], p["limiares_propostos"]
campos = (
    ("CPU total média (%)", "cpu_total_media_pct", "cpu_total_media_pct_max", "sup"),
    ("Desvio CPU total (%)", "cpu_total_desvio_pct", "cpu_total_desvio_pct_max", "sup"),
    ("CPU lógica mais ocupada (%)", "cpu_logica_max_media_pct", "cpu_logica_mais_ocupada_media_pct_max", "sup"),
    ("RAM disponível mínima (KiB)", "ram_disponivel_min_kib", "ram_disponivel_min_kib", "inf"),
    ("pswpin total (páginas)", "pswpin_total", "pswpin_max_paginas", "sup"),
    ("pswpout total (páginas)", "pswpout_total", "pswpout_max_paginas", "sup"),
)
print(f"K={len(m)}")
print("Métrica | mínimo | média | máximo | limite | folga")
for nome, chave, campo, sentido in campos:
    v = [item[chave] for item in m]
    folga = lim[campo] - max(v) if sentido == "sup" else min(v) - lim[campo]
    print(f"{nome} | {min(v):.3f} | {sum(v)/len(v):.3f} | {max(v):.3f} | {lim[campo]:.3f} | {folga:.3f}")
print(f"LOO: {p['leave_one_out']['reprovadas']}/{p['leave_one_out']['total']} reprovadas")
PY
```

OK se aparecer: `K=8`, seis linhas sem valor ausente e `LOO: 0/8 reprovadas`.
SE FALHAR: não aprove; cole a tabela para o revisor.

Aprovação (decisão humana; exige worktree limpa):

```bash
read -r -p "Nome do aprovador responsável: " APROVADOR
python3 -B scripts/aprovar_calibracao.py "$PROPOSTA" --backend "$BACKEND" --aprovador "$APROVADOR"
git -C "$REPO" status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `Calibração aprovada e salva em: …config/limiares_<BACKEND>.json`
e `0`.
SE FALHAR: se já existir calibração ativa, pare; não use `--substituir`.

## 7. Pilotos de parada (D13, D23) — [ESTIMATIVA] 10 min

### 7a. Ctrl+C real em primeiro plano

Conte os recursos antes:

```bash
printf 'containers dvmm antes: '; docker ps -aq --filter label=dvmm.rodada | wc -l
printf 'volumes dvmm antes: '; docker volume ls -q --filter label=dvmm.rodada | wc -l
```

```bash
cd "$REPO"
python3 -B scripts/orchestrator.py --backend "$BACKEND" --categoria piloto \
  --resource-saver inativo --niveis 1 --repeticoes 1
printf 'código de saída: %s\n' "$?"
```

Espere a rodada começar ([ESTIMATIVA] uns 90 s: 60 s de baseline de sessão,
20 s de baseline da rodada e a criação dos containers) e aperte **Ctrl+C uma
única vez**. Não aperte de novo enquanto a limpeza roda (D23).

OK se aparecer: `INTERROMPIDO: Ctrl+C` e `código de saída: 130`.
SE FALHAR: espere o prompt voltar, anote o que apareceu e avise o revisor.

### 7b. Piloto curto pelo launcher, parado pelo grupo

```bash
lancar_registrado "piloto_parada_${BACKEND}" --backend "$BACKEND" --categoria piloto \
  --resource-saver inativo --niveis 1 --repeticoes 1
```

Espere uns 90 s, confira que a rodada começou (`tail -n 5 "$LOG_ATUAL"`) e
mande **um único** sinal ao grupo:

```bash
ps -o pid,pgid,etime,args -p "$PID_ATUAL"
kill -INT -- "-$PID_ATUAL"
```

Espere uns 30 s e confira:

```bash
pgrep -a -f 'scripts/orchestrator.py' || printf 'nenhum orchestrator\n'
systemd-inhibit --list --no-pager | grep 'dvmm' || printf 'nenhum inhibitor dvmm\n'
tail -n 3 "$LOG_ATUAL"
printf 'containers dvmm depois: '; docker ps -aq --filter label=dvmm.rodada | wc -l
printf 'volumes dvmm depois: '; docker volume ls -q --filter label=dvmm.rodada | wc -l
```

OK se aparecer: `nenhum orchestrator`, `nenhum inhibitor dvmm`,
`INTERROMPIDO: Ctrl+C` e `python3 failed with exit status 130` no log, e as
contagens iguais às de **antes** do 7a. A rodada usa `--network none`, então
não há rede da sessão.
SE FALHAR: se o orchestrator ainda aparece, **espere** (a limpeza pode levar
algum tempo) e confira de novo; não mande outro sinal. Não remova nada à mão;
anote `docker ps -a --filter label=dvmm.rodada` e avise o revisor.

## 8. Só para L-QEMU: piloto funcional N=1,2,4 ×2 (D10) — [ESTIMATIVA] 16 min

```bash
if [[ "$BACKEND" == "L-QEMU" ]]; then
  lancar_registrado "piloto_qemu" --backend L-QEMU --categoria piloto \
    --resource-saver inativo --niveis 1 2 4 --repeticoes 2
else
  printf 'Não se aplica a %s.\n' "$BACKEND"
fi
```

```bash
while ps -p "$PID_ATUAL" >/dev/null 2>&1; do sleep 60; done; date '+terminou %H:%M:%S'
tail -n 5 "$LOG_ATUAL"
```

OK se aparecer: `Teste funcional encerrado` sem `ATENCAO: … FALHA`.
SE FALHAR: preserve e avise o revisor antes da sessão L-QEMU.

## 9. Manifesto de imagens — [ESTIMATIVA] 1 min

```bash
cd "$REPO"
mkdir -p dados/manifestos
python3 -B scripts/manifesto_imagens.py --saida "dados/manifestos/manifesto_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
```

OK se aparecer: `Manifesto: …` e `SHA-256: …`, sem `ERRO`. SE FALHAR: pare.

Depois do manifesto, **reboot** (D18) antes da sessão: passo 3 completo e
preflight.

## 10. Worktree limpa

```bash
git -C "$REPO" status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `0`. SE FALHAR: não lance; mostre `git status --short`.

## 11. Lançar a sessão K — [ESTIMATIVA] 1h45 a 1h50

Troque só o número na primeira linha (1, 2, 3 ou 4):

```bash
K=1
BACKEND_K="$(backend_sessao "$K")"
printf 'Sessão %s: backend %s, semente %s, ordem %s\n' "$K" "$BACKEND_K" "$((S + K))" "$ORDEM"
read -r -p "Reboot+checklist+preflight PASS feitos, $BACKEND_K ativo, Resource Saver inativo e print salvo? [s/N] " CONFIRMA
if [[ "$CONFIRMA" == s && "$BACKEND_K" == "$BACKEND" \
      && -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  lancar_registrado "sessao-$K" --backend "$BACKEND_K" --categoria oficial \
    --resource-saver inativo --sessao-id "sessao-$K" --sequencia "$ORDEM" \
    --posicao-sessao "$K" \
    --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
    --niveis 1 2 4 --repeticoes 15 --semente "$((S + K))"
else
  printf 'PARE: confirmação negada, backend %s ≠ %s ou worktree suja.\n' "$BACKEND_K" "$BACKEND"
fi
```

OK se aparecer: `PID: …`, `Acompanhar: tail -f …`,
`Parar com segurança: kill -INT -- -<PID>`. Anote o PID num papel.
SE FALHAR: `PARE` = nada foi lançado; corrija e rode de novo.

### Como acompanhar sem sobrecarga

- Acompanhe pelo celular (relógio). A cada 15–20 min, no máximo
  `tail -n 5 "$LOG_ATUAL"`. Sem `tail -f`, `htop` ou navegador.
- Nos primeiros 2 min, um único `tail -n 5` para ver que o baseline de sessão
  passou do gate. Se aparecer `Sessão oficial bloqueada…`, a sessão parou
  sozinha, sem criar containers: vá para "O que fazer se falhar".
- Ctrl+C neste terminal **não** atinge a sessão (ela roda em outra sessão de
  processos). Para parar de propósito: um único `kill -INT -- -<PID>`.
- Fim: `ps -p "$PID_ATUAL"` não lista mais o processo e o log termina com
  `Teste funcional encerrado. Arquivos em: …`.

## 12. Verificação pós-sessão — [ESTIMATIVA] 5 min

Se o terminal foi reaberto, rode antes o bloco 2 e recupere o log com
`LOG_ATUAL="$(sed -n 's/^Acompanhar: tail -f //p' "$(ls -t "$LOGS"/*_lancamento.txt | head -n 1)")"`.

```bash
cd "$REPO"
PASTA_SESSAO="$(sed -n 's/^Teste funcional encerrado\. Arquivos em: //p' "$LOG_ATUAL")"
printf 'Pasta: %s\n' "$PASTA_SESSAO"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print("resultado:", d.get("status"), d.get("codigo"))' "$PASTA_SESSAO/resultado_sessao.json"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))["sessao"]; print("sessao:", d)' "$PASTA_SESSAO/configuracao_usada.json"
printf 'rodadas: '; find "$PASTA_SESSAO" -maxdepth 1 -type d -name 'bloco*_pos*_N*' | wc -l
(cd "$PASTA_SESSAO" && sha256sum -c --quiet SHA256SUMS) && printf 'SHA256SUMS OK\n'
resumo_validas "$BACKEND"
printf 'containers dvmm: '; docker ps -aq --filter label=dvmm.rodada | wc -l
printf 'git status: '; git status --porcelain --untracked-files=normal | wc -l
```

OK se aparecer: `resultado: concluida 0`, `sessao_id` e posição certos,
`rodadas: 45` (ou o número de blocos × 3 numa continuação/extra),
`SHA256SUMS OK`, nenhuma linha `INVÁLIDA`, nenhum `ACIMA DE 10%`, a mesma
contagem de containers de antes e `git status: 0`.
SE FALHAR:
- Linhas `INVÁLIDA` sem alerta de 10%: anote e siga (D21a, D21f). A falta é
  coberta pelos blocos extras (passo 15).
- `ACIMA DE 10%`: pare e avise o revisor (D21e).
- Sessão interrompida, sem `resultado: concluida`: passo 14.
- SHA256SUMS com falha ou divergência do verificador numa rodada com
  `valida: true`: pare e avise o revisor.

## 13. Troca de backend

1. Selecione o outro backend no Docker Desktop e aplique, **antes** do reboot
   (mesmo caminho do passo 1b: Settings, opção de VMM / Virtual Machine).
2. Passo 3 completo (reboot, bloco 2 com o novo `BACKEND`, checklist, print),
   depois os passos 4 e 5.
3. Primeira vez deste backend (D16): passos 6, 7, 8 (se L-QEMU) e 9, e depois
   outro reboot, checklist e preflight (D18).
4. Backend já calibrado (sessão 4): direto para os passos 10 e 11.

Entre duas sessões do mesmo backend (2→3): passo 3, passo 5, 10 e 11.

## 14. Sessão de continuação (D21b)

Quando uma sessão termina sem `resultado: concluida` (saúde do Docker, falha
de infraestrutura, interrupção). Logo depois, no **mesmo backend**.

1. Preserve a pasta e o log da sessão interrompida e anote o horário.
2. Passo 3 (reboot, checklist) e passo 5 (preflight). Depois o bloco 2 e:

```bash
read -r -p "Número K da sessão interrompida (1-4): " K
read -r -p "Cole o caminho da pasta da sessão interrompida: " PASTA_INTERROMPIDA
R="$(blocos_restantes "$PASTA_INTERROMPIDA")"
KC=$(( $(ls "$LOGS"/continuacao-*_lancamento.txt 2>/dev/null | wc -l) + 1 ))
printf 'Continuação %s da sessão %s: backend %s, %s blocos, semente %s\n' "$KC" "$K" "$(backend_sessao "$K")" "$R" "$((S + 10 + KC))"
```

Regra dos blocos restantes: o último bloco iniciado só conta como concluído se
as 3 rodadas dele tiverem `valida: true`; restantes = 15 − blocos concluídos.
Todas as rodadas válidas da sessão interrompida continuam na análise (D21d).

```bash
read -r -p "Lançar a continuação $KC com $R blocos? [s/N] " CONFIRMA
if [[ "$CONFIRMA" == s && "$(backend_sessao "$K")" == "$BACKEND" && "$R" -ge 1 && "$R" -le 15 \
      && -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  lancar_registrado "continuacao-$KC" --backend "$BACKEND" --categoria oficial \
    --resource-saver inativo --sessao-id "sessao-$K-continuacao-$KC" --sequencia "$ORDEM" \
    --posicao-sessao "$K" \
    --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO; continuação D21b" \
    --niveis 1 2 4 --repeticoes "$R" --semente "$((S + 10 + KC))"
else
  printf 'PARE: confirmação negada, backend errado, R fora de 1-15 ou worktree suja.\n'
fi
```

OK se aparecer: `PID: …` e a linha de parada. SE FALHAR: `PARE` = nada foi
lançado. Se a continuação também falhar, **não** lance outra: avise o revisor.

## 15. Blocos extras (D21c)

Só depois da última sessão de um backend (ABBA: L-QEMU depois da sessão 3 e
L-DVMM depois da sessão 4; BAAB: L-DVMM depois da 3 e L-QEMU depois da 4).

```bash
resumo_validas "$BACKEND"
```

Se alguma linha de `$BACKEND` mostrar menos de 30 válidas: extras =
max(30 − válidas) entre N=1, 2 e 4. Se passar de 3, pare (limite de 10%) e avise
o revisor. Se for de 1 a 3, faça reboot, checklist e preflight e então:

```bash
read -r -p "Quantos blocos extras (1-3): " X
read -r -p "Posição da última sessão deste backend na ordem (1-4): " POS
KE=$(( $(ls "$LOGS"/extra-*_lancamento.txt 2>/dev/null | wc -l) + 1 ))
printf 'Extra %s: backend %s, %s blocos, semente %s, posição %s\n' "$KE" "$BACKEND" "$X" "$((S + 20 + KE))" "$POS"
read -r -p "Confirmar? [s/N] " CONFIRMA
if [[ "$CONFIRMA" == s && "$X" -ge 1 && "$X" -le 3 && "$(backend_sessao "$POS")" == "$BACKEND" \
      && -z "$(git -C "$REPO" status --porcelain --untracked-files=normal)" ]]; then
  lancar_registrado "extra-$KE" --backend "$BACKEND" --categoria oficial \
    --resource-saver inativo --sessao-id "extra-$BACKEND-$KE" --sequencia "$ORDEM" \
    --posicao-sessao "$POS" \
    --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO; blocos extras D21c" \
    --niveis 1 2 4 --repeticoes "$X" --semente "$((S + 20 + KE))"
else
  printf 'PARE: confirmação negada, X fora de 1-3, posição de outro backend ou worktree suja.\n'
fi
```

OK se aparecer: `PID: …`. SE FALHAR: `PARE` = nada foi lançado.

## Cenário ABBA (A = L-DVMM, B = L-QEMU) — [ESTIMATIVA] ~11 h no total

| Ordem | Passos | Tempo estimado |
|---|---|---|
| Preparar L-DVMM | 1b (trocar para Docker VMM), 3, 4, 5, 6, 7, 9; reboot, 3, 5, 10 | 1h |
| Sessão 1 (L-DVMM) | 11 com `K=1`, 12 | 1h50 |
| Troca → L-QEMU | 13: 3, 4, 5, 6, 7, 8, 9; reboot, 3, 5, 10 | 1h20 |
| Sessão 2 (L-QEMU) | 11 com `K=2`, 12 | 1h50 |
| Sessão 3 (L-QEMU) | 3, 5, 10; 11 com `K=3`, 12; 15 se faltar | 2h |
| Troca → L-DVMM | 13: 3, 4, 5, 10 | 15 min |
| Sessão 4 (L-DVMM) | 11 com `K=4`, 12; 15 se faltar | 1h50 |

## Cenário BAAB — [ESTIMATIVA] ~11 h no total

| Ordem | Passos | Tempo estimado |
|---|---|---|
| Preparar L-QEMU | 1b (manter QEMU), 3, 4, 5, 6, 7, 8, 9; reboot, 3, 5, 10 | 1h20 |
| Sessão 1 (L-QEMU) | 11 com `K=1`, 12 | 1h50 |
| Troca → L-DVMM | 13: 3, 4, 5, 6, 7, 9; reboot, 3, 5, 10 | 1h |
| Sessão 2 (L-DVMM) | 11 com `K=2`, 12 | 1h50 |
| Sessão 3 (L-DVMM) | 3, 5, 10; 11 com `K=3`, 12; 15 se faltar | 2h |
| Troca → L-QEMU | 13: 3, 4, 5, 10 | 15 min |
| Sessão 4 (L-QEMU) | 11 com `K=4`, 12; 15 se faltar | 1h50 |

O bloco do passo 11 recusa o lançamento se `backend_sessao K` não for o
`BACKEND` preparado; isso impede trocar a ordem do sorteio por engano.

## O que fazer se falhar

1. **Pare.** Não relance a mesma sessão e não troque a ordem. A única
   reposição prevista é a continuação (passo 14) ou os extras (passo 15).
2. **Preserve tudo:** a pasta em `dados/`, o `lancamento_*.log` e o
   `*_lancamento.txt` em `~/campanha_logs` e os prints. Não apague containers
   nem volumes à mão.
3. Para interromper uma sessão em andamento: **um único**
   `kill -INT -- -<PID>` e espere o processo sumir de `ps -p <PID>`. Nunca
   mande um segundo sinal (D23): ele interromperia a limpeza. Se o terminal
   foi fechado, o PID está no `*_lancamento.txt` mais recente em
   `~/campanha_logs`.
4. Registre: horário, sessão, `tail -n 20` do log, `resultado_sessao.json` e
   `docker ps -a --filter label=dvmm.rodada`.
5. **Avise o revisor** antes de lançar continuação ou extras.

## Histórico do ambiente

- 06/12/2026 ~11h: o Docker Desktop está configurado em L-QEMU **[RELATADO]**
  pela Sarah. Por isso o passo 1b só exige troca se o sorteio der ABBA.
- 06/12/2026 ~10h30: o app Claude Desktop (Linux beta) estava instalado; o
  Cowork desse app usa VM QEMU/KVM. A Sarah vai desinstalá-lo antes de
  qualquer K=8 oficial. **[PENDENTE]** Em 06/12 ~10h50 o pacote
  `claude-desktop 18.35363.2` ainda aparecia no `dpkg -l`; o item do checklist
  é obrigatório até a desinstalação ser registrada aqui.

## Por que esta forma de parar

Teste de 06/12/2026 com um script inofensivo no mesmo encadeamento do
launcher (`nohup env --default-signal=INT setsid systemd-inhibit … python3`),
systemd 259:

- `kill -INT <PID>`: o PID é o do `systemd-inhibit`, que ignora SIGINT
  (`SigIgn` inclui SIGINT) e não repassa o sinal. O Python não recebeu nada e
  nada terminou.
- `kill -INT -- -<PID>`: o `setsid` torna o PID líder da sessão e do grupo, e o
  sinal vai ao grupo inteiro. O Python recebeu **um** SIGINT, fez a limpeza
  simulada de 4 s, terminou com 130, o `systemd-inhibit` saiu depois dele e não
  ficou processo órfão.

O launcher passou a imprimir `kill -INT -- -<PID>` (commit `d2dd846`). O teste
automático agora simula o `systemd-inhibit` real.
