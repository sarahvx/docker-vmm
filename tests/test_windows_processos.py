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


class TestCpuExterna(unittest.TestCase):
    def fotos(self):
        # pid 0 = System Idle Process: 12 CPUs ociosas viram ~12 CPUs de "consumo".
        inicio = foto(0, [(0, "System Idle Process", 0.0, 1000.0), (4, "System", 1.0, 10.0),
                          (100, "python.exe", 2.0, 5.0), (101, "python.exe", 3.0, 1.0),
                          (200, "vmmemWSL", 4.0, 100.0), (201, "com.docker.backend.exe", 5.0, 10.0),
                          (202, "com.docker.sailor.exe", 6.0, 10.0),
                          (300, "msedgewebview2.exe", 7.0, 50.0)])
        fim = foto(60, [(0, "System Idle Process", 0.0, 1600.0), (4, "System", 1.0, 13.0),
                        (100, "python.exe", 2.0, 8.0), (101, "python.exe", 3.0, 2.2),
                        (200, "vmmemWSL", 4.0, 340.0), (201, "com.docker.backend.exe", 5.0, 16.0),
                        (202, "com.docker.sailor.exe", 6.0, 22.0),
                        (300, "msedgewebview2.exe", 7.0, 164.0)])
        fim["processos"].append({"pid": 400, "ppid": 100, "nome": "docker.exe", "criado": 70.0,
                                 "cpu_s": 0.6})
        return inicio, fim

    def test_pid_0_fora_do_total_e_do_ranking(self):
        c = pw.comparar(*self.fotos(), pids_kit={100}, pids_coletor={101})
        self.assertNotIn(0, [x["pid"] for x in c["top"]])
        self.assertTrue(c["pid_0_excluido"])
        # 3 + 3 + 1,2 + 240 + 6 + 12 + 114 + 0,6 = 379,8 s em 60 s
        self.assertAlmostEqual(c["cpus_logicas_total"], 379.8 / 60, places=3)

    def test_categorias_e_cpu_externa(self):
        c = pw.comparar(*self.fotos(), pids_kit={100}, pids_coletor={101})
        cat = c["cpu_por_categoria"]
        self.assertAlmostEqual(cat["backend"]["cpu_s"], 240 + 6 + 12)
        self.assertAlmostEqual(cat["kit"]["cpu_s"], 3.0 + 0.6)       # docker.exe filho do kit
        self.assertAlmostEqual(cat["coletor"]["cpu_s"], 1.2)
        self.assertAlmostEqual(cat["externo"]["cpu_s"], 114 + 3)     # msedgewebview2 + System
        self.assertAlmostEqual(c["cpu_externa_cpus_logicas"], 1.95)
        self.assertEqual(c["top_externos"][0]["nome"], "msedgewebview2.exe")
        curto = pw.resumo_curto(c)
        self.assertEqual(curto["cpu_externa_cpus_logicas"], 1.95)
        self.assertEqual(curto["top_externos"][0], {"nome": "msedgewebview2.exe",
                                                    "cpus_logicas": 1.9})

    def test_classificacao_por_nome(self):
        for nome, cat in (("com.docker.build.exe", "backend"), ("vmmemWSL", "backend"),
                          ("COM.DOCKER.SAILOR.EXE", "backend"), ("Docker Desktop.exe", "backend"),
                          ("vmmem", "externo"), ("TiWorker.exe", "externo")):
            self.assertEqual(pw.classificar({"pid": 9, "nome": nome}), cat, nome)


class TestInterferenciaExterna(unittest.TestCase):
    def test_limite_l(self):
        self.assertEqual(pw.LIMITE_CPU_EXTERNA, 0.5)
        self.assertTrue(pw.avaliar_cpu_externa({"cpu_externa_cpus_logicas": 0.5})["valida"])
        a = pw.avaliar_cpu_externa({"cpu_externa_cpus_logicas": 0.51,
                                    "top_externos": [{"nome": "x.exe", "cpus_logicas": 0.4}]})
        self.assertFalse(a["valida"])
        self.assertIn("x.exe 0.400", a["motivo"])

    def test_sem_leitura_nao_validada(self):
        for entrada in (None, {"estado": "nao_avaliavel"}):
            a = pw.avaliar_cpu_externa(entrada)
            self.assertEqual(a["estado"], "nao_verificada")
            self.assertFalse(a["valida"])


class TestNotebookLimpo(unittest.TestCase):
    def leituras(self, cpu_edge):
        fotos = iter([
            foto(0, [(0, "System Idle Process", 0.0, 0.0), (7, "msedgewebview2.exe", 1.0, 10.0),
                     (8, "vmmemWSL", 1.0, 0.0)]),
            foto(60, [(0, "System Idle Process", 0.0, 700.0),
                      (7, "msedgewebview2.exe", 1.0, 10.0 + cpu_edge), (8, "vmmemWSL", 1.0, 30.0)])])
        return lambda: next(fotos)

    def test_limpo(self):
        dormiu = []
        r = pw.checar_notebook_limpo(self.leituras(6.0), dormir=dormiu.append)
        self.assertEqual(dormiu, [60])
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["cpu_externa_cpus_logicas"], 0.1)
        self.assertEqual(r["top"][0]["nome"], "vmmemWSL")        # backend não conta
        self.assertNotIn(0, [x["pid"] for x in r["top"]])
        self.assertLessEqual(len(r["top"]), 10)

    def test_recusa_acima_de_meia_cpu(self):
        r = pw.checar_notebook_limpo(self.leituras(45.0), dormir=lambda s: None)
        self.assertFalse(r["ok"])
        self.assertIn("msedgewebview2.exe 0.750", r["motivos"][0])

    def test_leitura_com_erro_recusa(self):
        def falha():
            raise OSError("negado")
        r = pw.checar_notebook_limpo(falha, dormir=lambda s: None)
        self.assertFalse(r["ok"])
        self.assertIn("sem leitura", r["motivos"][0])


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
