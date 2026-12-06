"""Resumo do piloto de capacidade Redis (sem Docker)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import redis_capacidade as cap


def gravar_sessao(raiz, nome, backend, rodadas):
    pasta = Path(raiz) / nome
    pasta.mkdir()
    (pasta / "configuracao_sessao.json").write_text(json.dumps({"backend_declarado": backend}))
    for i, (n, valida, duracao, livre) in enumerate(rodadas, 1):
        rodada = pasta / f"rodada_b{i:02d}_p01_N{n}"
        rodada.mkdir()
        resumo = {"n": n, "valida": valida, "duracao_rodada_s": duracao,
                  "memoria_vm_pos_preparo": {"memtotal_kib": 1000, "memavailable_kib": livre},
                  "janela_vm": {"dispersao_inicio_ms": 10 * n, "dispersao_fim_ms": 5}}
        if valida:
            resumo["metricas"] = {"throughput": {"get_s_redis_agregado": 1000.0 * n}}
        else:
            resumo["erro_validacao"] = "ValueError: Janelas de medição insuficientemente alinhadas"
        (rodada / "resultado_rodada.json").write_text(json.dumps(resumo))
    return pasta


class TestCapacidade(unittest.TestCase):
    def test_tabela_n_maximo_e_estimativa(self):
        with tempfile.TemporaryDirectory() as raiz:
            dvmm = gravar_sessao(raiz, "a", "L-DVMM", [
                (1, True, 140, 800), (1, True, 140, 800), (8, True, 180, 600),
                (8, True, 180, 600), (32, True, 300, 150), (32, True, 300, 150)])
            qemu = gravar_sessao(raiz, "b", "L-QEMU", [
                (1, True, 150, 800), (1, True, 150, 800), (8, True, 190, 500),
                (8, True, 190, 500), (32, False, 320, 300), (32, True, 320, 300)])
            tabela = cap.resumir(cap.ler_rodadas([dvmm, qemu]))
            por = {(l["backend"], l["n"]): l for l in tabela}
            self.assertTrue(por[("L-DVMM", 8)]["aprovado"])
            self.assertFalse(por[("L-DVMM", 32)]["aprovado"])   # VM com 15% livre
            self.assertFalse(por[("L-QEMU", 32)]["aprovado"])   # 1/2 válida
            self.assertIn("alinhadas", por[("L-QEMU", 32)]["motivos"][0])
            self.assertEqual(cap.n_maximo(tabela), 8)
            a, b = cap.ajustar_duracao(tabela)
            self.assertAlmostEqual(a + b * 1, 150, delta=5)
            estimativa = cap.estimar_campanha([1, 2, 4, 8], 130.0, 5.0)
            self.assertAlmostEqual(estimativa["bloco_min"], (4 * 130 + 5 * 15) / 60)
            self.assertAlmostEqual(estimativa["campanha_h"],
                                   4 * (900 + 60 + 15 * (4 * 130 + 75)) / 3600)
            self.assertEqual(estimativa["rodadas_validas_previstas"], 240)
            saida = Path(raiz) / "resumo.json"
            with patch("sys.stdout"):
                self.assertEqual(cap.principal([str(dvmm), str(qemu), "--conjuntos", "1,8",
                                                "1,32", "--json", str(saida)]), 0)
            resumo = json.loads(saida.read_text())
            self.assertEqual([e["dentro_da_capacidade"] for e in resumo["estimativas"]],
                             [True, False])


if __name__ == "__main__":
    unittest.main()
