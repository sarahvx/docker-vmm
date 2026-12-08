"""Launcher da sessão Redis com systemd-inhibit e python3 simulados."""

import os
import signal
import time
import unittest
from pathlib import Path

import test_lancar_sessao as base

RAIZ = Path(__file__).resolve().parents[1]


class TesteLauncherRedis(base.TesteLauncherSessao):
    def setUp(self):
        self._launcher = base.LAUNCHER
        base.LAUNCHER = RAIZ / "scripts" / "lancar_redis.sh"

    def tearDown(self):
        base.LAUNCHER = self._launcher

    def test_inicia_com_inhibit_args_e_registra_pid_e_comandos(self):
        temporario, raiz, captura, pid, saida = self.executar_launcher(
            'printf "%s\\n" "$PWD" "$@" > "$DVMM_CAPTURE.python"\n'
        )
        try:
            python_args = raiz / "captura.txt.python"
            limite = time.monotonic() + 5
            while time.monotonic() < limite and not python_args.exists():
                time.sleep(0.02)
            self.assertTrue(python_args.exists())
            inhibit = (raiz / "captura.txt.inhibit").read_text().splitlines()
            self.assertEqual(inhibit[:2], ["--what=sleep:idle:handle-lid-switch",
                                           "--why=dvmm sessao redis"])
            args = python_args.read_text().splitlines()
            self.assertEqual(args[0], str(RAIZ))
            self.assertEqual(args[1:], ["-B", "-m", "scripts.redis_sessao",
                                        "--backend", "L-QEMU", "--categoria", "piloto"])
            self.assertIn(f"kill -INT -- -{pid}", saida)
            self.assertEqual(len(list(raiz.glob("lancamento_redis_*.log"))), 1)
        finally:
            try:
                os.kill(pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            temporario.cleanup()

    def test_backend_obrigatorio_e_rejeita_valor_invalido_antes_de_lancar(self):
        for argumentos in (["--categoria", "piloto"], ["--backend", "L-OUTRO"]):
            with self.subTest(argumentos=argumentos):
                temporario, raiz, captura, processo = self.chamar_launcher(
                    'printf launched > "$DVMM_CAPTURE.python"\n', argumentos,
                )
                try:
                    self.assertEqual(processo.returncode, 2)
                    self.assertFalse(Path(f"{captura}.python").exists())
                    self.assertFalse(list(raiz.glob("lancamento_*.log")))
                finally:
                    temporario.cleanup()


if __name__ == "__main__":
    unittest.main()
