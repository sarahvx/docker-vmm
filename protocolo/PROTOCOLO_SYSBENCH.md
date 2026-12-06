# Protocolo Sysbench Linux — congelado antes da sessão 1

**Estado:** rascunho para congelamento (06/12/2026). Os itens marcados
**[PROPOSTA — aguarda ok da Sarah]** ainda não valem. O protocolo fica
congelado no commit em que nenhum item [PROPOSTA] restar, e esse commit tem de
existir antes do primeiro dado da sessão 1. Mudanças posteriores entram como
desvio declarado, sem apagar o texto anterior. A operação está em
[roteiro_manual_campanha.md](roteiro_manual_campanha.md).

## 1. Desenho

- **Hardware:** Lenovo IdeaPad 1-15IAU7, i7-1255U (CPUs 0–3 = 2 P-cores com HT;
  4–11 = E-cores), ~11 GiB de RAM, Ubuntu, kernel 7.0.0-44-generic. VM do
  Docker: 4 vCPU, ~4 GiB, 1 GiB de swap.
- **Backends** (escopo Linux aprovado pelo professor em 03/12): L-DVMM (Docker
  Desktop + Docker VMM) e L-QEMU (Docker Desktop + QEMU/KVM). Windows
  congelado e preservado, fora desta campanha.
- **Fator:** N containers simultâneos = 1, 2, 4. **Unidade experimental:** a
  rodada. 30 rodadas válidas por condição (backend × N). Workers e amostras por
  segundo não são repetições.
- **Carga:** Sysbench CPU, imagem `dockervmm-benchmark:1.0` (versão do pacote
  APT não fixada; registrada com `--version`), 1 thread por container,
  `--cpu-max-prime=10000 --events=0 --report-interval=1 --time=72`. Descarta
  [1s]–[10s]; analisa [11s]–[70s] (60 relatórios, selecionados por índice).
  Agregado = soma por índice entre os N workers. Início sincronizado por
  barreira `flock`.
- **Rodada nominal de 125 s:** 20 s de baseline + 3 s + 72 s de carga + 30 s de
  recuperação. Baseline de sessão: 60 s.
- **Coletor do host:** `host_monitor.py` lê `/proc/stat`, `/proc/meminfo` e
  `/proc/vmstat` a cada 1 s, em CSV, com registro de eventos.
- **Sessões:** 4, em ABBA ou BAAB (D14: A = L-DVMM, B = L-QEMU). Cada sessão
  tem 15 blocos completos aleatorizados de N = 1, 2, 4 (45 rodadas, ~1h45),
  ou seja, `--repeticoes 15`. 2 sessões × 15 = 30 rodadas por condição.
  **[PROPOSTA — aguarda ok da Sarah]** `--repeticoes 15` por sessão.
- **Sorteio:** `random.Random(S).choice(("ABBA","BAAB"))` em
  `scripts/sortear_sessoes.py`, rodado uma vez pela Sarah, salvo em
  `protocolo/sorteio_sessoes.json` com a versão do Python e comitado. As
  sessões 1–4 usam as sementes S+1, S+2, S+3, S+4 (ordem dos blocos).
  **[PROPOSTA — aguarda ok da Sarah]** S = 20261206.
- **Total Sysbench:** 2 backends × 3 N × 30 = 180 rodadas válidas, mais 5–10%
  de reserva. **[PENDENTE]** A regra de uso da reserva precisa estar escrita
  aqui antes da sessão 1; a diretriz é a da seção 5.

## 2. Calibração e gate (regra v1)

- K=8 baselines de 60 s por backend, com boot limpo, preflight oficial PASS,
  Resource Saver inativo e o mesmo código (SHA de `host_monitor.py` e
  `baseline.py` registrado e conferido).
- Seis métricas: média da CPU total, desvio da CPU total, média da CPU lógica
  mais ocupada, RAM disponível mínima, swap-in total, swap-out total. Limite
  superior = máximo × 1,25 + folga (CPU +1,0 p.p.; swap +100 páginas). RAM:
  limite inferior = mínimo × 0,90. Aprovação só com 0 reprovações no
  leave-one-out.
- É um gate operacional de sanidade, não um teste estatístico. O LOO é quase
  vazio; a validação real é a checagem retrospectiva do baseline sujo de 04/12
  21:46 (L-DVMM) contra os limites L-DVMM
  (`scripts/checagem_retrospectiva_gate.py`).
- Fluxo: `orchestrator --somente-baseline 8` → `calibrar_baseline.py` (só
  escreve em `config/propostas/`) → revisão humana da tabela →
  `aprovar_calibracao.py --aprovador` (exige worktree limpa; grava
  `config/limiares_<backend>.json`; não sobrescreve sem `--substituir`) → o
  modo oficial carrega e valida. Sem calibração = `nao_calibrado` = modo
  oficial bloqueado depois do baseline de sessão de 60 s e antes de criar
  containers.

## 3. Decisões aprovadas (D1–D16)

D1 gate = sanidade operacional; margens mantidas; justificativa
retrospectiva. D2 aprovar só com 0 reprovações no LOO. D3 aprovação explícita
e rastreável. D4 K=8 refeito por backend com identidade de código (o ensaio de
05/12 não vale). D5 preflight oficial antes de cada K=8 e de cada sessão. D6
as 3 sessões de repouso de 5 min do protocolo de 23/11 foram substituídas pelo
K=8 + baselines da campanha (desvio declarado). D7 nenhuma exclusão por
resultado (quedas de EPS são reportadas, não excluídas). D8 swap absoluto não
é métrica (limitação). D9 overhead do coletor medido depois da campanha. D10
L-QEMU: piloto funcional N=1,2,4 ×2 + manifesto antes da 1ª sessão oficial
desse backend. D11 congelamento + checagem automática do SHA de
`host_monitor.py` e `baseline.py`. D12 Resource Saver inativo obrigatório no
oficial. D13 `sinal_recebido` + teste de Ctrl+C real nos dois backends. D14 A
= L-DVMM, B = L-QEMU, semente mestra única. D15 `--backend` obrigatório
(aborta se o backend detectado divergir). D16 preparar só o backend que abre;
o outro é preparado entre sessões, antes da sua 1ª sessão oficial.

## 4. Ambiente durante as medições

Boot limpo. Só um terminal aberto (sem navegador, VS Code, agentes, Discord,
Claude Desktop). Nenhuma VM de outro hipervisor; módulo do VirtualBox
descarregado (`systemctl stop vboxdrv.service`, reversível). Carregador
ligado. Perfil de energia igual na calibração e nas sessões (`balanced`, turbo
permitido). Sem suspensão: o launcher usa `systemd-inhibit`, a tampa fica
aberta e a suspensão automática na tomada fica desligada. Resource Saver
inativo, com print antes de cada sessão. Notebook quieto: no máximo
`tail -n 5` do log a cada 15–20 min. Nunca `swapoff`.
**[PROPOSTA — aguarda ok da Sarah]** Reboot limpo antes de cada sessão (no
mínimo a cada troca de backend), com a troca de backend feita antes do reboot.

## 5. Falhas e substituições

Categorias: `falha_workload`, `falha_instrumentacao`, `falha_infraestrutura`.
Uma rodada só é inválida por critério técnico pré-declarado (janela 11–70
incompleta, worker falhou, Docker não responsivo, verificador independente
falhou), nunca pelo valor medido. A 1ª falha de saúde do Docker encerra a
sessão; a reposição é uma "sessão de continuação" declarada. Todas as
tentativas são relatadas.

## 6. Plano de análise **[PROPOSTA — aguarda ok da Sarah]**

- **Métrica primária:** EPS agregado da rodada (média dos 60 agregados de 11 a
  70). Secundária: EPS por worker (agregado/N).
- **RQ3:** CPU total do host (média), CPU por CPU lógica, RAM disponível
  (mínima e média) e deltas de swap na janela de carga (início da carga +10 s
  até +70 s; o alinhamento de ~1 s não está demonstrado), e o delta em relação
  ao baseline da própria rodada.
- **Comparações primárias:** L-DVMM vs L-QEMU dentro de cada N (3 por
  métrica, correção de Holm). **RQ4:** efeito de N dentro de cada backend.
- Relatar média, DP, mediana, IC 95% bootstrap por rodada (semente fixa
  registrada), diferença de médias com IC e diferença relativa em %. Testes
  (Welch; Mann-Whitney como sensibilidade) são secundários.
- **Sessão como bloco:** médias por sessão e checagem do efeito de
  sessão/ordem (sessões 1 e 4 vs 2 e 3). Modelo misto só exploratório.
- Dados da campanha = pastas `dados/oficial/`. O campo `uso` de
  `configuracao_usada.json` traz o texto legado
  `APENAS_TESTE_FUNCIONAL_NAO_PUBLICAR_COMO_RESULTADO` também no modo oficial;
  o que identifica a campanha é `categoria: "oficial"`.

## 7. Limitações e hipóteses abertas

- Um único notebook; 2 sessões por backend (sessão e backend parcialmente
  confundidos); frequência e temperatura não amostradas (amostrador térmico
  P1-3 não feito); janela do host não alinhada ao segundo; `systemd-inhibit`
  não protege contra firmware ou bateria crítica; Resource Saver declarado pela
  operadora, não verificado pelo programa; a aprovação da calibração é
  rastreabilidade, não autenticação; a identificação do backend usa processos
  e descritores KVM (consistência, não identificação oficial).
- Queda de EPS em ~s51–61 no piloto L-QEMU N=1: o host estava plano no
  coletor; a hipótese térmica/de potência continua aberta.
- Incidente Docker de 04/12 ("kvm fail entry", com o VirtualBox usando
  `/dev/kvm`): causa relatada pela operadora, consistente com os logs; piloto
  contaminado; não afeta dados oficiais.
