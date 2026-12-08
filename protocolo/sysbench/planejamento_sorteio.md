# Sorteio da ordem das sessões

## Resultado

O sorteio foi feito uma única vez, antes de qualquer dado oficial, e
registrado no commit `1595086` (06/12/2026).

| Campo | Registro |
|---|---|
| Mapeamento A/B (D14) | A = L-DVMM; B = L-QEMU |
| Semente mestra S (D19) | `20261206` |
| Sequência sorteada | **ABBA** |
| Registro | `protocolo/sysbench/sorteio_sessoes.json` (na época do sorteio, em `protocolo/`) |
| SHA-256 do registro | `ca6e47359f84f269b27699c52fad4c32e2f6e12e4ead7b5d6a1a425c3fdca125` (sidecar `sorteio_sessoes.json.sha256`) |
| Versão do Python | `protocolo/sysbench/sorteio_sessoes.python.txt` (3.14.4) |

| Sessão | Backend | Semente |
|---|---|---|
| 1 | L-DVMM | S+1 = 20261207 |
| 2 | L-QEMU | S+2 = 20261208 |
| 3 | L-QEMU | S+3 = 20261209 |
| 4 | L-DVMM | S+4 = 20261210 |

O script grava a semente e a sequência A/B. O significado de A/B e as
sementes das sessões são definidos pelo protocolo (D14, D19) e repetidos
aqui.

## Método

O algoritmo é `random.Random(S).choice(("ABBA", "BAAB"))`, em
`scripts/sortear_sessoes.py`. A mesma semente na mesma versão do Python
reproduz a sequência. O script não fixa a versão do Python, e a operação
`choice` não tem compatibilidade declarada entre versões. Por isso a versão
usada foi registrada junto com o resultado.

Comando de sorteio (executado uma única vez, com o destino ainda inexistente; a semente foi informada pela opção `--semente`):

```bash
python3 scripts/sortear_sessoes.py --semente 20261206 --saida protocolo/sorteio_sessoes.json
```

`--saida` recebe o caminho de um **arquivo**. O script usa
`Path.write_text` e não protege contra sobrescrita. Por isso o registro
existente nunca deve ser usado como destino.

## Conferência

```bash
(cd protocolo && sha256sum -c sorteio_sessoes.json.sha256)
```

Saída esperada: `sorteio_sessoes.json: OK`.
