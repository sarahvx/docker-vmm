"""energia_win: powercfg, bateria e eventos Kernel-Power, só com saídas simuladas."""
import unittest
from datetime import datetime, timedelta, timezone

from scripts.windows import energia_win as en

# Formato de `powercfg /query` (texto traduzido; só as linhas 0x… são usadas).
QUERY_PT = """GUID do Esquema de Energia: 381b4222-f694-41f0-9685-ff5bb260df2e  (Equilibrado)
  GUID do Subgrupo: 7516b95f-f776-4464-8c53-06167f40cc99  (Vídeo)
    GUID da Configuração de Energia: 3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e  (Desligar vídeo após)
      Configuração Mínima Possível: 0x00000000
      Configuração Máxima Possível: 0xffffffff
      Incremento de Configurações Possíveis: 0x00000001
      Unidades de Configurações Possíveis: Segundos
    Índice de Configuração de Energia CA Atual: 0x{ac:08x}
    Índice de Configuração de Energia CC Atual: 0x{dc:08x}
"""


def executor_powercfg(tela=0, suspensao=0, falha=None):
    def executar(comando, limite):
        if comando[1] == "/getactivescheme":
            return 0, "GUID do Esquema de Energia: 381b...  (Equilibrado)\n", ""
        chave = comando[-1]
        if chave == falha:
            return 1, "", "erro"
        valor = tela if chave == "VIDEOIDLE" else suspensao
        return 0, QUERY_PT.format(ac=valor, dc=300), ""
    return executar


NA_TOMADA = lambda: {"tem_bateria": True, "percentual": 90, "na_tomada": True}


class TestPowercfg(unittest.TestCase):
    def test_indices(self):
        self.assertEqual(en.ler_indices_ac_dc(QUERY_PT.format(ac=0, dc=600)), {"ac": 0, "dc": 600})
        self.assertIsNone(en.ler_indices_ac_dc("sem valores"))

    def test_tudo_em_nunca_na_tomada(self):
        r = en.conferir_energia(executor_powercfg(), NA_TOMADA)
        self.assertTrue(r["ok"], r["motivos"])
        self.assertEqual(r["tela"], {"ac": 0, "dc": 300})

    def test_recusas(self):
        r = en.conferir_energia(executor_powercfg(tela=600, suspensao=1800), NA_TOMADA)
        self.assertEqual(len(r["motivos"]), 2)
        r = en.conferir_energia(executor_powercfg(),
                                lambda: {"tem_bateria": True, "percentual": 80, "na_tomada": False})
        self.assertIn("bateria", r["motivos"][0])
        r = en.conferir_energia(executor_powercfg(),
                                lambda: {"tem_bateria": True, "percentual": 80, "na_tomada": None})
        self.assertFalse(r["ok"])
        r = en.conferir_energia(executor_powercfg(falha="STANDBYIDLE"), NA_TOMADA)
        self.assertIn("não foi possível ler 'suspender'", r["motivos"][0])

        def sem_psutil():
            raise ImportError("psutil")
        self.assertFalse(en.conferir_energia(executor_powercfg(), sem_psutil)["ok"])

    def test_sem_bateria_aceita(self):
        self.assertTrue(en.conferir_energia(executor_powercfg(), lambda: {"tem_bateria": False})["ok"])

    def test_nao_altera_nada(self):
        comandos = []

        def executar(comando, limite):
            comandos.append(comando)
            return executor_powercfg()(comando, limite)

        en.conferir_energia(executar, NA_TOMADA)
        self.assertTrue(all(c[1] in ("/getactivescheme", "/query") for c in comandos))


def evento(evento_id, quando, registro):
    return (f"<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
            f"<Provider Name='Microsoft-Windows-Kernel-Power' Guid='{{x}}'/>"
            f"<EventID>{evento_id}</EventID><TimeCreated SystemTime='{quando}'/>"
            f"<EventRecordID>{registro}</EventRecordID></System>"
            f"<EventData><Data Name='Reason'>12</Data></EventData></Event>")


def utc(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=timezone.utc)


class TestEspera(unittest.TestCase):
    # Caso real de 30/12/2026 (hora local −03:00): 506 às 11:43:23, 507 às 12:05:24.
    XML_30_12 = (evento(506, "2026-12-30T14:43:23.1234567Z", 10)
                 + evento(507, "2026-12-30T15:05:24.7654321Z", 11))

    def avaliar(self, xml, inicio, fim, codigo=0):
        return en.avaliar_espera_rodada(utc(inicio), utc(fim),
                                        executor=lambda c, l: (codigo, xml, "erro x"),
                                        agora=utc(fim) + timedelta(seconds=5))

    def test_parse(self):
        eventos = en.parsear_eventos_xml(self.XML_30_12)
        self.assertEqual([e["id"] for e in eventos], [506, 507])
        self.assertEqual(eventos[0]["quando_utc"], "2026-12-30T14:43:23.123456+00:00")
        self.assertEqual(eventos[0]["dados"], {"Reason": "12"})
        self.assertEqual(en.parsear_eventos_xml(""), [])

    def test_espera_dentro_da_rodada(self):
        r = self.avaliar(self.XML_30_12, "2026-12-30T14:40:00", "2026-12-30T14:45:00")
        self.assertFalse(r["valida"])
        self.assertEqual(r["estado"], "espera_durante_rodada")
        self.assertEqual(len(r["eventos"]), 2)

    def test_espera_iniciada_antes_e_terminada_durante(self):
        r = self.avaliar(self.XML_30_12, "2026-12-30T15:00:00", "2026-12-30T15:10:00")
        self.assertFalse(r["valida"])

    def test_rodada_inteira_dentro_da_espera(self):
        r = self.avaliar(self.XML_30_12, "2026-12-30T14:50:00", "2026-12-30T14:52:00")
        self.assertFalse(r["valida"])

    def test_saida_sem_entrada_na_consulta(self):
        xml = evento(507, "2026-12-30T15:05:24Z", 11)
        r = self.avaliar(xml, "2026-12-30T15:00:00", "2026-12-30T15:10:00")
        self.assertFalse(r["valida"])
        self.assertTrue(r["intervalos_na_rodada"][0]["inicio_antes_da_consulta"])

    def test_entrada_sem_saida(self):
        xml = evento(42, "2026-12-30T14:00:00Z", 1)
        r = self.avaliar(xml, "2026-12-30T15:00:00", "2026-12-30T15:10:00")
        self.assertFalse(r["valida"])

    def test_espera_fora_da_rodada(self):
        r = self.avaliar(self.XML_30_12, "2026-12-30T15:10:00", "2026-12-30T15:20:00")
        self.assertTrue(r["valida"])
        self.assertEqual(r["estado"], "sem_espera")
        self.assertEqual(len(r["eventos"]), 2)  # registrados mesmo sem invalidar

    def test_suspensao_classica(self):
        xml = evento(42, "2026-12-30T15:01:00Z", 1) + evento(107, "2026-12-30T15:02:00Z", 2)
        self.assertFalse(self.avaliar(xml, "2026-12-30T15:00:00", "2026-12-30T15:10:00")["valida"])

    def test_erro_de_consulta(self):
        r = self.avaliar("", "2026-12-30T15:00:00", "2026-12-30T15:10:00", codigo=5)
        self.assertEqual(r["estado"], "erro_consulta")
        self.assertFalse(r["valida"])
        r = self.avaliar("<Event>quebrado", "2026-12-30T15:00:00", "2026-12-30T15:10:00")
        self.assertEqual(r["estado"], "erro_consulta")

    def test_consulta_inclui_retrospecto_e_ids(self):
        comando = en.consulta_wevtutil(utc("2026-12-29T15:00:00"), utc("2026-12-30T15:10:00"))
        self.assertEqual(comando[:3], ["wevtutil", "qe", "System"])
        self.assertIn("EventID=506", comando[3])
        self.assertIn("@SystemTime>='2026-12-29T15:00:00.000Z'", comando[3])
        self.assertIn("/f:xml", comando)


if __name__ == "__main__":
    unittest.main()
