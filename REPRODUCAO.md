# Reproduzir a automação Docker VMM

Este roteiro descreve o que está implementado e separa comandos testados de
etapas ainda não executadas. Ele não substitui a aprovação do protocolo
experimental.

## Escopo e ambiente

- **[RELATADO]** O escopo da campanha é Linux: L-DVMM e L-QEMU, aprovado pelo
  professor em 03/12/2026; o trabalho em Windows está congelado e preservado.
  O ambiente de reprodução é um host Ubuntu x86-64 com Docker Desktop for Linux
  e backend Linux/KVM. Outras distribuições não estão cobertas por este roteiro.
- **[VERIFICADO no código]** O orquestrador exige Linux, contexto Docker
  `desktop-linux`, Docker Desktop e uma VM Linux com 4 vCPUs. Para L-QEMU, a
  detecção também exige QEMU usando KVM, `-smp 4` e `-m 4084` MiB.
- **[VERIFICADO no código]** O preflight lê `/proc`, `/sys`, `free`, `swapon`,
  `ps`, `dpkg-query`, `powerprofilesctl` e `systemd-inhibit`. A conferência KVM
  usa `/proc/<pid>/fd` e `/dev/kvm`. A disponibilidade e os nomes desses
  recursos dependem do Linux e da distribuição.
- **[VERIFICADO no código]** Não há chamada a `sudo` nos scripts consultados.
  O usuário precisa conseguir executar a CLI do Docker e ler as evidências de
  KVM sem elevar privilégios. **[NÃO VERIFICADO]** Grupos e permissões exatos
  dependem da instalação local; este roteiro não recomenda alterar grupos.
- **[VERIFICADO no código]** No modo oficial, processo de usuário do VirtualBox
  e aplicativos classificados como pesados podem bloquear o preflight.
  Alimentação em bateria também resulta em FAIL no modo oficial. Resource Saver
  é informado pelo operador; o programa não comprova seu estado na interface.
- **[VERIFICADO em artefato anterior]** Uma execução registrou 12 CPUs lógicas:
  4 classificadas como P e 8 como E pelas máscaras PMU `cpu_core` e `cpu_atom`.
  Essa topologia é da máquina observada, não um requisito fixo para todo clone.
- **[VERIFICADO em registros desta máquina]** Foram observados Ubuntu 24.04,
  kernel do host `7.0.0-44-generic`, pacote `docker-desktop` 4.99.0-245822,
  pacote `qemu-system-x86` 1:10.2.1+ds-1ubuntu3.3 e pacote
  `virtualbox-7.2` 7.2.22-175245~Ubuntu~noble. São versões encontradas na
  máquina, não uma lista de versões obrigatórias; VirtualBox não deve estar
  executando durante o preflight.
- **[VERIFICADO em preflight/artefato]** O preflight registrou perfil de energia
  `balanced`, governor `powersave` e `intel_pstate no_turbo=0` (turbo habilitado).
  Esses valores são observações do host e ainda não constituem uma decisão
  metodológica de configuração.
- **[VERIFICADO no código]** Governor, estado de turbo, temperatura, perfil de
  energia e topologia são coletados quando disponíveis; o código não define um
  valor universal de governor/turbo nem os usa todos como gates.

## Python e dependências

- **[VERIFICADO]** Não há `requirements.txt`, `pyproject.toml`, `setup.py`,
  `Pipfile` ou manifesto equivalente rastreado. Os scripts de produção
  consultados usam a biblioteca padrão; não há dependência pip identificada.
- **[NÃO VERIFICADO]** O repositório não declara uma versão mínima do Python.
  Python 3.14.4 estava instalado na máquina desta inspeção; isso não estabelece
  compatibilidade mínima.
- **[VERIFICADO]** O Dockerfile Sysbench parte de `ubuntu:24.04`, mas instala
  `sysbench` pelo APT sem fixar a versão do pacote. A tag `dockervmm-benchmark:1.0`
  não garante, sozinha, que o binário seja Sysbench 1.0.20.
- **[VERIFICADO no código]** As referências do protótipo Redis são
  `redis:8.2.11-bookworm` e `docker-vmm-memtier:2.5.1`. O Dockerfile do memtier
  fixa o digest da imagem Debian-base e o SHA-256 do pacote memtier.
  **[VERIFICADO no Git]** O arquivo `.deb` que esse Dockerfile copia não está
  rastreado; um clone novo não o terá.
- **[VERIFICADO em manifesto anterior]** Um manifesto registrou Docker Server
  29.9.3, VM kernel `7.0.14-linuxkit`, 4 CPUs e IDs/digests das três imagens.
  Essas são observações daquele manifesto, não versões exigidas para toda
  máquina.
- **[VERIFICADO no código]** A configuração de sessão registra a imagem
  configurada e o ID da imagem, dados do host e dados da VM, incluindo kernel,
  CPUs, memória, imagem e backend conferido. A versão do pacote Docker Desktop
  e a versão do kernel do host aparecem na captura ambiental.
- **[VERIFICADO no código]** A versão da Docker Engine é registrada pelo
  manifesto de imagens separado, não como campo automático da configuração da
  sessão. A versão do Python é incluída na identidade dos baselines, mas não
  no bloco de identidade usado pelas sessões normais.
- **[NÃO VERIFICADO como registro estruturado por sessão]** O Sysbench 1.0.20
  não é fixado pelo Dockerfile nem aparece como versão obrigatória da imagem;
  o código registra a tag e o ID da imagem, mas isso não substitui registrar a
  versão efetivamente instalada no binário.

## Obter o código e rodar testes

Use um commit ou uma tag aprovados para a coleta. O repositório configurado como
`origin` é `https://github.com/sarahvx/docker-vmm.git`; esse clone remoto não foi
testado nesta auditoria. Em 06/12/2026 a branch local `v0.6-baseline` estava
10 commits à frente da referência local `origin/v0.6-baseline`, com as tags
locais `pre-k8-codigo-congelado` (8abca5e), `pre-k8-codigo-congelado-2`
(4f91374) e `protocolo-sysbench-congelado` (commit do protocolo congelado),
sem push. **[PENDENTE]** Não foi
verificado se o commit atual está disponível remotamente; sem publicação
autorizada, uma pessoa de fora pode não conseguir obter o código exato.

Exemplo para um commit/tag já publicado e aprovado:

```bash
git clone --branch <branch-publicada> https://github.com/sarahvx/docker-vmm.git docker-vmm
git -C docker-vmm switch --detach <commit-ou-tag-aprovado>
```

**[NÃO VERIFICADO]** O comando acima é um modelo; não foi executado contra a
rede. O clone local usado na auditoria foi feito a partir do commit `d92c47b`
da branch `v0.6-baseline`:

```bash
git clone ~/docker-vmm /tmp/clone_teste_reproducao
git -C /tmp/clone_teste_reproducao switch v0.6-baseline
```

- **[VERIFICADO]** O clone local terminou limpo em `d92c47b`.
- **[VERIFICADO]** Esse clone incluía apenas arquivos commitados; os documentos
  locais em `docs/` não estavam disponíveis nele.
- **[VERIFICADO]** A suíte completa foi executada duas vezes nesse clone:
  161 testes em cada execução. Ambas falharam em
  `test_ctrl_c_no_pid_impresso_encaminha_sinal_ao_processo`, que esperava o
  arquivo de confirmação de SIGINT. Executado isoladamente, esse teste passou.
  A causa da intermitência não foi determinada.
- **[VERIFICADO em 06/12/2026]** Na worktree local, a suíte completa passou com
  186 testes. O teste do launcher foi reescrito para simular o
  `systemd-inhibit` real e enviar o sinal ao grupo de processos
  (`test_sigint_no_grupo_do_pid_impresso_chega_ao_processo`).
- **[VERIFICADO]** Os testes foram executados com chamadas a `docker` e `sudo`
  bloqueadas por executáveis temporários. Nenhuma chamada chegou a esses
  comandos reais.
- **[VERIFICADO]** Comando usado:

```bash
python3 -B -W error::ResourceWarning -m unittest discover -s tests -q
```

Uma execução plenamente aprovada da suíte em clone limpo ainda está
**[PENDENTE]**.

## Preflight

O preflight isolado do host não consulta Docker nem usa sudo:

```bash
python3 -B scripts/preflight_ambiente.py \
  --modo oficial --resource-saver inativo --saida preflight_oficial.json
```

- **[VERIFICADO]** No host desta inspeção, o comando retornou `FAIL`: o check
  `aplicativos_pesados` falhou; VirtualBox de usuário, alimentação AC, RAM,
  swap e uptime passaram. O check de módulo VirtualBox ficou em WARN.
- **[VERIFICADO no código]** O processo retorna código 1 se houver FAIL e 0
  caso contrário.
- **[NÃO VERIFICADO]** A saída e o código de retorno de um preflight oficial
  PASS em um host de terceiro.

O preflight completo usado pelo orquestrador também verifica Docker, backend,
imagem e calibração. **[NÃO VERIFICADO]** Ele não foi executado nesta auditoria,
pois exige consultas Docker.

## Calibrar o próprio host

Os limiares em `config/limiares_<backend>.json`, quando criados e aprovados,
devem ser calibrados para o host que os produziu. Não reutilize os limiares de
outra máquina. Os dois arquivos ativos de calibração são ignorados pelo Git
para permitir manter as calibrações locais dos dois backends sem sujar a
worktree; preserve-os e distribua-os separadamente com seus hashes.
Em toda coleta de baseline ou sessão, informe explicitamente
`--backend L-DVMM` ou `--backend L-QEMU`. O programa confirma a opção contra o
backend detectado e aborta antes de inspecionar/executar a imagem ou criar
recursos de workload se houver divergência. A configuração e os baselines
registram `backend_declarado` e `backend_fonte: "flag"`.

1. Confirme no Docker Desktop o backend que será estudado, Resource Saver
   inativo, alimentação AC e ausência de processos VirtualBox e aplicativos
   pesados. Resolva os FAILs do preflight antes de avançar.
2. Com Docker ativo e worktree limpa, colete oito baselines. Exemplo para
   L-QEMU:

   ```bash
   python3 -B scripts/orchestrator.py \
     --backend L-QEMU --categoria piloto \
     --resource-saver inativo --somente-baseline 8
   ```

   **[NÃO VERIFICADO nesta auditoria]** O comando exige Docker responsivo,
   backend confirmado e preflight PASS. Em sucesso, o código imprime
   `Baselines coletados em: <pasta>`; essa saída não foi produzida nesta
   auditoria.
3. Revise os oito JSONs, suficiência, códigos do coletor, preflight, identidade
   do código, CSVs e `SHA256SUMS`. Cada baseline registra o ID da coleta,
   `boot_id`, hash do preflight oficial e hash do próprio `host.csv`. O
   calibrador verifica que os oito registros coincidem e preserva esses hashes
   e as seis métricas por baseline na proposta. Preserve também tentativas
   incompletas.
4. Gere uma proposta sem ativá-la:

   ```bash
   python3 -B scripts/calibrar_baseline.py --backend L-QEMU --diretorio <pasta-K8>
   ```

   **[NÃO VERIFICADO nesta auditoria]** Espera-se uma proposta em
   `config/propostas/` e seu sidecar `.sha256`; não executei esse comando.
5. Inspecione os limites e o leave-one-out. A aprovação requer K=8, zero
   reprovações no leave-one-out, hashes coerentes e worktree limpa. A aprovação
   é uma decisão humana, não automática:

   ```bash
   python3 -B scripts/aprovar_calibracao.py <proposta.json> --backend L-QEMU --aprovador "<nome>"
   ```

   Se já houver calibração ativa, a aprovação recusa por padrão. A opção
   `--substituir` arquiva a versão anterior em `config/historico/` com SHA-256
   antes de gravar a nova; preserve esse histórico localmente.

   **[NÃO VERIFICADO nesta auditoria]** A proposta não foi gerada nem aprovada.
   O arquivo ativo `config/limiares_L-QEMU.json` não existia no checkout
   inspecionado. Antes de aprovar, confirme que `git status --short` não mostra
   alterações, pois o fluxo exige worktree limpa.

## Checagem retrospectiva

Para comparar um baseline antigo com uma proposta, sem aprovar ou gravar
limiares:

```bash
python3 -B scripts/checagem_retrospectiva_gate.py \
  <proposta.json> <baseline_sessao.json> --rotulo "indicativo, outro backend"
```

O script imprime as seis métricas, limites e vereditos. Identidade de código
ou Resource Saver ausentes são informados, não inferidos; valores necessários
ausentes resultam em `INDETERMINADO`. A checagem não substitui calibração,
aprovação nem o gate oficial.

## Piloto e ordem de sessões

- **[NÃO VERIFICADO]** Com backend, calibração e autorização confirmados, um
  piloto funcional pode ser iniciado pelo launcher. Exemplo de formato, não
  executado:

  ```bash
  scripts/lancar_sessao.sh --backend L-QEMU --categoria piloto --resource-saver inativo --niveis 1 --repeticoes 1 --semente <semente-registrada>
  ```

- **[VERIFICADO no código]** `scripts/sortear_sessoes.py` aceita uma semente
  fornecida e escolhe entre `ABBA` e `BAAB`, gravando o JSON e seu SHA-256.
  O mapeamento A = L-DVMM, B = L-QEMU (D14) e a semente mestra S = 20261206
  (D19) estão no [protocolo congelado](./protocolo/PROTOCOLO_SYSBENCH.md). O
  resultado do sorteio fica em `protocolo/sorteio_sessoes.json`, comitado com
  o sidecar `.sha256`; não sorteie de novo.
- **[VERIFICADO no código]** `--repeticoes` é o número de blocos; cada bloco
  roda os níveis de `--niveis` em ordem aleatorizada pela semente. Sessão
  oficial: `--niveis 1 2 4 --repeticoes 15` (45 rodadas, D17).
- **[VERIFICADO em teste de 06/12/2026]** O PID impresso pelo launcher é o do
  `systemd-inhibit`, que ignora SIGINT. Pare uma sessão com um único
  `kill -INT -- -<PID>` (grupo de processos) e espere a limpeza.
- O roteiro de operação da campanha está em
  [protocolo/roteiro_manual_campanha.md](./protocolo/roteiro_manual_campanha.md);
  o [roteiro pré-K8](./protocolo/roteiro_operacional_pre_k8.md) é histórico.
- **[VERIFICADO]** O `--help` do sorteador foi executado sem realizar sorteio:

  ```text
  usage: sortear_sessoes.py [-h] --semente SEMENTE [--saida SAIDA]

  Sorteia e registra a sequência de sessões ABBA ou BAAB.

  options:
    -h, --help         show this help message and exit
    --semente SEMENTE
    --saida SAIDA
  ```

## Dados e integridade

- **[VERIFICADO no código]** Dados de piloto ficam sob
  `dados/piloto/`; dados oficiais Sysbench ficam sob
  `dados/oficial/testes_basicos/`. `dados/` é ignorado pelo Git de propósito.
- **[VERIFICADO no código]** As sessões geram `SHA256SUMS`. Para conferir um
  manifesto já produzido, entre na pasta da sessão e rode
  `sha256sum -c SHA256SUMS`. **[NÃO VERIFICADO nesta auditoria]** Essa
  conferência não foi executada nos dados existentes nesta tarefa.
- **[VERIFICADO no código]** O manifesto de imagens é uma etapa separada:
  `scripts/manifesto_imagens.py` registra referências, IDs, RepoDigests e
  metadados da Engine. **[NÃO VERIFICADO]** Não rode o script aqui, pois ele
  consulta Docker.

## Limitações conhecidas

- **[VERIFICADO no estado e nos registros existentes]** O plano considera
  Linux e Windows em dual boot no mesmo notebook; os contadores dos dois hosts
  não devem ser tratados como equivalentes sem metodologia aprovada.
- **[VERIFICADO no código]** O host pode ser híbrido P/E; a topologia é
  registrada quando as PMUs do sistema permitem identificá-la. Valores da
  topologia dependem da máquina.
- **[VERIFICADO no preflight/código]** Resource Saver é declarado pelo
  operador, processos de VirtualBox podem bloquear o modo oficial e carga de
  fundo pode reprovar o preflight. Use alimentação AC.
- **[VERIFICADO no código]** Temperatura, governor, turbo, perfil de energia,
  versão do host e configuração da VM podem não estar disponíveis em todo
  sistema; alguns itens são registrados como indisponíveis.
- **[VERIFICADO no Git]** `docs/`, `AGENTS.md` e configurações locais em
  `.git/info/exclude` não chegam a um clone. Instruções necessárias à
  reprodução devem ficar em arquivos rastreados, como este.
