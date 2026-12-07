# Relatório preliminar — campanha Sysbench (Linux): L-DVMM vs L-QEMU

**Situação:** preliminar, para revisão da equipe e do revisor. Ainda não é texto do TCC.
**Data:** 07/12/2026.

Rótulo usado neste relatório:
- **[R]** = [RESULTADO, gerado por `scripts/analise_sysbench.py`, commit `3120295`]. Os arquivos estão em `resultados/sysbench/` (commit `1ed70e2`).
- Os números de cada tabela marcada com [R] vêm de `tabelas.md` e dos CSV dessa pasta, sem edição manual.
- Hipóteses levam o rótulo **[HIPÓTESE]**. Nenhuma afirmação causal vai além do que os dados mostram.

## 1. O que foi analisado

- **Dados:**
  - 4 sessões oficiais em `dados/oficial/testes_basicos/`, em ABBA (sessão 1 e 4 = L-DVMM; 2 e 3 = L-QEMU), sementes 20261207–20261210;
  - código de coleta no commit `1935767` (tag `campanha-sysbench-concluida`);
  - cada sessão tem 15 blocos aleatorizados de N = 1, 4, 16, 64, e a unidade experimental é a rodada.
- **Conferência antes da análise:**
  - `sha256sum -c` passou nas 4 sessões;
  - o verificador independente (`scripts/verificar_agregado_independente.py`) passou nas 240 rodadas, com divergência máxima de 0,000000;
  - o script de análise recalcula o EPS dos logs brutos e confere, em toda rodada, que a média dos 60 agregados é igual à soma das médias por worker (diferença máxima de 0,0).
- **Plano seguido** (`protocolo/PROTOCOLO_SYSBENCH.md`):

| Linhas do protocolo | Item do plano | Como foi implementado |
|---|---|---|
| 142–143 | Métrica primária: EPS agregado (média dos 60 agregados 11–70). Secundária: EPS por worker | `eps_da_rodada()`: soma por índice dos N workers, média dos 60; por worker = agregado/N |
| 144–147 | RQ3: CPU total, CPU por CPU lógica, RAM disponível mín./média, swap, na janela de carga +10 s a +70 s, e delta vs baseline da rodada | `janela_host()` / `metricas_host()`: amostras periódicas com monotonic em (início+10 s, início+70 s] a partir do evento `janela_carga_inicio` (60 amostras em todas as 240 rodadas); delta = janela − `baseline_host.json`/`baseline_rodada` |
| 148–149, 303–304 | L-DVMM vs L-QEMU em cada N, Holm k = 4 por métrica | `tabela_comparacoes()` + `holm()` |
| 150–152 | Média, DP, mediana, IC 95% bootstrap por rodada (semente fixa), diferença com IC, diferença relativa %, Welch e Mann-Whitney secundários | `resumo()`, `comparar()`: bootstrap percentil, 10.000 reamostragens, semente 20261206 + rótulo da estimativa; diferença = L-DVMM − L-QEMU, relativa a L-QEMU |
| 153–156 | Sessão como bloco: médias por sessão, efeito de sessão/ordem | `tabela_sessoes()`: só descritivo (sessão 1 vs 4; 2 vs 3) |
| 157–160 | Dados = `dados/oficial/`, identificados por `categoria: "oficial"` | `descobrir_sessoes()` |
| 305–306 | RQ4: tendência em N de 1 a 64, descritiva, com IC por nível | `tabela_rq4()`: razão de médias em relação ao N=1 do mesmo backend, IC bootstrap |
| D7 | Nenhuma exclusão por resultado | `rodadas.csv` lista as 240 rodadas; só uma rodada tecnicamente inválida sairia das estatísticas (não houve nenhuma) |

- **Não feito:** o modelo misto (linha 156) é só exploratório e não foi rodado.

## 2. Contagem [R]

| Backend | N=1 | N=4 | N=16 | N=64 | Total |
|---|---|---|---|---|---|
| L-DVMM (sessões 1 e 4) | 30 | 30 | 30 | 30 | 120 |
| L-QEMU (sessões 2 e 3) | 30 | 30 | 30 | 30 | 120 |

As 240 rodadas são válidas e não há nenhuma inválida. A D21 não foi acionada: não houve continuação nem bloco extra.

## 3. Métrica primária: EPS agregado (eventos/s) [R]

| N | L-DVMM: média [IC 95%] | L-QEMU: média [IC 95%] | Diferença [IC 95%] | Dif. rel. % [IC 95%] | Welch p (Holm) | MW p (Holm) |
|---|---|---|---|---|---|---|
| 1 | 3.251,0 [3.248,7; 3.252,4] | 3.249,4 [3.246,0; 3.251,6] | 1,6 [−1,8; 5,5] | 0,05 [−0,06; 0,17] | 0,409 | 0,088 |
| 4 | 11.708,0 [11.668,6; 11.748,7] | 11.631,5 [11.577,6; 11.685,4] | 76,5 [9,2; 143,5] | 0,66 [0,08; 1,24] | 0,083 | 0,048 |
| 16 | 11.456,5 [11.405,8; 11.507,4] | 11.361,2 [11.308,1; 11.415,3] | 95,3 [20,5; 169,3] | 0,84 [0,18; 1,50] | 0,063 | 0,016 |
| 64 | 11.030,6 [10.981,5; 11.078,3] | 10.945,3 [10.891,9; 10.999,8] | 85,2 [14,3; 158,1] | 0,78 [0,13; 1,45] | 0,083 | 0,020 |

As colunas de p já trazem a correção de Holm. DP, mediana e os p sem correção estão em `tabelas.md` e `comparacoes_backend.csv`.

O que os dados mostram:
- **N=1:** a diferença entre os backends é de 0,05 %, e o IC contém o zero.
- **N=4, 16 e 64:** o L-DVMM tem média de 0,66 a 0,84 % maior que o L-QEMU, e o IC bootstrap da diferença não contém o zero.
- **Testes:**
  - Welch com Holm não passa de 0,05 em nenhum N (0,063 a 0,083);
  - Mann-Whitney com Holm fica abaixo de 0,05 em N = 4, 16 e 64.
  - Pelo plano, os testes são secundários.
- **Sessões:** a diferença entre as duas sessões do **mesmo** backend (1,8 a 2,6 % em N ≥ 4, seção 7) é maior que a diferença entre os backends (0,7 a 0,8 %). Por isso, a diferença entre backends deve ser lida com a ressalva da seção 9.

Figuras:
- `fig_eps_agregado.png` / `.svg`;
- `fig_diferenca_eps.png` / `.svg` (diferença relativa com IC);
- `fig_eps_por_worker.png` / `.svg`.

## 4. Métrica secundária: EPS por worker (eventos/s) [R]

| N | L-DVMM | L-QEMU |
|---|---|---|
| 1 | 3.251,0 [3.248,8; 3.252,4] | 3.249,4 [3.245,9; 3.251,5] |
| 4 | 2.927,0 [2.917,1; 2.937,3] | 2.907,9 [2.894,5; 2.921,3] |
| 16 | 716,0 [712,9; 719,1] | 710,1 [706,8; 713,4] |
| 64 | 172,4 [171,6; 173,1] | 171,0 [170,2; 171,9] |

Dentro de cada N, a diferença relativa e os p-valores são os mesmos do EPS agregado, porque o EPS por worker é o agregado dividido pelo mesmo N.

## 5. RQ4: tendência em N, em relação ao N=1 do mesmo backend [R]

| N | L-DVMM: escala do agregado | L-DVMM: eficiência por worker | L-QEMU: escala do agregado | L-QEMU: eficiência por worker |
|---|---|---|---|---|
| 1 | 1,000 | 1,000 | 1,000 | 1,000 |
| 4 | 3,601 [3,589; 3,614] | 0,900 [0,897; 0,903] | 3,580 [3,563; 3,597] | 0,895 [0,891; 0,899] |
| 16 | 3,524 [3,508; 3,539] | 0,220 [0,219; 0,221] | 3,496 [3,480; 3,514] | 0,219 [0,217; 0,220] |
| 64 | 3,393 [3,378; 3,408] | 0,053 [0,053; 0,053] | 3,368 [3,352; 3,386] | 0,053 [0,052; 0,053] |

Os dois backends têm o mesmo formato:
- o EPS agregado sobe de N=1 para N=4 (×3,58–3,60);
- depois cai pouco, até ×3,37–3,39 em N=64;
- a eficiência por worker cai para cerca de 1/N a partir de N=4.

[HIPÓTESE] Isso é compatível com a VM do Docker ter 4 vCPU: a partir de N=4, os workers dividem os mesmos 4 vCPU. A queda de N=4 para N=64 (cerca de 6 %) pode vir do custo de escalonar mais processos. Os dados não testam essa causa.

Figura: `fig_eficiencia_worker.png` / `.svg`.

## 6. RQ3: host na janela de carga [R]

### 6.1 CPU total do host (%) e delta em relação ao baseline da rodada (p.p.)

| N | L-DVMM: CPU | L-QEMU: CPU | Dif. CPU [IC] (Welch p Holm) | L-DVMM: delta | L-QEMU: delta | Dif. delta [IC] (Welch p Holm) |
|---|---|---|---|---|---|---|
| 1 | 8,65 | 8,66 | −0,01 [−0,05; 0,03] (0,729) | 7,85 | 8,14 | −0,28 [−0,40; −0,15] (<0,001) |
| 4 | 33,59 | 33,65 | −0,06 [−0,12; 0,00] (0,121) | 32,85 | 33,08 | −0,24 [−0,34; −0,10] (<0,001) |
| 16 | 33,58 | 33,63 | −0,05 [−0,08; −0,01] (0,064) | 32,76 | 33,15 | −0,40 [−0,52; −0,31] (<0,001) |
| 64 | 33,61 | 33,67 | −0,05 [−0,10; −0,01] (0,105) | 32,80 | 33,15 | −0,34 [−0,48; −0,24] (<0,001) |

- A CPU total do host fica perto de 8,65 % em N=1 e de 33,6 % em N ≥ 4, nos dois backends.
- [HIPÓTESE] Os valores ficam próximos de 1/12 e 4/12 das 12 CPUs lógicas, o que é compatível com 1 vCPU e com os 4 vCPU da VM ocupados.
- O delta em relação ao baseline é 0,24 a 0,40 p.p. menor no L-DVMM, com p < 0,001 depois de Holm. O baseline de 20 s da rodada é mais alto no L-DVMM, e é isso que produz essa diferença no delta.

A CPU lógica mais ocupada e a média de cada CPU lógica estão em `tabelas.md` e `cpu_logica.csv`. Nenhuma comparação dessa métrica fica abaixo de 0,05 depois de Holm.

Figura: `fig_cpu_host.png` / `.svg`.

### 6.2 RAM disponível do host (MiB)

| N | L-DVMM: mínima | L-QEMU: mínima | Dif. [IC] (Welch p Holm) | L-DVMM: delta da média | L-QEMU: delta da média |
|---|---|---|---|---|---|
| 1 | 7.037,2 | 6.877,2 | 160,0 [50,7; 260,3] (0,012) | 18,1 [5,7; 30,5] | −6,9 [−10,1; −3,6] |
| 4 | 7.030,2 | 6.874,7 | 155,5 [52,8; 249,3] (0,012) | −19,4 [−29,9; −9,4] | −9,5 [−15,6; −4,2] |
| 16 | 6.899,2 | 6.842,1 | 57,1 [−7,9; 124,4] (0,109) | −131,0 [−149,8; −112,1] | −15,0 [−18,5; −11,0] |
| 64 | 6.407,9 | 6.825,1 | −417,1 [−501,6; −332,3] (<0,001) | −719,4 [−749,1; −692,6] | −94,8 [−174,3; −40,0] |

- No L-DVMM, a RAM disponível do host cai com N: o delta da média vai de +18 MiB em N=1 a −719 MiB em N=64.
- No L-QEMU, a queda é menor: o delta vai de −7 a −95 MiB.
- Em N=64, a RAM mínima do L-DVMM fica 417 MiB abaixo da do L-QEMU.
- Em N=1 e N=4, a RAM mínima do L-DVMM fica cerca de 160 MiB acima da do L-QEMU. Esse nível de partida também varia entre as sessões do L-DVMM (seção 7).
- [HIPÓTESE] A memória dos containers pode ser contabilizada de forma diferente no host em cada backend (memória da VM entregue ao host sob demanda ou já reservada). Os dados não mostram o mecanismo.
- A diferença relativa (%) dos **deltas** não deve ser usada, porque o denominador (o delta do L-QEMU) fica perto de zero. Ela aparece nos CSV só porque o plano pede a diferença relativa para todas as métricas.

Figura: `fig_ram_host.png` / `.svg`.

### 6.3 Swap

O swap-in e o swap-out na janela de carga foram 0 páginas em todas as 240 rodadas, nos dois backends. Por isso não há teste aplicável [R].

## 7. Sessão como bloco (descritivo, sem teste) [R]

| N | Sessão 1 (L-DVMM) | Sessão 4 (L-DVMM) | 4 − 1 (%) | Sessão 2 (L-QEMU) | Sessão 3 (L-QEMU) | 3 − 2 (%) |
|---|---|---|---|---|---|---|
| 1 | 3.250,0 | 3.252,0 | 0,06 | 3.251,4 | 3.247,4 | −0,12 |
| 4 | 11.601,3 | 11.814,8 | 1,84 | 11.491,0 | 11.772,0 | 2,45 |
| 16 | 11.320,1 | 11.592,8 | 2,41 | 11.215,8 | 11.506,6 | 2,59 |
| 64 | 10.908,8 | 11.152,4 | 2,23 | 10.819,3 | 11.071,4 | 2,33 |

Os valores são a média do EPS agregado por sessão, com 15 rodadas em cada.

- Em N ≥ 4, a segunda sessão de cada backend tem EPS 1,8 a 2,6 % maior que a primeira.
- Em N=1, as sessões ficam iguais (diferença de 0,1 % ou menos).
- Em ordem cronológica, o EPS em N=64 foi 10.908,8 (S1), 10.819,3 (S2), 11.071,4 (S3) e 11.152,4 (S4). Ele tende a subir ao longo da noite, com exceção da S2.
- A RAM disponível média do L-DVMM foi 232 a 332 MiB menor na sessão 4 que na sessão 1 (`sessoes_diferencas.csv`).
- [HIPÓTESE] Uma condição do notebook que mudou ao longo da noite pode explicar o padrão de sessão, por exemplo a temperatura ambiente ou o comportamento térmico e de potência. A frequência e a temperatura não foram amostradas (D22), então isso não pode ser verificado.

## 8. Skew de início, como limitação [R]

| Backend | N=4: mín. / mediana / máx. (ms) | N=16 | N=64 |
|---|---|---|---|
| L-DVMM | 0,27 / 1,96 / 5,71 | 7,81 / 17,01 / 35,29 | 122,57 / 206,81 / 451,72 |
| L-QEMU | 0,81 / 2,71 / 7,29 | 8,51 / 19,41 / 39,12 | 54,48 / 245,92 / 467,81 |

- Em N=1, o skew é 0, porque há um único worker.
- No Sysbench, o skew só é registrado e não é critério de validade.
- Em N=64, o skew máximo (cerca de 0,45 s) passa da faixa de "≈0,1–0,25 s" citada na emenda 3 (seção 10.2), que veio do piloto com 1 rodada.
- A janela 11–70 é contada pelo índice de cada worker. Com um skew de até 0,47 s, os workers não cobrem exatamente o mesmo intervalo de tempo real.

## 9. Limitações

Do protocolo (seção 7, linhas 164–178, e D22):
- **Um único notebook** e só 2 sessões por backend. Em ABBA, a sessão e o backend ficam parcialmente confundidos.
- **Janela do host** não alinhada ao segundo: o alinhamento de cerca de 1 s com a carga não foi demonstrado.
- **Proteções e declarações:**
  - o `systemd-inhibit` não protege contra firmware ou bateria crítica;
  - o Resource Saver é declarado pela operadora (com print), não verificado pelo programa;
  - a aprovação da calibração é rastreabilidade, não autenticação;
  - a identificação do backend usa processos e descritores KVM (consistência, não identificação oficial).
- **D22:** frequência e temperatura da CPU não foram amostradas. A hipótese térmica e de potência (inclusive a queda de EPS em cerca de s51–61 no piloto L-QEMU N=1) continua aberta e só pode ser discutida qualitativamente.
- **Incidente Docker de 04/12** (VirtualBox usando `/dev/kvm`): contaminou um piloto e não afeta os dados oficiais.

Vistas nos dados desta campanha:
- **Efeito de sessão maior que o efeito de backend.** No EPS agregado com N ≥ 4, a variação entre as duas sessões do mesmo backend (1,8–2,6 %) é cerca de 3 vezes a diferença entre backends (0,7–0,8 %).
  - Os IC e os testes tratam as 30 rodadas como independentes e não levam em conta o agrupamento por sessão.
  - Com só 2 sessões por backend, não há como estimar a variância entre sessões com precisão.
  - A diferença de 0,7–0,8 % entre backends, portanto, **não deve ser apresentada como robusta**.
- **Skew real:** a mediana em N=64 é de 207–246 ms e o máximo de 452–468 ms (seção 8), acima da faixa do piloto.
- **Calibração (gate) em duas tentativas no L-DVMM:**
  - o K=8 de "ensaio" de 05/12 não foi usado (D4);
  - a tentativa 1 do L-DVMM (06/12 12h21) foi **reprovada** (LOO 1/8), com a hipótese de que a tela escureceu ou bloqueou durante a espera;
  - depois dela foram aplicadas a mitigação de tela (emenda 2) e a tentativa 2 (06/12 17h25), aprovada com LOO 0/8;
  - o L-QEMU foi aprovado na 1ª tentativa (LOO 0/8);
  - as duas tentativas do L-DVMM estão no pacote de arquivo.
- **Escopo e definições:**
  - N=128 ficou fora do desenho oficial (emenda 3, D24). Só há 1 rodada exploratória por backend, e a do L-DVMM foi inválida;
  - os deltas de swap são 0 em toda a campanha, então o swap não diferencia os backends nestas condições;
  - a diferença relativa dos deltas (RAM e CPU) não é interpretável, porque o denominador fica perto de zero.
- **Escolhas da análise:**
  - a janela do host começa no evento `janela_carga_inicio`, registrado antes da liberação da barreira; o comando de liberação levou de 52 a 140 ms (`barreira_liberada` em `eventos_host.csv`; máximo de 140 ms em N=64);
  - o IC bootstrap é percentil e é por rodada;
  - a diferença relativa usa o L-QEMU como referência.

## 10. Reprodução

Com o repositório no commit `3120295` ou em um commit posterior que não mude `scripts/analise_sysbench.py`:

```bash
cd ~/docker-vmm && python3 scripts/analise_sysbench.py --saida /tmp/reproducao_sysbench
```

- É preciso ter os dados brutos em `dados/oficial/testes_basicos/`, que estão no pacote `~/arquivo_campanha_sysbench_20261207/`.
- A saída é determinística: CSV e SVG saem idênticos byte a byte, exceto a data em `metadados.json` e `tabelas.md`.
- Versões usadas: Python 3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7 (em `metadados.json`).
