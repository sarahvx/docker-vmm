# Guia de execução da campanha Redis (Linux)

> Versão editorial. Este guia descreve como a campanha foi executada, de
> acordo com o [PROTOCOLO_REDIS.md](PROTOCOLO_REDIS.md) (DR1–DR10 e emendas)
> e o [PLANO_ANALISE_REDIS.md](PLANO_ANALISE_REDIS.md). O roteiro usado
> durante a coleta, com os comandos completos, está no commit `7153737`
> (arquivo `protocolo/roteiro_redis.md`, SHA-256
> `4f7eac0b57e962ac95d0e19aeb391a79137997ddd90ac12b6732ad75e0df46aa`).

## 1. Código e scripts de operação

- **Código do experimento:** commit `7153737`, registrado em
  `configuracao_sessao.json` de cada sessão, com worktree limpa. Ele é a tag
  `pre-redis-codigo-congelado` (`71935c7`) mais 2 linhas num teste dos
  scripts de operação.
- **Código reaproveitado do Sysbench:** o Redis usa o mesmo coletor do host
  (`host_monitor.py`), o mesmo baseline e gate (`baseline.py`), o mesmo
  preflight e as mesmas funções de conferência de backend do
  `orchestrator.py`. Em cada sessão, o driver confere que o SHA-256 de
  `host_monitor.py` e de `baseline.py` é igual ao da tag
  `pre-k8-codigo-congelado-3`.
- **Driver e launcher:** `scripts/redis_sessao.py` (sessão),
  `scripts/redis_prototipo.py` (rodada: cria os pares, faz a pré-carga, roda
  o memtier e lê os contadores do Redis) e `scripts/lancar_redis.sh`
  (lança a sessão em segundo plano com `systemd-inhibit`).
- **Scripts de operação:** os blocos RP, RD e RE são scripts bash, rodados
  com `bash ~/campanha_blocos_redis/bloco_X.sh <argumentos>` num terminal
  comum. Eles ficam no pacote de dados da campanha Redis, fora do Git, no
  arquivo `campanha_blocos_redis.tar.gz` (SHA-256
  `403f656040ff0b6e22198319f5057e88e2b135e1abd9a70335490feec53259d7`), junto
  com o próprio `SHA256SUMS` e com os testes deles:

```text
39262658efef8bb7826190ef1c05d0bc5800c6020a2558adc1d498ac503cfbcc  bloco_RP.sh
43b2e5ba7862ad6cadd5e1d662346d340894c54741a15a1e2d766a6410e9abbe  bloco_RD.sh
7a7b4bb2f1d8bd5ad8f3de0968a5f1b085694c1357b5065d80c52dcf4bdebbb5  bloco_RE.sh
```

- O código Redis rodou numa worktree separada, `~/docker-vmm-redis`, no
  branch `redis`. Os blocos usam esse caminho (ou o da variável
  `REPO_REDIS`).
- Cada bloco confere o `SHA256SUMS` antes de qualquer passo. Depois disso,
  cada etapa só roda se a anterior passou.
- No primeiro problema, o bloco imprime `PARE no BLOCO X, etapa "…"` e grava
  `~/campanha_logs/PARE_bloco_X_<horário>.txt`. A regra é registrar e analisar
  o problema antes de continuar. O bloco não é repetido antes dessa análise.
- Ao terminar, o bloco imprime `BLOCO X CONCLUÍDO`, um resumo curto e o
  próximo passo. O resumo também fica em
  `~/campanha_logs/resumo_bloco_X_<horário>.txt`.
- O launcher é sempre chamado de dentro de `~/campanha_logs`, para que os
  `lancamento_redis_*.log` não sujem a worktree.

## 2. Decisões operacionais

As decisões DR1–DR10 estão na seção 10 do protocolo. As que mudam a operação:

| Decisão | Resumo operacional |
|---|---|
| DR2 | N = 1, 4, 16 e 32 pares; sessão oficial = 15 blocos de 4 rodadas (60 rodadas). |
| DR4 | R = 20270101. Sessão K usa R+K; continuação R+10+K; blocos extras R+20+K. |
| DR5 | As duas imagens são salvas uma vez (`docker save`) e carregadas no outro backend só se faltarem; os IDs são conferidos com o manifesto antes de cada bloco. |
| DR6 | O gate do baseline de sessão usa as calibrações do Sysbench. Numa sessão, a 1ª reprovação admite uma única nova tentativa, depois de reboot; a 2ª seguida para a campanha. Num bloco extra, a 1ª reprovação já para. |
| DR10 | Freios de memória: host com pelo menos 2 GiB antes da rodada; VM com pelo menos 15 % livre nas leituras ociosas. |

Também valem as regras de operação do Sysbench (seção 2 do
[guia do Sysbench](../sysbench/roteiro_manual_campanha.md)): reboot limpo antes
de cada sessão (D18), espera de 300 s depois de o Docker Desktop ficar
"running" (emenda 1a), mitigação de tela (emenda 2) e parada com um único
sinal (D23).

## 3. Níveis e ordem das sessões

Depois do piloto de capacidade dos dois backends, os níveis foram registrados
com `scripts/redis_registrar_niveis.py` e a ordem foi sorteada uma única vez,
com `scripts/sortear_sessoes.py --semente 20270101`. Os registros entraram no
commit `71935c7`, com o protocolo e o plano de análise. Hoje eles estão em
`protocolo/redis/` (`niveis_redis.json`, `sorteio_sessoes_redis.json`, os
`.sha256` e a versão do Python). Na coleta, ficavam em `protocolo/`, e é esse
caminho que aparece em `configuracao_sessao.json`.

| Sessão | Backend | No Docker Desktop | Semente |
|---|---|---|---|
| 1 | L-DVMM | Docker VMM | 20270102 |
| 2 | L-QEMU | QEMU | 20270103 |
| 3 | L-QEMU | QEMU | 20270104 |
| 4 | L-DVMM | Docker VMM | 20270105 |

## 4. Sequência de execução

| Quando | O que foi feito |
|---|---|
| 07/12, 14:51–16:08 | Docker VMM: `bloco_RP.sh L-DVMM` (piloto de capacidade; N = 1 a 32 aprovados) |
| 07/12, 16:28–17:05 | Troca para **QEMU**; reboot; `bloco_RP.sh L-QEMU` (parou em N=4 por prazo de leitura do aquecimento; ver seção 10) |
| 07/12, 18:46–18:56 | Reboot; `bloco_RP.sh L-QEMU continuacao 4` (parou de novo em N=4; ver seção 10) |
| 07/12, 19:20–20:20 | Reboot; continuação 2 a partir de N=4, já com as emendas de 07/12 (N = 4 a 32 aprovados; N=64 bloqueado pela projeção de memória) |
| 07/12, 21:03 | Registro dos níveis (DR2) e do sorteio; protocolo, plano e código congelados (`71935c7`) |
| 07/12, 21:32 | Troca para **Docker VMM**; reboot; `bloco_RD.sh 1`; no fim, `bloco_RE.sh 1` |
| 08/12, 02:06 | Troca para **QEMU**; reboot; `bloco_RD.sh 2` e `bloco_RE.sh 2` |
| 08/12, 06:18 | Reboot; `bloco_RD.sh 3` e `bloco_RE.sh 3` |
| 08/12, 09:40 | Troca para **Docker VMM**; reboot; `bloco_RD.sh 4` e `bloco_RE.sh 4` |
| 08/12, 13:04 | Troca para **QEMU**; reboot; `bloco_RD.sh 3 extra 1` (bloqueado pelo gate; ver seção 10) |

## 5. Imagens

- Servidor: `redis:8.2.11-bookworm`. Cliente: `docker-vmm-memtier:2.5.1`,
  construída com [`docker/Dockerfile.memtier`](../../docker/Dockerfile.memtier)
  a partir do pacote `memtier-benchmark_2.5.1~bookworm_amd64.deb` (SHA-256
  `00bfa6781605f479a5cc804d29319edd73d8d9d0bcf863636b63c9fc0a271bb1`), que não
  está no Git.
- O BLOCO RP do primeiro backend criou `~/campanha_redis_imagens/`, com o tar
  das duas imagens (`docker save`) e o manifesto (IDs, camadas e SHA-256).
  No segundo backend, o bloco confere o SHA-256 do tar e só faz o
  `docker load` se as imagens faltarem.
- Essa pasta está no pacote de dados (`campanha_redis_imagens.tar.gz`).

## 6. BLOCO RP — piloto de capacidade: `bloco_RP.sh L-DVMM` ou `L-QEMU`

O bloco:

1. roda o mesmo checklist do Sysbench, confere ou cria o manifesto das
   imagens, faz a captura só de leitura, a espera de 300 s e o preflight
   oficial;
2. roda N = 1, 2, 4, 8, 16 e 32 em ordem crescente, 2 rodadas válidas por N
   (`--categoria piloto`); nos 2 maiores N aprovados, mais 3 rodadas;
3. só tenta N=64 (exploratório, 1 rodada) se N=32 for aprovado e a projeção
   de memória permitir;
4. para no primeiro N reprovado ou no freio de memória: a VM livre no pico,
   projetada para o N seguinte, abaixo de 25 %;
5. trata prazo esgotado de um comando docker ou erro do Docker como falha de
   infraestrutura, nunca como capacidade: a rodada é excluída e reposta, até
   2 vezes por N;
6. usa 120 s de recuperação nas rodadas de 16 e 32 pares, para observar a
   volta da RAM do host (as sessões oficiais usam 30 s);
7. imprime a tabela do piloto e as estimativas de duração da campanha.

O bloco recusa repetir o piloto de um backend. A continuação,
`bloco_RP.sh <backend> continuacao <N>`, exige reboot, refaz checklist,
captura, espera e preflight, conta as rodadas válidas já feitas e grava em
arquivos próprios (`piloto_redis_<backend>_continuacao_*`,
`…_continuacao2_*`). Nada das execuções anteriores é alterado. A tabela final
junta todas as execuções.

## 7. BLOCO RD — sessão oficial: `bloco_RD.sh K` (ou `K continuacao`, ou `K extra X`)

Depois do reboot, com o Docker Desktop "running". O bloco:

1. confere o branch, o sorteio e os níveis (pelo SHA-256 dos registros), a
   calibração do backend e o manifesto das imagens;
2. roda o checklist e a captura só de leitura;
3. espera 300 s e roda o preflight oficial;
4. confere a worktree limpa e que não sobrou nenhum recurso Redis;
5. lança a sessão a partir de `~/campanha_logs`, com `--niveis 1 4 16 32
   --repeticoes 15 --semente R+K`, o `sessao_id`, a sequência, a posição e a
   origem do sorteio;
6. acompanha os primeiros 2 min (baseline e gate de sessão) e imprime o PID,
   o comando de parada e o `tail` recomendado.

Por dentro, o bloco chama o launcher assim (sessão 1):

```bash
cd ~/campanha_logs
~/docker-vmm-redis/scripts/lancar_redis.sh --backend L-DVMM --categoria oficial \
  --resource-saver inativo --sessao-id redis-sessao-1 --sequencia ABBA \
  --posicao-sessao 1 --origem-sorteio "protocolo/sorteio_sessoes_redis.json SHA256=<sha>" \
  --niveis 1 4 16 32 --repeticoes 15 --semente 20270102 \
  --manifesto-imagens ~/campanha_redis_imagens/manifesto_imagens_redis.json
```

O bloco recusa se a sessão K já foi lançada. Nos blocos extras, `X` é o
número de blocos e K é a última sessão do backend.

## 8. BLOCO RE — conferência da sessão: `bloco_RE.sh K`

Quando a sessão termina, o bloco:

1. recusa se o processo ainda roda;
2. confere o `resultado_sessao.json` e o `SHA256SUMS` da sessão;
3. confere que não sobraram containers, volumes ou redes Redis;
4. conta as válidas por N do backend e para se alguma condição passar de
   10 % de inválidas ou se a sessão terminou pelo freio de memória;
5. indica o próximo passo: a sessão seguinte (com ou sem troca de backend),
   uma continuação ou blocos extras.

## 9. Em caso de falha

1. **Parar.** A mesma sessão não é relançada, e a ordem não muda. As únicas
   reposições previstas são a continuação e os blocos extras, pelo BLOCO RD.
2. **Preservar tudo:** a pasta em `dados/`, os arquivos em `~/campanha_logs`
   (`lancamento_redis_*.log`, `*_lancamento.txt`, `PARE_*.txt`,
   `resumo_*.txt`) e os prints. Containers e volumes não são apagados à mão.
3. **Interromper uma sessão em andamento:** **um único**
   `kill -INT -- -<PID>`, e esperar o processo sumir. Nunca mandar um segundo
   sinal.
4. **Gate do baseline de sessão reprovado:** seguir a DR6 (seção 2).

## 10. Ocorrências

- **07/12, 16:46 (piloto L-QEMU, N=4):** a consulta feita por `docker exec`
  durante o aquecimento passou do prazo de 5 s, com as 4 vCPUs da VM
  saturadas. O bloco tratou isso como falha. Os prazos dessa consulta foram
  revistos antes da continuação (commit `56d1c1f`).
- **07/12, 19:05 (continuação L-QEMU, N=4):** a leitura do aquecimento levou
  7,66 s e acionou o freio. O bloco escreveu "capacidade atingida", o que
  estava errado. Emendas de 07/12 (seção 7 do protocolo): nenhum
  `docker exec` feito sob carga decide validade ou freio; a leitura do
  aquecimento passou a ser de melhor esforço; falhas de infraestrutura no
  piloto são excluídas e repostas. Os arquivos originais não foram
  alterados.
- **07/12, 21:27:59:** a primeira tentativa de abrir a sessão 1 parou no
  checklist, por worktree suja (`tests/test_blocos_redis.py`). Nada foi
  medido. O arquivo foi commitado (`7153737`) e a sessão foi aberta às 21:37.
- **Sessões 2 e 4:** uma rodada inválida em cada uma, pela guarda do relógio
  da VM (seção 5 do protocolo). O BLOCO RE indicou 1 bloco extra para
  L-QEMU e 1 para L-DVMM.
- **08/12, 13:09:** o bloco extra do L-QEMU (`redis-extra-L-QEMU-1`, semente
  20270122) foi bloqueado pelo gate do baseline de sessão: a dispersão da CPU
  total e a média da CPU lógica mais ocupada ficaram acima do limite. Nenhuma
  rodada foi medida. Como num bloco extra a 1ª reprovação já para (DR6), a
  equipe decidiu não executar blocos extras, nem para L-QEMU nem para
  L-DVMM. As condições L-QEMU N=4 e L-DVMM N=16 ficaram com 29 rodadas
  válidas.
