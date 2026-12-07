# Roteiro operacional por backend

> **Substituído em 06/12/2026 por [roteiro_manual_campanha.md](roteiro_manual_campanha.md).**
> Mantido como histórico. Não use para operar: os blocos abaixo contêm `exit`
> (fecha o terminal interativo), lançam a sessão com `--repeticoes 30`
> (30 blocos = 90 rodadas por sessão, o dobro do desenho de 15 blocos) e
> chamam o launcher da raiz do repositório, onde o `lancamento_*.log` suja a
> worktree e bloqueia o modo oficial.

Este roteiro foi preparado, não executado. Os comandos de preflight oficial,
K=8, aprovação, pilotos, manifesto e sessões dependem de autorização própria.
Não os execute com o motor Docker sem a confirmação correspondente. Todos os
comandos abaixo são para o checkout congelado e um terminal na raiz do
repositório.

## Valores pendentes na época

O mapeamento A/B está aprovado pela decisão D14: A=L-DVMM e B=L-QEMU. A
semente proposta era `S=20261206`, depois confirmada pela equipe. O sorteio
deveria ser executado uma única vez e registrado em
`protocolo/sorteio_sessoes.json`; até então, não havia ordem oficial. O
resultado está em [planejamento_sorteio.md](planejamento_sorteio.md).

Depois que o JSON tiver sido registrado, carregue os valores dele sem
sortear novamente:

```bash
SEMENTE_MESTRA="$(python3 -c 'import json; from pathlib import Path; print(json.loads(Path("protocolo/sorteio_sessoes.json").read_text())["semente"])')"
SHA_SORTEIO="$(sha256sum protocolo/sorteio_sessoes.json | cut -d' ' -f1)"
ORDEM="$(python3 -c 'import json; from pathlib import Path; print(json.loads(Path("protocolo/sorteio_sessoes.json").read_text())["sequencia"])')"
printf 'S=%s ordem=%s SHA256=%s\n' "$SEMENTE_MESTRA" "$ORDEM" "$SHA_SORTEIO"
```

**Não verificado:** estes comandos só leem o registro já escolhido.

Condições manuais: boot Ubuntu limpo; Docker Desktop no backend indicado;
Resource Saver inativo; alimentação AC; nenhum VirtualBox em execução; carga
de fundo controlada. Se qualquer passo falhar, pare, preserve os artefatos e
relate a falha. Não repita K=8, não remova recursos e não troque o backend até
uma decisão explícita.

## Captura de ambiente fora do repositório

Antes do preflight, registre o ambiente em `~/ambiente_20261206.txt`, sem
salvá-lo em `dados/` nem incluí-lo em commit. Estes comandos estão no roteiro
e não foram executados nesta revisão:

```bash
ARQUIVO_AMBIENTE="$HOME/ambiente_20261206.txt"
{
  printf 'capturado_em='
  date --iso-8601=seconds
  printf '\n== Python ==\n'
  python3 --version
  printf '\n== Docker version ==\n'
  docker version
  printf '\n== Docker info (campos principais) ==\n'
  docker info | grep -E \
    '^(Server Version| Operating System| Kernel Version| OSType| Architecture| CPUs| Total Memory):'
  printf '\n== Kernel do host ==\n'
  uname -a
  printf '\n== Módulos KVM/VirtualBox ==\n'
  lsmod | grep -E 'kvm|vbox' || printf 'nenhuma correspondência em lsmod\n'
  printf '\n== Perfil de energia ==\n'
  powerprofilesctl get
  printf '\n== Governors cpufreq ==\n'
  encontrou_governor=0
  for caminho in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    if [[ -r "$caminho" ]]; then
      printf '%s: ' "$caminho"
      cat "$caminho"
      encontrou_governor=1
    fi
  done
  if ((encontrou_governor == 0)); then
    printf 'governor cpufreq indisponível\n'
  fi
  printf '\n== Intel pstate no_turbo ==\n'
  caminho_no_turbo=/sys/devices/system/cpu/intel_pstate/no_turbo
  if [[ -r "$caminho_no_turbo" ]]; then
    cat "$caminho_no_turbo"
  else
    printf 'no_turbo indisponível\n'
  fi
  printf '\n== Entrypoint da imagem de benchmark ==\n'
  docker image inspect --format \
    'Entrypoint={{json .Config.Entrypoint}} Cmd={{json .Config.Cmd}}' \
    dockervmm-benchmark:1.0
} >"$ARQUIVO_AMBIENTE" 2>&1
printf 'Registro salvo em %s\n' "$ARQUIVO_AMBIENTE"
```

O bloco imprime apenas o caminho depois de capturar; confira o arquivo antes
de prosseguir. Se alguma consulta falhar ou estiver ausente, preserve a saída
de erro e não registre um valor presumido. Confira a linha `Entrypoint` no
arquivo: só se a imagem indicar `sysbench` como executável de entrada, acrescente
a versão ao mesmo registro:

```bash
docker run --rm dockervmm-benchmark:1.0 --version \
  >>"$HOME/ambiente_20261206.txt" 2>&1
```

Se o entrypoint não for confirmado como Sysbench, não execute esse último
comando. **Saídas esperadas ainda não verificadas:** versões e campos
ambientais aparecem no registro; a chamada de versão informa Sysbench 1.0.20
somente se a imagem corresponder ao Dockerfile e ao executável inspecionado.

**Antes de cada sessão**, tire um print da tela do Docker Desktop mostrando o
Resource Saver inativo. Guarde cada print fora do repositório, com backend,
sessão e horário identificáveis. Se o estado não estiver claramente inativo,
pare antes de lançar qualquer sessão.

## Preparação comum de cada backend

Crie uma pasta de evidências ignorada pelo Git e rode o preflight somente
leitura:

```bash
read -r -p "Backend confirmado no Docker Desktop (L-DVMM/L-QEMU): " BACKEND
case "$BACKEND" in
  L-DVMM|L-QEMU) ;;
  *) printf 'ERRO: backend inválido.\n' >&2; exit 2 ;;
esac
mkdir -p dados/preflight
python3 -B scripts/preflight_ambiente.py \
  --modo oficial --resource-saver inativo \
  --saida "dados/preflight/preflight_${BACKEND}_$(date +%Y%m%d_%H%M%S).json"
```

**Esperado se os requisitos passarem, não verificado:** `Resultado: PASS` e
JSON no caminho indicado. FAIL ou erro significa parar; o preflight não
confirma o backend Docker, que é conferido pelo orquestrador.

Colete K=8 no backend selecionado:

```bash
python3 -B scripts/orchestrator.py \
  --backend "$BACKEND" --categoria piloto \
  --resource-saver inativo --somente-baseline 8
```

**Esperado em sucesso, não verificado:** `Baselines coletados em: <PASTA_K8>`.
O comando depende de Docker responsivo; não cria containers de workload.
Examine os oito JSONs, suficiência, códigos de saída, boot ID, preflight,
hashes dos CSVs e `SHA256SUMS` antes de continuar.

```bash
read -r -p "Cole o caminho K=8 impresso pelo orquestrador: " PASTA_K8
```

Gere a proposta local:

```bash
python3 -B scripts/calibrar_baseline.py \
  --backend "$BACKEND" --diretorio "$PASTA_K8"
```

**Esperado, não verificado:** caminho do JSON de proposta e seu sidecar
`.sha256` em `config/propostas/`. Leia a proposta e registre, para cada uma
das seis métricas, mínimo, média, máximo, limite e folga; confira `K=8` e
`leave_one_out.reprovadas == 0`. Processos do host são registrados, não
participam dos limites. Não aprove uma proposta com dado ausente ou divergente.

```bash
read -r -p "Cole o caminho JSON da proposta impressa: " PROPOSTA
read -r -p "Nome do aprovador responsável: " APROVADOR
python3 - "$PROPOSTA" <<'PY'
import json
import sys
from pathlib import Path

proposta = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
medidas = proposta["metricas_por_baseline"]
limiares = proposta["limiares_propostos"]
campos = (
    ("CPU total média (%)", "cpu_total_media_pct", "cpu_total_media_pct_max", "superior"),
    ("Desvio CPU total (%)", "cpu_total_desvio_pct", "cpu_total_desvio_pct_max", "superior"),
    ("CPU lógica mais ocupada (%)", "cpu_logica_max_media_pct", "cpu_logica_mais_ocupada_media_pct_max", "superior"),
    ("RAM disponível mínima (KiB)", "ram_disponivel_min_kib", "ram_disponivel_min_kib", "inferior"),
    ("pswpin total (páginas)", "pswpin_total", "pswpin_max_paginas", "superior"),
    ("pswpout total (páginas)", "pswpout_total", "pswpout_max_paginas", "superior"),
)
print("Métrica | mínimo | média | máximo | limite | folga")
for nome, chave, campo_limite, sentido in campos:
    valores = [item[chave] for item in medidas]
    limite = limiares[campo_limite]
    folga = limite - max(valores) if sentido == "superior" else min(valores) - limite
    print(
        f"{nome} | {min(valores):.3f} | {sum(valores) / len(valores):.3f} | "
        f"{max(valores):.3f} | {limite:.3f} | {folga:.3f}"
    )
print(
    f"LOO: {proposta['leave_one_out']['reprovadas']}/"
    f"{proposta['leave_one_out']['total']} reprovadas"
)
PY
```

Somente após a revisão humana, aprove:

```bash
python3 -B scripts/aprovar_calibracao.py \
  "$PROPOSTA" --backend "$BACKEND" --aprovador "$APROVADOR"
```

**Esperado, não verificado:** `Calibração aprovada e salva em:
config/limiares_<BACKEND>.json`. Se já existir calibração ativa, pare e peça
decisão; não acrescente `--substituir` automaticamente.

## Piloto curto com Ctrl+C real

Use o orquestrador diretamente no primeiro plano (não o launcher em segundo
plano), espere a carga começar e pressione Ctrl+C uma vez:

```bash
python3 -B scripts/orchestrator.py \
  --backend "$BACKEND" --categoria piloto \
  --resource-saver inativo --niveis 1 --repeticoes 1
```

**Esperado, não verificado:** retorno 130, registro do sinal/interrupção e
tentativa de limpeza dos recursos daquela sessão. Confira os artefatos e
`resultado_sessao.json`; não infira que a limpeza foi concluída só pelo código
de saída.

Para L-QEMU, execute também o piloto diagnóstico N=1,2,4 com duas repetições:

```bash
if [[ "$BACKEND" == "L-QEMU" ]]; then
python3 -B scripts/orchestrator.py \
  --backend L-QEMU --categoria piloto \
  --resource-saver inativo --niveis 1 2 4 --repeticoes 2
fi
```

**Esperado, não verificado:** seis rodadas técnicas concluídas, se todas
passarem. Este piloto é carga real e exige autorização própria.

Registre o manifesto de imagens do backend após os pilotos:

```bash
mkdir -p dados/manifestos
python3 -B scripts/manifesto_imagens.py \
  --saida "dados/manifestos/manifesto_${BACKEND}.json"
```

**Esperado, não verificado:** caminho e SHA-256 do manifesto, com consultas
obrigatórias completas. O comando consulta Docker; se falhar, pare.

## Verificação após cada sessão

Use o caminho real da pasta timestamped da sessão criada pelo orquestrador
(`dados/<categoria>/testes_basicos/<timestamp_id>`); `--sessao-id` é metadado e
não é o nome dessa pasta:

```bash
read -r -p "Cole o caminho real da pasta da sessão: " PASTA_SESSAO_REAL
read -r -p "Cole o caminho de uma rodada N=1 dessa sessão: " RODADA_N1
(cd "$PASTA_SESSAO_REAL" && sha256sum -c SHA256SUMS)
python3 -c 'from pathlib import Path; from scripts.verificar_agregado_independente import verificar_rodada; import sys; print(verificar_rodada(Path(sys.argv[1])))' "$RODADA_N1"
```

**Esperado, não verificado:** todos os hashes terminam em `OK`; o verificador
independente retorna uma rodada, confirma os 60 índices 11–70 por worker e
apresenta EPS agregado coerente.

## Cenário 1 — L-DVMM abre a sessão 1

Com o mapeamento D14, este cenário corresponde a `ABBA`.

1. Faça boot limpo e confirme manualmente L-DVMM. Na pergunta de preparação
   comum, informe `L-DVMM`.
2. Faça K=8, revise a proposta, aprove e execute o piloto curto Ctrl+C real
   em `L-DVMM`, usando os comandos comuns.
3. Registre o manifesto L-DVMM.
4. Lance a sessão 1, usando a semente `S+1` e os valores registrados:

```bash
test "$ORDEM" = ABBA || {
  printf 'ERRO: o sorteio não corresponde a ABBA; pare.\n' >&2
  exit 1
}
scripts/lancar_sessao.sh \
  --backend L-DVMM --categoria oficial --resource-saver inativo \
  --sessao-id sessao-1 --sequencia ABBA --posicao-sessao 1 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 1))"
```

5. Verifique hashes e uma rodada pelo procedimento acima. Pare se qualquer
   verificação falhar.
6. **Troca manual:** selecione L-QEMU no Docker Desktop. Rode preflight
   oficial, responda à pergunta comum com `L-QEMU`, faça K=8, revise/aprove a
   proposta, execute o piloto Ctrl+C real,
   o piloto L-QEMU N=1,2,4 ×2 e o manifesto L-QEMU.
7. Lance cada sessão L-QEMU sequencialmente; espere o término e verifique
   SHA-256 e uma rodada antes de iniciar a próxima:

```bash
scripts/lancar_sessao.sh \
  --backend L-QEMU --categoria oficial --resource-saver inativo \
  --sessao-id sessao-2 --sequencia ABBA --posicao-sessao 2 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 2))"
```

```bash
scripts/lancar_sessao.sh \
  --backend L-QEMU --categoria oficial --resource-saver inativo \
  --sessao-id sessao-3 --sequencia ABBA --posicao-sessao 3 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 3))"
```
8. **Troca manual:** volte para L-DVMM e rode o preflight oficial novamente.
   Responda à pergunta comum com `L-DVMM`. Lance a sessão 4 em L-DVMM,
   `--sequencia ABBA`, posição 4, ID `sessao-4` e
   semente `S+4`. Valide SHA-256 e uma rodada.

```bash
scripts/lancar_sessao.sh \
  --backend L-DVMM --categoria oficial --resource-saver inativo \
  --sessao-id sessao-4 --sequencia ABBA --posicao-sessao 4 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 4))"
```

## Cenário 2 — L-QEMU abre a sessão 1

Com o mapeamento D14, este cenário corresponde a `BAAB`.

1. Faça boot limpo e confirme manualmente L-QEMU. Na pergunta de preparação
   comum, informe `L-QEMU`.
2. Faça K=8, revise a proposta, aprove, execute o piloto Ctrl+C real, o piloto
   L-QEMU N=1,2,4 ×2 e registre o manifesto L-QEMU.
3. Lance a sessão 1 em L-QEMU com `--sequencia BAAB`, posição 1, ID
   `sessao-1` e semente `S+1`:

```bash
test "$ORDEM" = BAAB || {
  printf 'ERRO: o sorteio não corresponde a BAAB; pare.\n' >&2
  exit 1
}
scripts/lancar_sessao.sh \
  --backend L-QEMU --categoria oficial --resource-saver inativo \
  --sessao-id sessao-1 --sequencia BAAB --posicao-sessao 1 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 1))"
```

4. Verifique hashes e uma rodada. **Troca manual:** selecione L-DVMM no Docker
   Desktop. Rode preflight oficial, responda à pergunta comum com `L-DVMM`,
   faça K=8, revise/aprove, piloto Ctrl+C
   real e manifesto L-DVMM.
5. Lance cada sessão L-DVMM sequencialmente; espere o término e verifique
   SHA-256 e uma rodada antes de iniciar a próxima:

```bash
scripts/lancar_sessao.sh \
  --backend L-DVMM --categoria oficial --resource-saver inativo \
  --sessao-id sessao-2 --sequencia BAAB --posicao-sessao 2 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 2))"
```

```bash
scripts/lancar_sessao.sh \
  --backend L-DVMM --categoria oficial --resource-saver inativo \
  --sessao-id sessao-3 --sequencia BAAB --posicao-sessao 3 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 3))"
```
6. **Troca manual:** volte para L-QEMU e rode novo preflight oficial. Responda
   à pergunta comum com `L-QEMU`. Lance a
   sessão 4 em L-QEMU, `--sequencia BAAB`, posição 4, ID `sessao-4` e
   semente `S+4`. Verifique hashes e uma rodada.

```bash
scripts/lancar_sessao.sh \
  --backend L-QEMU --categoria oficial --resource-saver inativo \
  --sessao-id sessao-4 --sequencia BAAB --posicao-sessao 4 \
  --origem-sorteio "protocolo/sorteio_sessoes.json SHA256=$SHA_SORTEIO" \
  --niveis 1 2 4 --repeticoes 30 --semente "$((SEMENTE_MESTRA + 4))"
```

Se o sorteio não corresponder ao cenário escolhido, não use este roteiro:
pare e peça revisão da sequência. Nunca troque a sequência ou repita uma
sessão para contornar uma falha.
