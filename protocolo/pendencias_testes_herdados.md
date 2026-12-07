# Pendências: testes herdados que leem o `config/` real

> **RESOLVIDO (07/12/2026, ~10h -03:00).** Os 4 testes foram tornados
> herméticos no `main` pelo commit `f9252f8` ("test: isolar do config/ real os
> testes que esperam nao_calibrado"; `main` = `v0.6-baseline` = `0f2f815`, que
> contém `ea4e8e6`). O `redis` recebeu o `main` pelo merge `57edd55`; o teste 4
> (`test_redis_prototipo`) voltou à asserção hermética do `main` no commit
> `917cc94` (o ajuste antigo `2c2a2e1` deixou de valer). **[VERIFICADO]** Suíte
> do `redis`: 265 testes, **OK** (100 % verde, sem falhas conhecidas); `main`
> sozinho: 204 testes, OK. O texto abaixo fica só como registro histórico.

Versão de 06/12/2026 (noite, -03:00), branch `redis`. Registro para a correção **hermética**
posterior no `v0.6-baseline` (depois da campanha Sysbench). Nenhum teste do
Sysbench é alterado no `redis`.

## Causa comum

**[VERIFICADO]** Desde `1935767` (tag `calibracoes-aprovadas`), os arquivos
`config/limiares_L-DVMM.json` e `config/limiares_L-QEMU.json` são **rastreados
no Git**. Os 4 testes abaixo não isolam o `config/`: o código testado chama
`carregar_calibracao_baseline(backend)` sem caminho, que lê o arquivo real
`config/limiares_<backend>.json` (`scripts/baseline.py`,
`caminho_calibracao_baseline`). Antes o arquivo não existia e o estado era
`nao_calibrado`; agora o arquivo existe e o estado é `calibrado`. Os testes
ainda esperam `nao_calibrado` e `sha256` nulo.

## Os 4 testes que falham no HEAD de `origin/v0.6-baseline` (`1935767`)

**[VERIFICADO]** Suíte rodada numa cópia limpa de `origin/v0.6-baseline`
(`git archive`): `Ran 190 tests`, `FAILED (failures=4)`.

| # | Teste (nome completo) | Onde falha | Mensagem |
|---|---|---|---|
| 1 | `test_orchestrator_basico.TesteSessao.test_agregado_n1` | `tests/test_orchestrator_basico.py:740` (`verificar_agregado`), chamado da linha 1407 | `'calibrado' != 'nao_calibrado'` |
| 2 | `test_orchestrator_basico.TesteSessao.test_agregado_n2` | mesma linha 740, chamado da linha 1410 | `'calibrado' != 'nao_calibrado'` |
| 3 | `test_orchestrator_basico.TesteSessao.test_agregado_n4_e_ordem_da_barreira` | mesma linha 740, chamado da linha 1459 | `'calibrado' != 'nao_calibrado'` |
| 4 | `test_redis_prototipo.TestRedisPrototipo.test_dois_pares_validados_em_bridge_e_limpos` | `tests/test_redis_prototipo.py:408` | `'calibrado' != 'nao_calibrado'` |

Motivo dos 4: leem o `config/` real, e `config/limiares_*.json` agora está
comitado. Nos testes 1–3 o backend é `BACKEND_TESTE = "L-QEMU"`
(`test_orchestrator_basico.py:20`); depois da linha 740, as linhas 743
(`sha256` nulo), 756 (`gate` = `nao_calibrado`) e 757–759 (`sha256` nulo no
`baseline_sessao.json`) também dependem do arquivo real. No teste 4 o
backend é `L-DVMM`.

## Situação no branch `redis` (histórico, até o merge `57edd55`)

- Testes 1–3: falhavam também no `redis` e não foram corrigidos aqui.
- Teste 4: tinha sido ajustado no `redis` pelo commit `2c2a2e1`.

Até 07/12/2026 a suíte do `redis` era reportada como "X OK + 3 falhas
conhecidas". **Desde o merge do `main`, qualquer falha é problema real.**

## Teste 4: o que mudou, linha a linha

Arquivo: `tests/test_redis_prototipo.py`. Teste:
`TestRedisPrototipo.test_dois_pares_validados_em_bridge_e_limpos`.
Commit: `2c2a2e1` ("test(redis): estado da calibração registrado segue o
arquivo real em config/").

No `v0.6-baseline` (`1935767`), linhas 408–411:

```python
        self.assertEqual(
            configuracao["calibracao_baseline"]["estado"], "nao_calibrado"
        )
        self.assertIsNone(configuracao["calibracao_baseline"]["sha256"])
```

No `redis` (HEAD), essas 4 linhas viraram 5 (hoje nas linhas 411–415, porque
a rodada 4 inseriu 3 linhas antes delas no `DockerSimulado`):

```python
        # O estado registrado é o do arquivo real (as calibrações foram
        # comitadas em 1935767; antes disso o estado era nao_calibrado).
        esperado = redis.carregar_calibracao_baseline("L-DVMM")
        self.assertEqual(configuracao["calibracao_baseline"]["estado"], esperado["estado"])
        self.assertEqual(configuracao["calibracao_baseline"]["sha256"], esperado["sha256"])
```

Linha a linha:

1. `self.assertEqual(` + `... ["estado"], "nao_calibrado"` + `)` (3 linhas):
   trocadas pelos 2 comentários, pela linha `esperado = ...` e por uma
   comparação de `estado` com `esperado["estado"]`.
2. `self.assertIsNone(... ["sha256"])`: trocada pela comparação de `sha256`
   com `esperado["sha256"]`.
3. As linhas vizinhas (`gate_baseline_sessao` = `nao_calibrado` antes;
   `arquivo` = `config/limiares_L-DVMM.json` depois) **não** mudaram.

Outras diferenças do mesmo arquivo entre `v0.6-baseline` e `redis` (não são
da calibração, mas também tocam o arquivo; vêm da rodada 4):

- `DockerSimulado`, linha 89 do `v0.6-baseline`: `info_redis(...)` recebe
  `+ em_voo`, e uma linha `em_voo = 5 if self.problema == "em_voo" ...` entra
  antes dela.
- `DockerSimulado`, depois da linha 146 do `v0.6-baseline`: 2 linhas novas
  (`if self.problema == "skew_alerta" ...` e `inicio += 4 * 10**8`).

## Como corrigir no `v0.6-baseline` sem gerar conflito — [PROPOSTA]

Decisão da Sarah. Opções:

- **Teste 4, opção A (sem conflito):** aplicar no `v0.6-baseline`
  **exatamente** o mesmo trecho do `redis` (as 5 linhas acima). Mudança
  idêntica dos dois lados não gera conflito no merge. Depois disso, tornar o
  teste hermético **só no `setUp`** (por exemplo, `mock.patch` de
  `redis.carregar_calibracao_baseline` lendo um arquivo temporário): as linhas
  411–415 continuam certas, porque comparam com o mesmo
  `redis.carregar_calibracao_baseline`.
- **Teste 4, opção B:** voltar a esperar `nao_calibrado` e isolar o
  `config/` no `setUp`. Isso mexe nas mesmas linhas que o `redis` mudou:
  vai dar conflito no merge, a resolver ficando com a versão do
  `v0.6-baseline`.
- **Testes 1–3:** não existem diferenças no `redis` em
  `tests/test_orchestrator_basico.py` (diff vazio contra `v0.6-baseline`).
  Qualquer correção lá não gera conflito com o `redis`.
