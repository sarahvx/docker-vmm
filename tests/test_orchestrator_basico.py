"""Testes sem Docker real: python3 -B -m unittest discover -s tests -v."""
import csv
import hashlib
import io
import json
import signal
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import count
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import Mock, patch
from uuid import UUID

from scripts import baseline, orchestrator as o
from scripts.host_monitor import CAMPOS_EVENTO, registrar_evento


BACKEND_TESTE = "L-QEMU"
RAIZ_REPO = Path(__file__).resolve().parent.parent


def calibracao_ausente(backend, caminho=None):
    """Carregador real lendo um diretório vazio: o teste não depende do config/ do repositório.

    O campo "arquivo" continua sendo o caminho que o código pediu, relativo à raiz."""
    pedido = (Path(caminho) if caminho is not None
              else baseline.caminho_calibracao_baseline(backend))
    with tempfile.TemporaryDirectory() as vazio:
        resultado = baseline.carregar_calibracao_baseline(backend, Path(vazio) / pedido.name)
    resultado["arquivo"] = pedido.resolve().relative_to(RAIZ_REPO).as_posix()
    return resultado


def principal_com_backend(argumentos=()):
    return o.principal(["--backend", BACKEND_TESTE, *argumentos])


class TesteBackendCLI(unittest.TestCase):
    def test_backend_e_obrigatorio_para_sessao(self):
        saida_erro = io.StringIO()
        with redirect_stderr(saida_erro):
            with self.assertRaises(SystemExit) as erro:
                o.principal(["--categoria", "piloto"])
        self.assertEqual(erro.exception.code, 2)
        self.assertIn("--backend é obrigatório", saida_erro.getvalue())


def saida_sysbench(worker=1, *, ausente=None, duplicado=None, threads_erradas=None):
    """Gera EPS distintos por segundo e por worker para conferir a soma."""
    linhas = [
        f"T_START 1000.{worker:03d}",
        "CPU speed:",
        "    events per second: 999.00",
        "    total time: 72.0000s",
        "    total number of events: 71928",
    ]
    for segundo in range(1, 73):
        if segundo == ausente:
            continue
        threads = 2 if segundo == threads_erradas else 1
        linha = f"[ {segundo}s ] thds: {threads} eps: {100 * worker + segundo}.00 lat (ms,95%): 0.56"
        linhas.append(linha)
        if segundo == duplicado:
            linhas.append(linha)
    return "\n".join(linhas) + "\n"


def ler_csv(caminho):
    with caminho.open(newline="", encoding="utf-8") as arquivo:
        return list(csv.DictReader(arquivo))


def capturar_janela_simulada(coletor, pasta, nome, duracao):
    pasta = Path(pasta)
    if not (pasta / "host.csv").exists():
        (pasta / "host.csv").write_text(
            "tipo_amostra,monotonic_ns\nperiodica,1\n", encoding="utf-8"
        )
    eventos = pasta / "eventos_host.csv"
    if not eventos.exists():
        with eventos.open("w", newline="", encoding="utf-8") as arquivo:
            csv.writer(arquivo).writerow(CAMPOS_EVENTO)
    registrar_evento(pasta, nome, f"{nome}_inicio")
    coletor.registrar(f"{nome}_inicio")
    registrar_evento(pasta, nome, f"{nome}_fim")
    coletor.registrar(f"{nome}_fim")
    return {
        "duracao_nominal_s": duracao,
        "resumo": {},
        "suficiencia": {"estado": True, "amostras": 60},
    }


class TesteLeitor(unittest.TestCase):
    def test_janela_fixa_e_resumo_global(self):
        dados = o.extrair_resultados(saida_sysbench())
        self.assertTrue(dados["janela_valida"])
        self.assertEqual(dados["relatorios_janela"], 60)
        self.assertEqual(dados["quantidade_relatorios"], 72)
        self.assertEqual(dados["eps_por_segundo"], {t: 100 + t for t in range(11, 71)})
        self.assertEqual(dados["eps_medio_janela"], 140.5)
        self.assertEqual(dados["eventos_por_segundo_diagnostico"], 999.0)
        self.assertEqual(dados["total_eventos"], 71928)
        self.assertEqual(dados["tempo_sysbench_s"], 72.0)
        self.assertEqual(dados["t_inicio_vm_epoch"], 1000.001)

    def test_indice_ausente(self):
        dados = o.extrair_resultados(saida_sysbench(ausente=11))
        self.assertEqual(dados["intervalos_ausentes"], "11")
        self.assertEqual(dados["relatorios_janela"], 59)
        self.verificar_janela_invalida(dados)

    def test_indice_duplicado(self):
        dados = o.extrair_resultados(saida_sysbench(duplicado=70))
        self.assertEqual(dados["intervalos_duplicados"], "70")
        self.assertEqual(dados["relatorios_janela"], 60)
        self.verificar_janela_invalida(dados)

    def test_threads_incorretas(self):
        dados = o.extrair_resultados(saida_sysbench(threads_erradas=35))
        self.assertEqual(dados["threads_incorretas"], [35])
        self.verificar_janela_invalida(dados)

    def test_saida_sem_relatorios(self):
        dados = o.extrair_resultados("erro do sysbench")
        self.assertIsNone(dados["eventos_por_segundo_diagnostico"])
        self.assertEqual(dados["quantidade_relatorios"], 0)
        self.verificar_janela_invalida(dados)

    def verificar_janela_invalida(self, dados):
        self.assertFalse(dados["janela_valida"])
        self.assertEqual(dados["eps_por_segundo"], {})
        self.assertIsNone(dados["eps_medio_janela"])

    def test_cronograma_repete_semente_e_cada_bloco_contem_todos_os_niveis(self):
        primeiro = o.gerar_cronograma([1, 2, 4], 5, 8675309)
        segundo = o.gerar_cronograma([1, 2, 4], 5, 8675309)

        self.assertEqual(primeiro, segundo)
        self.assertEqual(primeiro["semente"], 8675309)
        for bloco in primeiro["blocos"]:
            self.assertCountEqual(bloco["ordem_niveis"], [1, 2, 4])

    def test_validacao_campanha_rejeita_niveis_e_repeticoes_invalidos(self):
        casos = (
            ([], 1, 1, "piloto"),
            ([3], 1, 1, "piloto"),
            ([1, 1], 1, 1, "piloto"),
            ([1], 0, 1, "piloto"),
            ([1], 31, 1, "piloto"),
            ([1], 1, -1, "piloto"),
        )
        for args in casos:
            with self.subTest(args=args), self.assertRaises(ValueError):
                o.validar_parametros_campanha(*args)

    def test_validacao_aceita_niveis_altos_ate_128(self):
        for niveis in ([8], [16], [32], [64], [128], [8, 16, 32, 64, 128],
                       [1, 2, 4, 8, 16, 32, 64, 128]):
            with self.subTest(niveis=niveis):
                o.validar_parametros_campanha(niveis, 1, 1, "piloto")

    def test_validacao_recusa_niveis_fora_da_lista_e_duplicados(self):
        for niveis in ([3], [0], [256], [8, 8], [64, 128, 64], [-8]):
            with self.subTest(niveis=niveis), self.assertRaises(ValueError):
                o.validar_parametros_campanha(niveis, 1, 1, "piloto")

    def test_validacao_preserva_duracao_e_aquecimento_sysbench(self):
        for campo, valor in (
            ("DURACAO", 71),
            ("AQUECIMENTO", 9),
            ("FIM_JANELA", 69),
        ):
            with self.subTest(campo=campo), patch.object(o, campo, valor):
                with self.assertRaisesRegex(ValueError, "duração 72 s"):
                    o.validar_parametros_campanha([1], 1, 1, "piloto")


class TesteComandoDocker(unittest.TestCase):
    @patch.object(o.subprocess, "run")
    def test_executa_com_argumentos_e_captura_saida(self, simulado):
        simulado.return_value = CompletedProcess(["docker", "ps"], 0, "ok\n", "")
        self.assertEqual(o.executar_docker("ps", limite=20).stdout, "ok\n")
        simulado.assert_called_once_with(
            ["docker", "ps"], capture_output=True, text=True, timeout=20
        )

    @patch.object(o.subprocess, "run")
    def test_falha_com_e_sem_verificacao(self, simulado):
        simulado.return_value = CompletedProcess(["docker", "info"], 1, "", "daemon indisponivel")
        with self.assertRaisesRegex(RuntimeError, "daemon indisponivel"):
            o.executar_docker("info")
        self.assertEqual(o.executar_docker("info", verificar=False).returncode, 1)

    @patch.object(o.subprocess, "run")
    def test_saude_docker_usa_docker_version_com_timeout_de_15s(self, simulado):
        simulado.return_value = CompletedProcess(
            ["docker", "version"], 0, "Client\nServer\n", ""
        )

        self.assertEqual(o.verificar_saude_docker(), "Client\nServer")

        simulado.assert_called_once_with(
            ["docker", "version"], capture_output=True, text=True, timeout=15
        )

    @patch.object(o.subprocess, "run")
    def test_saude_docker_classifica_timeout_como_nao_responsivo(self, simulado):
        simulado.side_effect = TimeoutExpired(["docker", "version"], 15)

        with self.assertRaisesRegex(o.DockerNaoResponsivo, "não respondeu em 15 s"):
            o.verificar_saude_docker()

    @patch.object(o.subprocess, "run")
    def test_saude_docker_classifica_retorno_nao_zero(self, simulado):
        simulado.return_value = CompletedProcess(
            ["docker", "version"], 1, "", "daemon indisponível"
        )

        with self.assertRaisesRegex(o.DockerNaoResponsivo, "daemon indisponível"):
            o.verificar_saude_docker()

    @patch.object(o, "listar_processos_kvm", return_value=[])
    @patch.object(o, "avaliar_backend", return_value=(True, "backend simulado"))
    @patch.object(o, "executar_docker")
    def test_conferencia_baseline_nao_cria_container(self, executar, avaliar, listar):
        executar.side_effect = (
            CompletedProcess(["docker", "context", "show"], 0, "desktop-linux\n", ""),
            CompletedProcess(
                ["docker", "info"], 0,
                json.dumps({
                    "OperatingSystem": "Docker Desktop",
                    "NCPU": 4,
                    "OSType": "linux",
                    "KernelVersion": "kernel",
                    "MemTotal": 123,
                }),
                "",
            ),
        )

        resultado = o.conferir_backend_sem_criar_container(BACKEND_TESTE)

        self.assertEqual(resultado["backend_conferido"], "backend simulado")
        self.assertEqual(
            [(chamada.args, chamada.kwargs) for chamada in executar.call_args_list],
            [
                (("context", "show"), {"limite": 15}),
                (("info", "--format", "{{json .}}"), {"limite": 15}),
            ],
        )
        listar.assert_called_once_with()
        avaliar.assert_called_once_with([], BACKEND_TESTE)

    def test_detecta_os_dois_backends_declarados(self):
        for backend in o.BACKENDS_VALIDOS:
            with self.subTest(backend=backend):
                with (
                    patch.object(o, "listar_processos_kvm", return_value=[]),
                    patch.object(o, "avaliar_backend", return_value=(True, "confirmado")) as avaliar,
                    patch.object(o, "executar_docker") as executar,
                ):
                    executar.side_effect = (
                        CompletedProcess(["docker", "context", "show"], 0, "desktop-linux\n", ""),
                        CompletedProcess(
                            ["docker", "info"], 0,
                            json.dumps({
                                "OperatingSystem": "Docker Desktop",
                                "NCPU": 4,
                                "OSType": "linux",
                                "KernelVersion": "kernel",
                                "MemTotal": 123,
                            }),
                            "",
                        ),
                    )
                    resultado = o.conferir_backend_sem_criar_container(backend)

                self.assertEqual(resultado["backend_declarado"], backend)
                avaliar.assert_called_once_with([], backend)
                self.assertEqual(executar.call_count, 2)

    @patch.object(o, "listar_processos_kvm", return_value=[])
    @patch.object(o, "avaliar_backend", return_value=(False, "backend incompatível"))
    @patch.object(o, "executar_docker")
    def test_backend_incompativel_aborta_antes_de_inspecionar_ou_rodar_imagem(
        self, executar, avaliar, listar,
    ):
        executar.side_effect = (
            CompletedProcess(["docker", "context", "show"], 0, "desktop-linux\n", ""),
            CompletedProcess(
                ["docker", "info"], 0,
                json.dumps({
                    "OperatingSystem": "Docker Desktop",
                    "NCPU": 4,
                    "OSType": "linux",
                    "KernelVersion": "kernel",
                    "MemTotal": 123,
                }),
                "",
            ),
        )

        with self.assertRaisesRegex(RuntimeError, "backend incompatível"):
            o.conferir_ambiente("L-DVMM")

        self.assertEqual(executar.call_count, 2)
        self.assertEqual(
            [chamada.args[0] for chamada in executar.call_args_list],
            ["context", "info"],
        )
        avaliar.assert_called_once_with([], "L-DVMM")
        listar.assert_called_once_with()


class TesteAmbienteHost(unittest.TestCase):
    def capturar_snapshot_simulado(self, processos):
        chamadas = []

        def simular(comando, **kwargs):
            chamadas.append((comando, kwargs["timeout"]))
            if comando == ["uname", "-r"]:
                raise TimeoutExpired(comando, 5)
            if comando == ["cat", "/proc/modules"]:
                return CompletedProcess(
                    comando, 0,
                    "kvm_intel 1 4 kvm\nvboxdrv 2 0\nsnd 3 0\n", "",
                )
            if comando == ["ps", "-eo", "pid=,ppid=,lstart=,args="]:
                return CompletedProcess(comando, 0, processos, "")
            if comando == ["uptime", "-s"]:
                return CompletedProcess(comando, 0, "2026-12-05 08:00:00\n", "")
            if comando == ["swapon", "--show"]:
                return CompletedProcess(comando, 0, "NAME TYPE SIZE USED PRIO\n", "")
            if comando == ["free", "-k"]:
                return CompletedProcess(
                    comando, 0,
                    "Mem: 1000 500 100 0 100 400\nSwap: 200 50 150\n", "",
                )
            if comando == ["free", "-h"]:
                return CompletedProcess(comando, 0, "Mem: 1Gi 500Mi\n", "")
            if comando == ["powerprofilesctl", "get"]:
                return CompletedProcess(comando, 0, "balanced\n", "")
            if comando == ["systemd-inhibit", "--list"]:
                return CompletedProcess(comando, 0, "WHO UID USER PID COMM WHAT WHY\n", "")
            if comando == [
                "ps", "-eo", "pid=,lstart=,rss=,args=", "--sort=-rss",
            ]:
                return CompletedProcess(
                    comando, 0,
                    "123 Mon Dec 5 10:00:00 2026 2048 /usr/lib/virtualbox/VBoxSVC\n",
                    "",
                )
            if comando == [
                "dpkg-query", "-W", "-f=${Version}", "docker-desktop",
            ]:
                return CompletedProcess(comando, 0, "4.40.0\n", "")
            if comando == [
                "dpkg-query", "-W", "-f=${Version}", "virtualbox-7.2",
            ]:
                return CompletedProcess(comando, 0, "7.2.22\n", "")
            if comando == [
                "dpkg-query", "-W", "-f=${Version}", "qemu-system-x86",
            ]:
                return CompletedProcess(comando, 0, "1:9.2.0\n", "")
            if comando[:3] == ["journalctl", "-k", "--since"]:
                return CompletedProcess(
                    comando, 1, "",
                    "No journal files were opened due to insufficient permissions.",
                )
            self.fail(f"Consulta de ambiente sem resposta simulada: {comando!r}")

        with (
            patch.object(o.subprocess, "run", side_effect=simular),
            patch.object(o, "capturar_energia_sysfs", return_value={
                "alimentacao_ac": {"estado": "indisponivel", "valor": None},
                "governors_cpufreq": {"estado": "indisponivel", "valor": []},
                "intel_pstate_no_turbo": {"estado": "indisponivel", "valor": None},
                "thermal_zones": {"estado": "indisponivel", "valor": []},
            }),
            redirect_stdout(io.StringIO()) as terminal,
        ):
            ambiente = o.capturar_ambiente_host("2026-12-05T10:00:00-03:00")
        return ambiente, chamadas, terminal.getvalue()

    def test_snapshot_registra_modulos_processos_rss_e_permissao_journal(self):
        linhas_processos = (
            "123 1 Mon Dec 5 10:00:00 2026 /usr/lib/virtualbox/VBoxSVC\n"
            "456 1 Mon Dec 5 10:01:00 2026 /usr/bin/qemu-system-x86_64\n"
        )
        ambiente, chamadas, terminal = self.capturar_snapshot_simulado(linhas_processos)
        self.assertIn("T", ambiente["capturado_utc"])
        self.assertEqual(ambiente["uname_r"]["estado"], "expirado")
        modulos = ambiente["modulos_kvm_vbox"]["valor"]
        self.assertEqual(modulos["linhas_kvm_vbox"], [
            "kvm_intel 1 4 kvm", "vboxdrv 2 0",
        ])
        self.assertEqual(modulos["kvm_intel"], {
            "linha": "kvm_intel 1 4 kvm", "contagem_uso": 4,
        })
        self.assertEqual(
            ambiente["processos_hipervisores"]["valor"]["processos"][0]["pid"], 123
        )
        self.assertEqual(
            ambiente["top15_rss"]["valor"]["processos"][0]["rss_kib"], 2048
        )
        self.assertEqual(ambiente["docker_desktop_dpkg"]["valor"], "4.40.0")
        self.assertEqual(ambiente["virtualbox_7_2_dpkg"]["valor"], "7.2.22")
        self.assertEqual(ambiente["qemu_system_x86_dpkg"]["valor"], "1:9.2.0")
        self.assertEqual(ambiente["powerprofilesctl_get"]["valor"], "balanced")
        self.assertEqual(ambiente["systemd_inhibitors"]["estado"], "ok")
        self.assertTrue(ambiente["hipervisor_concorrente_detectado"])
        self.assertEqual(ambiente["journalctl_kernel"]["estado"], "sem permissao")
        self.assertIn("VirtualBox detectado", terminal)
        self.assertIn(
            ["journalctl", "-k", "--since", "2026-12-05T10:00:00-03:00"],
            [comando for comando, _ in chamadas],
        )
        self.assertTrue(all(timeout in (5, 10) for _, timeout in chamadas))
        self.assertFalse(any(comando[0] == "docker" for comando, _ in chamadas))

    def test_parser_registra_aplicativos_pesados_sem_confundir_threads_kernel(self):
        linhas = (
            "2695 2 Sat Dec 5 21:48:27 2026 "
            "kworker/R-iprt- [kworker/R-iprt-VBoxWQueue]\n"
            "321 1 Sat Dec 5 21:48:27 2026 /usr/lib/firefox/firefox\n"
            "322 1 Sat Dec 5 21:48:28 2026 /usr/bin/code --no-sandbox\n"
        )

        processos = o._parsear_processos_hipervisores(linhas)["processos"]

        self.assertEqual([p["pid"] for p in processos], [321, 322])
        self.assertTrue(all(p["aplicativo_pesado"] for p in processos))
        self.assertFalse(any(p["virtualbox_usuario"] for p in processos))

    def test_parser_identifica_aplicativos_pelo_nome_exato_do_executavel(self):
        executaveis = (
            "firefox", "firefox-esr", "chrome", "google-chrome",
            "google-chrome-stable", "chromium", "chromium-browser", "code",
            "code-oss", "code-insiders", "vscode", "claude-desktop",
            "copilot-runtime", "discord", "slack", "spotify", "teams",
            "teams-for-linux",
        )
        linhas = "\n".join(
            f"{indice} 1 Sat Dec 5 21:48:27 2026 /usr/bin/{executavel}"
            for indice, executavel in enumerate(executaveis, start=100)
        )

        processos = o._parsear_processos_hipervisores(linhas)["processos"]

        self.assertEqual(len(processos), len(executaveis))
        self.assertTrue(all(p["aplicativo_pesado"] for p in processos))

    def test_parser_ignora_argumentos_de_apps_e_preserva_qemu_virtualbox(self):
        linhas = (
            "201 1 Sat Dec 5 21:48:27 2026 "
            "/opt/docker-desktop/Docker Desktop --type=utility "
            "--code-cache-schemes=app\n"
            "202 1 Sat Dec 5 21:48:27 2026 "
            "/opt/docker-desktop/Docker Desktop --type=renderer "
            "--code-cache-schemes=app\n"
            "203 1 Sat Dec 5 21:48:27 2026 "
            "python3 scripts/preflight_ambiente.py --modo piloto "
            "--saida /tmp/preflight_lqemu_sem_firefox.json\n"
            "204 1 Sat Dec 5 21:48:27 2026 "
            "/usr/bin/qemu-system-x86_64 --code-cache-schemes=app\n"
            "205 1 Sat Dec 5 21:48:27 2026 "
            "/usr/lib/virtualbox/VBoxHeadless --startvm 1234\n"
            "206 1 Sat Dec 5 21:48:27 2026 "
            "/usr/bin/VirtualBox --startvm 1234\n"
        )

        processos = o._parsear_processos_hipervisores(linhas)["processos"]

        self.assertEqual([p["pid"] for p in processos], [204, 205, 206])
        self.assertFalse(processos[0]["aplicativo_pesado"])
        self.assertTrue(processos[1]["virtualbox_usuario"])
        self.assertFalse(processos[1]["aplicativo_pesado"])
        self.assertTrue(processos[2]["virtualbox_usuario"])
        self.assertFalse(processos[2]["aplicativo_pesado"])

    def test_leitura_sysfs_registra_energia_governor_turbo_e_temperatura(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            arquivos = {
                "class/power_supply/AC/type": "Mains\n",
                "class/power_supply/AC/online": "1\n",
                "devices/system/cpu/cpu0/cpufreq/scaling_governor": "schedutil\n",
                "devices/system/cpu/intel_pstate/no_turbo": "0\n",
                "class/thermal/thermal_zone0/type": "x86_pkg_temp\n",
                "class/thermal/thermal_zone0/temp": "48000\n",
            }
            for relativo, conteudo in arquivos.items():
                caminho = raiz / relativo
                caminho.parent.mkdir(parents=True, exist_ok=True)
                caminho.write_text(conteudo, encoding="utf-8")

            energia = o.capturar_energia_sysfs(raiz)

        self.assertTrue(energia["alimentacao_ac"]["valor"])
        self.assertEqual(
            energia["governors_cpufreq"]["valor"][0]["governor"], "schedutil"
        )
        self.assertEqual(energia["intel_pstate_no_turbo"]["valor"], "0")
        self.assertEqual(
            energia["thermal_zones"]["valor"][0]["temperatura_celsius"], 48.0
        )

    def test_threads_kernel_vbox_exatas_nao_sao_processo_virtualbox_usuario(self):
        linhas_processos = (
            "2695 2 Sat Dec 5 21:48:27 2026 "
            "kworker/R-iprt- [kworker/R-iprt-VBoxWQueue]\n"
            "2705 2 Sat Dec 5 21:48:27 2026 iprt-VBoxTscThr [iprt-VBoxTscThread]\n"
        )

        ambiente, _, terminal = self.capturar_snapshot_simulado(linhas_processos)

        self.assertEqual(
            ambiente["processos_hipervisores"]["valor"]["processos"], []
        )
        self.assertFalse(ambiente["hipervisor_concorrente_detectado"])
        self.assertNotIn("VirtualBox detectado", terminal)

    def test_processo_de_usuario_virtualbox_detectado(self):
        linhas_processos = (
            "321 1 Sat Dec 5 21:48:27 2026 "
            "/usr/lib/virtualbox/VBoxHeadless --startvm 1234\n"
        )

        ambiente, _, terminal = self.capturar_snapshot_simulado(linhas_processos)

        processos = ambiente["processos_hipervisores"]["valor"]["processos"]
        self.assertEqual(len(processos), 1)
        self.assertTrue(processos[0]["virtualbox_usuario"])
        self.assertTrue(ambiente["hipervisor_concorrente_detectado"])
        self.assertIn("VirtualBox detectado", terminal)

    def test_qemu_e_libvirt_sao_registrados_sem_bloquear(self):
        linhas_processos = (
            "456 1 Mon Dec 5 10:01:00 2026 /usr/bin/qemu-system-x86_64\n"
            "789 1 Mon Dec 5 10:02:00 2026 /usr/sbin/libvirtd --timeout 120\n"
        )

        ambiente, _, terminal = self.capturar_snapshot_simulado(linhas_processos)

        processos = ambiente["processos_hipervisores"]["valor"]["processos"]
        self.assertEqual(len(processos), 2)
        self.assertFalse(any(processo["virtualbox_usuario"] for processo in processos))
        self.assertFalse(ambiente["hipervisor_concorrente_detectado"])
        self.assertNotIn("VirtualBox detectado", terminal)


class TesteSessao(unittest.TestCase):
    ROTULO = "dvmm.rodada=12345678"
    FILTRO = f"label={ROTULO}"
    GUARDA = "dvmm_basico_guarda_12345678"
    VOLUME = "dvmm_basico_sync_12345678"
    CRIAR_VOLUME = ("volume", "create", "--label", ROTULO, VOLUME)
    INSPECIONAR_VOLUME = ("volume", "inspect", VOLUME)
    PRONTIDAO = ("exec", GUARDA, "sh", "-c", "ls /sync/ready 2>/dev/null | wc -l")
    LISTAR_PARA_LIMPEZA = ("ps", "-a", "--format", "{{.ID}} {{.Names}}", "--filter", FILTRO)

    def setUp(self):
        pasta = self.enterContext(tempfile.TemporaryDirectory())
        self.raiz = Path(pasta)
        self.n = 1
        self.comandos = []
        self.respostas = {}
        self.logs = {}
        self.sondagens = 0
        self.identidade = {
            "commit": "abc123",
            "worktree_limpo": True,
            "arquivos_sha256": {
                arquivo: "a" * 64
                for arquivo in baseline.ARQUIVOS_IDENTIDADE_CALIBRACAO
            },
            "versao_python": "Python 3.12.0",
        }

        # Substitui o subprocesso. O tratamento de returncode em executar_docker continua real.
        self.enterContext(patch.object(o.subprocess, "run", side_effect=self.docker_simulado))
        self.preflight = self.enterContext(patch.object(o, "conferir_ambiente", return_value={}))
        self.enterContext(patch.object(
            o, "configuracao_host", return_value={"boot_id": "boot-teste"}
        ))
        self.enterContext(patch.object(
            o, "capturar_ambiente_host",
            return_value={"hipervisor_concorrente_detectado": False},
        ))
        self.preflight_host = self.enterContext(patch.object(
            o, "avaliar_preflight_host",
            return_value={
                "modo": "oficial",
                "status": "PASS",
                "checks": [{"item": "modulo_vbox", "status": "WARN"}],
                "resource_saver": {
                    "estado": "inativo",
                    "origem": "declaracao_operador",
                },
                "ambiente": {"hipervisor_concorrente_detectado": False},
            },
        ))
        self.enterContext(patch.object(
            o, "conferir_backend_sem_criar_container",
            return_value={
                "backend_declarado": BACKEND_TESTE,
                "backend_conferido": "backend simulado",
                "contexto": "desktop-linux",
            },
        ))
        self.enterContext(patch.object(
            o, "capturar_janela", side_effect=capturar_janela_simulada,
        ))
        self.enterContext(patch.object(
            o, "avaliar_suficiencia",
            return_value={"estado": True, "motivos": [], "amostras": 60},
        ))
        self.enterContext(patch.object(
            o, "avaliar_gate_sessao",
            return_value={"estado": "nao_calibrado", "motivos": ["limiares não calibrados"]},
        ))
        self.enterContext(patch.object(o, "capturar_processos", return_value={}))
        self.enterContext(patch.object(
            o, "carregar_calibracao_baseline", side_effect=calibracao_ausente,
        ))
        self.enterContext(patch.object(
            o, "identidade_calibracao", return_value=self.identidade,
        ))
        self.enterContext(patch.object(
            o, "identidade_codigo",
            return_value={
                "commit": "abc", "worktree_limpo": True,
                "arquivos_sha256": {"scripts/orchestrator.py": "hash"},
            },
        ))
        self.coletor_sessao = Mock()
        self.coletor = Mock()
        self.enterContext(patch.object(
            o, "ColetorHost", side_effect=[self.coletor_sessao, self.coletor]
        ))
        self.coletor_sessao.parar.return_value = 0
        self.coletor.parar.return_value = 0
        self.enterContext(patch.object(o, "RAIZ", self.raiz))
        ids = (UUID(int=i << 80) for i in count(0x123456780000))
        self.enterContext(patch.object(o, "uuid4", side_effect=ids))
        self.enterContext(patch.object(o.time, "sleep"))
        self.terminal = self.enterContext(redirect_stdout(io.StringIO()))

    def docker_simulado(self, comando, **kwargs):
        if comando[0] != "docker":
            args = tuple(comando)
            self.comandos.append(args)
            if args == ("free", "-h"):
                return CompletedProcess(comando, 0, "Mem total\n", "")
            if args == ("swapon", "--show"):
                return CompletedProcess(comando, 0, "NAME TYPE SIZE USED PRIO\n", "")
            self.fail(f"Comando de diagnóstico sem resposta simulada: {args!r}")
        self.assertEqual(comando[0], "docker")
        args = tuple(comando[1:])
        self.comandos.append(args)
        if args in self.respostas:
            resposta = self.respostas[args]
            if isinstance(resposta, BaseException):
                raise resposta
            codigo, stdout, stderr = resposta
            return CompletedProcess(comando, codigo, stdout, stderr)

        stdout = ""
        if args == ("version",):
            stdout = "Client: Docker\nServer: Docker\n"
        elif args == self.CRIAR_VOLUME:
            stdout = self.VOLUME + "\n"
        elif args[:2] == ("run", "-d"):
            if "--entrypoint" in args and args[args.index("--entrypoint") + 1] == "flock":
                stdout = "guarda\n"
            else:
                cid = args[args.index("-e") + 1]
                stdout = cid.removeprefix("CID=") + "\n"
        elif args == self.PRONTIDAO:
            self.sondagens += 1
            # A primeira leitura ainda encontra um worker por chegar.
            stdout = f"{self.n - 1 if self.sondagens == 1 else self.n}\n"
        elif args[:1] == ("wait",):
            stdout = "0\n"
        elif args[:1] == ("logs",):
            if args[1:2] == ("--tail",):
                stdout = "diagnóstico\n"
            else:
                worker = int(args[1][1:])
                stdout = self.logs.get(worker, saida_sysbench(worker))
        elif args[:1] == ("inspect",):
            stdout = '{"Status":"running"}\n'
        elif (
            args[:2] == ("ps", "-a")
            and "--format" in args
            and "--filter" in args
        ):
            stdout = ""
        elif args == self.INSPECIONAR_VOLUME:
            return CompletedProcess(
                comando, 1, "[]\n", f"Error response from daemon: get {self.VOLUME}: no such volume\n"
            )
        elif args not in (
            ("exec", self.GUARDA, "test", "-e", "/sync/locked"),
            ("ps", "-a", "-q", "--filter", self.FILTRO, "--filter", "status=exited"),
            ("kill", self.GUARDA),
            self.LISTAR_PARA_LIMPEZA,
            ("ps", "-aq", "--filter", self.FILTRO),
            ("volume", "rm", self.VOLUME),
        ) and args[:2] != ("rm", "-f"):
            self.fail(f"Comando Docker sem resposta simulada: {args!r}")
        return CompletedProcess(comando, 0, stdout, "")

    def executar_sessao(self, n=1):
        self.n = n
        with patch.multiple(o, DURACAO=72, THREADS=1,
                            AQUECIMENTO=10, FIM_JANELA=70):
            codigo = principal_com_backend([
                "--niveis", str(n), "--repeticoes", "1", "--semente", "123",
            ])
        sessoes = list((self.raiz / "dados" / "piloto" / "testes_basicos").iterdir())
        self.assertEqual(len(sessoes), 1)
        self.sessao = sessoes[0]
        self.rodada = self.sessao / f"bloco01_pos01_N{n}"
        return codigo

    def verificar_limpeza(self, workers=(), recuperado=None):
        remocoes = []
        if workers:
            remocoes.append(("rm", "-f", *workers))
        if recuperado:
            remocoes.append(("rm", "-f", recuperado))
        remocoes.extend([("rm", "-f", self.GUARDA), ("volume", "rm", self.VOLUME)])
        self.assertEqual(
            [cmd for cmd in self.comandos if cmd[0] == "rm" or cmd[:2] == ("volume", "rm")],
            remocoes,
        )
        indice_inspecao_volume = self.comandos.index(self.INSPECIONAR_VOLUME)
        self.assertEqual(
            self.comandos[indice_inspecao_volume - 1],
            ("ps", "-aq", "--filter", self.FILTRO),
        )
        self.assertIn(self.LISTAR_PARA_LIMPEZA, self.comandos)

    def verificar_agregado(self, n, base, media):
        self.assertEqual(self.executar_sessao(n), 0)
        configuracao = json.loads((self.sessao / "configuracao_usada.json").read_text())
        self.assertEqual(configuracao["categoria"], "piloto")
        self.assertEqual(configuracao["backend_declarado"], BACKEND_TESTE)
        self.assertEqual(configuracao["backend_fonte"], "flag")
        self.assertEqual(configuracao["codigo"]["commit"], "abc")
        self.assertEqual(configuracao["semente"], 123)
        self.assertEqual(
            configuracao["calibracao_baseline"]["estado"], "nao_calibrado"
        )
        self.assertIsNone(configuracao["calibracao_baseline"]["sha256"])
        self.assertEqual(
            configuracao["calibracao_baseline"]["arquivo"],
            f"config/limiares_{BACKEND_TESTE}.json",
        )
        self.assertIn("scripts/orchestrator.py", configuracao["codigo"]["arquivos_sha256"])
        cronograma = json.loads((self.sessao / "cronograma.json").read_text())
        self.assertEqual(cronograma["semente"], 123)
        self.assertEqual(cronograma["blocos"][0]["ordem_niveis"], [n])
        baseline_sessao = json.loads((self.sessao / "baseline_sessao.json").read_text())
        self.assertEqual(baseline_sessao["duracao_nominal_s"], 60)
        self.assertEqual(baseline_sessao["backend_declarado"], BACKEND_TESTE)
        self.assertEqual(baseline_sessao["backend_fonte"], "flag")
        self.assertEqual(baseline_sessao["gate"]["estado"], "nao_calibrado")
        self.assertIsNone(
            baseline_sessao["calibracao_baseline"]["sha256"]
        )
        self.assertIn("ambiente_pre_sessao", baseline_sessao)
        self.assertEqual(
            baseline_sessao["resource_saver"]["origem"], "declaracao_operador"
        )
        baseline_rodada = json.loads((self.rodada / "baseline_host.json").read_text())
        self.assertIsNotNone(baseline_rodada["baseline_rodada"])
        self.assertIsNotNone(baseline_rodada["recuperacao"])
        self.assertIs(baseline_rodada["suficiencia_amostral_host"]["estado"], True)
        resultados = ler_csv(self.sessao / "resultados.csv")
        self.assertEqual(len(resultados), n)
        for indice, registro in enumerate(resultados, 1):
            self.assertEqual(registro["status"], "ok_tecnico")
            self.assertEqual(registro["codigo_saida"], "0")
            self.assertEqual(registro["relatorios_janela"], "60")
            self.assertEqual(
                (self.rodada / f"container_{indice:03d}.log").read_text(), saida_sysbench(indice)
            )
        manifesto = self.sessao / "SHA256SUMS"
        entradas_hash = {
            linha.split("  ", 1)[1]: linha.split("  ", 1)[0]
            for linha in manifesto.read_text(encoding="ascii").splitlines()
        }
        for caminho in (
            *(self.rodada / f"container_{indice:03d}.log" for indice in range(1, n + 1)),
            self.rodada / "host.csv",
            self.rodada / "eventos_host.csv",
        ):
            relativo = caminho.relative_to(self.sessao).as_posix()
            self.assertEqual(
                entradas_hash[relativo],
                hashlib.sha256(caminho.read_bytes()).hexdigest(),
            )
        linhas = ler_csv(self.rodada / "throughput_janela.csv")
        self.assertEqual([int(linha["segundo"]) for linha in linhas], list(range(11, 71)))
        self.assertEqual([float(linha["eps_agregado"]) for linha in linhas],
                         [base + n * t for t in range(11, 71)])
        self.assertEqual({linha["containers_validos"] for linha in linhas}, {str(n)})
        resumo = json.loads((self.rodada / "sincronizacao.json").read_text())
        self.assertEqual(resumo["status"], "ok_tecnico")
        self.assertEqual(resumo["janela"], [11, 70])
        self.assertEqual(resumo["eps_agregado_medio_diagnostico"], media)
        self.assertEqual(resumo["diferenca_primeiro_ultimo_inicio_ms"], n - 1)
        self.verificar_limpeza(tuple(f"c{i:03d}" for i in range(1, n + 1)))

    def test_categoria_oficial_bloqueia_antes_do_preflight_sem_calibracao(self):
        codigo = principal_com_backend([
            "--categoria", "oficial", "--sessao-id", "sessao-1",
            "--sequencia", "AB", "--posicao-sessao", "1",
            "--origem-sorteio", "sequência sorteada e registrada antes da coleta",
            "--resource-saver", "inativo", "--semente", "123",
        ])

        self.assertEqual(codigo, 1)
        self.preflight.assert_not_called()
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        configuracao = json.loads((sessao / "configuracao_usada.json").read_text())
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(configuracao["categoria"], "oficial")
        self.assertEqual(configuracao["sessao"]["sessao_id"], "sessao-1")
        self.assertEqual(configuracao["sessao"]["sequencia"], "AB")
        self.assertEqual(configuracao["sessao"]["posicao_sessao"], 1)
        self.assertEqual(configuracao["gate_baseline_sessao"]["estado"], "nao_calibrado")
        self.assertEqual(resultado["status"], "bloqueado_por_gate_baseline")

    def test_resource_saver_nao_inativo_bloqueia_oficial_antes_de_docker(self):
        codigo = principal_com_backend([
            "--categoria", "oficial", "--sessao-id", "sessao-rs",
            "--sequencia", "AB", "--posicao-sessao", "1",
            "--origem-sorteio", "sequência registrada",
            "--resource-saver", "desconhecido", "--semente", "123",
        ])

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "bloqueado_preflight")
        self.assertEqual(resultado["etapa"], "resource_saver")
        self.assertEqual(resultado["resource_saver"], "desconhecido")
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()
        self.preflight.assert_not_called()

    def test_codigo_diferente_da_calibracao_bloqueia_oficial_antes_de_docker(self):
        identidade = {
            "commit": "coleta",
            "arquivos_sha256": {
                "scripts/orchestrator.py": "0" * 64,
                "scripts/host_monitor.py": "0" * 64,
                "scripts/baseline.py": "0" * 64,
            },
        }
        calibracao = {
            "estado": "calibrado",
            "sha256": "a" * 64,
            "limiares": {},
            "identidade_codigo_coleta": identidade,
            "aprovacao": {"commit_codigo": "aprovacao"},
        }
        with patch.object(
            o, "carregar_calibracao_baseline", return_value=calibracao,
        ):
            codigo = principal_com_backend([
                "--categoria", "oficial", "--sessao-id", "sessao-codigo",
                "--sequencia", "AB", "--posicao-sessao", "1",
                "--origem-sorteio", "sequência registrada",
                "--resource-saver", "inativo", "--semente", "123",
            ])

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        configuracao = json.loads(
            (sessao / "configuracao_usada.json").read_text()
        )
        self.assertEqual(
            resultado["status"],
            "bloqueado_codigo_diferente_da_calibracao",
        )
        self.assertEqual(
            configuracao["calibracao_codigo"]["commit_coleta"], "coleta"
        )
        self.assertEqual(
            configuracao["calibracao_codigo"]["commit_aprovacao"], "aprovacao"
        )
        self.assertTrue(
            configuracao["calibracao_codigo"][
                "orchestrator_diferente_da_calibracao"
            ]
        )
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()

    def test_virtualbox_usuario_bloqueia_oficial_antes_de_docker_ou_coletor(self):
        ambiente = {
            "hipervisor_concorrente_detectado": True,
            "processos_hipervisores": {"estado": "ok"},
        }
        with (
            patch.object(o, "identidade_codigo", return_value={
                "commit": "abc",
                "worktree_limpo": True,
                "arquivos_sha256": {},
            }),
            patch.object(o, "carregar_calibracao_baseline", return_value={
                "estado": "nao_calibrado", "sha256": None,
            }),
            patch.object(o, "verificar_saude_docker"),
            patch.object(o, "capturar_ambiente_host", return_value=ambiente),
        ):
            codigo = o.main(
                categoria="oficial",
                estado_resource_saver="inativo",
                metadados_sessao={
                    "sessao_id": "sessao-vbox",
                    "sequencia": "AB",
                    "posicao_sessao": 1,
                    "origem_sorteio": "sorteio registrado antes do teste",
                },
                niveis=[1],
                repeticoes=1,
                semente=123,
                backend=BACKEND_TESTE,
            )

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        configuracao = json.loads((sessao / "configuracao_usada.json").read_text())
        self.assertEqual(resultado["status"], "bloqueado_hipervisor_concorrente")
        self.assertEqual(resultado["ambiente_pre_sessao"], ambiente)
        self.assertEqual(configuracao["ambiente_pre_sessao"], ambiente)
        self.assertEqual(self.comandos, [])
        self.preflight.assert_not_called()
        self.coletor_sessao.iniciar.assert_not_called()

    def test_oficial_exige_semente_antes_de_criar_dados(self):
        codigo = principal_com_backend([
            "--categoria", "oficial", "--sessao-id", "sessao-1",
            "--sequencia", "AB", "--posicao-sessao", "1",
            "--origem-sorteio", "sequência registrada",
        ])

        self.assertEqual(codigo, 1)
        self.assertFalse((self.raiz / "dados").exists())

    def test_oficial_recusa_arvore_suja_antes_do_coletor_e_preflight(self):
        codigo_sujo = {
            "commit": "abc", "worktree_limpo": False,
            "worktree_status_porcelain": [" M scripts/orchestrator.py"],
            "arquivos_sha256": {},
        }
        with patch.object(o, "identidade_codigo", return_value=codigo_sujo):
            codigo = principal_com_backend([
                "--categoria", "oficial", "--sessao-id", "sessao-1",
                "--sequencia", "AB", "--posicao-sessao", "1",
                "--origem-sorteio", "sorteio documentado",
                "--semente", "123",
            ])

        self.assertEqual(codigo, 1)
        self.preflight.assert_not_called()
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        configuracao = json.loads((sessao / "configuracao_usada.json").read_text())
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertFalse(configuracao["codigo"]["worktree_limpo"])
        self.assertEqual(configuracao["sessao"]["sessao_id"], "sessao-1")
        self.assertEqual(resultado["status"], "bloqueado_worktree_sujo")

    def test_ctrl_c_no_baseline_de_sessao_registra_e_para_coletor(self):
        handlers = {}

        def registrar_handler(numero, handler):
            if callable(handler):
                handlers[numero] = handler
            return signal.SIG_DFL

        def enviar_sigint(*_):
            handlers[signal.SIGINT](signal.SIGINT, None)

        with (
            patch.object(o.signal, "signal", side_effect=registrar_handler),
            patch.object(o, "capturar_janela", side_effect=enviar_sigint),
        ):
            self.assertEqual(principal_com_backend(), 130)

        sessao, = (self.raiz / "dados" / "piloto" / "testes_basicos").iterdir()
        self.assertIn("Ctrl+C", (sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        eventos = ler_csv(sessao / "eventos_host.csv")
        sinal, = [evento for evento in eventos if evento["evento"] == "sinal_recebido"]
        self.assertEqual(sinal["detalhe"], "SIGINT")
        self.assertGreater(int(sinal["epoch_ns"]), 0)
        self.assertGreater(int(sinal["monotonic_ns"]), 0)
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "interrompida")
        self.coletor_sessao.parar.assert_called_once_with()
        self.preflight.assert_not_called()

    def test_sinal_term_registra_nome_e_dois_relogios(self):
        pasta = self.raiz / "eventos"
        pasta.mkdir()

        o.registrar_sinal_recebido(pasta, signal.SIGTERM)

        evento, = ler_csv(pasta / "eventos_host.csv")
        self.assertEqual(evento["evento"], "sinal_recebido")
        self.assertEqual(evento["detalhe"], "SIGTERM")
        self.assertGreater(int(evento["epoch_ns"]), 0)
        self.assertGreater(int(evento["monotonic_ns"]), 0)

    def test_falha_ao_registrar_sinal_nao_impede_codigo_ctrl_c_130(self):
        for indice, erro in enumerate(
            (OSError("falha OSError"), RuntimeError("falha RuntimeError")), 1
        ):
            with self.subTest(erro=type(erro).__name__):
                handlers = {}

                def registrar_handler(numero, handler):
                    if callable(handler):
                        handlers[numero] = handler
                    return signal.SIG_DFL

                def enviar_sigint(*_):
                    handlers[signal.SIGINT](signal.SIGINT, None)

                saida = io.StringIO()
                with (
                    patch.object(o.signal, "signal", side_effect=registrar_handler),
                    patch.object(o, "registrar_sinal_recebido", side_effect=erro),
                    patch.object(o, "capturar_janela", side_effect=enviar_sigint),
                    patch.object(
                        o, "uuid4", return_value=UUID(int=indice << 104)
                    ),
                    redirect_stdout(saida),
                ):
                    codigo = principal_com_backend()

                self.assertEqual(codigo, 130, saida.getvalue())
                self.assertIn("AVISO: falha ao registrar sinal recebido", saida.getvalue())

    def test_sigterm_pelo_handler_devolve_codigo_143(self):
        handlers = {}

        def registrar_handler(numero, handler):
            if callable(handler):
                handlers[numero] = handler
            return signal.SIG_DFL

        def enviar_sigterm(*_):
            handlers[signal.SIGTERM](signal.SIGTERM, None)

        with (
            patch.object(o.signal, "signal", side_effect=registrar_handler),
            patch.object(o, "registrar_sinal_recebido"),
            patch.object(o, "capturar_janela", side_effect=enviar_sigterm),
        ):
            codigo = principal_com_backend()

        self.assertEqual(codigo, 143)

    def test_docker_nao_responsivo_aborta_antes_do_baseline_da_sessao(self):
        with patch.object(
            o, "verificar_saude_docker",
            side_effect=o.DockerNaoResponsivo("timeout simulado"),
        ):
            codigo = principal_com_backend()

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "piloto" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "docker_nao_responsivo")
        self.assertEqual(resultado["categorias_falha"], ["falha_infraestrutura"])
        self.coletor_sessao.iniciar.assert_not_called()
        self.assertEqual(self.comandos, [])

    def test_docker_nao_responsivo_aborta_tambem_sessao_oficial(self):
        with (
            patch.object(
                o, "avaliar_gate_sessao",
                return_value={"estado": "aprovado", "motivos": []},
            ),
            patch.object(
                o, "verificar_saude_docker",
                side_effect=o.DockerNaoResponsivo("timeout simulado"),
            ),
        ):
            codigo = principal_com_backend([
                "--categoria", "oficial",
                "--sessao-id", "sessao-oficial",
                "--sequencia", "AB",
                "--posicao-sessao", "1",
                "--origem-sorteio", "sequência registrada",
                "--resource-saver", "inativo", "--semente", "123",
            ])

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "oficial" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "docker_nao_responsivo")
        manifesto = sessao / "SHA256SUMS"
        self.assertTrue(manifesto.is_file())
        self.assertIn("resultado_sessao.json", manifesto.read_text(encoding="ascii"))
        self.coletor_sessao.iniciar.assert_not_called()
        self.assertEqual(self.comandos, [])

    def test_docker_cai_apos_baseline_e_antes_do_preflight_com_container(self):
        with patch.object(
            o, "verificar_saude_docker",
            side_effect=[None, o.DockerNaoResponsivo("timeout no preflight")],
        ):
            codigo = principal_com_backend()

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "piloto" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "docker_nao_responsivo")
        self.assertEqual(resultado["etapa"], "preflight")
        self.preflight.assert_not_called()
        self.assertFalse(any(comando[:2] == ("run", "-d") for comando in self.comandos))

    def test_docker_nao_responsivo_antes_da_rodada_aborta_sem_criar_recursos(self):
        with patch.object(
            o, "verificar_saude_docker",
            side_effect=[None, None, o.DockerNaoResponsivo("timeout na rodada")],
        ):
            codigo = principal_com_backend()

        self.assertEqual(codigo, 1)
        sessao, = (self.raiz / "dados" / "piloto" / "testes_basicos").iterdir()
        resultado = json.loads((sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "docker_nao_responsivo")
        self.assertIn("rodada_01_pos01_N1", resultado["etapa"])
        self.assertFalse((sessao / "bloco01_pos01_N1").exists())
        self.assertFalse(any(
            comando[:2] == ("volume", "create") or comando[:2] == ("run", "-d")
            for comando in self.comandos
        ))

    def test_saude_docker_falha_antes_de_criar_a_pasta_da_rodada(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        with patch.object(
            o, "verificar_saude_docker",
            side_effect=o.DockerNaoResponsivo("daemon indisponível"),
        ):
            with self.assertRaisesRegex(o.DockerNaoResponsivo, "indisponível"):
                o.testar_rodada(1, 1, pasta_sessao, Mock(), "piloto")

        self.assertFalse((pasta_sessao / "bloco01_pos01_N1").exists())
        self.assertEqual(self.comandos, [])

    def test_somente_baseline_coleta_k_sem_preflight_ou_recursos(self):
        codigo = principal_com_backend([
            "--somente-baseline", "2", "--resource-saver", "inativo",
        ])

        self.assertEqual(codigo, 0)
        pasta, = (self.raiz / "dados" / "piloto" / "calibracao").iterdir()
        resumo = json.loads((pasta / "resumo.json").read_text())
        self.assertEqual(resumo["status"], "concluida")
        self.assertEqual(resumo["backend_declarado"], BACKEND_TESTE)
        self.assertEqual(resumo["backend_fonte"], "flag")
        self.assertEqual(len(resumo["baselines_coletados"]), 2)
        self.assertEqual(resumo["identidade_codigo"], self.identidade)
        self.assertEqual(
            resumo["preflight_ambiente"],
            {"arquivo": "preflight_ambiente.json", "status": "PASS"},
        )
        preflight = json.loads(
            (pasta / "preflight_ambiente.json").read_text()
        )
        self.assertEqual(preflight["modo"], "oficial")
        self.assertEqual(preflight["checks"][0]["status"], "WARN")
        self.assertEqual(preflight["resource_saver"]["estado"], "inativo")
        self.assertEqual(resumo["boot_id"], "boot-teste")
        self.assertTrue(resumo["id_coleta_k8"])
        self.assertEqual(len(resumo["preflight_sha256"]), 64)
        self.assertFalse(
            resumo["ambiente_pre_sessao"]["hipervisor_concorrente_detectado"]
        )
        for indice in (1, 2):
            baseline = json.loads(
                (pasta / f"baseline_{indice:02d}.json").read_text()
            )
            self.assertEqual(baseline["backend_declarado"], BACKEND_TESTE)
            self.assertEqual(baseline["backend_fonte"], "flag")
            self.assertEqual(baseline["backend"], BACKEND_TESTE)
            self.assertEqual(baseline["resource_saver"], "inativo")
            self.assertEqual(baseline["identidade_codigo"], self.identidade)
            self.assertEqual(baseline["id_coleta_k8"], resumo["id_coleta_k8"])
            self.assertEqual(baseline["boot_id"], "boot-teste")
            self.assertEqual(
                baseline["preflight_sha256"], resumo["preflight_sha256"]
            )
            self.assertEqual(
                baseline["host_csv_sha256"],
                hashlib.sha256(
                    (pasta / baseline["arquivos_brutos"] / "host.csv").read_bytes()
                ).hexdigest(),
            )
            self.assertIs(baseline["suficiencia"]["estado"], True)
            self.assertIn("processos_top15", baseline)
            self.assertTrue((pasta / baseline["arquivos_brutos"]).is_dir())
        self.assertEqual(self.comandos, [("version",), ("version",)])
        self.preflight_host.assert_called_once_with("oficial", "inativo")
        self.preflight.assert_not_called()

    def test_somente_baseline_sem_boot_id_aborta_antes_da_coleta(self):
        with patch.object(o, "configuracao_host", return_value={}):
            codigo = principal_com_backend([
                "--somente-baseline", "1", "--resource-saver", "inativo",
            ])

        self.assertEqual(codigo, 1)
        pasta, = (self.raiz / "dados" / "piloto" / "calibracao").iterdir()
        resultado = json.loads((pasta / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "falha_preflight")
        self.assertEqual(resultado["etapa"], "boot_id")
        self.assertFalse(list(pasta.glob("baseline_*.json")))
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()

    def test_somente_baseline_fail_no_preflight_aborta_antes_da_coleta(self):
        self.preflight_host.return_value = {
            "modo": "oficial",
            "status": "FAIL",
            "checks": [{"item": "alimentacao_ac", "status": "FAIL"}],
            "resource_saver": {"estado": "inativo"},
            "ambiente": {"hipervisor_concorrente_detectado": False},
        }

        codigo = principal_com_backend(["--somente-baseline", "2"])

        self.assertEqual(codigo, 1)
        pasta, = (self.raiz / "dados" / "piloto" / "calibracao").iterdir()
        preflight = json.loads(
            (pasta / "preflight_ambiente.json").read_text()
        )
        resultado = json.loads(
            (pasta / "resultado_sessao.json").read_text()
        )
        self.assertEqual(preflight["status"], "FAIL")
        self.assertEqual(resultado["status"], "bloqueado_preflight")
        self.assertFalse(list(pasta.glob("baseline_*.json")))
        self.assertFalse(list(pasta.glob("brutos_baseline_*")))
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()
        self.assertTrue((pasta / "SHA256SUMS").is_file())

    def test_somente_baseline_recusa_worktree_suja_antes_de_criar_recursos(self):
        identidade_suja = {
            **self.identidade,
            "worktree_limpo": False,
        }
        with patch.object(
            o, "identidade_calibracao", return_value=identidade_suja,
        ):
            codigo = principal_com_backend(["--somente-baseline", "1"])

        self.assertEqual(codigo, 1)
        self.assertFalse(
            (self.raiz / "dados" / "piloto" / "calibracao").exists()
        )
        self.assertEqual(self.comandos, [])
        self.coletor_sessao.iniciar.assert_not_called()
        self.preflight.assert_not_called()
        self.preflight_host.assert_not_called()
        self.assertIn("worktree suja", self.terminal.getvalue())

    def test_somente_baseline_aborta_sem_coletor_se_docker_nao_responde(self):
        with patch.object(
            o, "verificar_saude_docker",
            side_effect=o.DockerNaoResponsivo("timeout simulado"),
        ):
            codigo = principal_com_backend(["--somente-baseline", "1"])

        self.assertEqual(codigo, 1)
        pasta, = (self.raiz / "dados" / "piloto" / "calibracao").iterdir()
        resumo = json.loads((pasta / "resumo.json").read_text())
        resultado = json.loads((pasta / "resultado_sessao.json").read_text())
        self.assertEqual(resumo["status"], "docker_nao_responsivo")
        self.assertEqual(resultado["status"], "docker_nao_responsivo")
        self.coletor_sessao.iniciar.assert_not_called()

    def test_diagnostico_registra_expiracao_individual_de_comandos(self):
        pasta = self.raiz / "diagnostico"
        pasta.mkdir()
        with (pasta / "eventos_host.csv").open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.writer(arquivo)
            escritor.writerow(CAMPOS_EVENTO)
            escritor.writerow((
                "rodada", "baseline_rodada_inicio", "1796431652089000000",
                "15381987900000", "", "",
            ))
        chamadas = []

        def simular(comando, **kwargs):
            chamadas.append((tuple(comando), kwargs["timeout"]))
            if comando[0] == "docker" and comando[1] == "ps":
                return CompletedProcess(
                    comando, 0,
                    "c001 worker\ncguard dvmm_basico_guarda_12345678\n", "",
                )
            if comando[0] == "docker" and comando[1] == "inspect":
                raise TimeoutExpired(comando, 10)
            if comando[0] == "docker":
                return CompletedProcess(comando, 0, "logs\n", "")
            if comando == ["free", "-h"]:
                raise TimeoutExpired(comando, 10)
            return CompletedProcess(comando, 0, "swap\n", "")

        ambiente = {"hipervisor_concorrente_detectado": False}
        with (
            patch.object(o.subprocess, "run", side_effect=simular),
            patch.object(o, "capturar_ambiente_host", return_value=ambiente) as capturar,
        ):
            diagnostico = o.capturar_diagnostico_falha(
                pasta, self.ROTULO, self.GUARDA, [(1, "c001")]
            )

        gravado = json.loads((pasta / "diagnostico_falha.json").read_text())
        self.assertEqual(gravado, diagnostico)
        self.assertTrue(all(timeout == 10 for _, timeout in chamadas))
        self.assertTrue(all(
            item["inspect_estado"]["estado"] == "expirado"
            for item in diagnostico["containers"]
        ))
        self.assertEqual(diagnostico["memoria_host"]["free_h"]["estado"], "expirado")
        self.assertEqual(diagnostico["memoria_host"]["swapon_show"]["stdout"], "swap")
        self.assertEqual(diagnostico["ambiente_falha"], ambiente)
        self.assertIsNotNone(capturar.call_args.args[0])

    def test_falha_na_recuperacao_sysbench_oficial_fica_gravada_e_invalida(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        janela_valida = {
            "duracao_nominal_s": 20,
            "resumo": {},
            "suficiencia": {"estado": True, "motivos": [], "amostras": 20},
        }
        with patch.object(
            o, "capturar_janela",
            side_effect=[janela_valida, RuntimeError("recuperação simulada falhou")],
        ):
            resultado = o.testar_rodada(1, 1, pasta_sessao, Mock(), "oficial")

        rodada = pasta_sessao / "bloco01_pos01_N1"
        baseline = json.loads((rodada / "baseline_host.json").read_text())
        estado = json.loads((rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertEqual(resultado["falhas_instrumentacao"], 1)
        self.assertEqual(baseline["recuperacao"]["estado"], "falha_instrumentacao")
        self.assertIn("recuperação simulada falhou", baseline["recuperacao"]["erro"])
        self.assertFalse(estado["valida"])
        self.assertEqual(estado["status"], "falha_instrumentacao")

    def test_ctrl_c_na_recuperacao_sysbench_grava_resultado_antes_de_propagar(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        janela_valida = {
            "duracao_nominal_s": 20,
            "resumo": {},
            "suficiencia": {"estado": True, "motivos": [], "amostras": 20},
        }
        with patch.object(
            o, "capturar_janela", side_effect=[janela_valida, KeyboardInterrupt()],
        ):
            with self.assertRaises(KeyboardInterrupt):
                o.testar_rodada(1, 1, pasta_sessao, Mock(), "piloto")

        rodada = pasta_sessao / "bloco01_pos01_N1"
        resultado = json.loads((rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["interrupcao"], "Ctrl+C")
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertTrue(any(
            falha["etapa"] == "recuperacao" and falha["estado"] == "interrompida"
            for falha in resultado["falhas_instrumentacao"]
        ))
        self.coletor_sessao.parar.assert_called_once_with()

    def test_baseline_insuficiente_bloqueia_rodada_oficial_sem_criar_docker(self):
        pasta_sessao = self.raiz / "sessao"
        pasta_sessao.mkdir()
        insuficiente = {
            "duracao_nominal_s": 20,
            "resumo": {},
            "suficiencia": {"estado": False, "motivos": ["cadência insuficiente"], "amostras": 10},
        }
        with patch.object(o, "capturar_janela", return_value=insuficiente):
            resultado = o.testar_rodada(1, 1, pasta_sessao, Mock(), "oficial")

        rodada = pasta_sessao / "bloco01_pos01_N1"
        dados = json.loads((rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_instrumentacao")
        self.assertFalse(dados["valida"])
        self.assertTrue(any(
            falha["etapa"] == "baseline_rodada"
            for falha in dados["falhas_instrumentacao"]
        ))
        self.assertFalse(any(
            comando[:2] == ("volume", "create")
            or comando[:2] == ("run", "-d")
            for comando in self.comandos
        ))

    def test_agregado_n1(self):
        self.verificar_agregado(1, 100, 140.5)

    def test_agregado_n2(self):
        self.verificar_agregado(2, 300, 381.0)

    def test_virtualbox_registrado_nao_bloqueia_sessao(self):
        with patch.object(
            o, "capturar_ambiente_host",
            return_value={"hipervisor_concorrente_detectado": True},
        ):
            self.assertEqual(self.executar_sessao(), 0)

    def test_eventos_barreira_gravam_prontos_retorno_duracao_e_timestamps(self):
        class ColetorComEventos:
            def __init__(self, pasta, rodada):
                self.pasta = pasta
                self.rodada = rodada

            def iniciar(self):
                with (self.pasta / "eventos_host.csv").open(
                    "x", newline="", encoding="utf-8"
                ) as arquivo:
                    csv.writer(arquivo).writerow(CAMPOS_EVENTO)

            def registrar(self, evento, worker="", detalhe="", timestamp=None):
                registrar_evento(
                    self.pasta, self.rodada, evento, worker, detalhe, timestamp
                )

            def parar(self):
                return 0

        with patch.object(o, "ColetorHost", side_effect=ColetorComEventos):
            self.assertEqual(self.executar_sessao(), 0)

        eventos = ler_csv(self.rodada / "eventos_host.csv")
        prontos, = [e for e in eventos if e["evento"] == "barreira_prontos"]
        liberada, = [e for e in eventos if e["evento"] == "barreira_liberada"]
        self.assertEqual(json.loads(prontos["detalhe"]), {"n_prontos": 1})
        self.assertGreater(int(prontos["epoch_ns"]), 0)
        self.assertGreater(int(prontos["monotonic_ns"]), 0)
        detalhe = json.loads(liberada["detalhe"])
        self.assertEqual(detalhe["codigo_saida"], 0)
        self.assertGreaterEqual(detalhe["duracao_ms"], 0)
        self.assertEqual(detalhe["estado"], "ok")
        self.assertEqual(
            liberada["epoch_ns"],
            next(e["epoch_ns"] for e in eventos
                 if e["evento"] == "fim_comando_liberacao_barreira"),
        )

    def test_agregado_n4_e_ordem_da_barreira(self):
        self.verificar_agregado(4, 1000, 1162.0)
        comandos = self.comandos
        self.assertEqual(comandos[:3], [("version",)] * 3)
        self.assertEqual(comandos[3], self.CRIAR_VOLUME)
        guarda = comandos[4]
        self.assertIn(self.GUARDA, guarda)
        self.assertIn(self.ROTULO, guarda)
        self.assertIn(f"{self.VOLUME}:/sync", guarda)
        self.assertEqual(guarda[-8:], (
            "flock", o.IMAGEM, "-F", "-x", "/sync/lock", "sh", "-c",
            "touch /sync/locked; exec sleep 86400",
        ))
        self.assertEqual(comandos[5], ("exec", self.GUARDA, "test", "-e", "/sync/locked"))
        for i, worker in enumerate(comandos[6:10], 1):
            self.assertEqual(worker[:2], ("run", "-d"))
            self.assertIn(f"CID=c{i:03d}", worker)
            self.assertIn(self.ROTULO, worker)
            self.assertIn(f"{self.VOLUME}:/sync", worker)
            script = worker[-1]
            etapas = ["/sync/ready/$CID", "flock -s /sync/lock", "echo T_START", "exec sysbench"]
            posicoes = [script.index(etapa) for etapa in etapas]
            self.assertEqual(posicoes, sorted(posicoes))
            self.assertIn("--time=72 --events=0 --report-interval=1", script)
        encerrados = ("ps", "-a", "-q", "--filter", self.FILTRO, "--filter", "status=exited")
        self.assertEqual(comandos[10:16], [
            encerrados, self.PRONTIDAO, encerrados, self.PRONTIDAO,
            ("kill", self.GUARDA), ("wait", "c001"),
        ])
        self.assertEqual([chamada.args[0] for chamada in self.coletor.registrar.call_args_list], [
            "baseline_rodada_inicio", "baseline_rodada_fim", "inicio_criacao_recursos",
            "barreira_prontos", "janela_carga_inicio", "inicio_liberacao_barreira",
            "fim_comando_liberacao_barreira", "barreira_liberada",
            *["worker_encerramento_observado"] * 4,
            "janela_carga_fim", "recuperacao_inicio", "recuperacao_fim",
        ])
        self.coletor.iniciar.assert_called_once_with()
        self.coletor.parar.assert_called_once_with()

    def verificar_rodada_incompleta(self, codigo_worker, diagnostico):
        self.assertEqual(self.executar_sessao(2), 1)
        primeiro, segundo = ler_csv(self.sessao / "resultados.csv")
        self.assertEqual(primeiro["status"], "ok_tecnico")
        self.assertEqual(segundo["status"], "incompleto")
        self.assertEqual(segundo["codigo_saida"], codigo_worker)
        self.assertIn(diagnostico, (self.rodada / "erro_002.txt").read_text())
        resumo = json.loads((self.rodada / "sincronizacao.json").read_text())
        self.assertEqual(resumo["status"], "incompleto")
        self.assertIsNone(resumo["eps_agregado_medio_diagnostico"])
        janela = ler_csv(self.rodada / "throughput_janela.csv")
        self.assertEqual(len(janela), 60)
        self.assertEqual({linha["eps_agregado"] for linha in janela}, {""})
        self.assertEqual({linha["containers_validos"] for linha in janela}, {"1"})
        self.verificar_limpeza(("c001", "c002"))

    def test_worker_com_codigo_nao_zero(self):
        self.respostas["wait", "c002"] = (0, "2\n", "")
        self.verificar_rodada_incompleta("2", "codigo=2")
        self.assertEqual((self.rodada / "container_002.log").read_text(), saida_sysbench(2))
        resultado = json.loads((self.rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_workload")
        self.assertEqual(resultado["categorias_falha"], ["falha_workload"])

    def test_falha_na_coleta_de_log(self):
        self.respostas["logs", "c002"] = (1, "", "log indisponivel")
        self.verificar_rodada_incompleta("0", "docker logs: log indisponivel")
        self.assertEqual((self.rodada / "container_002.log").read_text(), "log indisponivel")
        resultado = json.loads((self.rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_infraestrutura")

    def test_janela_incompleta_impede_soma(self):
        self.logs[2] = saida_sysbench(2, ausente=11)
        self.verificar_rodada_incompleta("0", "ausentes=11")
        resultado = json.loads((self.rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_workload")

    def test_timeout_wait_grava_diagnostico_e_classifica_infraestrutura(self):
        self.respostas["wait", "c001"] = TimeoutExpired(
            ["docker", "wait", "c001"], 192
        )

        self.assertEqual(self.executar_sessao(), 1)

        rodada = json.loads((self.rodada / "resultado_rodada.json").read_text())
        sessao = json.loads((self.sessao / "resultado_sessao.json").read_text())
        diagnostico = json.loads(
            (self.rodada / "diagnostico_falha.json").read_text()
        )
        self.assertEqual(rodada["status"], "falha_infraestrutura")
        self.assertEqual(rodada["categorias_falha"], ["falha_infraestrutura"])
        self.assertEqual(sessao["status"], "falha_infraestrutura")
        self.assertEqual(diagnostico["containers"][0]["id"], "c001")
        self.assertEqual(
            diagnostico["containers"][0]["logs_tail_50"]["comando"][:4],
            ["docker", "logs", "--tail", "50"],
        )

    def test_interrupcao_registra_sessao_e_limpa_rodada(self):
        self.respostas["wait", "c001"] = KeyboardInterrupt()
        self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("Ctrl+C", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("Ctrl+C", (self.rodada / "estado_rodada.txt").read_text())
        self.assertEqual((self.rodada / "parcial_001.log").read_text(), saida_sysbench())
        self.assertLess(self.comandos.index(("logs", "c001")),
                        self.comandos.index(("rm", "-f", "c001")))
        self.verificar_limpeza(("c001",))
        self.coletor.parar.assert_called_once_with()

    def test_ctrl_c_preservado_quando_coletor_e_consulta_docker_falham(self):
        self.respostas["wait", "c001"] = KeyboardInterrupt()
        self.coletor.parar.side_effect = OSError("falha no pipe do coletor")
        self.respostas[self.INSPECIONAR_VOLUME] = (1, "", "daemon indisponível")
        self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("Ctrl+C", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("daemon indisponível", (self.rodada / "limpeza_pendente.txt").read_text())
        self.assertIn("falha no pipe do coletor", self.terminal.getvalue())
        self.verificar_limpeza(("c001",))

    def test_ctrl_c_durante_parada_do_coletor_preservado_quando_limpeza_lanca_erro(self):
        self.coletor.parar.side_effect = KeyboardInterrupt()
        with patch.object(o, "limpar_rodada", side_effect=OSError("falha ao gravar limpeza")) as limpar:
            self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("Ctrl+C", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("falha ao gravar limpeza", self.terminal.getvalue())
        limpar.assert_called_once()

    def test_ctrl_c_preservado_se_registros_da_limpeza_e_sessao_falham(self):
        self.respostas["wait", "c001"] = KeyboardInterrupt()
        self.respostas[self.INSPECIONAR_VOLUME] = (1, "", "daemon indisponível")
        escrever = Path.write_text

        def simular_falha_ao_gravar(caminho, *args, **kwargs):
            if caminho.name in {"limpeza_pendente.txt", "SESSAO_INTERROMPIDA.txt"}:
                raise OSError(f"falha ao gravar {caminho.name}")
            return escrever(caminho, *args, **kwargs)

        with patch.object(Path, "write_text", simular_falha_ao_gravar):
            self.assertEqual(self.executar_sessao(), 130)
        self.assertIn("falha ao gravar limpeza_pendente.txt", self.terminal.getvalue())
        self.assertIn("falha ao gravar SESSAO_INTERROMPIDA.txt", self.terminal.getvalue())
        self.verificar_limpeza(("c001",))

    def test_sigterm_registra_interrupcao_e_limpa_rodada(self):
        simular = self.docker_simulado

        def sinal_durante_espera(comando, **kwargs):
            if comando == ["docker", "wait", "c001"]:
                signal.raise_signal(signal.SIGTERM)
            return simular(comando, **kwargs)

        with patch.object(o.subprocess, "run", side_effect=sinal_durante_espera):
            self.assertEqual(self.executar_sessao(), 143)
        self.assertIn("SIGTERM", (self.sessao / "SESSAO_INTERROMPIDA.txt").read_text())
        self.assertIn("SIGTERM", (self.rodada / "estado_rodada.txt").read_text())
        self.coletor.parar.assert_called_once_with()
        self.verificar_limpeza(("c001",))

    def test_falha_do_coletor_preserva_saida_sysbench(self):
        self.coletor.parar.return_value = 1
        self.assertEqual(self.executar_sessao(), 1)
        self.assertTrue((self.rodada / "falha_coletor.txt").is_file())
        self.assertEqual(ler_csv(self.sessao / "resultados.csv")[0]["status"], "ok_tecnico")
        self.assertEqual((self.rodada / "container_001.log").read_text(), saida_sysbench())
        self.verificar_limpeza(("c001",))

    def test_falha_ao_criar_volume(self):
        self.respostas[self.CRIAR_VOLUME] = (1, "", "falha ao criar volume")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertIn("falha ao criar volume", (self.rodada / "estado_rodada.txt").read_text())
        self.assertFalse(any(cmd[0] == "run" for cmd in self.comandos))
        self.verificar_limpeza()

    def test_worker_encerra_antes_da_liberacao(self):
        consulta = ("ps", "-a", "-q", "--filter", self.FILTRO, "--filter", "status=exited")
        self.respostas[consulta] = (0, "c001\n", "")
        self.assertEqual(self.executar_sessao(), 1)
        rodada = json.loads((self.rodada / "resultado_rodada.json").read_text())
        sessao = json.loads((self.sessao / "resultado_sessao.json").read_text())
        self.assertEqual(rodada["status"], "falha_workload")
        self.assertEqual(sessao["status"], "falha_workload")
        self.assertNotIn(self.PRONTIDAO, self.comandos)
        self.assertNotIn(("kill", self.GUARDA), self.comandos)
        self.assertIn("encerrou antes da liberacao", (self.rodada / "estado_rodada.txt").read_text())
        self.assertEqual((self.rodada / "parcial_001.log").read_text(), saida_sysbench())
        self.verificar_limpeza(("c001",))

    def test_falha_ao_criar_worker_recupera_id_pelo_rotulo(self):
        # Simula um worker criado pelo daemon sem ID devolvido ao orquestrador.
        simular = self.docker_simulado

        def falhar_segundo_worker(comando, **kwargs):
            if comando[1:3] == ["run", "-d"] and "CID=c002" in comando:
                self.respostas[tuple(comando[1:])] = (1, "", "falha ao criar worker")
            return simular(comando, **kwargs)

        self.respostas[self.LISTAR_PARA_LIMPEZA] = (0, f"c002 worker-2\ng00 {self.GUARDA}\n", "")
        with patch.object(o.subprocess, "run", side_effect=falhar_segundo_worker):
            self.assertEqual(self.executar_sessao(2), 1)
        self.assertIn("falha ao criar worker", (self.rodada / "estado_rodada.txt").read_text())
        self.assertEqual((self.rodada / "parcial_001.log").read_text(), saida_sysbench())
        self.assertNotIn(("kill", self.GUARDA), self.comandos)
        self.verificar_limpeza(("c001",), recuperado="c002")

    def test_volume_remanescente_gera_diagnostico(self):
        self.respostas["volume", "rm", self.VOLUME] = (1, "", "volume em uso")
        self.respostas[self.INSPECIONAR_VOLUME] = (0, '[{"Name": "%s"}]' % self.VOLUME, "")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertIn(self.VOLUME, (self.rodada / "limpeza_pendente.txt").read_text())
        resultado = json.loads((self.rodada / "resultado_rodada.json").read_text())
        self.assertEqual(resultado["status"], "falha_infraestrutura")
        self.assertEqual(resultado["categorias_falha"], ["falha_infraestrutura"])
        self.assertTrue((self.rodada / "diagnostico_falha.json").is_file())
        self.verificar_limpeza(("c001",))

    def test_volume_ausente_confirmado_pelo_daemon(self):
        self.respostas["volume", "rm", self.VOLUME] = (1, "", "volume já removido")
        self.assertEqual(self.executar_sessao(), 0)
        self.assertFalse((self.rodada / "limpeza_pendente.txt").exists())
        self.verificar_limpeza(("c001",))

    def test_falha_do_inspect_nao_confirma_ausencia_do_volume(self):
        self.respostas[self.INSPECIONAR_VOLUME] = (1, "[]\n", "daemon indisponível")
        self.assertEqual(self.executar_sessao(), 1)
        diagnostico = (self.rodada / "limpeza_pendente.txt").read_text()
        self.assertIn(f"confirmar a ausência do volume {self.VOLUME}", diagnostico)
        self.assertIn("daemon indisponível", diagnostico)
        self.assertNotIn("ainda existe", diagnostico)
        self.verificar_limpeza(("c001",))

    def test_falha_de_preflight_registra_erro_sem_criar_recursos(self):
        self.preflight.side_effect = RuntimeError("backend divergente")
        self.assertEqual(self.executar_sessao(), 1)
        self.assertEqual((self.sessao / "erro_preflight.txt").read_text(), "backend divergente")
        self.assertEqual(self.comandos, [("version",), ("version",)])
        resultado = json.loads((self.sessao / "resultado_sessao.json").read_text())
        self.assertEqual(resultado["status"], "falha_instrumentacao")


if __name__ == "__main__":
    unittest.main()
