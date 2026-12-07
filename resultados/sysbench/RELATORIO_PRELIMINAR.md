# Relatório preliminar — campanha Sysbench (Linux): L-DVMM vs L-QEMU

**Situação:** preliminar, para revisão da equipe e do revisor. Ainda não é texto do TCC.
**Data:** 07/12/2026.

Rótulo usado neste relatório:
- **[R]** = [RESULTADO, gerado por `scripts/analise_sysbench.py`, commit `3120295`]. Os arquivos estão em `resultados/sysbench/` (commit `1ed70e2`).
- Os números de cada tabela marcada com [R] vêm de `tabelas.md` e dos CSV dessa pasta, sem edição manual.
- **[E]** = [RESULTADO EXPLORATÓRIO, não pré-registrado, gerado por `scripts/analise_sysbench_exploratoria.py`, commit `1ae6963`]. Os arquivos estão em `resultados/sysbench/exploratoria/` (commit `c124bc0`). Os números que já existiam na versão `87e1eee` não mudaram. Esses números ficam só na seção 11 e não substituem a análise primária.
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

- **Não feito:** o modelo misto (linha 156) é só exploratório e não foi rodado, porque o `statsmodels` não está instalado (seção 11.4).

## 2. Contagem [R]

| Backend | N=1 | N=4 | N=16 | N=64 | Total |
|---|---|---|---|---|---|
| L-DVMM (sessões 1 e 4) | 30 | 30 | 30 | 30 | 120 |
| L-QEMU (sessões 2 e 3) | 30 | 30 | 30 | 30 | 120 |

As 240 rodadas são válidas e não há nenhuma inválida. A D21 não foi acionada: não houve continuação nem bloco extra.

## 3. Métrica primária: EPS agregado (eventos/s) [R]

| N | L-DVMM: média [IC 95%] | L-QEMU: média [IC 95%] | Diferença [IC 95%] | Dif. rel. % [IC 95%] | Welch p (Holm) | MW p (Holm, sensibilidade) |
|---|---|---|---|---|---|---|
| 1 | 3.251,0 [3.248,7; 3.252,4] | 3.249,4 [3.246,0; 3.251,6] | 1,6 [−1,8; 5,5] | 0,05 [−0,06; 0,17] | 0,409 | 0,088 |
| 4 | 11.708,0 [11.668,6; 11.748,7] | 11.631,5 [11.577,6; 11.685,4] | 76,5 [9,2; 143,5] | 0,66 [0,08; 1,24] | 0,083 | 0,048 |
| 16 | 11.456,5 [11.405,8; 11.507,4] | 11.361,2 [11.308,1; 11.415,3] | 95,3 [20,5; 169,3] | 0,84 [0,18; 1,50] | 0,063 | 0,016 |
| 64 | 11.030,6 [10.981,5; 11.078,3] | 10.945,3 [10.891,9; 10.999,8] | 85,2 [14,3; 158,1] | 0,78 [0,13; 1,45] | 0,083 | 0,020 |

- **Multiplicidade:** os IC 95% bootstrap desta tabela **não são corrigidos** para as 4 comparações (uma por N). Só os p-valores trazem a correção de Holm. Como sensibilidade, a seção 11.1 mostra o IC de Bonferroni (98,75 %) da diferença relativa.
- DP, mediana e os p sem correção estão em `tabelas.md` e `comparacoes_backend.csv`.

O que os dados mostram:
- **N=1:** a diferença entre os backends é de 0,05 %, e o IC contém o zero.
- **N=4, 16 e 64:** o L-DVMM tem média de 0,66 a 0,84 % maior que o L-QEMU. O IC 95% da diferença, sem correção para as 4 comparações, não contém o zero. Com Bonferroni (seção 11.1), o IC contém o zero em N=4 e N=64, e em N=16 o limite inferior fica em 0,01 %.
- **Testes:** pelo plano, os testes são secundários.
  - **Nenhum Welch ajustado por Holm ficou abaixo de 0,05** (0,063 a 0,083).
  - O Mann-Whitney é só análise de sensibilidade no plano congelado. Os valores dele ficam na tabela, mas não são tratados como achado.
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
- a partir de N=4, a eficiência por worker cai quase na proporção de 4/N, porque os N workers dividem os 4 vCPU da VM (seção 11.5b).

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
- Em ordem cronológica, o EPS em N=64 foi 10.908,8 (S1), 10.819,3 (S2), 11.071,4 (S3) e 11.152,4 (S4). Ele tende a subir ao longo da noite, com exceção da S2. A seção 11.3 (exploratória) mostra que o padrão é de nível por sessão (S1 e S2 mais baixas, S3 e S4 mais altas), sem inclinação clara dentro de cada sessão.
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
- **Carryover de RAM no L-DVMM:** depois de uma rodada com N=64, o baseline da rodada seguinte começa cerca de 216 MiB mais baixo (seção 11.5). Por isso, o delta de RAM de uma rodada, medido em relação ao baseline da própria rodada, depende do N da rodada anterior.
  - A ordem aleatorizada espalha esse efeito entre os N, mas não o equilibra exatamente.
  - Como sensibilidade, a seção 11.5 usa a RAM mínima absoluta e o delta em relação ao baseline de sessão. A conclusão de RAM se mantém, mas o tamanho da diferença em N=64 depende da referência (−354 a −625 MiB).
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
- **Análises exploratórias (seção 11):** não foram pré-registradas e foram escolhidas depois de ver os resultados primários. Servem para entender a robustez e não mudam a conclusão primária.
- **Escolhas da análise:**
  - a janela do host começa no evento `janela_carga_inicio`, registrado antes da liberação da barreira; o comando de liberação levou de 52 a 140 ms (`barreira_liberada` em `eventos_host.csv`; máximo de 140 ms em N=64);
  - o IC bootstrap é percentil e é por rodada;
  - a diferença relativa usa o L-QEMU como referência.

## 10. Reprodução (análise primária)

Com o repositório no commit `3120295` ou em um commit posterior que não mude `scripts/analise_sysbench.py`:

```bash
cd ~/docker-vmm && python3 scripts/analise_sysbench.py --saida /tmp/reproducao_sysbench
```

- É preciso ter os dados brutos em `dados/oficial/testes_basicos/`, que estão no pacote `~/arquivo_campanha_sysbench_20261207/`.
- A saída é determinística: CSV e SVG saem idênticos byte a byte, exceto a data em `metadados.json` e `tabelas.md`.
- Versões usadas: Python 3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7 (em `metadados.json`).

## 11. Análises exploratórias (não pré-registradas) [E]

Esta seção foi pedida depois da revisão da análise primária. **Nada aqui faz parte do plano congelado.** As tabelas e figuras das seções 2 a 8 não mudaram. Todas as tabelas desta seção são **exploratórias (não pré-registradas)**. As versões completas, com IC, estão em `exploratoria/tabelas_exploratorias.md` e nos CSV da mesma pasta.

### 11.1 Multiplicidade: IC de Bonferroni da diferença relativa do EPS agregado — exploratória (não pré-registrada) [E]

| N | Dif. rel. (%) | IC 95% sem correção (= seção 3) | IC 98,75% (Bonferroni, 4 comparações) |
|---|---|---|---|
| 1 | 0,05 | [−0,06; 0,17] | [−0,08; 0,21] |
| 4 | 0,66 | [0,08; 1,24] | [−0,08; 1,40] |
| 16 | 0,84 | [0,18; 1,50] | [0,01; 1,66] |
| 64 | 0,78 | [0,13; 1,45] | [−0,08; 1,63] |

- Os dois IC saem das **mesmas** 10.000 reamostragens. O IC 95% bate com o primário nas 44 comparações (11 métricas × 4 N), e um teste automático confere essa propriedade em dados sintéticos.
- Com a correção, o IC contém o zero em N=1, 4 e 64. Em N=16 ele quase toca o zero.

### 11.2 Efeito de sessão — exploratória (não pré-registrada) [E]

**Média por sessão** (15 rodadas por célula; o IC 95% de cada média está em `tabelas_exploratorias.md`, E2):

| N | Métrica | S1 L-DVMM | S2 L-QEMU | S3 L-QEMU | S4 L-DVMM |
|---|---|---|---|---|---|
| 1 | EPS agregado | 3.250,0 | 3.251,4 | 3.247,4 | 3.252,0 |
| 4 | EPS agregado | 11.601,3 | 11.491,0 | 11.772,0 | 11.814,8 |
| 16 | EPS agregado | 11.320,1 | 11.215,8 | 11.506,6 | 11.592,8 |
| 64 | EPS agregado | 10.908,8 | 10.819,3 | 11.071,3 | 11.152,4 |
| 1 | CPU host (%) | 8,63 | 8,62 | 8,69 | 8,67 |
| 4 | CPU host (%) | 33,52 | 33,61 | 33,69 | 33,65 |
| 16 | CPU host (%) | 33,56 | 33,62 | 33,65 | 33,61 |
| 64 | CPU host (%) | 33,57 | 33,64 | 33,69 | 33,66 |
| 1 | RAM: delta da média (MiB) | 20,0 | −3,5 | −10,3 | 16,2 |
| 4 | RAM: delta da média (MiB) | −30,0 | −4,8 | −14,2 | −8,7 |
| 16 | RAM: delta da média (MiB) | −113,9 | −16,3 | −13,7 | −148,2 |
| 64 | RAM: delta da média (MiB) | −719,6 | −98,8 | −90,7 | −719,2 |
| 1 | RAM mínima (MiB) | 7.150,2 | 6.838,3 | 6.916,2 | 6.924,2 |
| 4 | RAM mínima (MiB) | 7.199,5 | 6.850,9 | 6.898,5 | 6.860,9 |
| 16 | RAM mínima (MiB) | 7.031,6 | 6.837,2 | 6.847,0 | 6.766,7 |
| 64 | RAM mínima (MiB) | 6.554,1 | 6.819,8 | 6.830,3 | 6.261,7 |

**Diferença entre as sessões do mesmo backend (2ª − 1ª)**, com IC 95% bootstrap (E3):
- **EPS agregado, N ≥ 4:**
  - L-DVMM (S4 − S1): +1,84 % [1,65; 2,08], +2,41 % [2,16; 2,66] e +2,23 % [1,82; 2,56];
  - L-QEMU (S3 − S2): +2,45 % [2,09; 2,81], +2,59 % [2,38; 2,81] e +2,33 % [1,68; 2,83].
  - Em N=1, a diferença fica entre −0,12 % e +0,06 %.
- **CPU do host:** de 0,03 a 0,13 p.p. entre sessões.
- **RAM, delta da média em N=64:** muda 0,4 MiB no L-DVMM (−719,6 e −719,2) e 8,2 MiB no L-QEMU.
- **RAM mínima (valor absoluto):** no L-DVMM ela muda 226 a 339 MiB entre S1 e S4. O nível de partida da RAM varia por sessão, e por isso o **delta** é a medida de RAM mais estável.

**L-DVMM − L-QEMU por estimativas que usam a sessão — EPS agregado — exploratória (não pré-registrada)** [E]

| N | ABBA: média(S1,S4) − média(S2,S3), % [IC 95%] | Par S1 − S2, % [IC 95%] | Par S4 − S3, % [IC 95%] | Sessão como unidade (gl = 2), % [IC 95%] |
|---|---|---|---|---|
| 1 | 0,05 [−0,05; 0,17] | −0,04 [−0,18; 0,05] | 0,14 [0,02; 0,35] | 0,05 [−0,25; 0,35] |
| 4 | 0,66 [0,46; 0,86] | 0,96 [0,77; 1,14] | 0,36 [0,01; 0,73] | 0,66 [−5,87; 7,19] |
| 16 | 0,84 [0,67; 1,00] | 0,93 [0,78; 1,08] | 0,75 [0,46; 1,04] | 0,84 [−6,71; 8,39] |
| 64 | 0,78 [0,43; 1,10] | 0,83 [0,18; 1,39] | 0,73 [0,42; 1,03] | 0,78 [−6,11; 7,67] |

Como ler esta tabela:
- **Mesma estimativa pontual da seção 3.** Cada sessão tem 15 rodadas por N, então a estimativa ABBA é idêntica à diferença primária. Ela cancela uma tendência linear no tempo e também um salto de nível entre a 1ª metade da campanha (S1, S2) e a 2ª (S3, S4), porque cada backend tem uma sessão em cada metade.
- **O que muda é a incerteza.**
  - O IC "ABBA" reamostra rodadas dentro de cada sessão. Ele ainda trata as sessões como fixas e não inclui a variação entre sessões.
  - A coluna "sessão como unidade" usa as 4 médias de sessão como observações. O IC fica em cerca de ±6 a ±8 %, porque o desvio-padrão entre sessões do mesmo backend é de 175 a 199 eventos/s em N ≥ 4, contra uma diferença de 76 a 95. Com só 2 sessões por backend (gl = 2), essa variância é mal estimada e a inferência é fraca.
- **Sinal consistente nos pares de posições vizinhas:** nos dois pares (S1 vs S2 e S4 vs S3), o L-DVMM ficou à frente em N ≥ 4, com +0,36 a +0,96 %.
- **Degrau entre as metades da campanha:** média(S3, S4) − média(S1, S2) = +2,14 % [1,94; 2,35] em N=4, +2,50 % [2,33; 2,67] em N=16 e +2,28 % [1,92; 2,59] em N=64 (E4b). Em N=1 o degrau é de −0,03 %.
  - O ABBA equilibra esse degrau: cada backend tem uma sessão em cada metade (L-DVMM em S1 e S4; L-QEMU em S2 e S3), então ele não entra na diferença entre backends.
- **Mesmo assim, não há robustez estatística:** nenhum Welch com Holm ficou abaixo de 0,05 (seção 3), e com a sessão como unidade o IC inclui o zero em todos os N. A consistência do sinal é compatível com uma diferença pequena a favor do L-DVMM, mas com 2 sessões por backend o desenho não a separa da variação entre sessões.
- **CPU do host:** pela estimativa ABBA, o L-DVMM fica 0,05 a 0,06 p.p. abaixo em N ≥ 4. Com a sessão como unidade, o IC vai de cerca de −1 % a +1 %. A conclusão continua sendo de CPU equivalente.

### 11.3 Tendência no tempo — exploratória (não pré-registrada) [E]

Inclinação do EPS agregado contra as horas desde a 1ª rodada da sessão, com IC 95% t e gl = 13. Os valores estão em % da média da sessão por hora; cada sessão durou cerca de 2 h.

| Sessão | N=4: %/h [IC 95%] | N=64: %/h [IC 95%] |
|---|---|---|
| S1 L-DVMM (17h58–20h06) | 0,06 [−0,08; 0,20] | −0,40 [−0,95; 0,16] |
| S2 L-QEMU (20h42–22h53) | −0,27 [−0,53; 0,00] | −0,76 [−1,56; 0,04] |
| S3 L-QEMU (23h11–01h22) | 0,08 [−0,47; 0,62] | 0,36 [−0,07; 0,79] |
| S4 L-DVMM (01h49–03h58) | 0,29 [−0,06; 0,63] | −0,13 [−0,44; 0,19] |

- **Dentro da sessão:** nenhuma das 16 inclinações (4 sessões × 4 N, em `tendencia_inclinacoes.csv`) tem IC que exclua o zero. A da S2 em N=4 encosta no zero (limite superior +0,00001 %/h). Os sinais também variam entre as sessões.
- **Entre as sessões:** a mudança aparece entre a S2 (fim às 22h53) e a S3 (início às 23h11). As sessões S1 e S2 ficam num nível e S3 e S4 em outro, de 2,1 a 2,5 % acima em N ≥ 4 (seção 11.2; figuras `fig_tendencia_horario` e `fig_tendencia_ordem`).
- [HIPÓTESE] Cada sessão começa com um reboot (D18). Um nível diferente por boot, ou uma condição ambiente que mudou entre 23h e 4h (temperatura da sala, estado térmico ou de potência do notebook), é compatível com esse padrão. Frequência e temperatura não foram amostradas (D22), então isso **não é testável** com estes dados.

Figuras: `exploratoria/fig_tendencia_ordem.png` / `.svg` e `exploratoria/fig_tendencia_horario.png` / `.svg`.

### 11.4 Modelo com sessão — exploratória (não pré-registrada)

- O `statsmodels` **não está instalado** neste notebook e não foi instalado. Por isso, o modelo misto (EPS ~ backend × N + efeito aleatório de sessão) **não foi ajustado**.
- A coluna "sessão como unidade" da seção 11.2 é a alternativa simples. Ela trata a sessão como a unidade de variação, que é o papel do efeito aleatório de sessão no modelo misto. Ela não é igual ao modelo, porque analisa cada N separadamente.
- Mesmo com o modelo, só haveria 2 sessões por backend. A variância entre sessões seria mal estimada, e a inferência sobre o backend continuaria fraca.

### 11.5 RAM disponível do host (RQ3) — exploratória (não pré-registrada) [E]

**A queda se repete nas duas sessões?** Sim.
- No L-DVMM, o delta da média em N=64 foi −719,6 MiB (S1) e −719,2 MiB (S4).
- No L-QEMU ele ficou pequeno nas duas sessões: −98,8 MiB (S2) e −90,7 MiB (S3).
- Em N=16 o padrão já aparece: −113,9 e −148,2 MiB no L-DVMM, contra −16,3 e −13,7 MiB no L-QEMU.
- Pela estimativa ABBA, a diferença em N=64 é de −624,7 MiB [−690,1; −538,6]. Com a sessão como unidade, ela é de −624,7 MiB [−642,3; −607,1], porque nesse caso as sessões quase não variam.

**Curva típica numa rodada N=64** (`exploratoria/fig_ram_rodada_N64.png` / `.svg`, mediana por segundo das 15 rodadas de cada sessão; tempo contado do início da carga):

| Fase | L-DVMM (S1 e S4) | L-QEMU (S2 e S3) |
|---|---|---|
| Baseline (−33 a −13 s) | 0 | 0 |
| Criação dos containers (cerca de −10 a 0 s) | cai rápido até cerca de −700 MiB | cai cerca de 40–60 MiB |
| Carga (0 a 75 s) | estável perto de −700 MiB | estável perto de −40 MiB |
| Remoção dos containers (75 a 78 s) | sobe para cerca de −330 MiB | desce para cerca de −145 MiB |
| Recuperação (78 a 108 s) | sobe devagar até cerca de −215 MiB | volta para cerca de −40 MiB |

As faixas acima são lidas na figura. Os números exatos da recuperação estão em `ram_recuperacao.csv`:

| Sessão | N | Delta na carga (média) | Delta nos últimos 5 s da recuperação: média [mín.; máx.] | Baseline da rodada seguinte − atual |
|---|---|---|---|---|
| S1 L-DVMM | 64 | −719,6 | −243,2 [−616,8; −153,7] | −216,6 |
| S4 L-DVMM | 64 | −719,2 | −241,2 [−546,2; −121,1] | −216,2 |
| S2 L-QEMU | 64 | −98,8 | −104,0 [−887,4; −23,2] | −101,3 |
| S3 L-QEMU | 64 | −90,7 | −96,5 [−814,5; −13,4] | −89,2 |

**A RAM volta ao nível do baseline na recuperação?**
- **L-DVMM, N=64:** não, em 30 s ela não volta. Cerca de 1/3 da queda continua no fim da recuperação (cerca de −240 MiB), e o baseline da rodada seguinte começa cerca de 216 MiB mais baixo.
  - Depois de rodadas com N ≤ 16, o baseline seguinte do L-DVMM sobe (de +14 a +80 MiB, E6).
  - Isso indica que a memória volta aos poucos, ao longo das rodadas seguintes, e não fica presa de vez.
- **L-QEMU, N=64:** a mediana volta para cerca de −40 MiB. A média no fim da recuperação (cerca de −100 MiB) é puxada por poucas rodadas com quedas grandes (mínimo de −887 MiB).
- **Nos dois backends:** a RAM disponível do baseline cai ao longo de cada sessão (`rodadas.csv`, coluna `ram_disp_media_baseline_mib`). Isso não é exclusivo do L-DVMM.

**Carryover: o delta de uma rodada depende da anterior** (`ram_carryover.csv`, E6b, L-DVMM):
- **N=16:** o delta da média foi de −71,2 MiB quando a rodada anterior tinha N=64 (11 rodadas). Depois de N=1, 4 ou 16, ficou entre −158,6 e −170,7 MiB.
- **N=1:** o delta foi de +49,1 MiB depois de N=64, contra −11,5 MiB depois de N=4.
- **N=64:** o delta ficou entre −693,9 e −722,2 MiB quando a anterior tinha N=1, 4 ou 16. Só 1 rodada teve outra N=64 antes (−599,2 MiB).
- **L-QEMU:** o efeito é menor. Em N=16, por exemplo, o delta foi de −6,0 MiB depois de N=64, contra −16,2 a −20,2 MiB nos outros casos.
- A ordem aleatorizada dentro dos blocos espalha a rodada anterior entre os N, mas não a equilibra exatamente. As contagens de cada combinação estão na tabela E6b.

**Sensibilidade: duas medidas que não usam o baseline da rodada** — exploratória (não pré-registrada) [E]

| N | Mínima absoluta [R]: L-DVMM / L-QEMU / dif. | Delta da média vs. baseline de sessão (60 s): L-DVMM / L-QEMU / dif. [IC 95%] (Welch p Holm) |
|---|---|---|
| 1 | 7.037,2 / 6.877,2 / +160,0 | −827,2 / −1.046,8 / +219,6 [118,5; 310,5] (<0,001) |
| 4 | 7.030,2 / 6.874,7 / +155,5 | −838,8 / −1.051,1 / +212,3 [125,6; 283,1] (<0,001) |
| 16 | 6.899,2 / 6.842,1 / +57,1 | −967,2 / −1.083,9 / +116,6 [69,4; 164,4] (<0,001) |
| 64 | 6.407,9 / 6.825,1 / −417,1 | −1.448,0 / −1.094,3 / −353,7 [−414,1; −285,9] (<0,001) |

A mínima absoluta é a da análise primária (seção 6.2). O delta da mínima em relação à mínima do baseline de sessão dá praticamente os mesmos números (E6c).

**Mudança de N=1 para N=64 dentro de cada backend** (`ram_variacao_N1_N64.csv`, E6d; MiB, com IC 95%):

| Medida | L-DVMM | L-QEMU |
|---|---|---|
| Mínima absoluta | −629,3 [−741,3; −516,7] | −52,2 [−142,7; 14,9] |
| Delta da média vs. baseline da rodada | −737,5 [−769,7; −708,0] | −87,9 [−167,6; −32,9] |
| Delta da média vs. baseline de sessão | −620,8 [−709,4; −537,4] | −47,5 [−134,2; 17,5] |
| Delta da mínima vs. baseline de sessão | −629,3 [−723,3; −542,8] | −52,2 [−136,4; 13,9] |

**A conclusão de RAM se mantém?** Sim, na forma de "o L-DVMM perde muito mais RAM disponível quando N cresce".
- De N=1 para N=64, o L-DVMM perde de 620 a 740 MiB em todas as medidas. O L-QEMU perde de 47 a 88 MiB, e o IC inclui o zero em 3 das 4 medidas.
- Em N=64, o L-DVMM tem menos RAM disponível que o L-QEMU nas três medidas: −625 MiB (delta da rodada), −354 MiB (baseline de sessão) e −417 MiB (mínima absoluta). O tamanho da diferença depende da referência.
- **Níveis absolutos (menos confiáveis):** com poucos containers, as medidas que não usam o baseline da rodada mostram o L-DVMM com **mais** RAM disponível que o L-QEMU (+155 a +220 MiB em N=1 e 4). Essa comparação entre backends junta sessões e boots diferentes: o nível de partida da RAM muda de uma sessão para outra, por exemplo 226 a 339 MiB entre S1 e S4 no L-DVMM (seção 11.2). Por isso ela é menos confiável que a mudança com N dentro de cada backend.
- **Contraste robusto:** é a **mudança** da RAM disponível com N dentro de cada backend. De N=1 para N=64, o L-DVMM perde 620–740 MiB e o L-QEMU perde 47–88 MiB. A conclusão de RAM se apoia nesse contraste: quando N cresce, o L-DVMM reduz muito mais a RAM disponível do host.

[HIPÓTESE] O padrão é compatível com o L-DVMM pedir memória ao host sob demanda quando os containers são criados e devolvê-la aos poucos depois da remoção, enquanto o L-QEMU manteria a memória da VM já ocupada desde o início. A RAM mínima do L-DVMM mais alta em N=1 e N=4 (seção 6.2) também é compatível com isso. Os dados não mostram o mecanismo, e isso não foi verificado na documentação dos backends.

### 11.5b RQ4: escalabilidade em N nos dois backends

As razões em relação ao N=1 e a eficiência por worker estão na análise primária e eram pré-registradas [R] (seção 5, `rq4_tendencia_N.csv`). A variação a partir de N=4 não estava no plano e é exploratória [E] (`rq4_variacao_desde_N4.csv`, E8).

| Medida | L-DVMM | L-QEMU | L-DVMM − L-QEMU |
|---|---|---|---|
| EPS(N=4) / EPS(N=1) [R] | 3,601 [3,589; 3,614] | 3,580 [3,563; 3,597] | — |
| Variação de N=4 para N=16 [E] | −2,15 % [−2,69; −1,59] | −2,32 % [−2,96; −1,67] | +0,18 p.p. [−0,67; 1,01] |
| Variação de N=4 para N=64 [E] | −5,79 % [−6,31; −5,26] | −5,90 % [−6,55; −5,27] | +0,11 p.p. [−0,69; 0,94] |
| Eficiência por worker vs. N=1, N=4 [R] | 0,900 [0,897; 0,903] | 0,895 [0,891; 0,899] | — |
| Eficiência por worker vs. N=1, N=16 [R] | 0,220 [0,219; 0,221] | 0,219 [0,217; 0,220] | — |
| Eficiência por worker vs. N=1, N=64 [R] | 0,053 [0,053; 0,053] | 0,053 [0,052; 0,053] | — |

- **Os dois backends escalam do mesmo jeito.** O EPS agregado sobe cerca de ×3,6 de N=1 para N=4, cai cerca de 2,2–2,3 % até N=16 e 5,8–5,9 % até N=64.
- A diferença entre os backends nessa queda é de 0,1–0,2 p.p., e o IC inclui o zero.
- **A eficiência por worker de 0,220/0,219 (N=16) e 0,053 (N=64) é esperada e não mede sobrecarga.** A VM tem 4 vCPU e cada container roda 1 thread. Com N > 4, cada worker recebe no máximo 4/N da CPU (teto de 0,25 em N=16 e de 0,0625 em N=64), enquanto em N=1 o único worker tem 1 vCPU inteiro.
- **O indicador do custo real de ter mais containers é a variação do EPS agregado a partir de N=4:** −2,15 % (N=16) e −5,79 % (N=64) no L-DVMM; −2,32 % e −5,90 % no L-QEMU.
- A estimativa do revisor (≈ ×3,6 e ≈ −5,8 a −5,9 % de N=4 para 64) está confirmada.

### 11.6 Rascunho da conclusão (para a Sarah e o revisor aprovarem)

> No Sysbench CPU, a diferença de desempenho entre L-DVMM e L-QEMU foi pequena: 0,05 % com 1 container e 0,66 a 0,84 % a favor do L-DVMM com 4, 16 e 64 containers. O sinal foi o mesmo nos dois pares de sessões vizinhas (S1 vs S2 e S4 vs S3: +0,36 a +0,96 %). O degrau de 2,1 a 2,5 % entre a primeira e a segunda metade da campanha não entra nessa comparação, porque no desenho ABBA cada backend tem uma sessão em cada metade. Mesmo assim, a diferença não tem robustez estatística: nenhum teste de Welch ajustado por Holm ficou abaixo de 0,05 (0,063 a 0,083), e com a sessão como unidade (2 por backend) o IC inclui o zero. A escalabilidade foi igual nos dois backends. O EPS agregado com 4 containers foi ×3,60 (L-DVMM) e ×3,58 (L-QEMU) o de 1 container. A eficiência por worker em relação ao N=1 foi de 0,900 e 0,895 em N=4, 0,220 e 0,219 em N=16 e 0,053 nos dois em N=64. Os valores de N=16 e N=64 são esperados e não medem sobrecarga: a VM tem 4 vCPU, e com N > 4 cada worker recebe no máximo 4/N da CPU. O indicador do custo real de ter mais containers é a variação do EPS agregado a partir de N=4: de 4 para 16 containers, ele caiu 2,15 % (L-DVMM) e 2,32 % (L-QEMU); de 4 para 64, caiu 5,79 % e 5,90 % (diferença entre backends de 0,11 p.p., IC 95% de −0,69 a 0,94). A CPU do host foi equivalente (diferença de até 0,06 p.p., em torno de 33,6 % com 4 ou mais containers). A RAM disponível do host foi a única métrica com diferença grande e reprodutível, e o contraste robusto é a mudança da RAM com N dentro de cada backend. De 1 para 64 containers, o L-DVMM perdeu de 620 a 740 MiB de RAM disponível, conforme a medida (mínima absoluta, ou delta em relação ao baseline da rodada ou da sessão), contra 47 a 88 MiB no L-QEMU. O resultado se repetiu nas duas sessões de cada backend: com 64 containers, o delta foi de −719,6 e −719,2 MiB no L-DVMM e de −98,8 e −90,7 MiB no L-QEMU. Conclusão de RAM: quando o número de containers cresce, o L-DVMM reduz muito mais a RAM disponível do host que o L-QEMU. Os níveis absolutos entre backends são menos confiáveis, porque comparam sessões e boots diferentes. Um exemplo é o L-DVMM com 155 a 220 MiB a mais com 1 ou 4 containers. Por isso a conclusão não se apoia neles. Depois de uma rodada com 64 containers, só parte da memória voltou nos 30 s de recuperação: o baseline da rodada seguinte começou cerca de 216 MiB mais baixo. Esses resultados valem para um único notebook, uma VM de 4 vCPU e uma carga só de CPU.

## 12. Reprodução (análises exploratórias)

```bash
cd ~/docker-vmm && python3 scripts/analise_sysbench_exploratoria.py --saida /tmp/reproducao_exploratoria
```

- Usa os mesmos dados brutos e reaproveita as funções de `scripts/analise_sysbench.py`.
- A saída é determinística: rodei duas vezes no commit `87e1eee`, e os CSV e SVG saíram idênticos byte a byte.
