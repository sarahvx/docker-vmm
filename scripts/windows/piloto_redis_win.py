"""Kit mínimo de PILOTOS DE CAPACIDADE do Redis no Windows (W-DVMM × W-WSL2).

PILOTO: não é dado oficial, não exige protocolo congelado nem gate de baseline.
Uma rodada por N pares (padrão 1, 4, 16, 32 = 2, 8, 32, 64 containers), em
ordem crescente, num único backend por execução. Saída em
%USERPROFILE%\\evidencias_windows\\pilotos\\PILOTO_redis_<backend>_<data>_<hora>
(fora do repositório; --destino dentro de resultados/ ou dados/ é recusado).

Reaproveita, sem alterar, o código do Linux e o kit do Sysbench:
- scripts/redis_prototipo.py: RodadaRedis inteira (rede bridge interna, pré-carga
  de 10.000 chaves, barreira por arquivo, aquecimento 10 s + medição 60 s só GET,
  finalizar() com limpeza e inventário, auditar() com os critérios 1–5 e 7).
  Esta subclasse troca só o coletor (ColetorWin) e o pré-voo (sem /proc do host).
- scripts/redis_sessao.py: freios da VM (15 % livre, MemTotal 1 %), leitura do
  aquecimento, diagnóstico de janela, métricas, categorias, RAM do host por fase,
  colunas do CSV.
- scripts/redis_capacidade.py: avaliar_nivel (20 % livre no pico, projeção 25 %).
- scripts/windows: coletor_win, backend_win e ParadaSegura/VigiaRamHost do kit
  do Sysbench.

Adaptações em tempo de execução (nenhum arquivo é alterado): durante o piloto,
`redis_prototipo.capturar_janela` aponta para `capturar_janela_win` (resumo sem
pswp*, W4) e `redis_prototipo.CONTEXTO` para o contexto escolhido
(--contexto, padrão "desktop-linux"); os valores originais voltam no fim.

Critérios de validade 1–9 (PROTOCOLO_REDIS.md, seção 5): 1–5 e 7 pela
auditoria/finalização do protótipo; 6 pelo coletor (suficiência de baseline,
carga e recuperação; código 0); 8 pela parada segura (rodada interrompida não
é válida); 9 pelos freios (rodada com freio não é válida).

Uso, na raiz do repositório, no PowerShell:
  $env:PYTHONUTF8 = "1"
  .\\.venv\\Scripts\\python -B -m scripts.windows.piloto_redis_win --backend W-WSL2
"""
import argparse
import csv
import hashlib
import json
import re
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from scripts import redis_capacidade as capacidade
from scripts import redis_prototipo as prototipo
from scripts import redis_sessao as rs
from scripts.orchestrator import gerar_sha256sums
from scripts.windows import (backend_win, codigos_saida_win, energia_win, latencia_win,
                             processos_win)
from scripts.windows.coletor_win import ColetorWin, capturar_janela_win, resumir_janela_win
from scripts.windows.piloto_sysbench_win import (
    DESTINO_PADRAO,
    ParadaSegura,
    VigiaRamHost,
    manter_acordado,
    ram_host_disponivel_mib,
    validar_destino,
)

RAIZ = Path(__file__).resolve().parents[2]
NIVEIS_PADRAO = (1, 4, 16, 32)
VERSAO_DD_ESPERADA = "4.103.0"   # W1: versão fixada pela autora
CONTEXTO_PADRAO = "desktop-linux"
IDS_LINUX = {   # DECISOES_WINDOWS.md, seção 3 (W15)
    "redis": "sha256:bb302517211721bf85ae3152b663c848a7cb36e79b02d69239ce20b5ddce95be",
    "memtier": "sha256:9478d004829e33c682272b82c8380b6098447b842de7f05dfaf7cbc728ade865",
}
REFERENCIAS = {"redis": prototipo.IMAGEM_REDIS, "memtier": prototipo.IMAGEM_CLIENTE}
RAM_HOST_MINIMA_KIB = rs.FREIO_HOST_DISPONIVEL_MIN_KIB   # 2 GiB, como no Linux
RAM_HOST_PARADA_MIB = 1024
AVISO_PILOTO = ("PILOTO DE CAPACIDADE REDIS: NÃO É DADO OFICIAL. Sem protocolo congelado, "
                "sem gate de baseline. Serve só para escolher os níveis de N (W7).\n")
ARQUIVOS_CODIGO = (
    "scripts/windows/piloto_redis_win.py", "scripts/windows/piloto_sysbench_win.py",
    "scripts/windows/coletor_win.py", "scripts/windows/backend_win.py",
    "scripts/redis_prototipo.py", "scripts/redis_sessao.py", "scripts/redis_cliente.py",
    "scripts/redis_metricas.py", "scripts/redis_latencia.py", "scripts/redis_capacidade.py",
    "scripts/windows/latencia_win.py",
    "scripts/baseline.py", "scripts/host_monitor.py", "scripts/orchestrator.py",
)


# ------------------------------------------------------------ adaptação em tempo de execução

@contextmanager
def adaptar_prototipo(contexto):
    """Troca, só durante o piloto, o resumo de janela e o contexto do Docker."""
    originais = (prototipo.capturar_janela, prototipo.CONTEXTO)
    prototipo.capturar_janela = capturar_janela_win
    prototipo.CONTEXTO = contexto
    try:
        yield
    finally:
        prototipo.capturar_janela, prototipo.CONTEXTO = originais


def sha256_codigo():
    return {nome: hashlib.sha256((RAIZ / nome).read_bytes()).hexdigest() for nome in ARQUIVOS_CODIGO}


# ------------------------------------------------------------ rodada

class RodadaRedisWin(prototipo.RodadaRedis):
    """RodadaRedis com coletor Windows e pré-voo sem /proc do host."""

    def __init__(self, pasta, tentativa, backend, n, *, fabrica_coletor=ColetorWin,
                 recuperacao_s=prototipo.DURACAO_RECUPERACAO_S, conferencia_backend=None,
                 fotografar_processos=processos_win.foto_processos):
        super().__init__(
            pasta, tentativa, backend, n, REFERENCIAS["redis"], REFERENCIAS["memtier"],
            categoria="piloto", estado_resource_saver="desconhecido",
            metadados_sessao={"sessao_id": tentativa, "plataforma": "windows"},
            calibracao_baseline={"uso": "piloto_windows_sem_gate", "arquivo": None},
            duracao_recuperacao_s=recuperacao_s,
        )
        self.coletor = fabrica_coletor(pasta, tentativa)
        self.fotografar_processos = fotografar_processos
        self.fotos_processos = {}
        self.conferencia_backend = conferencia_backend or {}
        self.configuracao["contexto"] = prototipo.CONTEXTO
        self.configuracao["monitoramento_host"] = {
            "coletor": "scripts/windows/coletor_win.py", "fonte": "psutil",
            "intervalo_s": 1.0, "pswp": "vazio (W4)", "swap": "uso do pagefile"}
        self.salvar_configuracao()

    def evento(self, nome, *args, **kwargs):
        # Tempo de CPU por processo: só duas leituras, nas marcas da janela de carga.
        if nome == "janela_carga_inicio":
            self.fotos_processos["inicio"] = processos_win.fotografar(self.fotografar_processos)
        super().evento(nome, *args, **kwargs)
        if nome == "janela_carga_fim":
            self.fotos_processos["fim"] = processos_win.fotografar(self.fotografar_processos)

    def pre_voo(self):
        info = json.loads(prototipo.docker("info", "--format", "{{json .}}").stdout)
        if (info.get("OperatingSystem"), info.get("OSType"), info.get("NCPU")) != (
                "Docker Desktop", "linux", backend_win.VCPUS_ESPERADAS):
            raise RuntimeError("Esperado Docker Desktop Linux com 4 vCPUs (W2).")
        self.configuracao["vm"] = {
            "kernel": info.get("KernelVersion"), "vcpus": info.get("NCPU"),
            "ram_bytes": info.get("MemTotal"), "engine": info.get("ServerVersion"),
            "evidencia_backend": self.conferencia_backend}
        imagens = {}
        for nome, referencia in self.referencias.items():
            imagem, = json.loads(prototipo.docker("image", "inspect", "--", referencia).stdout)
            if (imagem.get("Os"), imagem.get("Architecture")) != ("linux", "amd64"):
                raise RuntimeError(f"Imagem {referencia} precisa ser linux/amd64.")
            imagens[nome] = {"id": imagem["Id"], "repo_digests": imagem.get("RepoDigests") or [],
                             "plataforma": "linux/amd64",
                             "rotulos": (imagem.get("Config") or {}).get("Labels") or {}}
        self.configuracao["imagens"] = imagens
        self.configuracao["sha256_codigo_windows"] = sha256_codigo()
        self.salvar_configuracao()

    def preparar_servidor(self, par, comandos):
        """Igual ao do protótipo, mas a pré-carga RESP vai em BYTES.

        `redis_prototipo.docker()` usa text=True; no Windows o stdin em modo texto
        troca "\n" por "\r\n" ao escrever, e o "\r\n" do RESP viraria "\r\r\n"
        (pré-carga quebrada, critério 2). Os outros comandos não mandam stdin.
        """
        prazo = time.monotonic() + 20
        while True:
            ping = prototipo.docker("container", "exec", par.servidor, "redis-cli", "PING",
                                    verificar=False, limite=5)
            if ping.returncode == 0 and ping.stdout.strip() == "PONG":
                break
            if time.monotonic() >= prazo:
                raise RuntimeError(f"Redis do par {par.numero} não respondeu PONG.")
            time.sleep(0.2)
        versao = prototipo.docker("container", "exec", par.servidor, "redis-cli", "--raw",
                                  "INFO", "server").stdout
        if f"redis_version:{prototipo.VERSAO_REDIS}" not in versao.splitlines():
            raise ValueError(f"Versão do servidor Redis inesperada no par {par.numero}.")
        (self.pasta_par(par) / "redis-info-server.txt").write_text(versao, encoding="utf-8")
        self.evento("servidor_pronto", worker=par.numero)
        carga = docker_bytes("container", "exec", "-i", par.servidor, "redis-cli", "--pipe",
                             "--pipe-timeout", "10", entrada=comandos.encode("ascii"), limite=25)
        (self.pasta_par(par) / "pre-carga.log").write_text(carga.stdout + carga.stderr,
                                                           encoding="utf-8")
        quantidade = prototipo.docker("container", "exec", par.servidor, "redis-cli",
                                      "DBSIZE").stdout.strip()
        if carga.returncode or not re.search(rf"^errors: 0, replies: {prototipo.CHAVES}$",
                                             carga.stdout, re.M):
            raise RuntimeError(f"Falha na pré-carga do par {par.numero}.")
        if quantidade != str(prototipo.CHAVES):
            raise ValueError(f"Par {par.numero} com {quantidade} chaves. Esperadas {prototipo.CHAVES}.")
        self.evento("pre_carga_concluida", worker=par.numero, detalhe=f"chaves={quantidade}")

    def ids_containers(self):
        return [cid for par in self.pares for cid in (par.servidor, par.cliente) if cid]


def docker_bytes(*argumentos, entrada, limite=20):
    """docker com stdin binário (sem tradução de fim de linha); saída como texto."""
    r = subprocess.run(["docker", "--context", prototipo.CONTEXTO, *argumentos], input=entrada,
                       capture_output=True, timeout=limite)
    return subprocess.CompletedProcess(r.args, r.returncode,
                                       r.stdout.decode("utf-8", errors="replace"),
                                       r.stderr.decode("utf-8", errors="replace"))


class FreioMemoriaHost(rs.FreioMemoria):
    """Freio pela RAM do Windows (host), não pela memória da VM."""


MSG_FREIO_VM_LINUX = "FREIO DE MEMÓRIA do driver (VM abaixo do limite)"
MSG_FREIO_HOST = "FREIO DE MEMÓRIA do host (RAM disponível do Windows abaixo do limite)"


def conferir_memoria_host_win(ler_ram_mib, total_kib=None):
    """Mesmo freio do Linux (2 GiB disponíveis antes da rodada), lido do Windows."""
    try:
        disponivel_kib = int(ler_ram_mib() * 1024)
    except Exception as erro:  # sem leitura não segue
        raise FreioMemoriaHost(f"freio de memória: leitura do host falhou ({erro})") from erro
    if disponivel_kib < RAM_HOST_MINIMA_KIB:
        raise FreioMemoriaHost(f"freio de memória: host com {disponivel_kib // 1024} MiB disponíveis "
                              f"(< {RAM_HOST_MINIMA_KIB // 1024} MiB) antes da rodada")
    return {"memtotal_kib": total_kib, "memavailable_kib": disponivel_kib}


def ram_total_host_kib():
    import psutil

    return psutil.virtual_memory().total // 1024


def resumo_host_win(rodada):
    carga = (resumir_janela_win(rodada.pasta, "janela_carga_inicio", "janela_carga_fim")
             if rodada.carga_iniciada else None)
    baseline = (rodada.baseline_host.get("baseline_rodada") or {}).get("resumo")
    return {"carga": carga, "baseline_rodada": baseline,
            "suficiencia_carga": rodada.baseline_host.get("suficiencia_amostral_host"),
            "suficiencia_baseline": ((rodada.baseline_host.get("baseline_rodada") or {})
                                     .get("suficiencia") or {}).get("estado"),
            "suficiencia_recuperacao": ((rodada.baseline_host.get("recuperacao") or {})
                                        .get("suficiencia") or {}).get("estado")}


def executar_rodada_win(pasta_sessao, backend, ordem, n, n_anterior, *, ler_ram_host,
                        ram_host_parada_mib=RAM_HOST_PARADA_MIB, total_host_kib=None,
                        fabrica_coletor=ColetorWin, recuperacao_s=prototipo.DURACAO_RECUPERACAO_S,
                        conferencia_backend=None, fabrica_rodada=RodadaRedisWin,
                        fotografar_processos=processos_win.foto_processos):
    """Uma rodada, como Sessao.executar_rodada do Linux, sem pthread_sigmask."""
    id_rodada = f"piloto_pos{ordem:02d}_N{n}"
    pasta = Path(pasta_sessao) / id_rodada
    pasta.mkdir()
    inicio = time.monotonic()
    rodada = fabrica_rodada(pasta, uuid4().hex, backend, n, fabrica_coletor=fabrica_coletor,
                            recuperacao_s=recuperacao_s, conferencia_backend=conferencia_backend,
                            fotografar_processos=fotografar_processos)
    resumo = {"rodada": id_rodada, "backend": backend, "bloco": 1, "posicao": ordem, "n": n,
              "containers": 2 * n, "tentativa": rodada.tentativa, "n_anterior": n_anterior,
              "recuperacao_s": recuperacao_s, "categoria": "piloto",
              "janela_validada_funcionalmente": False}
    codigo = 0
    vigia = None
    try:
        rodada.iniciou_coletor = True
        rodada.coletor.iniciar()
        rodada.pre_voo()
        resumo["memoria_host_pre_rodada"] = conferir_memoria_host_win(ler_ram_host, total_host_kib)
        leituras = resumo["memoria_vm_durante_criacao"] = []

        def frear(par):
            if par.numero % rs.FREIO_CADA_PARES == 0 or par.numero == n:
                leitura = {"servidores_iniciados": par.numero, **rs.memoria_vm(rodada)}
                leituras.append(leitura)
                rs.conferir_memoria_vm(leitura, f"com {par.numero} servidores iniciados")
                if len(leituras) == 1:
                    resumo["memtotal_diferenca_docker_info"] = rs.conferir_memtotal_vm(
                        leitura, (rodada.configuracao.get("vm") or {}).get("ram_bytes"))

        def ler_aquecimento(fim_previsto):
            # Melhor esforço (emenda de 07/12/2026), igual ao Linux.
            tempos = resumo["tempos_leitura_aquecimento"] = {
                "consulta_clientes_s": None, "leitura_vm_s": None, "margem_s": None}
            limite = fim_previsto - time.monotonic()
            if limite < prototipo.LEITURA_AQUECIMENTO_MIN_S:
                leitura = {"erro": f"sem tempo antes do fim do aquecimento ({limite:.2f} s)"}
            else:
                inicio_leitura = time.monotonic()
                try:
                    bruta = rodada.ler_memoria_aquecimento(limite)
                    leitura = {**rs.ler_meminfo(bruta.pop("meminfo")), **bruta,
                               "pares": n, "container": "cliente do par 1"}
                except (RuntimeError, OSError, ValueError, TypeError, KeyError, AttributeError,
                        subprocess.SubprocessError) as erro:
                    leitura = {"erro": f"{type(erro).__name__}: {erro}",
                               "falha_docker": rs.falha_do_docker(erro)}
                fim_leitura = time.monotonic()
                tempos["leitura_vm_s"] = round(fim_leitura - inicio_leitura, 3)
                tempos["margem_s"] = round(fim_previsto - fim_leitura, 3)
            resumo["memoria_vm_aquecimento"] = leitura
            resumo["leitura_aquecimento_ok"] = False
            resumo["leitura_aquecimento_motivo"] = leitura.get("erro") or "não conferida"
            if leitura.get("memtotal_kib") and leitura.get("memavailable_kib") is not None:
                rs.conferir_memoria_vm(leitura, "no meio do aquecimento (memtier do aquecimento ativos)")

        def frear_entre_fases():
            resumo["memoria_vm_entre_fases"] = rs.memoria_vm(rodada)
            rs.conferir_memoria_vm(resumo["memoria_vm_entre_fases"],
                                   "entre as fases (clientes ativos, antes da medição)")

        def matar_carga():
            rodada.evento("freio_ram_host")
            ids = rodada.ids_containers()
            if ids:
                prototipo.docker("container", "kill", *ids, verificar=False, limite=60)

        rodada.ao_iniciar_servidor = frear
        rodada.ao_entre_fases = frear_entre_fases
        rodada.ao_aquecimento = ler_aquecimento
        rodada.preparar()
        resumo["memoria_vm_pos_preparo"] = rs.memoria_vm(rodada)
        rs.conferir_memoria_vm(resumo["memoria_vm_pos_preparo"], "depois de criar os 2N containers")
        vigia = VigiaRamHost(ler_ram_host, ram_host_parada_mib, matar_carga)
        vigia.start()
        rodada.executar_fases()
        resumo["memoria_vm_depois_medicao"] = rs.memoria_vm(rodada)
    except KeyboardInterrupt:
        rodada.interrompida = True
        resumo["interrupcao"] = signal.Signals(signal.SIGINT).name
        codigo = 130
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as erro:
        resumo["erro_execucao"] = f"{type(erro).__name__}: {erro}"
        resumo["freio_memoria"] = isinstance(erro, rs.FreioMemoria)
        if resumo["freio_memoria"]:
            resumo["origem_freio"] = "host" if isinstance(erro, FreioMemoriaHost) else "vm"
        resumo["freio_cego"] = isinstance(erro, rs.FreioCego)
        resumo["falha_docker"] = rs.falha_do_docker(erro) or getattr(erro, "falha_docker", False)
        codigo = 1
    finally:
        if vigia is not None:
            vigia.parar.set()
            vigia.join(5)
            resumo["ram_host_minima_vigia_mib"] = vigia.minimo_mib
            if vigia.disparou is not None:
                resumo["freio_memoria"] = True
                resumo["origem_freio"] = "host"
                resumo["falha_docker"] = False
                resumo["erro_execucao"] = (
                    f"FreioMemoria: RAM disponível do Windows caiu para {vigia.disparou:.0f} MiB "
                    f"(< {ram_host_parada_mib} MiB) durante a carga; containers mortos")
                codigo = codigo or 1
        try:
            resumo["erros_limpeza"] = rodada.finalizar()
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as erro:
            resumo["erros_limpeza"] = [str(erro)]
        if rodada.interrupcao_recuperacao:
            resumo["interrupcao"] = rodada.interrupcao_recuperacao
            codigo = 130
        resumo["falhas_instrumentacao"] = rodada.falhas_instrumentacao
        if "memoria_vm_aquecimento" in resumo:
            ok, motivo = rs.validar_leitura_aquecimento(
                resumo["memoria_vm_aquecimento"], [rodada.pasta_par(p) for p in rodada.pares])
            resumo["leitura_aquecimento_ok"], resumo["leitura_aquecimento_motivo"] = ok, motivo
        if codigo == 0 and not resumo["erros_limpeza"] and not rodada.falhas_instrumentacao:
            try:
                resumo.update(rodada.auditar())
                # Latência pela tabela .txt (o .hgrm do memtier é log compactado).
                resumo["metricas"] = latencia_win.metricas_rodada_win(
                    rodada, rs.metricas_rodada(rodada))
            except (RuntimeError, OSError, ValueError, KeyError) as erro:
                resumo["erro_validacao"] = f"{type(erro).__name__}: {erro}"
                resumo["janela_validada_funcionalmente"] = False
                codigo = 1
        if "janela_vm" not in resumo:
            resumo["diagnostico_janela"] = rs.diagnostico_janela(pasta, n)
        if rodada.fotos_processos:
            comparacao = processos_win.comparar(
                rodada.fotos_processos.get("inicio"), rodada.fotos_processos.get("fim"),
                pids_coletor=[getattr(getattr(rodada.coletor, "processo", None), "pid", None)])
            resumo["cpu_processos"] = processos_win.resumo_curto(comparacao)
            rs.salvar_json(pasta / "cpu_processos.json",
                           {"comparacao": comparacao, "leituras": rodada.fotos_processos})
        resumo["host"] = resumo_host_win(rodada)
        resumo["memoria_host_carga"] = rs.pico_memoria_host(resumo)
        resumo["ram_host"] = rs.ram_host_rodada(pasta, resumo["host"], n_anterior)
        codigo = codigo or int(bool(resumo["erros_limpeza"] or rodada.falhas_instrumentacao))
        resumo["codigo"] = codigo
        resumo["valida"] = codigo == 0 and resumo["janela_validada_funcionalmente"] is True
        resumo["categorias_falha"] = rs.categorias_da_rodada(resumo)
        resumo["status"] = ("valida" if resumo["valida"]
                            else "interrompida" if resumo.get("interrupcao") else "invalida")
        resumo["imagens"] = rodada.configuracao.get("imagens")
        resumo["duracao_rodada_s"] = round(time.monotonic() - inicio, 3)
        rs.salvar_json(pasta / "resultado_rodada.json", resumo)
    if resumo.get("interrupcao"):
        raise KeyboardInterrupt("parada segura")
    return resumo


# ------------------------------------------------------------ pré-condições e sessão

def conferir_contexto(contexto):
    r = prototipo.docker("context", "inspect", contexto, verificar=False, limite=15)
    return r.returncode == 0


def conferir_imagens_win():
    """IDs locais das duas imagens (None se ausente) e comparação com o Linux."""
    ids = {}
    for nome, referencia in REFERENCIAS.items():
        r = prototipo.docker("image", "inspect", "--format", "{{.Id}}", "--", referencia,
                             verificar=False, limite=30)
        ids[nome] = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    return {"referencias": REFERENCIAS, "ids": ids, "ids_linux": IDS_LINUX,
            "iguais_ao_linux": {nome: ids[nome] == IDS_LINUX[nome] for nome in ids}}


def problemas_iniciais(conf, imagens, contexto_ok, args):
    problemas = list(conf["motivos"])
    if conf.get("docker_desktop_versao") and conf["docker_desktop_versao"] != args.versao_docker_desktop:
        problemas.append(f"Docker Desktop {conf['docker_desktop_versao']} ≠ "
                         f"{args.versao_docker_desktop} fixada (W1)")
    if not contexto_ok:
        problemas.append(f"contexto Docker {args.contexto!r} não existe (`docker context ls`)")
    for nome, imagem_id in imagens["ids"].items():
        if imagem_id is None:
            problemas.append(f"imagem {REFERENCIAS[nome]} ausente neste backend (W15)")
        elif not imagens["iguais_ao_linux"][nome] and not args.aceitar_imagem_diferente:
            problemas.append(f"ID de {REFERENCIAS[nome]} ({imagem_id}) ≠ ID das campanhas Linux (W15)")
    return problemas


def decidir_escalada(rodadas, n, anterior, proximo):
    """Uma rodada por N: avaliar_nivel do Linux com 1 rodada esperada."""
    codigo, mensagens, contagem = capacidade.avaliar_nivel(
        rodadas, n, esperadas=1, anterior=anterior or 0, proximo=proximo or 0)
    # avaliar_nivel (Linux, não alterado) atribui todo freio à VM; no Windows o freio
    # pode ser da RAM do host (antes da rodada ou pelo vigia durante a carga).
    if any(r.get("origem_freio") == "host" for r in rodadas if r.get("n") == n):
        mensagens = [m.replace(MSG_FREIO_VM_LINUX, MSG_FREIO_HOST) for m in mensagens]
    return {"codigo": codigo, "mensagens": mensagens, "contagem": contagem,
            "sobe": codigo == 0}


def motivo_detalhado(r):
    """Texto do motivo de uma rodada inválida (o mesmo critério de redis_sessao.linha_csv)."""
    return (r.get("erro_validacao") or r.get("erro_execucao")
            or "; ".join(r.get("erros_limpeza") or [])
            or ("falha de instrumentação: " + json.dumps(r.get("falhas_instrumentacao"),
                                                        ensure_ascii=False)
                if r.get("falhas_instrumentacao") else "")
            or ((r.get("espera_windows") or {}).get("motivo") or "")
            or ((r.get("interferencia_externa") or {}).get("motivo") or ""))


def aplicar_cpu_externa(r, pasta):
    """Interferência externa (DECISOES_WINDOWS.md, 13.2): CPU externa > L invalida.
    Ambiente, não capacidade: como a espera, o N fica "não avaliado"."""
    if not r.get("valida") and "cpu_processos" not in r:
        return None
    a = processos_win.avaliar_cpu_externa(r.get("cpu_processos"))
    r["interferencia_externa"] = a
    if not a["valida"]:
        if r.get("valida"):
            r["valida"] = False
            r["status"] = "invalida"
        categoria = ("interferencia_externa" if a["estado"] == "interferencia_externa"
                     else "cpu_externa_nao_verificada")
        r["categorias_falha"] = list(dict.fromkeys([*(r.get("categorias_falha") or []), categoria]))
    rs.salvar_json(Path(pasta) / r["rodada"] / "resultado_rodada.json", r)
    return a


def aplicar_espera(r, pasta, inicio_utc, fim_utc, espera):
    """Kernel-Power 42/107/506/507: invalida a rodada se houve espera em qualquer parte
    dela; consulta com erro também invalida. Não é capacidade: é ambiente."""
    try:
        e = espera(inicio_utc, fim_utc)
    except Exception as erro:
        e = {"estado": "erro_consulta", "valida": False, "eventos": [],
             "motivo": f"{type(erro).__name__}: {erro}"}
    r["espera_windows"] = e
    if not e.get("valida"):
        r["valida"] = False
        r["status"] = "invalida"
        categoria = ("espera_windows" if e.get("estado") == "espera_durante_rodada"
                     else "espera_windows_nao_verificada")
        r["categorias_falha"] = list(dict.fromkeys([*(r.get("categorias_falha") or []), categoria]))
    pasta_rodada = Path(pasta) / r["rodada"]
    rs.salvar_json(pasta_rodada / "espera_windows.json", e)
    rs.salvar_json(pasta_rodada / "resultado_rodada.json", r)
    return e


def executar_piloto(args, *, coletar=backend_win.coletar_evidencias,
                    ler_ram_host=ram_host_disponivel_mib, total_host_kib=ram_total_host_kib,
                    fabrica_coletor=ColetorWin, fabrica_rodada=RodadaRedisWin, agora=datetime.now,
                    energia=energia_win.conferir_energia,
                    espera=energia_win.avaliar_espera_rodada,
                    fotografar_processos=processos_win.foto_processos,
                    limpeza=processos_win.checar_notebook_limpo):
    destino = validar_destino(args.destino)
    pasta = destino / f"PILOTO_redis_{args.backend}_{agora():%Y%m%d_%H%M%S}"
    pasta.mkdir(parents=True)
    (pasta / "PILOTO_NAO_OFICIAL.txt").write_text(AVISO_PILOTO, encoding="utf-8")
    sessao = {"categoria": "piloto", "benchmark": "redis", "backend": args.backend,
              "niveis": args.niveis, "rodadas_por_nivel": 1,
              "inicio_local": agora().isoformat(timespec="seconds"),
              "python": sys.version, "plataforma": sys.platform, "contexto": args.contexto,
              "versao_docker_desktop_fixada": args.versao_docker_desktop,
              "aceitar_imagem_diferente": args.aceitar_imagem_diferente,
              "rodadas": [], "decisoes": [], "parada": None}
    print(AVISO_PILOTO.strip(), flush=True)
    with adaptar_prototipo(args.contexto):
        evid = coletar()
        rs.salvar_json(pasta / "backend_inicio_evidencias.json", evid)
        conf = backend_win.conferir_backend(
            args.backend, evid, aceitar_inconclusivo=args.aceitar_backend_inconclusivo)
        sessao["backend_inicio"] = conf
        sessao["settings_store_sha256"] = backend_win.copiar_settings_store(
            pasta / "settings-store_inicio.json")
        contexto_ok = conferir_contexto(args.contexto)
        sessao["imagens"] = imagens = conferir_imagens_win()
        sessao["energia_inicio"] = en = energia()
        problemas = list(en["motivos"]) + problemas_iniciais(conf, imagens, contexto_ok, args)
        # Notebook limpo (DECISOES_WINDOWS.md, 12.4): só se o resto passou, para
        # não gastar 60 s numa sessão que já seria recusada.
        if not problemas:
            sessao["notebook_limpo"] = limpo = limpeza(fotografar_processos)
            processos_win.imprimir_limpeza(limpo)
            problemas += list(limpo["motivos"])
        if problemas:
            sessao["parada"] = {"motivo": "pré-condição", "detalhes": problemas}
            _fechar(pasta, sessao, coletar, args, codigo=codigos_saida_win.PRE_CONDICAO)
            for p in problemas:
                print(f"  FALHA: {p}", flush=True)
            return 2
        if not all(imagens["iguais_ao_linux"].values()):
            sessao["desvio_imagens"] = "IDs diferentes das campanhas Linux aceitos só para piloto"
            print("  AVISO: imagens com ID diferente do Linux (registrado).", flush=True)

        parada = ParadaSegura()
        parada.instalar()
        manter_acordado(True)
        codigo = 0
        resumos = []
        try:
            total = total_host_kib()
            for ordem, n in enumerate(args.niveis, start=1):
                print(f"Rodada piloto Redis {ordem}/{len(args.niveis)}: N={n} pares "
                      f"({2 * n} containers)", flush=True)
                anterior = args.niveis[ordem - 2] if ordem > 1 else None
                proximo = args.niveis[ordem] if ordem < len(args.niveis) else None
                inicio_utc = datetime.now(timezone.utc)
                r = executar_rodada_win(
                    pasta, args.backend, ordem, n, anterior, ler_ram_host=ler_ram_host,
                    ram_host_parada_mib=args.ram_host_parada_mib, total_host_kib=total,
                    fabrica_coletor=fabrica_coletor, recuperacao_s=args.recuperacao_s,
                    conferencia_backend=conf, fabrica_rodada=fabrica_rodada,
                    fotografar_processos=fotografar_processos)
                e = aplicar_espera(r, pasta, inicio_utc, datetime.now(timezone.utc), espera)
                ext = aplicar_cpu_externa(r, pasta)
                resumos.append(r)
                sessao["rodadas"].append({k: r.get(k) for k in (
                    "rodada", "n", "containers", "status", "valida", "categorias_falha",
                    "erro_execucao", "erro_validacao", "freio_memoria", "origem_freio",
                    "duracao_rodada_s",
                    "cpu_processos", "interferencia_externa")})
                sessao["rodadas"][-1]["motivo"] = motivo_detalhado(r) if not r["valida"] else ""
                sessao["rodadas"][-1]["espera_windows"] = {
                    k: e.get(k) for k in ("estado", "valida", "motivo", "eventos",
                                          "intervalos_na_rodada")}
                if e.get("estado") != "sem_espera":
                    print(f"  ESPERA DO WINDOWS: {e.get('motivo')}", flush=True)
                with (pasta / "rodadas.csv").open("w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=rs.COLUNAS)
                    w.writeheader()
                    for item in resumos:
                        w.writerow(rs.linha_csv(item))
                get_s = ((r.get("metricas") or {}).get("throughput") or {}).get("get_s_redis_agregado")
                print(f"  N={n}: {r['status']} | GET/s agregado = {get_s}", flush=True)
                if ext is not None and not ext["valida"]:
                    print(f"  {ext['motivo']}", flush=True)
                if not e.get("valida"):
                    # Ambiente, não capacidade: o N fica "não avaliado" e a escalada para.
                    decisao = {"codigo": None, "sobe": False, "contagem": None,
                               "mensagens": [f"N={n}: não avaliado — {e.get('motivo')}"]}
                elif ext is not None and not ext["valida"]:
                    decisao = {"codigo": None, "sobe": False, "contagem": None,
                               "mensagens": [f"N={n}: não avaliado — {ext['motivo']}"]}
                else:
                    decisao = decidir_escalada(resumos, n, anterior, proximo)
                sessao["decisoes"].append({"n": n, **decisao})
                for m in decisao["mensagens"]:
                    print(f"  {m}", flush=True)
                if not decisao["sobe"]:
                    sessao["parada"] = {"motivo": f"escalada parou em N={n}",
                                        "codigo_avaliar_nivel": decisao["codigo"]}
                    break
        except KeyboardInterrupt:
            sessao["parada"] = {"motivo": "parada segura (Ctrl+C/CTRL_BREAK)"}
            codigo = 130
            print("  Parada segura: rodada limpa, nenhum N seguinte será iniciado.", flush=True)
        finally:
            manter_acordado(False)
            codigo = _fechar(pasta, sessao, coletar, args, interrompido=codigo == 130)
            parada.restaurar()
    print(f"Pasta do piloto: {pasta}", flush=True)
    print(f"Código de saída {codigo}: {codigos_saida_win.SIGNIFICADO[codigo]}", flush=True)
    return codigo


def _fechar(pasta, sessao, coletar, args, interrompido=False, codigo=None):
    evid = coletar()
    rs.salvar_json(pasta / "backend_fim_evidencias.json", evid)
    fim = backend_win.conferir_backend(args.backend, evid,
                                       aceitar_inconclusivo=args.aceitar_backend_inconclusivo)
    sessao["backend_fim"] = fim
    inicio = sessao.get("backend_inicio") or {}
    sessao["mesmo_backend_e_versao"] = (
        inicio.get("backend_inferido") == fim["backend_inferido"]
        and inicio.get("docker_desktop_versao") == fim["docker_desktop_versao"])
    sessao["fim_local"] = datetime.now().isoformat(timespec="seconds")
    codigo = codigos_saida_win.registrar(sessao, codigo if codigo is not None else
                                         codigos_saida_win.codigo_saida(
                                             sessao, interrompido=interrompido))
    rs.salvar_json(pasta / "sessao_piloto.json", sessao)
    gerar_sha256sums(pasta)
    return codigo


def _niveis(texto):
    niveis = [int(x) for x in texto.split(",") if x.strip()]
    if not niveis or len(set(niveis)) != len(niveis) or any(
            n not in prototipo.NIVEIS_N or n > prototipo.TETO_PARES_OFICIAL for n in niveis):
        raise argparse.ArgumentTypeError(
            f"níveis (pares) devem ser únicos, em {prototipo.NIVEIS_N} e ≤ {prototipo.TETO_PARES_OFICIAL}")
    return sorted(niveis)


def analisar_argumentos(argv=None):
    p = argparse.ArgumentParser(description="Piloto de capacidade Redis no Windows (não oficial).")
    p.add_argument("--backend", required=True, choices=backend_win.BACKENDS_WIN)
    p.add_argument("--niveis", type=_niveis, default=list(NIVEIS_PADRAO),
                   help="pares, ex.: 1,4,16,32 (ordem crescente; 2N containers)")
    p.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    p.add_argument("--contexto", default=CONTEXTO_PADRAO)
    p.add_argument("--versao-docker-desktop", default=VERSAO_DD_ESPERADA)
    p.add_argument("--recuperacao-s", type=int, default=prototipo.DURACAO_RECUPERACAO_S)
    p.add_argument("--ram-host-parada-mib", type=float, default=RAM_HOST_PARADA_MIB)
    p.add_argument("--aceitar-backend-inconclusivo", action="store_true")
    p.add_argument("--aceitar-imagem-diferente", action="store_true",
                   help="só pilotos: segue com IDs diferentes das campanhas Linux (registrado)")
    args = p.parse_args(argv)
    rs.validar_recuperacao(args.recuperacao_s, "piloto")
    return args


def principal(argv=None):
    args = analisar_argumentos(argv)
    if sys.platform == "win32" and not sys.flags.utf8_mode:
        print("Defina PYTHONUTF8=1 (ou use python -X utf8) antes de rodar.", file=sys.stderr)
        return 2
    return executar_piloto(args)


if __name__ == "__main__":
    raise SystemExit(principal())
