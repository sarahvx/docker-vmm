# Plano de análise da campanha Redis

Versão congelada antes da sessão 1. O processamento lê somente os dados
oficiais em `dados/oficial/redis/` e grava resultados em
`resultados/redis/`; não altera dados brutos. A implementação está em
`scripts/analise_redis.py`.

## População e unidade

Incluem-se todas as tentativas oficiais registradas, válidas ou inválidas.
Validade segue `PROTOCOLO_REDIS.md`, seção 5, sem exclusão baseada no valor das
métricas. A unidade da análise primária é a rodada válida. As quatro sessões
são preservadas como agrupamentos descritivos de sensibilidade; não se
consideram pares, conexões, segundos ou rodadas dentro de uma sessão como
sessões independentes.

Condições são L-DVMM e L-QEMU nos níveis N=1, 4, 16 e 32. A métrica primária é
`get_s_redis_agregado`, a soma das taxas GET bem-sucedidas por par, cada uma
dividida pela duração real da respectiva janela de medição.

## Análises pré-especificadas

1. **Descrição por backend × N:** número de tentativas, válidas e inválidas;
   média, desvio-padrão amostral, mediana e IC de 95% da média por bootstrap
   de rodadas para GET/s agregado e por par, p99 agregado confiável, CPU do
   host e medidas de RAM do host.
2. **Comparação primária entre backends:** em cada N, diferença de médias
   `L-DVMM − L-QEMU` em GET/s agregado, IC bootstrap de 95% para a diferença
   e teste t de Welch bilateral. Ajusta-se o conjunto de quatro valores p de
   Welch pela correção de Holm.
3. **Sensibilidade não paramétrica:** teste bilateral de Mann–Whitney entre
   backends em cada N para GET/s agregado; os quatro valores p também recebem
   correção de Holm. Não substitui a comparação primária.
4. **RQ4 — escalabilidade:** para cada backend, razão entre a média de GET/s
   agregado em N e a média em N=1, com IC bootstrap de 95% que reamostra
   independentemente as rodadas de numerador e denominador. Relata-se também
   GET/s médio por par.
5. **RQ3 — recursos do host:** estatísticas descritivas de CPU média na carga,
   diferença carga-baseline, RAM média disponível no baseline, queda durante a
   carga, mínimos por fase e RAM disponível ao fim da recuperação. `n_anterior`
   permanece associado à rodada nos dados de saída para identificar possível
   carryover; não se altera a análise primária por essa variável.
6. **Latência secundária:** resumo de p99 agregado somente quando
   `latencia.confiavel` é verdadeiro. Uma latência não confiável não exclui
   throughput nem a rodada.
7. **Sessão como unidade de sensibilidade:** médias e contagens válidas de
   GET/s agregado por sessão × backend × N, apresentadas individualmente. Com
   duas sessões por backend, esta análise é descritiva; não se calcula um
   teste inferencial tratando rodadas como substitutas de sessões.

## Reamostragem e reprodutibilidade

Bootstrap percentil com 10.000 reamostragens e nível de confiança 95%. A
semente mestra é 20270101; cada estimativa usa um fluxo determinístico derivado
da semente e do rótulo da estimativa. As saídas são CSVs UTF-8 com ordem fixa
de colunas e linhas, números em formato estável e `metadados.json` contendo
hashes SHA-256 dos JSONs de entrada e versões de Python, NumPy e SciPy.

Reexecutar o mesmo código sobre os mesmos JSONs com as mesmas versões das
dependências deve gerar arquivos byte a byte idênticos. Não se incluem data e
hora de execução, nem caminhos absolutos, nos metadados.

## Saídas

- `rodadas.csv`: todas as tentativas e campos de métrica disponíveis;
- `contagem.csv`: tentativas, válidas e inválidas por backend × N;
- `resumo_backend_N.csv`: estatísticas por condição e métrica;
- `comparacoes_primarias.csv`: Welch, Holm e Mann–Whitney para GET/s agregado;
- `escalabilidade.csv`: razões para RQ4 e ICs;
- `sessoes.csv`: sensibilidade descritiva por sessão;
- `metadados.json`: parâmetros, contagens, versões e hashes das entradas.

## Execução

```bash
python3 -B scripts/analise_redis.py \
  --dados dados/oficial/redis \
  --saida resultados/redis
```

O teste automatizado constrói sessões e rodadas artificiais em diretório
temporário. Esses valores servem somente para testar a estrutura, os cálculos
e a reprodutibilidade; não são resultados experimentais.
