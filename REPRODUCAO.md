# Como reproduzir o estudo

Este guia é para quem quer refazer o estudo Sysbench (L-DVMM × L-QEMU) a
partir deste repositório. Há dois níveis de reprodução:

1. **Reproduzir a análise** com os dados brutos arquivados da campanha
   (seções 1, 2, 9 e 10). Os números, as tabelas e as figuras saem idênticos.
2. **Repetir o experimento** em outro host (seções 1 a 9). Os números
   absolutos dependem do hardware e das versões; o que se reproduz é o
   procedimento.

O método está no [protocolo](protocolo/PROTOCOLO_SYSBENCH.md) e os resultados
no [relatório final](resultados/sysbench/RELATORIO_SYSBENCH.md).

## 1. Obter o código

```bash
git clone https://github.com/sarahvx/docker-vmm.git
cd docker-vmm
git tag -n1
```

| Para | Use a tag | Commit |
|---|---|---|
| Repetir a coleta com o mesmo código | `campanha-sysbench-concluida` | `1935767` |
| Reproduzir a análise e o relatório | `analise-sysbench-v1` | último commit da análise |
| Ler o protocolo como foi congelado antes da coleta | `protocolo-sysbench-congelado` e `protocolo-sysbench-emenda-1`, `-2`, `-3` | ver o [README](README.md#tags) |

Para a coleta, use o código da tag da campanha:

```bash
git switch --detach campanha-sysbench-concluida
```

Os scripts de coleta (`orchestrator.py`, `host_monitor.py`, `baseline.py`,
`lancar_sessao.sh`) não mudaram depois da tag `pre-k8-codigo-congelado-3`
(`77a385d`). Para conferir o código usado em cada sessão, compare o commit
registrado na captura de ambiente da sessão com o da tag.

## 2. Requisitos

**Para a análise**
- Python 3 com numpy, scipy e matplotlib. Versões usadas no relatório: Python
  3.14.4, numpy 2.3.5, scipy 1.16.3 e matplotlib 3.10.7 (registradas em
  `resultados/sysbench/metadados.json`).
- Não há arquivo de dependências (`requirements.txt` ou equivalente). Os
  scripts de coleta usam só a biblioteca padrão do Python.

**Para a coleta**
- Host Linux x86-64 com KVM e Docker Desktop for Linux. O estudo usou:

| Item | Valor no estudo |
|---|---|
| Notebook | Lenovo IdeaPad 1-15IAU7, Intel Core i7-1255U (2 P-cores com HT + 8 E-cores = 12 CPUs lógicas), cerca de 11 GiB de RAM |
| Sistema | Ubuntu, kernel 7.0.0-44-generic |
| Docker Desktop | 4.99.0 (245822); cliente 29.10.0; engine 29.9.3 |
| VM do Docker | 4 vCPU, cerca de 4 GiB de memória, 1 GiB de swap; kernel 7.0.14-linuxkit |
| Energia | Carregador ligado; perfil `balanced`; turbo permitido |

- O orquestrador exige o contexto Docker `desktop-linux` e uma VM com 4 vCPU.
  No L-QEMU, ele também exige um processo QEMU usando KVM, com `-smp 4` e
  `-m 4084`.
- Os scripts não usam `sudo`. O usuário precisa rodar a CLI do Docker e ler as
  evidências de KVM em `/proc` sem privilégios extras.
- O preflight lê `/proc`, `/sys`, `free`, `swapon`, `ps`, `dpkg-query`,
  `powerprofilesctl` e `systemd-inhibit`. Os nomes e a disponibilidade desses
  recursos podem variar entre distribuições.

## 3. Testes

```bash
python3 -B -W error::ResourceWarning -m unittest discover -s tests -q
```

Os testes não precisam de Docker nem de `sudo`.

## 4. Imagem da carga

A carga usa a imagem local `dockervmm-benchmark:1.0`, construída a partir de
[`docker/Dockerfile`](docker/Dockerfile) (`ubuntu:24.04` + `sysbench` pelo APT):

```bash
docker build -t dockervmm-benchmark:1.0 docker/
docker image inspect --format '{{.Id}}' dockervmm-benchmark:1.0
docker run --rm dockervmm-benchmark:1.0 --version
```

| Item | Valor no estudo |
|---|---|
| ID da imagem | `sha256:398307c0d1278fa1f03cc20413190a10cc5039f6d9a50f0ab0883b8255b285f5` |
| Camadas | `sha256:369ede38…a51ce` e `sha256:b1d190fa…285765` |
| Sysbench dentro da imagem | 1.0.20 |

- O Dockerfile não fixa a versão do pacote `sysbench`, nem o digest da imagem
  base. Uma nova construção terá outro ID e pode trazer outra versão. Registre
  o ID e a saída do `--version` antes de coletar.
- A imagem é local: o "digest" registrado é o próprio ID, não um digest de
  registro.
- `scripts/manifesto_imagens.py` grava as referências, os IDs, os digests das
  camadas e as versões da engine num JSON. Rode-o em cada backend, depois dos
  pilotos.

## 5. Preparar o host

**Ambiente durante qualquer medição** (calibração, piloto ou sessão):
- boot limpo e um só terminal aberto, sem outros aplicativos;
- nenhuma VM de outro hipervisor, e o módulo do VirtualBox descarregado;
- carregador ligado, tampa aberta e suspensão automática desligada (o
  launcher usa `systemd-inhibit`);
- Resource Saver do Docker Desktop inativo;
- escurecimento e bloqueio de tela desligados;
- notebook sem uso durante a sessão.

**Escolher o backend.** Nas configurações do Docker Desktop, na opção de
máquina virtual, escolha **Docker VMM** (L-DVMM) ou **QEMU** (L-QEMU), aplique
e reinicie o host. Com L-DVMM não deve haver processo `qemu`; com L-QEMU deve
haver exatamente um `qemu-system-x86_64`. O orquestrador recusa a execução se
o backend detectado não bater com `--backend`.

**Espera de assentamento.** Depois que o Docker Desktop fica "running",
espere 300 s antes do preflight.

**Preflight oficial** (só lê o host; não consulta o Docker):

```bash
python3 -B scripts/preflight_ambiente.py \
  --modo oficial --resource-saver inativo --saida preflight_oficial.json
```

O código de saída é 1 se algum item falhar. Corrija os itens com FAIL antes de
continuar. O estado do Resource Saver é declarado por quem opera, não
verificado pelo programa.

## 6. Calibrar o gate no próprio host (K=8)

Os limites do gate dependem do host. Não reutilize os de
`config/limiares_*.json` em outra máquina. A regra está na seção 6 do
[protocolo](protocolo/PROTOCOLO_SYSBENCH.md).

Para cada backend, com a worktree limpa:

1. Colete 8 baselines de 60 s:

   ```bash
   python3 -B scripts/orchestrator.py \
     --backend L-QEMU --categoria piloto \
     --resource-saver inativo --somente-baseline 8
   ```

2. Gere a proposta. Ela fica em `config/propostas/`, ainda sem efeito:

   ```bash
   python3 -B scripts/calibrar_baseline.py --backend L-QEMU --diretorio <pasta-do-K8>
   ```

3. Revise a tabela das 6 métricas e o leave-one-out. A aprovação exige 0
   reprovações no leave-one-out e é uma decisão humana:

   ```bash
   python3 -B scripts/aprovar_calibracao.py <proposta.json> --backend L-QEMU --aprovador "<nome>"
   ```

   O resultado é gravado em `config/limiares_<backend>.json`. Sem esse arquivo,
   o modo oficial fica bloqueado (`nao_calibrado`). A aprovação recusa
   sobrescrever uma calibração existente; `--substituir` arquiva a anterior em
   `config/historico/`.

No estudo, foram permitidas no máximo 2 tentativas de K=8 por backend, cada
uma depois de um reboot (emenda 2).

## 7. Antes das sessões

- **Testes de interrupção (D13, D23):** em cada backend, um Ctrl+C real em
  primeiro plano e um `kill -INT -- -<PID>` pelo launcher. Confira o registro
  `sinal_recebido SIGINT` e que não sobraram containers, volumes ou redes
  `dvmm`.
- **Piloto funcional (D10):** 1 bloco de N = 1, 4, 16 e 64 com
  `--categoria piloto`.
- **Ordem das sessões:** foi sorteada uma única vez
  ([planejamento_sorteio.md](protocolo/planejamento_sorteio.md)). Para repetir
  o mesmo desenho, use a ordem registrada em `protocolo/sorteio_sessoes.json`
  (ABBA: sessões 1 e 4 em L-DVMM, 2 e 3 em L-QEMU). Num estudo novo, sorteie
  de novo com `scripts/sortear_sessoes.py --semente <S>` antes de qualquer
  dado.

## 8. Executar as sessões oficiais

Cada sessão começa com reboot, checklist, espera de 300 s e preflight
oficial. O launcher roda a partir de uma pasta fora do repositório, para que
os logs não sujem a worktree:

```bash
cd <pasta-de-logs>
<repositorio>/scripts/lancar_sessao.sh --backend L-DVMM --categoria oficial \
  --resource-saver inativo --niveis 1 4 16 64 --repeticoes 15 \
  --semente <S+K> --sessao-id sessao-<K> --sequencia ABBA \
  --posicao-sessao <K> --origem-sorteio <registro-do-sorteio>
```

- `--repeticoes` é o número de blocos: 15 blocos de 4 rodadas = 60 rodadas por
  sessão. As sementes das sessões 1 a 4 são S+1 a S+4 (no estudo, 20261207 a
  20261210).
- O launcher imprime o PID. Para parar, mande **um único**
  `kill -INT -- -<PID>` e espere a limpeza. Não mande um segundo sinal.
- Reposições (sessão de continuação ou blocos extras) seguem a regra D21 do
  protocolo. No estudo, não foram necessárias.

No estudo, cada etapa foi executada por scripts de operação (blocos B, C, D, E
e P), que fazem o checklist, a espera, o preflight, o lançamento e a
conferência. Esses scripts estão no pacote de dados, no arquivo
`campanha_blocos.tar.gz`. O que cada bloco faz, em que ordem e com que
argumentos está no
[guia de execução da campanha](protocolo/roteiro_manual_campanha.md).

## 9. Verificar os dados

Cada pasta de sessão e de calibração tem o próprio `SHA256SUMS`:

```bash
cd <pasta-da-sessao> && sha256sum -c SHA256SUMS
```

O verificador independente recalcula o EPS agregado de cada rodada direto dos
logs dos workers e compara com o valor gravado pelo orquestrador:

```bash
python3 -B scripts/verificar_agregado_independente.py <pasta-sessao-1> <pasta-sessao-2> ...
```

Uma rodada só conta como válida se tiver `valida: true` no resultado da
sessão **e** passar no verificador. No estudo, as 240 rodadas passaram, com
divergência 0,000000.

## 10. Rodar a análise

Com as 4 sessões oficiais em `dados/oficial/testes_basicos/`:

```bash
python3 scripts/analise_sysbench.py --saida /tmp/reproducao_sysbench
python3 scripts/analise_sysbench_exploratoria.py --saida /tmp/reproducao_exploratoria
```

`analise_sysbench.py` aceita `--dados <pasta>` para ler as sessões de outro
lugar e `--sem-figuras` para pular as figuras.

- A saída é determinística: bootstrap com semente fixa (20261206 + rótulo da
  estimativa) e SVG sem data.
- Compare com `resultados/sysbench/` e `resultados/sysbench/exploratoria/`:
  CSV, PNG e SVG devem sair idênticos byte a byte. Só o commit e o horário de
  geração mudam em `metadados.json` e na linha 3 dos `tabelas*.md`.
- O plano de análise está na seção 10 do protocolo. As análises exploratórias
  não foram pré-registradas.

## 11. Dados arquivados

Os dados brutos **não** estão no repositório. Eles ficam num pacote de arquivo
fora do Git:

| Arquivo do pacote | Conteúdo |
|---|---|
| `dados_campanha_sysbench.tar.gz` | As 4 sessões oficiais, as calibrações K=8 (inclusive a tentativa reprovada), os pilotos de capacidade, os testes de interrupção, o piloto funcional, os preflights e os manifestos de imagem. Caminhos relativos à raiz do repositório |
| `config_calibracao.tar.gz` | `config/limiares_*.json` aprovados e as propostas de calibração |
| `campanha_logs.tar.gz` | Logs de lançamento, resumos dos blocos, capturas de ambiente e tabelas de capacidade |
| `campanha_blocos.tar.gz` | Scripts de operação (blocos B, C, D, E e P) e o `SHA256SUMS` deles |
| `protocolo.tar.gz` | `protocolo/` no commit `1935767` |
| `verificacao_independente_240_rodadas.txt` | Saída do verificador independente |
| `MANIFESTO.md` e `SHA256SUMS` | Descrição do pacote e hashes de todos os arquivos |

Para usar o pacote:

```bash
cd <pasta-do-pacote> && sha256sum -c SHA256SUMS
tar -xzf dados_campanha_sysbench.tar.gz -C <raiz-do-repositorio>
```

O pacote não é publicado junto com o repositório.

## 12. Limitações para quem reproduz

- O estudo usou um único notebook. Os limites do gate, a topologia P/E e os
  níveis absolutos de EPS, CPU e RAM são do host usado.
- O Sysbench não é fixado por versão no Dockerfile (seção 4).
- Frequência e temperatura da CPU não são amostradas.
- O Resource Saver é declarado por quem opera, não verificado pelo programa.
- O alinhamento, ao segundo, entre a janela de coleta do host e a carga não
  foi demonstrado.
- Com 2 sessões por backend, sessão e backend ficam parcialmente
  confundidos; o relatório trata isso nas seções 7.6 e 8.1.
