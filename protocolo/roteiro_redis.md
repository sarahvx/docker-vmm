# Roteiro da campanha Redis (Linux) — RASCUNHO

Versão de 06/12/2026, branch `redis`. Acompanha o
[PROTOCOLO_REDIS.md](PROTOCOLO_REDIS.md) (rascunho, tudo **[PROPOSTA]**).
Só comece **depois do fim da campanha Sysbench** e com o ok do revisor.
[ESTIMATIVA] marca tempo previsto, não medido.

Como usar (igual aos blocos do Sysbench):

- Os blocos são arquivos em `protocolo/blocos_redis/` e são copiados para
  `~/campanha_blocos_redis/`. Rode com `bash ~/campanha_blocos_redis/bloco_X.sh …`
  num terminal comum. **Não cole** o texto no terminal.
- Cada bloco confere o `SHA256SUMS`, não usa `exit`, para no primeiro erro com
  `PARE no BLOCO X, etapa "…"`, grava `~/campanha_logs/PARE_bloco_X_<horário>.txt`
  e diz o que mandar ao revisor. **Não rode o bloco de novo antes da resposta.**
- Ao terminar, imprime `BLOCO X CONCLUÍDO`, um resumo curto para o celular e o
  próximo passo (salvo em `~/campanha_logs/resumo_bloco_X_<horário>.txt`).
- Parar uma sessão: **um único** `kill -INT -- -<PID>` e esperar a limpeza.

## 0. Pegar o branch `redis` (sem merge para o `main`)

O `~/docker-vmm` fica no `main`. O Redis roda num worktree separado,
`~/docker-vmm-redis`, no branch `redis`; os blocos usam esse caminho (ou o da
variável `REPO_REDIS`, se ela estiver definida).

```bash
cd ~/docker-vmm
git status --short            # tem que estar vazio
git fetch origin redis
git fetch origin --tags
git worktree add ~/docker-vmm-redis redis   # só na primeira vez
cd ~/docker-vmm-redis
git log --oneline -1
git merge-base --is-ancestor calibracoes-aprovadas HEAD && echo ANCESTRAL
python3 -B -W error::ResourceWarning -m unittest discover -s tests -q
```

OK se aparecer: `ANCESTRAL` e, no fim da suíte, `OK` (284 testes em
07/12/2026). **Qualquer falha: PARE.** **[VERIFICADO]** O `redis` já contém o
`main` (`0f2f815`, merge `57edd55`); as antigas "3 falhas conhecidas" foram
resolvidas no `main` (`f9252f8`). A suíte precisa de `numpy`, `scipy` e
`matplotlib` (testes de análise do Sysbench). **Não faça merge** do `redis` para
o `main` nem para o `v0.6-baseline`. O `~/docker-vmm` continua no `main`.
`config/` é rastreado: o Redis nunca escreve lá, e **nunca** use
`aprovar_calibracao.py --substituir` (protocolo, seção 3.1).

Se o `git fetch` não achar o branch (o push não foi feito), use o bundle
`redis.bundle` (confira o SHA-256 que veio junto antes de usar):

```bash
cd ~/docker-vmm
git bundle verify ~/Downloads/redis.bundle
git fetch ~/Downloads/redis.bundle redis:redis
git worktree add ~/docker-vmm-redis redis
```

## 1. Instalar os blocos

```bash
mkdir -p ~/campanha_blocos_redis
cp ~/docker-vmm-redis/protocolo/blocos_redis/bloco_R?.sh ~/docker-vmm-redis/protocolo/blocos_redis/SHA256SUMS ~/campanha_blocos_redis/
(cd ~/campanha_blocos_redis && sha256sum -c SHA256SUMS)
```

OK se aparecer: três linhas `OK`.

## 2. Imagens (antes do primeiro piloto)

No **primeiro** backend, as duas imagens já precisam existir:

```bash
docker image inspect --format '{{.Id}} {{.RepoDigests}}' redis:8.2.11-bookworm docker-vmm-memtier:2.5.1
```

**[PENDENTE]** Se a do memtier faltar, ela é construída com o `.deb` que está
fora do Git (`docker/Dockerfile.memtier`, contexto dedicado com o arquivo
`memtier-benchmark_2.5.1~bookworm_amd64.deb`, SHA-256 `00bfa678…71bb1`). Avise o
revisor antes de construir.

O BLOCO RP do primeiro backend cria `~/campanha_redis_imagens/` com o tar das
duas imagens e o manifesto (IDs, camadas, SHA-256). No segundo backend, se as
imagens faltarem, o bloco confere o SHA-256 do tar e faz o `docker load`.
**Guarde essa pasta** junto com os dados (ela não vai para o Git).

## 3. Sequência — [ESTIMATIVA]

| Quando | O que fazer | Tempo |
|---|---|---|
| Fim do Sysbench | Seção 0 e 1; trocar para **Docker VMM**; fechar tudo; reboot | 15 min |
| Docker Desktop "running", 1 terminal | `bash ~/campanha_blocos_redis/bloco_RP.sh L-DVMM` → mandar a tabela | ~85 min |
| Trocar para **QEMU** antes do reboot; reboot | `bash ~/campanha_blocos_redis/bloco_RP.sh L-QEMU` → mandar a tabela (agora com os dois backends) | ~85 min |
| Com o revisor | Seção 4: níveis (DR2) e sorteio com R = 20270101; commit | 15 min |
| Trocar para o backend da sessão 1; reboot | `bloco_RD.sh 1`; no fim `bloco_RE.sh 1` | 2,5–3,2 h |
| Reboot (trocar se o RE mandar) | `bloco_RD.sh 2` … `bloco_RE.sh 2` | 2,5–3,2 h |
| Reboot | `bloco_RD.sh 3` … `bloco_RE.sh 3` | 2,5–3,2 h |
| Reboot (trocar se o RE mandar) | `bloco_RD.sh 4` … `bloco_RE.sh 4` | 2,5–3,2 h |

Tempos pela seção 6.3 do protocolo (tempos medidos do Sysbench; níveis 1, 4,
16, 32, teto de 32 pares): campanha de 10,3–11,4 h de sessões. O BLOCO RE sempre
imprime o próximo passo (sessão seguinte, continuação ou extras).

No piloto (BLOCO RP), as rodadas de 16 e 32 pares, inclusive as extras, usam
recuperação de 120 s em vez de 30 s (`--recuperacao-s 120`), para medir a curva
de retorno da RAM do host. São no máximo 10 rodadas × 90 s = 15 min a mais por
backend. As sessões oficiais continuam com 30 s (o driver recusa outro valor no
modo oficial). A tabela do piloto desconta esse excesso na duração média, para a
projeção da campanha continuar com 30 s.

## 4. Decisões depois do piloto (antes da sessão 1)

Com a tabela dos dois backends e o ok do revisor:

```bash
cd ~/docker-vmm-redis
# Níveis escolhidos pela Sarah (exemplo; use os da decisão DR2):
python3 -B -m scripts.redis_registrar_niveis --niveis 1 4 16 32 \
  --origem "piloto de capacidade de DD/MM; resumo ~/campanha_logs/piloto_redis_resumo_L-QEMU.txt"
# Semente mestra Redis R = 20270101 (DR4, decidida em 06/12/2026 22h34 -03:00):
python3 -B scripts/sortear_sessoes.py --semente 20270101 --saida protocolo/sorteio_sessoes_redis.json
python3 --version > protocolo/sorteio_sessoes_redis.python.txt
python3 -B -W error::ResourceWarning -m unittest discover -s tests -q
git add protocolo/niveis_redis.json protocolo/niveis_redis.json.sha256 \
  protocolo/sorteio_sessoes_redis.json protocolo/sorteio_sessoes_redis.json.sha256 \
  protocolo/sorteio_sessoes_redis.python.txt protocolo/PROTOCOLO_REDIS.md \
  protocolo/PLANO_ANALISE_REDIS.md protocolo/roteiro_redis.md \
  protocolo/ARQUIVOS_QUE_NAO_VAO_PARA_O_MAIN.txt \
  protocolo/CONTEXTO_PARA_NUVEM.md protocolo/redis_contexto.md \
  scripts/analise_redis.py tests/test_analise_redis.py tests/test_blocos_redis.py
git commit -m "docs(protocolo): congelar desenho da campanha Redis"
git status --short            # tem que estar vazio
```

O sorteio é feito **uma vez**. Não sorteie de novo.

## 5. Blocos

- **BLOCO RP** — `bash ~/campanha_blocos_redis/bloco_RP.sh L-DVMM` (ou `L-QEMU`):
  checklist do Sysbench, imagens (cria ou confere o manifesto; carrega o tar se
  faltar), captura só de leitura, 300 s, preflight oficial e piloto N = 1, 2, 4,
  8, 16, 32 (2 rodadas cada; +3 nos 2 maiores aprovados; depois 64 pares com 1
  rodada, só exploratória) até o primeiro N reprovado ou até o **freio
  de memória** (VM livre no pico — leitura no meio do aquecimento — projetada
  para o próximo N < 25 %, ou freio do driver). Imprime a tabela e as estimativas de duração. Recusa repetir o
  piloto do mesmo backend. **Falha de infraestrutura** (prazo de um comando
  docker esgotado ou erro do Docker) não é capacidade: a rodada é excluída e
  reposta (até 2 reposições por nível; rótulo `_reposicao`). Se continuar
  falhando, a mensagem diz "NÃO avaliado: FALHA DE INFRAESTRUTURA" (nunca
  "capacidade atingida") e o fim do bloco mostra o comando da continuação. A
  leitura da VM no aquecimento é melhor esforço (emenda de 07/12/2026): sem
  ela, o nível é avaliado pelas leituras ociosas − 3 p.p.
  OK se aparecer: `BLOCO RP CONCLUÍDO` e `N máximo aprovado em todos os backends: …`.
- **BLOCO RP, continuação** — `bash ~/campanha_blocos_redis/bloco_RP.sh L-QEMU continuacao 4`
  (o N em que a execução anterior parou): só depois do ok do revisor e de um
  **reboot**. Exige que uma execução anterior tenha lançado esse N e nenhuma o
  seguinte. Refaz checklist, captura, 300 s e preflight; conta as rodadas
  válidas já obtidas (roda só o que falta) e segue com as mesmas regras (2
  válidas por N; 5 nos 2 maiores aprovados; 64 pares exploratório se 32 passar).
  Nada das execuções anteriores é alterado: cada continuação grava em arquivos
  próprios (`piloto_redis_<backend>_continuacao_*`, depois `_continuacao2_*`, …).
  A tabela final junta todas as execuções dos dois backends.
  OK se aparecer: `CONTINUAÇÃO 2 do piloto de L-QEMU a partir de N=4`,
  `N=4 aprovado (2 válidas; 2 falha(s) de infraestrutura excluída(s)` e
  `BLOCO RP CONCLUÍDO`.
- **BLOCO RD** — `bash ~/campanha_blocos_redis/bloco_RD.sh K` (ou `K continuacao`,
  ou `K extra X`): confere branch, sorteio e níveis, calibração do backend
  (a do Sysbench), manifesto das imagens; checklist, captura, 300 s, preflight;
  lança a sessão oficial com semente R+K e confere os primeiros 2 min.
  OK se aparecer: `BLOCO RD CONCLUÍDO` e `PID: …`.
- **BLOCO RE** — `bash ~/campanha_blocos_redis/bloco_RE.sh K`: confere que a
  sessão terminou, o `SHA256SUMS`, que nenhum recurso Redis sobrou, as
  contagens por N do backend (para se alguma condição passar de 10 % de
  inválidas; dá PARE se a sessão terminou pelo freio de memória) e diz o
  próximo passo.

O texto completo dos blocos está nos arquivos; o `SHA256SUMS` garante que a
cópia em `~/campanha_blocos_redis/` é idêntica à do branch.

## 6. O que fazer se falhar

Siga o `PARE`. **Gate do baseline de sessão reprovado** (DR6): na 1ª vez, depois
do ok do revisor, reboot, checklist e `bloco_RD.sh K` de novo (uma única nova
tentativa); na 2ª vez seguida, PARE: nova decisão com emenda, sem recalibrar.
Não apague pastas, não remova containers à mão, não mande um
segundo sinal. Mande ao revisor a saída desde a etapa indicada e o arquivo
`PARE_…txt`.

## 7. O que só se valida no notebook real

Ver a lista no fim do [PROTOCOLO_REDIS.md](PROTOCOLO_REDIS.md): Docker Desktop
real nos dois backends, N alto (memória e alinhamento), um `.hgrm` real,
`/proc/meminfo` da VM, `docker save/load` com o mesmo ID, sinal real com
containers reais, freio de memória com valores reais.
