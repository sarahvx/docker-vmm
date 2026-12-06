# Planejamento do sorteio das sessões

## Situação

**Ainda não sorteado.** Não há sequência, semente confirmada ou registro de
sorteio. Nenhum sorteio foi executado nesta revisão. A semente `20261206` foi
proposta, mas aguarda a confirmação final da Sarah.

## Mapeamento A/B aprovado

Conforme a decisão D14:

- A = L-DVMM
- B = L-QEMU

O resultado será `ABBA` ou `BAAB`. As quatro sementes das sessões oficiais
serão, respectivamente, `S+1`, `S+2`, `S+3` e `S+4`, em que `S` é a semente
mestra confirmada e registrada pela Sarah. A proposta atual para `S` é
`20261206`; não a use até a confirmação final. Não preencher os campos de
sequência ou SHA por estimativa:

| Campo | Registro |
|---|---|
| Mapeamento A/B confirmado | Sim — D14 |
| Semente mestra S | Proposta `20261206`; confirmação pendente |
| Sequência sorteada | Pendente |
| SHA-256 do JSON | Pendente |
| Data/hora local do sorteio | Pendente |
| Sementes das sessões 1–4 | S+1, S+2, S+3, S+4 |

O script grava a semente e a sequência A/B, mas não grava o significado de A/B
nem as quatro sementes das sessões. Este arquivo é o registro complementar
para esses campos.

## Comando a executar uma única vez, após a confirmação

Primeiro confirme que `protocolo/sorteio_sessoes.json` ainda não existe.
Depois que a Sarah confirmar ou substituir a proposta `S=20261206`, use o
prompt para registrar o valor confirmado:

```bash
test ! -e protocolo/sorteio_sessoes.json || {
  printf 'ERRO: o registro de sorteio já existe; não sobrescrever.\n' >&2
  exit 1
}
read -r -p "Semente mestra S escolhida pela Sarah: " S
python3 scripts/sortear_sessoes.py \
  --semente "$S" \
  --saida protocolo/sorteio_sessoes.json
```

O comando não foi executado. **Saída esperada, ainda não verificada:** o
programa imprime o JSON com `versao`, `semente`, `opcoes` e `sequencia`, além
do caminho salvo e do SHA-256; cria também
`protocolo/sorteio_sessoes.json.sha256`.

`--saida` recebe o caminho de um **arquivo**, não de uma pasta. Sem essa opção,
o script usa `sequencia_sessoes_<S>.json` no diretório de trabalho atual. O
código usa `Path.write_text`, portanto sobrescreve um destino existente; não
há proteção contra sobrescrita. Não execute se o caminho já existir.

O algoritmo é `random.Random(S).choice(("ABBA", "BAAB"))`. A mesma semente e
versão de Python reproduzem a sequência no ambiente usado, mas o script não
fixa a versão do Python e não declara compatibilidade da operação `choice`
entre versões. Registre a versão junto ao resultado.

Depois do sorteio, verifique o sidecar a partir da pasta `protocolo/`:

```bash
(cd protocolo && sha256sum -c sorteio_sessoes.json.sha256)
```

**Saída esperada, não verificada:** `sorteio_sessoes.json: OK`.
