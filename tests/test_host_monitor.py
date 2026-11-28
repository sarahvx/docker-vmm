"""Testes do coletor com contadores Linux sintéticos."""
import csv
import hashlib
import io
import json
import os
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import host_monitor as h

SCRIPTS = Path(h.__file__).resolve().parent


class TesteHost(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proc = self.pasta / "proc"
        self.proc.mkdir()
        self.escrever_proc(0)

    def escrever_proc(self, etapa):
        (self.proc / "stat").write_text(
            f"cpu {100 + 24 * etapa} {10 + 6 * etapa} 0 {200 + 60 * etapa} "
            f"{10 + 10 * etapa} 0 0 0 {20 + 12 * etapa} {1 + 3 * etapa}\n"
            f"cpu2 {50 + 8 * etapa} {5 + 2 * etapa} 0 {100 + 36 * etapa} "
            f"{5 + 4 * etapa} 0 0 0 {10 + 4 * etapa} {1 + etapa}\n"
            f"cpu7 {50 + 16 * etapa} {5 + 4 * etapa} 0 {100 + 24 * etapa} "
            f"{5 + 6 * etapa} 0 0 0 {10 + 8 * etapa} {2 * etapa}\n"
        )
        (self.proc / "meminfo").write_text(
            "MemTotal: 8000 kB\nMemAvailable: 3000 kB\nSwapTotal: 1000 kB\nSwapFree: 600 kB\n"
        )
        (self.proc / "vmstat").write_text(f"pswpin {10 + 3 * etapa}\npswpout {20 + etapa}\n")

    def test_deltas_e_intervalo_real(self):
        antes = h.ler_contadores(self.proc)
        self.escrever_proc(1)
        depois = h.ler_contadores(self.proc)
        metricas = h.calcular_metricas(antes, depois, 1.5, 4096)
        # 30 ticks ativos, 60 idle e 10 iowait. Os 15 ticks guest já
        # estão incluídos nos 30 ativos e não aumentam o numerador.
        self.assertAlmostEqual(metricas["cpu_total_pct"], 30)
        self.assertAlmostEqual(metricas["cpu2_pct"], 20)
        self.assertAlmostEqual(metricas["cpu7_pct"], 40)
        self.assertAlmostEqual(metricas["cpu_logicas_equivalentes"], 0.6)
        self.assertEqual(metricas["ram_usada_kib"], 5000)
        self.assertEqual(metricas["swap_usada_kib"], 400)
        self.assertEqual(metricas["pswpin_delta_paginas"], 3)
        self.assertEqual(metricas["pswpout_delta_paginas"], 1)
        self.assertEqual(metricas["swap_in_bytes_s"], 8192)
        self.assertAlmostEqual(metricas["swap_out_bytes_s"], 4096 / 1.5)

    def test_configuracao_registra_clk_tck_boot_e_revisao(self):
        self.assertIsNone(h.configuracao_host(self.proc)["boot_id"])
        boot = self.proc / "sys/kernel/random/boot_id"
        boot.parent.mkdir(parents=True)
        boot.write_text("boot-sintetico\n")
        config = h.configuracao_host(self.proc)
        self.assertEqual(config["sc_clk_tck"], os.sysconf("SC_CLK_TCK"))
        self.assertEqual(config["boot_id"], "boot-sintetico")
        self.assertEqual(config["coletor_sha256"], hashlib.sha256(Path(h.__file__).read_bytes()).hexdigest())

    def test_topologia_por_pmu_e_tipo_desconhecido(self):
        sysfs = self.pasta / "sys"
        for nome, cpus in (("cpu_core", "7,10-11"), ("cpu_atom", "2")):
            pmu = sysfs / "bus/event_source/devices" / nome
            pmu.mkdir(parents=True)
            (pmu / "cpus").write_text(cpus)
        mapa = h.ler_topologia(["cpu2", "cpu7", "cpu10", "cpu3"], sysfs)
        self.assertEqual([mapa[c]["tipo"] for c in ("cpu2", "cpu7", "cpu10", "cpu3")],
                         ["E", "P", "P", "desconhecido"])

    def test_delta_regressivo_fica_vazio_e_sinalizado(self):
        self.escrever_proc(1)
        antes = h.ler_contadores(self.proc)
        self.escrever_proc(0)
        metricas = h.calcular_metricas(antes, h.ler_contadores(self.proc), 1, 4096)
        self.assertIsNone(metricas["cpu_total_pct"])
        self.assertIsNone(metricas["swap_in_bytes_s"])
        self.assertEqual(metricas["deltas_invalidos"], "cpu,cpu2,cpu7,pswpin,pswpout")

    def iniciar(self, intervalo=0.05):
        coletor = h.ColetorHost(self.pasta, "N2_rep1", proc=self.proc, intervalo=intervalo)
        self.addCleanup(coletor.parar)
        coletor.iniciar()
        return coletor

    def linhas(self, nome):
        with (self.pasta / nome).open() as arquivo:
            return list(csv.DictReader(arquivo))

    def test_csv_progressivo_e_encerramento_normal(self):
        coletor = self.iniciar()
        primeira, *_ = self.linhas("host.csv")
        self.assertEqual(primeira["intervalo_s"], "")
        self.assertEqual(primeira["tipo_amostra"], "inicial")
        self.escrever_proc(1)
        self.assertEqual(coletor.parar(), 0)
        amostras = self.linhas("host.csv")
        self.assertGreaterEqual(len(amostras), 2)
        self.assertEqual(amostras[-1]["tipo_amostra"], "final")
        self.assertTrue(all(a["tipo_amostra"] == "periodica" for a in amostras[1:-1]))
        self.assertTrue(all(a["rodada"] == "N2_rep1" for a in amostras))
        for anterior, atual in zip(amostras, amostras[1:]):
            delta = int(atual["monotonic_ns"]) - int(anterior["monotonic_ns"])
            self.assertGreater(delta, 0)
            self.assertAlmostEqual(float(atual["intervalo_s"]), delta / 1e9)
            self.assertGreater(int(atual["epoch_ns"]), 0)
        self.assertEqual([e["evento"] for e in self.linhas("eventos_host.csv")],
                         ["inicio_coleta", "fim_coleta"])

    def test_csv_preserva_contadores_e_permite_recalcular_cpu(self):
        coletor = self.iniciar(intervalo=10)
        self.escrever_proc(1)
        self.assertEqual(coletor.parar(), 0)
        inicial, final = self.linhas("host.csv")
        campos_ativos_e_ociosos = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
        campos_brutos = (*campos_ativos_e_ociosos, "guest", "guest_nice")
        antes = json.loads(inicial["contadores_cpu_ticks"])
        depois = json.loads(final["contadores_cpu_ticks"])
        esperados = (
            {"cpu": (100, 10, 0, 200, 10, 0, 0, 0, 20, 1),
             "cpu2": (50, 5, 0, 100, 5, 0, 0, 0, 10, 1),
             "cpu7": (50, 5, 0, 100, 5, 0, 0, 0, 10, 0)},
            {"cpu": (124, 16, 0, 260, 20, 0, 0, 0, 32, 4),
             "cpu2": (58, 7, 0, 136, 9, 0, 0, 0, 14, 2),
             "cpu7": (66, 9, 0, 124, 11, 0, 0, 0, 18, 2)},
        )
        for lido, esperado in zip((antes, depois), esperados):
            self.assertEqual(lido, {cpu: dict(zip(campos_brutos, valores))
                                    for cpu, valores in esperado.items()})
        for cpu, coluna in (("cpu", "cpu_total_pct"), ("cpu2", "cpu2_pct"), ("cpu7", "cpu7_pct")):
            with self.subTest(cpu=cpu):
                deltas = {campo: depois[cpu][campo] - antes[cpu][campo] for campo in campos_ativos_e_ociosos}
                total = sum(deltas.values())
                ativos = total - deltas["idle"] - deltas["iowait"]
                self.assertAlmostEqual(float(final[coluna]), 100 * ativos / total)

    def test_alertas_por_amostra_e_resumo_independentes_da_saida(self):
        # A primeira leitura demora 2,2 s e consome dois prazos de 1 s.
        agora_ns = 0
        leituras = 0
        ler_contadores = h.ler_contadores

        def ler(proc):
            nonlocal agora_ns, leituras
            if leituras == 0:
                agora_ns += 2_200_000_000
            leituras += 1
            return ler_contadores(proc)

        def aguardar(canais, _, __, timeout):
            nonlocal agora_ns
            if leituras == 1:
                agora_ns += round(timeout * 1e9)
                return [], [], []
            agora_ns += 200_000_000
            return canais, [], []

        relogio = SimpleNamespace(
            monotonic=lambda: agora_ns / 1e9, monotonic_ns=lambda: agora_ns,
            time_ns=lambda: 1_000_000_000_000 + agora_ns, process_time_ns=lambda: 0,
        )
        with (
            patch.object(h, "time", relogio),
            patch.object(h, "ler_contadores", side_effect=ler),
            patch.object(h.select, "select", side_effect=aguardar),
            patch.object(h.signal, "signal"),
            patch.object(h.sys, "stdin", new=SimpleNamespace(fileno=lambda: 0)),
            patch.object(h.os, "read", return_value=b"1"),
            redirect_stdout(io.StringIO()),
        ):
            # O leitor sintético conserva os contadores, gerando deltas de CPU nulos.
            self.assertEqual(h.coletar(self.pasta, "N2_rep1", self.proc, 1.0), 0)

        inicial, periodica, final = self.linhas("host.csv")
        self.assertEqual(inicial["amostra_com_valores_invalidos"], "False")
        self.assertEqual(periodica["tipo_amostra"], "periodica")
        self.assertEqual(periodica["intervalo_s"], "3.0")
        self.assertEqual(periodica["prazos_periodicos_pulados"], "2")
        self.assertEqual(periodica["intervalo_longo"], "True")
        self.assertEqual(periodica["possivel_lacuna"], "True")
        self.assertEqual(periodica["motivos_invalidade"], "deltas_invalidos")
        self.assertEqual(final["tipo_amostra"], "final")
        self.assertEqual(final["intervalo_s"], "0.2")
        self.assertEqual(final["intervalo_longo"], "False")
        resumo = json.loads((self.pasta / "estado_coletor.json").read_text())
        self.assertEqual(resumo["codigo"], 0)
        qualidade = resumo["qualidade_dados"]
        self.assertEqual(qualidade["amostras_com_valores_invalidos"], 2)
        self.assertEqual(qualidade["intervalos_longos"], 1)
        self.assertEqual(qualidade["intervalos_com_possivel_lacuna"], 1)
        self.assertEqual(qualidade["prazos_periodicos_pulados"], 2)
        self.assertEqual(qualidade["maior_intervalo_s"], 3.0)
        self.assertTrue(qualidade["amostra_final_gravada"])

    def test_falha_preserva_amostra_e_registra_motivo(self):
        coletor = self.iniciar()
        (self.proc / "vmstat").write_text("pswpin 10\n")
        self.assertEqual(coletor.parar(), 1)
        self.assertTrue(self.linhas("host.csv"))
        self.assertIn("pswpout", self.linhas("eventos_host.csv")[-1]["detalhe"])
        resumo = json.loads((self.pasta / "estado_coletor.json").read_text())
        self.assertEqual(resumo["codigo"], 1)
        self.assertFalse(resumo["qualidade_dados"]["amostra_final_gravada"])

    def test_sigterm_preserva_dados(self):
        coletor = self.iniciar()
        coletor.processo.send_signal(signal.SIGTERM)
        self.assertEqual(coletor.processo.wait(timeout=5), 143)
        self.assertTrue(self.linhas("host.csv"))
        self.assertIn("SIGTERM", self.linhas("eventos_host.csv")[-1]["detalhe"])

    def test_morte_do_responsavel_fecha_pipe(self):
        codigo = (
            "import os,sys; from pathlib import Path; from host_monitor import ColetorHost; "
            "c=ColetorHost(Path(sys.argv[1]), 'N2_rep1', proc=Path(sys.argv[2])); "
            "c.iniciar(); os._exit(0)"
        )
        subprocess.run([sys.executable, "-B", "-c", codigo, str(self.pasta), str(self.proc)],
                       cwd=SCRIPTS, check=True, timeout=10, capture_output=True)
        self.assertTrue(self.linhas("host.csv"))
        self.assertEqual(self.linhas("eventos_host.csv")[-1]["detalhe"], "responsavel_encerrado")

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "O teste requer pidfd no Linux")
    def test_sigkill_do_responsavel_encerra_processo_do_coletor(self):
        codigo = (
            "import signal,sys; from pathlib import Path; from host_monitor import ColetorHost; "
            "c=ColetorHost(Path(sys.argv[1]), 'N2_rep1', proc=Path(sys.argv[2])); "
            "c.iniciar(); print(c.processo.pid, flush=True); signal.pause()"
        )
        pai = subprocess.Popen(
            [sys.executable, "-B", "-c", codigo, str(self.pasta), str(self.proc)],
            cwd=SCRIPTS, stdout=subprocess.PIPE,
        )
        pidfd = None
        try:
            prontos, _, _ = select.select([pai.stdout], [], [], 10)
            self.assertTrue(prontos, "O responsável não informou o PID do coletor")
            pidfd = os.pidfd_open(int(pai.stdout.readline()))
            self.assertFalse(select.select([pidfd], [], [], 0)[0])
            pai.kill()
            self.assertEqual(pai.wait(timeout=5), -signal.SIGKILL)
            self.assertEqual(select.select([pidfd], [], [], 5)[0], [pidfd],
                             "O processo coletor continuou vivo após a perda do pipe")
        finally:
            if pai.poll() is None:
                pai.kill()
                pai.wait(timeout=5)
            pai.stdout.close()
            if pidfd is not None:
                try:
                    if not select.select([pidfd], [], [], 0)[0]:
                        signal.pidfd_send_signal(pidfd, signal.SIGKILL)
                finally:
                    os.close(pidfd)
        self.assertTrue(self.linhas("host.csv"))
        resumo = json.loads((self.pasta / "estado_coletor.json").read_text())
        self.assertEqual(resumo["motivo"], "responsavel_encerrado")
        self.assertNotEqual(resumo["codigo"], 0)


if __name__ == "__main__":
    unittest.main()
