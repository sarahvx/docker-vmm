"""Teste mock do launcher desacoplado, sem Docker."""

import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
LAUNCHER = RAIZ / "scripts" / "lancar_sessao.sh"


class TesteLauncherSessao(unittest.TestCase):
    def chamar_launcher(self, conteudo_python, argumentos):
        temporario = tempfile.TemporaryDirectory()
        raiz = Path(temporario.name)
        binarios = raiz / "bin"
        binarios.mkdir()
        captura = raiz / "captura.txt"
        (binarios / "python3").write_text(
            "#!/usr/bin/env bash\n" + conteudo_python, encoding="utf-8"
        )
        # Imita o systemd-inhibit real (systemd 259): ignora SIGINT, executa o
        # comando como processo filho com SIGINT restaurado e espera por ele.
        # Assim o PID impresso pelo launcher é o do inhibit, não o do Python.
        (binarios / "systemd-inhibit").write_text(
            "#!/usr/bin/env bash\n"
            "printf '%s\\n' \"$@\" > \"$DVMM_CAPTURE.inhibit\"\n"
            "shift 2\n"
            "trap '' INT\n"
            "env --default-signal=INT \"$@\" &\n"
            "wait \"$!\"\n",
            encoding="utf-8",
        )
        (binarios / "python3").chmod(0o755)
        (binarios / "systemd-inhibit").chmod(0o755)
        ambiente = os.environ.copy()
        ambiente["PATH"] = f"{binarios}:{ambiente['PATH']}"
        ambiente["DVMM_CAPTURE"] = str(captura)
        processo = subprocess.run(
            [str(LAUNCHER), *argumentos],
            cwd=raiz, env=ambiente, capture_output=True, text=True, timeout=10,
        )
        return temporario, raiz, captura, processo

    def executar_launcher(self, conteudo_python):
        temporario, raiz, captura, processo = self.chamar_launcher(
            conteudo_python, ["--backend", "L-QEMU", "--categoria", "piloto"],
        )
        self.assertEqual(processo.returncode, 0, processo.stderr)
        pid = int(next(
            linha.split(":", 1)[1]
            for linha in processo.stdout.splitlines()
            if linha.startswith("PID:")
        ))
        return temporario, raiz, captura, pid, processo.stdout

    def test_inicia_com_inhibit_args_e_registra_pid_e_comandos(self):
        temporario, raiz, captura, pid, saida = self.executar_launcher(
            'printf "%s\\n" "$@" > "$DVMM_CAPTURE.python"\n'
        )
        try:
            inhibit = raiz / "captura.txt.inhibit"
            python_args = raiz / "captura.txt.python"
            limite = time.monotonic() + 5
            while time.monotonic() < limite and not python_args.exists():
                time.sleep(0.02)
            self.assertTrue(python_args.exists())
            self.assertEqual(
                inhibit.read_text().splitlines()[:2],
                ["--what=sleep:idle:handle-lid-switch", "--why=dvmm sessao"],
            )
            args = python_args.read_text().splitlines()
            self.assertEqual(args[0], str(RAIZ / "scripts" / "orchestrator.py"))
            self.assertEqual(
                args[1:], ["--backend", "L-QEMU", "--categoria", "piloto"]
            )
            self.assertIn(f"kill -INT -- -{pid}", saida)
            self.assertEqual(len(list(raiz.glob("lancamento_*.log"))), 1)
        finally:
            try:
                os.kill(pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            temporario.cleanup()

    def test_backend_obrigatorio_e_rejeita_valor_invalido_antes_de_lancar(self):
        for argumentos in (["--categoria", "piloto"], ["--backend", "Windows"]):
            with self.subTest(argumentos=argumentos):
                temporario, raiz, captura, processo = self.chamar_launcher(
                    'printf launched > "$DVMM_CAPTURE.python"\n', argumentos,
                )
                try:
                    self.assertEqual(processo.returncode, 2)
                    self.assertIn("--backend", processo.stderr)
                    self.assertFalse(Path(f"{captura}.python").exists())
                    self.assertFalse(list(raiz.glob("lancamento_*.log")))
                finally:
                    temporario.cleanup()

    def test_sigint_no_grupo_do_pid_impresso_chega_ao_processo(self):
        temporario, raiz, captura, pid, _ = self.executar_launcher(
            "trap 'printf interrupted > \"$DVMM_CAPTURE.signal\"; exit 0' INT\n"
            "printf ready > \"$DVMM_CAPTURE.ready\"\n"
            "while :; do sleep 0.1; done\n"
        )
        try:
            pronto = Path(f"{captura}.ready")
            limite = time.monotonic() + 5
            while time.monotonic() < limite and not pronto.exists():
                time.sleep(0.02)
            self.assertTrue(pronto.exists(), "o handler de SIGINT não ficou pronto")
            self.assertEqual(os.getpgid(pid), pid, "o PID impresso não lidera o próprio grupo")
            sinal = raiz / "captura.txt.signal"
            os.killpg(pid, signal.SIGINT)
            limite = time.monotonic() + 5
            while time.monotonic() < limite and not sinal.exists():
                time.sleep(0.02)
            self.assertTrue(sinal.exists(), "o SIGINT não chegou ao processo supervisionado")
        finally:
            try:
                os.killpg(pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            temporario.cleanup()
