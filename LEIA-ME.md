# Projeto Docker VMM — orquestrador BÁSICO (v0.1)

Esta versão serve para **aprender e validar a automação** antes de implementar o experimento científico completo.

## O que ela faz

1. Confere se o Docker Desktop responde, se o contexto é `desktop-linux`, se a VM tem 4 CPUs e se a imagem `dockervmm-benchmark:1.0` está disponível.
2. Inicia os containers em segundo plano (`docker run -d`), com Sysbench CPU e 1 thread por container.
3. Espera os containers terminarem, salva um log por container e um CSV com **diagnósticos**, não com resultados científicos.
4. Remove **somente** os containers que o próprio programa criou.
5. Salva o identificador da imagem, os parâmetros e algumas informações sobre o Docker para rastreabilidade.

**Não implementa** sincronização por barreira/T0, monitoramento do host, aquecimento descartado, linha de base, controle de falhas robusto para milhares de rodadas, balanceamento experimental ou comparação de backends. As medidas de throughput individuais não devem ser somadas ou usadas no artigo como se o início tivesse sido sincronizado. A saída `ok_tecnico` significa apenas que o container terminou com sucesso.

## Instalar com segurança

O arquivo novo se chama `scripts/orchestrator.py`, mas **não substitua sem guardar o atual**.

No terminal:

```bash
cd ~/docker-vmm
cp scripts/orchestrator.py ~/orchestrator_backup_antes_basico.py
```

Extraia o pacote baixado e copie **apenas** `scripts/orchestrator.py` para `~/docker-vmm/scripts/orchestrator.py`. Coloque `tests/test_orchestrator_basico.py` em `~/docker-vmm/tests/`, se desejar executar os testes unitários. **Não substitua** os scripts de diagnóstico, os logs históricos nem o Dockerfile.

O projeto deve conter:

```text
docker-vmm/
├── docker/Dockerfile           # já existente
├── scripts/
│   └── orchestrator.py        # este arquivo
├── tests/
│   └── test_orchestrator_basico.py
└── dados/                     # já ignorado no Git
```

## Executar

Abra o Docker Desktop e confira na interface se está selecionado o **Docker VMM** e se o **Resource Saver está OFF**. O código não consegue comprovar a seleção pelo nome do backend, somente o contexto Docker e alguns recursos da VM.

Na pasta `~/docker-vmm/scripts`:

```bash
python3 orchestrator.py
```

**Não é preciso instalar `psutil`**, porque esta etapa ainda não mede CPU e RAM do hospedeiro. Só é necessário Python 3, Docker Desktop em funcionamento e a imagem do benchmark já construída.

As configurações ficam no começo do próprio arquivo:

```python
IMAGEM = "dockervmm-benchmark:1.0"
NIVEIS = [1]
REPETICOES = 1
DURACAO = 15
THREADS = 1
LIMITE_PRIMOS = 10000
```

**Primeiro teste:** deixe `[1]` e `1` repetição. Só depois do teste funcional bem-sucedido considere `[1, 2, 4]`. Esta versão limita os testes a no máximo 4 containers, 3 repetições e 120 segundos por rodada para evitar iniciar acidentalmente a campanha final.

## Saídas

Cada execução cria uma pasta exclusiva:

```text
dados/testes_basicos/AAAAmmdd_HHMMSS_XXXXXX/
├── configuracao_usada.json
├── resultados.csv
└── N1_rep1/
    └── container_001.log
```

Os arquivos em `dados/` não devem ser enviados ao GitHub sem revisão. O nome `configuracao_usada.json` é apenas o **registro de saída** gerado automaticamente: você **não precisa criar ou editar JSON nenhum**.

## Testar o leitor sem Docker

No pacote extraído, a partir da raiz dele:

```bash
python3 -m unittest discover -s tests -p 'test_orchestrator_basico.py' -v
```

Esses testes verificam o leitor do Sysbench, a criação e limpeza de 4 containers simulados e o registro correto de falha simulada. Eles **não substituem** a validação com containers reais.

## Próximas etapas

Depois do teste de um container, validar N=2 e N=4. Em seguida, **separadamente**, voltar a incluir a barreira de sincronização e o monitoramento do hospedeiro, cada componente acompanhado de testes, e só então revisar o protocolo científico. O planejamento posterior prevê 30 repetições por condição após aprovação; esta implementação não deve ser utilizada nessa coleta.
