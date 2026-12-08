# Guia de execução da campanha Sysbench (Linux)

> Versão editorial. Este guia descreve como a campanha foi executada, de
> acordo com o [PROTOCOLO_SYSBENCH.md](PROTOCOLO_SYSBENCH.md) (D1–D26 e
> emendas 1–3). O texto integral usado durante a coleta, com o código
> completo dos blocos, está na tag `campanha-sysbench-concluida` (arquivo
> `protocolo/roteiro_manual_campanha.md`, SHA-256
> `eb1da7d06408ce749f8816b6d28f6e56b7715c6793bb0db59d61cb2a678d039e`).

## 1. Código e scripts de operação

- **Código do experimento:** tag `campanha-sysbench-concluida` (commit
  `1935767`). Esse commit está registrado na captura de ambiente de cada
  sessão. Não houve mudança de código depois da tag
  `pre-k8-codigo-congelado-3` (`77a385d`).
- **Scripts de operação:** os blocos B, C, D, E e P são scripts bash, rodados
  com `bash ~/campanha_blocos/bloco_X.sh <argumentos>` num terminal comum. Eles
  ficam no pacote de dados da campanha, fora do Git, no arquivo
  `campanha_blocos.tar.gz` (SHA-256
  `ca8dd31e35a6a0556f5a698ebea8569d8250b58d6d658c65c78a905317ceca11`), junto
  com o próprio `SHA256SUMS`:

```text
9d1fe166e94b54df7065ec229a9947bca7989743b3609491f66150bbced8158c  bloco_B.sh
dd61cfe613859d721e3b9289656bdc2fc9bb536ab9fa0438767d5639205ccbad  bloco_C.sh
c3246c6fc9cd7637ff75e6653fd8e70e1732b0ad8eb9e83a63340904d21dd728  bloco_D.sh
d6199c93c9350272c07da2dce2a5dedae50a9f50f53b00412fb8a2994145f773  bloco_E.sh
2b4877df0d71f8a6341cf4a232c33a53a9471ab7a59cc1b827a370bfcbbb58d6  bloco_P.sh
```

- O **BLOCO A** (preparação antes do primeiro reboot) era colado no terminal.
  O código dele está no texto integral da tag citada acima.
- Os blocos B a E começam em `~/docker-vmm` e conferem o `SHA256SUMS` antes de
  qualquer passo. Depois disso, cada etapa só roda se a anterior passou.
- No primeiro problema, o bloco imprime `PARE no BLOCO X, etapa "…"` e grava
  `~/campanha_logs/PARE_bloco_X_<horário>.txt`. A regra é registrar e analisar
  o problema antes de continuar. O bloco não é repetido antes dessa análise.
- Ao terminar, o bloco imprime `BLOCO X CONCLUÍDO`, um resumo curto e o
  próximo passo. O resumo também fica em
  `~/campanha_logs/resumo_bloco_X_<horário>.txt`.
- O launcher é sempre chamado de dentro de `~/campanha_logs`, para que os
  `lancamento_*.log` não sujem a worktree. O `.gitignore` também ignora esses
  arquivos.

## 2. Decisões operacionais

| Decisão | Resumo operacional |
|---|---|
| D17 | `--repeticoes` = número de **blocos**. Sessão oficial (emenda 3): `--niveis 1 4 16 64 --repeticoes 15` (60 rodadas). |
| D18 | Reboot limpo antes de **cada** sessão oficial e de **cada** K=8, seguido de checklist e preflight oficial. |
| D19 | S = 20261206. Sessões 1–4 usam S+1…S+4. |
| D20 | Plano de análise congelado no protocolo. |
| D21 | Só critério técnico invalida rodada. Continuação: semente S+10+k. Blocos extras: até 3 por backend, semente S+20+k. Todas as rodadas válidas entram e todas as tentativas são relatadas. Inválidas acima de 10 % numa condição: parar. O último bloco iniciado só conta como concluído se as 4 rodadas forem válidas. |
| D22 | Frequência e temperatura não são amostradas (limitação declarada). |
| D23 | Parar sempre com **um único** Ctrl+C (primeiro plano) ou **um único** `kill -INT -- -<PID>` (launcher) e esperar a limpeza. Nunca mandar um segundo sinal. |
| Emenda 1a | Depois do Docker Desktop "running": checklist, captura só de leitura e `sleep 300` antes do preflight de todo K=8 e de toda sessão oficial (inclusive continuação e extras). |
| Emenda 1b | O `docker run … --version` da captura fica para depois dos pilotos, junto do manifesto. |
| Emenda 2 | No máximo 2 tentativas de K=8 por backend; mitigação de tela exigida pelo checklist depois de aplicada. |
| Emenda 3 | D24: N = 1, 4, 16, 64; 15 blocos de 4 rodadas por sessão; ABBA. D25: recuperação de 30 s mantida. D26: logs e limpeza sem otimização. Ordem: L-QEMU calibrado primeiro, depois a tentativa 2 do L-DVMM, depois a sessão 1. |

## 3. Ordem das sessões

O sorteio foi feito uma única vez (commit `1595086`; detalhes em
[planejamento_sorteio.md](planejamento_sorteio.md)): S = 20261206,
**ORDEM = ABBA**.

| Sessão | Backend | No Docker Desktop | Semente |
|---|---|---|---|
| 1 | L-DVMM | Docker VMM | 20261207 |
| 2 | L-QEMU | QEMU | 20261208 |
| 3 | L-QEMU | QEMU | 20261209 |
| 4 | L-DVMM | Docker VMM | 20261210 |

## 4. Sequência de execução (emenda 3)

Os pilotos de capacidade (BLOCO P) dos dois backends vieram antes da emenda 3.
Depois dela, os **dois** backends foram calibrados antes da sessão 1 (D16
substituída).

| Etapa | O que foi feito |
|---|---|
| Troca para **QEMU**; reboot | `bloco_B.sh 2` (K=8 do L-QEMU) → revisão da tabela de calibração → `bloco_C.sh 2` (aprovação, testes de interrupção e piloto funcional de 1 bloco) |
| Troca para **Docker VMM**; reboot | `bloco_B.sh 1 tentativa2` (K=8 do L-DVMM, tentativa 2) → revisão da tabela → `bloco_C.sh 1` |
| Reboot | `bloco_D.sh 1` (sessão 1) e, no fim, `bloco_E.sh 1` |
| Troca para **QEMU**; reboot | `bloco_D.sh 2` e `bloco_E.sh 2` |
| Reboot | `bloco_D.sh 3` e `bloco_E.sh 3` |
| Troca para **Docker VMM**; reboot | `bloco_D.sh 4` e `bloco_E.sh 4` |

O BLOCO E sempre indica o próximo passo. As reposições previstas pela D21
(continuação e blocos extras) não foram necessárias: as 4 sessões terminaram
com 60 de 60 rodadas válidas.

- **Continuação** (D21b, sessão incompleta): reboot no mesmo backend e
  `bloco_D.sh K continuacao`. O bloco calcula os blocos restantes e a semente
  S+10+k.
- **Blocos extras** (D21c): reboot e `bloco_D.sh K extra X`, com K = última
  sessão do backend. O bloco recusa se o total passar de 3 blocos.

## 5. Troca de backend no Docker Desktop

A troca é feita **antes** do reboot da sessão que usa o novo backend.

1. Nas configurações do Docker Desktop, na opção de máquina virtual, selecione
   **Docker VMM** (L-DVMM) ou **QEMU** (L-QEMU) e aplique.
2. Espere o Docker Desktop terminar de aplicar. A conferência é feita pelo
   checklist dos blocos B e D, pelos processos qemu:
   - L-DVMM: nenhum processo qemu;
   - L-QEMU: exatamente um, o `qemu-system-x86_64` do Docker Desktop.

   O orquestrador também confere e recusa a execução se o backend não bater
   com o `--backend` (D15).

## 6. BLOCO A — preparação, antes do primeiro reboot

O bloco:
- confere os arquivos dos blocos e o sorteio, e indica o backend da sessão 1;
- remove um aplicativo de desktop que cria a própria VM QEMU/KVM, se ele
  estiver instalado, e o repositório apt desse aplicativo;
- roda `apt update` e confere que o pacote não aparece mais no `dpkg -l`.

Resultado esperado: `BLOCO A CONCLUÍDO`, com o sorteio ABBA e a indicação de
trocar o Docker Desktop para Docker VMM.

## 7. BLOCO B — calibração K=8: `bloco_B.sh K` (ou `K tentativa2`)

Depois do reboot, com o Docker Desktop "running" e um só terminal aberto. K é
a sessão que o backend abre: **1** para o L-DVMM e **2** para o L-QEMU.

O bloco faz, em ordem:

1. checklist automático:
   - backend identificado pelos processos qemu;
   - carregador ligado e perfil `balanced`;
   - sem suspensão;
   - `vboxdrv` parado (o próprio bloco para o serviço se ele estiver ativo);
   - nenhum outro aplicativo aberto;
   - `docker info` respondendo;
   - worktree limpa;
2. captura só de leitura do ambiente;
3. `sleep 300` (emenda 1a);
4. preflight oficial;
5. K=8 pelo launcher;
6. `calibrar_baseline.py`;
7. impressão da tabela das 6 métricas e do leave-one-out (LOO). O bloco para
   aqui. A tabela é revisada antes da aprovação.

Resultado esperado: `BLOCO B CONCLUÍDO` e `LOO: 0/8 reprovadas`. O bloco
recusa repetir o K=8 de um backend que já foi lançado.

**Tentativa 2 (emenda 2).** Se o LOO reprovar, o bloco grava
`~/campanha_logs/calibracao_reprovada_<backend>_t1.txt` e para. Depois de
investigar a causa, faz-se o reboot e roda-se `bloco_B.sh K tentativa2`.

O bloco só aceita a tentativa 2 se a proposta da tentativa 1 do mesmo backend
existir, conferir com o `.sha256` e tiver LOO maior que 0. Ele grava os
arquivos `k8_<backend>_t2_*` e `proposta_<backend>_t2.txt` sem tocar nos da
tentativa 1. A `tentativa3` é recusada. Se a tentativa 2 também reprovar, a
campanha para e é reavaliada.

**Mitigação de tela (emenda 2).** A mitigação é aplicada uma vez, sem sudo,
com `gsettings`:
- `org.gnome.desktop.session idle-delay 0`;
- `org.gnome.desktop.screensaver lock-enabled false`;
- `org.gnome.settings-daemon.plugins.power idle-dim false`.

Os valores anteriores ficam em `~/campanha_logs/mitigacao_tela.txt`. A partir
daí, todo checklist (B, C, D e P, nos dois backends) exige esses três valores.

Para desfazer depois da campanha:

```bash
gsettings reset org.gnome.desktop.session idle-delay
gsettings reset org.gnome.desktop.screensaver lock-enabled
gsettings reset org.gnome.settings-daemon.plugins.power idle-dim
```

## 8. BLOCO C — aprovação e pilotos: `bloco_C.sh K`

Depois da revisão da tabela de calibração, no mesmo boot do BLOCO B e com o
mesmo K. O bloco usa a proposta da última tentativa
(`proposta_<backend>_t2.txt`, se existir) e recusa se ela não tiver LOO 0/8.
Depois faz:

1. checklist;
2. aprovação com `aprovar_calibracao.py --aprovador`, com o nome da operadora
   (nunca `--substituir`);
3. **teste de interrupção 1:** Ctrl+C real em primeiro plano. A operadora
   aperta Ctrl+C **uma vez**, logo depois de `Todos os 1 na barreira.
   Soltando...`. O código 130 é o esperado, e o bloco continua;
4. **teste de interrupção 2:** pelo launcher. O bloco espera o início da carga
   no log e manda **um** `kill -INT -- -PID`;
5. em cada teste, confere `sinal_recebido SIGINT` e que não sobraram
   containers, volumes ou redes `dvmm`;
6. só no L-QEMU: piloto funcional de 1 bloco com N = 1, 4, 16, 64 (D10,
   emenda 3);
7. manifesto de imagens e engine;
8. `docker run … --version`, anexado à captura (emenda 1b).

Resultado esperado: `BLOCO C CONCLUÍDO`. O passo seguinte é o reboot e o
BLOCO D.

## 9. BLOCO D — sessão oficial: `bloco_D.sh K` (ou `K continuacao`, ou `K extra X`)

Depois do reboot, com o Docker Desktop "running". O bloco faz:

1. checklist;
2. captura só de leitura;
3. `sleep 300`;
4. preflight oficial;
5. confere a worktree limpa;
6. lança a sessão a partir de `~/campanha_logs`, com
   `--niveis 1 4 16 64 --repeticoes 15 --semente S+K`, o `sessao_id`, a
   sequência, a posição e a origem do sorteio;
7. acompanha os primeiros 2 min (gate do baseline de sessão) e imprime o PID,
   o comando de parada e o `tail` recomendado.

O bloco recusa se a sessão K já foi lançada antes ou se o backend não tem
calibração aprovada. Durante a sessão, o notebook não é usado. O
acompanhamento se limita a um `tail -n 5 <log>` a cada 15–20 min.

## 10. BLOCO E — conferência da sessão: `bloco_E.sh K`

Quando a sessão termina, o bloco:

1. lê `~/campanha_logs/ultimo_lancamento.txt` e recusa se o processo ainda
   roda;
2. acha a pasta da sessão pelo `sessao_id`;
3. confere o `resultado_sessao.json`, o número de rodadas e o `SHA256SUMS`;
4. conta as válidas (`valida: true` **e** verificador independente OK) e
   imprime a tabela backend × N, com o alerta de 10 % de inválidas;
5. confere que não sobraram containers, volumes ou redes `dvmm` e que a
   worktree está limpa;
6. indica o próximo bloco:
   - o D da sessão seguinte;
   - a troca de backend, com B, C e D;
   - uma continuação (D21b);
   - ou blocos extras (D21c).

Se aparecer `ACIMA DE 10%`, a campanha para (D21e).

## 11. BLOCO P — piloto de capacidade: `bloco_P.sh L-DVMM` ou `L-QEMU`

O piloto de capacidade serviu para escolher os níveis altos de N (emenda 3;
código em `77a385d`). Ele não precisa de calibração: na categoria piloto, o
gate fica `nao_calibrado` e só é registrado. A mitigação de tela é
obrigatória. A ordem foi: L-DVMM primeiro; depois a troca para QEMU, o reboot e
o L-QEMU.

O bloco:

1. confere o `SHA256SUMS` e o backend informado;
2. recusa se `~/campanha_logs/capacidade_<BACKEND>.txt` já existir;
3. pede duas confirmações manuais e roda o checklist (com a mitigação), a
   espera de 300 s e o preflight oficial;
4. confere que não há containers, volumes ou redes `dvmm.rodada`;
5. lança pelo launcher um N por vez, em ordem crescente (8, 16, 32, 64 e
   128), com `--categoria piloto --niveis N --repeticoes 1`;
6. espera cada N terminar (até 30 min, sem mandar sinal) e confere de novo os
   recursos;
7. para no primeiro N que falhar: rodada inválida, worker sem 60/60, limpeza
   não confirmada ou recursos sobrando;
8. salva em `~/campanha_logs/capacidade_<BACKEND>.txt` uma tabela com uma
   linha por N:
   - status, workers 60/60, duração da rodada e tempo de logs + limpeza;
   - skew de início e limpeza ok;
   - RAM disponível mínima do host e swap in/out;
   - CPU total média nos 30 s de recuperação, comparada com a do baseline de
     20 s.

Os resultados estão na seção 10.2 do protocolo.

## 12. Em caso de falha

1. **Parar.** A mesma sessão não é relançada, e a ordem não muda. As únicas
   reposições previstas são a continuação e os blocos extras, pelo BLOCO D.
2. **Preservar tudo:**
   - a pasta em `dados/`;
   - em `~/campanha_logs`: os `lancamento_*.log`, `*_lancamento.txt`,
     `PARE_*.txt` e `resumo_*.txt`;
   - os prints.

   Containers e volumes não são apagados à mão.
3. **Interromper uma sessão em andamento:** **um único**
   `kill -INT -- -<PID>`, e esperar o processo sumir de `ps -p <PID>`. Nunca
   mandar um segundo sinal (D23). O PID está no `ultimo_lancamento.txt` e no
   `*_lancamento.txt` mais recente.
4. **Registrar e analisar** o `PARE_*.txt` e a saída do bloco antes de
   continuar.

## 13. Por que esta forma de parar

Teste de 06/12/2026 com um script inofensivo, no mesmo encadeamento do
launcher (`nohup env --default-signal=INT setsid systemd-inhibit … python3`),
com o systemd 259:

- `kill -INT <PID>`: o PID é o do `systemd-inhibit`, que ignora SIGINT e não
  repassa o sinal. O processo Python não recebeu nada, e nada terminou.
- `kill -INT -- -<PID>`: o `setsid` torna o PID líder da sessão e do grupo, e
  o sinal vai ao grupo inteiro. O Python recebeu **um** SIGINT, fez a limpeza
  simulada de 4 s e terminou com 130. O `systemd-inhibit` saiu depois dele, e
  não ficou processo órfão.

O launcher passou a imprimir `kill -INT -- -<PID>` (commit `d2dd846`). O teste
automático simula o `systemd-inhibit` real.

No BLOCO C, o teste 1 roda em primeiro plano, e o Ctrl+C do terminal chega ao
orquestrador **e** ao próprio bloco. Um `trap` mantém o bloco vivo enquanto o
orquestrador faz a limpeza e sai com 130.

## 14. Ocorrências de preparação (antes de qualquer dado oficial)

- **06/12/2026, ~10h30–11h25:** havia no notebook um aplicativo de desktop
  (beta) que cria a própria VM QEMU/KVM. Ele foi removido e o repositório apt
  dele também. Em 06/12 ~11h25 foi conferido que o pacote já não aparecia no
  `dpkg -l`. O checklist dos blocos B e D recusa se o pacote voltar.
- **06/12/2026, ~11h25:** `vboxdrv.service` estava ativo e habilitado no boot.
  O checklist para o serviço a cada boot.
- **06/12/2026, 12:02:45:** o `bloco_B.sh 1` (L-DVMM) parou na captura, antes
  da espera de 300 s, do preflight e do K=8. Nada foi medido.
  - Causa: com o Docker 29.9.3, o format `{{json .Config.Cmd}}` do
    `docker image inspect` falha, porque a imagem `dockervmm-benchmark:1.0`
    (ID `398307c0d127`) só tem ENTRYPOINT.
  - Correção operacional, sem mudança de protocolo (commit `1c0c19a`): o
    format passou a usar `index .Config "Cmd"`.
- **06/12/2026, 12:21:51–12:30:21:** K=8 do L-DVMM, tentativa 1, **calibração
  reprovada** (LOO 1/8; emenda 2b).
  - Registros preservados e nunca aprovados: a pasta
    `dados/piloto/calibracao/20261206_122151_bbe9a7` e a proposta
    `config/propostas/limiares_L-DVMM_20261206T153021Z.json`.
  - Só a baseline 1 reprovou (CPU média, desvio e CPU lógica mais ocupada).
    Houve um pico de 12:22:29 a 12:22:40 nas CPUs 0 e 2, que chegou a 92 %.
  - Causa provável [HIPÓTESE, confiança alta]: a tela do GNOME escureceu e
    bloqueou por inatividade (`idle-delay` de 300 s, igual à espera da emenda
    1). Os indícios:
    - o `gnome-shell` usou ~13,7 % de uma CPU dentro da baseline 1, contra
      ≤ 0,9 % nas outras 7;
    - o journal mostra o `gnome-shell` e o `update-notifier` reagindo às
      12:22:28–39.
  - A mitigação de tela (emenda 2c) foi aplicada antes da tentativa 2.
