"""processos_win e as duas leituras de CPU por processo nos kits (simulado)."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.windows import piloto_redis_win as pr
from scripts.windows import processos_win as pw


def foto(mono_s, processos, negados=0):
    return {"monotonic_ns": int(mono_s * 1e9), "epoch_ns": 0, "duracao_leitura_ms": 12.0,
            "acesso_negado": negados,
            "processos": [{"pid": pid, "nome": nome, "criado": criado, "cpu_s": cpu}
                          for pid, nome, criado, cpu in processos]}


class TestComparar(unittest.TestCase):
    def test_top_e_cpus_logicas(self):
        inicio = foto(100, [(1, "vmmem", 1.0, 500.0), (2, "TiWorker.exe", 2.0, 10.0),
                            (3, "python.exe", 3.0, 5.0), (4, "morreu.exe", 4.0, 1.0)])
        fim = foto(160, [(1, "vmmem", 1.0, 740.0), (2, "TiWorker.exe", 2.0, 70.0),
                         (3, "python.exe", 3.0, 5.6), (9, "novo.exe", 9.0, 3.0)])
        c = pw.comparar(inicio, fim)
        self.assertEqual(c["janela_s"], 60.0)
        self.assertEqual([p["nome"] for p in c["top"]],
                         ["vmmem", "TiWorker.exe", "novo.exe", "python.exe"])
        self.assertEqual(c["top"][0]["cpus_logicas"], 4.0)
        self.assertEqual(c["top"][1]["cpus_logicas"], 1.0)
        self.assertTrue(c["top"][2]["novo_na_janela"])
        self.assertEqual(c["encerrados_na_janela"], 1)
        self.assertEqual(c["novos_na_janela"], 1)

    def test_pid_reaproveitado_e_outro_processo(self):
        inicio = foto(0, [(7, "a.exe", 1.0, 100.0)])
        fim = foto(10, [(7, "b.exe", 50.0, 2.0)])
        c = pw.comparar(inicio, fim)
        self.assertEqual(c["top"][0]["cpu_s"], 2.0)
        self.assertEqual(c["encerrados_na_janela"], 1)

    def test_limite_de_15_e_agrupado_por_nome(self):
        procs_i = [(i, f"p{i % 20}", float(i), 0.0) for i in range(40)]
        procs_f = [(i, f"p{i % 20}", float(i), float(i + 1)) for i in range(40)]
        c = pw.comparar(foto(0, procs_i), foto(10, procs_f))
        self.assertEqual(len(c["top"]), 15)
        self.assertEqual(len(c["top_por_nome"]), 15)
        self.assertEqual(c["top_por_nome"][0]["nome"], "p19")   # 20 + 40 s

    def test_erro_ou_ausente_nao_avaliavel(self):
        self.assertEqual(pw.comparar(None, foto(1, []))["estado"], "nao_avaliavel")
        c = pw.comparar({"erro": "ImportError: psutil"}, foto(1, []))
        self.assertIn("psutil", c["motivo"])

    def test_fotografar_nao_derruba(self):
        def falha():
            raise PermissionError("negado")
        self.assertIn("PermissionError", pw.fotografar(falha)["erro"])


class TestRedisDuasLeituras(unittest.TestCase):
    def test_so_nas_marcas_da_janela(self):
        chamadas = []

        def fotografar():
            chamadas.append(1)
            return foto(len(chamadas) * 60, [(1, "vmmem", 1.0, 240.0 * len(chamadas))])

        class ColetorNulo:
            def __init__(self, *a):
                self.eventos = []

            def registrar(self, nome, *a, **k):
                self.eventos.append(nome)

        with tempfile.TemporaryDirectory() as tmp:
            r = pr.RodadaRedisWin(Path(tmp), "t", "W-WSL2", 1, fabrica_coletor=ColetorNulo,
                                  fotografar_processos=fotografar)
            (Path(tmp) / "eventos_host.csv").write_text("x\n", encoding="utf-8")
            for nome in ("baseline_rodada_inicio", "janela_carga_inicio", "cliente_x",
                         "janela_carga_fim", "recuperacao_inicio"):
                r.evento(nome)
            self.assertEqual(len(chamadas), 2)
            self.assertEqual(set(r.fotos_processos), {"inicio", "fim"})
            c = pw.comparar(r.fotos_processos["inicio"], r.fotos_processos["fim"])
            self.assertEqual(c["top"][0]["cpus_logicas"], 4.0)
            json.dumps(c)


if __name__ == "__main__":
    unittest.main()
