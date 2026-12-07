"""Resumo do piloto de capacidade Redis (sem Docker)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import redis_capacidade as cap


def gravar_sessao(raiz, nome, backend, rodadas, aquecimento=True, livre_aquecimento=None):
    pasta = Path(raiz) / nome
    pasta.mkdir()
    (pasta / "configuracao_sessao.json").write_text(json.dumps({"backend_declarado": backend}))
    for i, (n, valida, duracao, livre) in enumerate(rodadas, 1):
        rodada = pasta / f"rodada_b{i:02d}_p01_N{n}"
        rodada.mkdir()
        resumo = {"n": n, "valida": valida, "duracao_rodada_s": duracao,
                  "memoria_vm_pos_preparo": {"memtotal_kib": 1000, "memavailable_kib": livre},
                  "janela_vm": {"dispersao_inicio_ms": 10 * n, "dispersao_fim_ms": 5}}
        resumo["tempos_leitura_aquecimento"] = {"consulta_clientes_s": 0.1 * n,
                                                "leitura_vm_s": 0.05 * n, "margem_s": 3 - 0.1 * n}
        if aquecimento:
            # Leitura no meio do aquecimento (rodada 8); por padrão igual à do pós-preparo.
            resumo["memoria_vm_aquecimento"] = {
                "memtotal_kib": 1000,
                "memavailable_kib": livre if livre_aquecimento is None else livre_aquecimento(n)}
        if valida:
            resumo["metricas"] = {"throughput": {"get_s_redis_agregado": 1000.0 * n}}
        else:
            resumo["erro_validacao"] = "ValueError: Janelas de medição insuficientemente alinhadas"
        (rodada / "resultado_rodada.json").write_text(json.dumps(resumo))
    return pasta


class TestCapacidade(unittest.TestCase):
    def test_duracao_desconta_recuperacao_longa_do_piloto(self):
        from scripts.baseline import DURACAO_RECUPERACAO_S
        self.assertEqual(cap.RECUPERACAO_OFICIAL_S, DURACAO_RECUPERACAO_S)
        self.assertEqual(cap.duracao_com_recuperacao_oficial(
            {"duracao_rodada_s": 250.0, "recuperacao_s": 120}), 160.0)
        self.assertEqual(cap.duracao_com_recuperacao_oficial({"duracao_rodada_s": 150.0}), 150.0)
        self.assertEqual(cap.duracao_com_recuperacao_oficial(
            {"duracao_rodada_s": 150.0, "recuperacao_s": 30}), 150.0)

    def test_falha_de_infraestrutura_e_tentativa_mas_nao_reprova_o_n(self):
        # Piloto L-QEMU de 07/12: N=4 com 1 TimeoutExpired do docker exec (gravado como
        # falha_workload, antes da classificação) + continuação com 2 válidas.
        with tempfile.TemporaryDirectory() as raiz:
            antiga = gravar_sessao(raiz, "antiga", "L-QEMU", [(4, False, 43, 840), (4, True, 160, 840)])
            arquivo = antiga / "rodada_b01_p01_N4" / "resultado_rodada.json"
            resumo = json.loads(arquivo.read_text())
            del resumo["erro_validacao"], resumo["memoria_vm_aquecimento"]
            resumo.update(erro_execucao="TimeoutExpired: Command '['docker', ...]' timed out "
                          "after 5 seconds", categorias_falha=["falha_workload"])
            arquivo.write_text(json.dumps(resumo))
            nova = gravar_sessao(raiz, "nova", "L-QEMU", [(4, True, 162, 830), (4, True, 158, 830)])
            linha, = cap.resumir(cap.ler_rodadas([antiga]))
            self.assertFalse(linha["aprovado"])          # só 1 rodada avaliada: não basta
            linha, = cap.resumir(cap.ler_rodadas([antiga, nova]))
        self.assertEqual((linha["tentadas"], linha["validas"], linha["falhas_infraestrutura"]),
                         (4, 3, 1))
        self.assertTrue(linha["aprovado"])
        self.assertEqual(linha["duracao_media_s"], 160)  # sem a rodada abortada (43 s)
        self.assertTrue(linha["motivos"][0].startswith("[infraestrutura] TimeoutExpired"))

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
            self.assertAlmostEqual(por[("L-DVMM", 32)]["aquecimento_consulta_max_s"], 3.2)
            self.assertAlmostEqual(por[("L-DVMM", 32)]["aquecimento_leitura_vm_max_s"], 1.6)
            self.assertAlmostEqual(por[("L-DVMM", 32)]["aquecimento_margem_min_s"], -0.2)

            # Aquecimento mais cheio que o pós-preparo: é ele que reprova (N=8 com 15 %).
            outra = gravar_sessao(raiz, "c", "L-DVMM", [(8, True, 180, 600), (8, True, 180, 600)],
                                  livre_aquecimento=lambda n: 150)
            linha, = cap.resumir(cap.ler_rodadas([outra]))
            self.assertAlmostEqual(linha["memoria_vm_livre_min"], 0.15)
            self.assertAlmostEqual(linha["memoria_vm_aquecimento_min"], 0.15)
            self.assertFalse(linha["aprovado"])
            # Sem rodadas: não aprovado (sem min([])).
            self.assertFalse(cap.memoria_aprovada([], []))
            self.assertFalse(cap.memoria_aprovada([0.5], [{}, {}]))
            self.assertTrue(cap.memoria_aprovada([0.5, 0.2], [{}, {}]))
            # Emenda de 07/12: sem a leitura do aquecimento, ociosas − 3 p.p. (60 % → 57 %).
            sem = gravar_sessao(raiz, "d", "L-DVMM", [(8, True, 180, 600), (8, True, 180, 600)],
                                aquecimento=False)
            linha, = cap.resumir(cap.ler_rodadas([sem]))
            self.assertTrue(linha["aprovado"])
            self.assertAlmostEqual(linha["memoria_vm_livre_min"], 0.57)
            self.assertEqual(linha["aquecimento_validadas"], 0)
            # A folga decide: 22 % ociosa vira 19 % (< 20 %) sem a leitura do aquecimento.
            justa = gravar_sessao(raiz, "e", "L-DVMM", [(8, True, 180, 220), (8, True, 180, 220)],
                                  aquecimento=False)
            linha, = cap.resumir(cap.ler_rodadas([justa]))
            self.assertFalse(linha["aprovado"])
            a, b = cap.ajustar_duracao(tabela)
            self.assertAlmostEqual(a + b * 1, 150, delta=5)
            a, b = cap.ajustar_duracao(tabela, "L-DVMM")
            self.assertAlmostEqual(a + b * 1, 140, delta=5)
            estimativa = cap.estimar_campanha([1, 2, 4, 8], {
                "L-DVMM": lambda n: 130.0 + 5.0 * n, "L-QEMU": lambda n: 140.0 + 5.0 * n})
            self.assertAlmostEqual(estimativa["por_backend"]["L-DVMM"]["bloco_min"],
                                   (4 * 130 + 5 * 15) / 60)
            self.assertAlmostEqual(estimativa["campanha_h"],
                                   2 * (900 + 60 + 15 * (4 * 130 + 75)) / 3600
                                   + 2 * (900 + 60 + 15 * (4 * 140 + 75)) / 3600)
            self.assertEqual(estimativa["rodadas_validas_previstas"], 240)
            saida = Path(raiz) / "resumo.json"
            with patch("sys.stdout"):
                self.assertEqual(cap.principal([str(dvmm), str(qemu), "--conjuntos", "1,8",
                                                "1,32", "--json", str(saida)]), 0)
            resumo = json.loads(saida.read_text())
            self.assertEqual([e["dentro_da_capacidade"] for e in resumo["estimativas"]],
                             [True, False])

    def test_avaliar_nivel_do_piloto(self):
        def rodada(n, valida=True, livre=600, aquecimento=600, **extra):
            r = {"n": n, "valida": valida, "backend": "L-QEMU",
                 "memoria_vm_pos_preparo": {"memtotal_kib": 1000, "memavailable_kib": livre},
                 "memoria_vm_entre_fases": {"memtotal_kib": 1000, "memavailable_kib": livre}}
            if aquecimento is not None:
                r["memoria_vm_aquecimento"] = {"memtotal_kib": 1000, "memavailable_kib": aquecimento}
            r.update(extra)
            return r

        infra = rodada(4, False, erro_execucao="TimeoutExpired: docker exec", falha_docker=True,
                       categorias_falha=["falha_infraestrutura"])
        # Freio antigo por falha da leitura do aquecimento (antes da emenda): infraestrutura.
        atrasada = rodada(4, False, aquecimento=None, freio_memoria=True,
                          categorias_falha=["falha_workload", "freio_memoria"],
                          erro_execucao="FreioMemoria: freio de memória: leitura da VM falhou no meio "
                                        "do aquecimento (memtier do aquecimento ativos) (leitura "
                                        "terminou depois do fim previsto do aquecimento)")
        self.assertTrue(cap.falha_infraestrutura(atrasada))
        # 1 válida + 2 de infraestrutura: faltam rodadas (5), não é reprovação.
        codigo, mensagens, contagem = cap.avaliar_nivel([rodada(4), infra, atrasada], 4, 2)
        self.assertEqual(codigo, 5)
        self.assertEqual(contagem, {"tentadas": 3, "validas": 1, "infra": 2, "faltam": 1})
        self.assertIn("FALHA(S) DE INFRAESTRUTURA", mensagens[-1])
        # As válidas de execuções diferentes contam juntas (L-QEMU N=4 de 07/12).
        codigo, _, contagem = cap.avaliar_nivel([rodada(4), infra, atrasada, rodada(4)], 4, 2)
        self.assertEqual((codigo, contagem["faltam"]), (0, 0))
        # Sem rodadas: faltam todas.
        self.assertEqual(cap.avaliar_nivel([], 8, 2)[0], 5)
        # Freio do driver por % livre: capacidade.
        freio = rodada(8, False, freio_memoria=True, categorias_falha=["falha_workload", "freio_memoria"],
                       erro_execucao="FreioMemoria: freio de memória: VM com 10% livre (< 15%) entre as fases")
        codigo, mensagens, _ = cap.avaliar_nivel([rodada(8), freio], 8, 2)
        self.assertEqual(codigo, 1)
        self.assertIn("FREIO DE MEMÓRIA do driver", mensagens[-1])
        # Outra inválida (workload) também reprova.
        self.assertEqual(cap.avaliar_nivel([rodada(8), rodada(8, False)], 8, 2)[0], 1)
        # VM abaixo de 20 %: reprovado; sem a leitura do aquecimento, ociosas − 3 p.p.
        self.assertEqual(cap.avaliar_nivel([rodada(8, livre=190, aquecimento=190)] * 2, 8, 2)[0], 1)
        sem = rodada(8, livre=220, aquecimento=None)
        self.assertEqual(cap.avaliar_nivel([sem, sem], 8, 2)[0], 1)
        nao_validada = rodada(8, livre=220, aquecimento=220, leitura_aquecimento_ok=False)
        self.assertEqual(cap.avaliar_nivel([nao_validada] * 2, 8, 2)[0], 1)
        validada = rodada(8, livre=220, aquecimento=220, leitura_aquecimento_ok=True)
        self.assertEqual(cap.avaliar_nivel([validada] * 2, 8, 2)[0], 0)
        # Projeção do pico: 80 % em N=4 e 60 % em N=8 → 20 % em N=16 (< 25 %): código 4.
        rodadas = [rodada(4, livre=800, aquecimento=800)] * 2 + [rodada(8, aquecimento=600)] * 2
        codigo, mensagens, _ = cap.avaliar_nivel(rodadas, 8, 2, anterior=4, proximo=16)
        self.assertEqual(codigo, 4)
        self.assertIn("projetada para N=16: 20%", mensagens[-1])
        # Sessão anormal ou freio cego: 3.
        self.assertEqual(cap.avaliar_nivel([rodada(8)] * 2, 8, 2, sessao={"status": "freio_cego"})[0], 3)
        self.assertEqual(cap.avaliar_nivel([rodada(8)] * 2, 8, 2,
                                           sessao={"status": "docker_nao_responsivo"})[0], 3)

    def test_referencia_sysbench(self):
        # Redis N pares ≈ Sysbench 2N containers + logs/limpeza + 2 s.
        self.assertAlmostEqual(cap.rodada_referencia_sysbench("L-DVMM", 64), 160.3 + 6.1 + 2)
        self.assertAlmostEqual(cap.rodada_referencia_sysbench("L-QEMU", 1), 129.2 + 0.7 + 2)
        self.assertAlmostEqual(cap.rodada_referencia_sysbench("L-QEMU", 16, pessimista=True),
                               138.9 + 1.9 + 2 + 1.2 * 16)
        with self.assertRaises(ValueError):
            cap.rodada_referencia_sysbench("L-DVMM", 128)
        with tempfile.TemporaryDirectory() as raiz:
            saida = Path(raiz) / "r.json"
            with patch("sys.stdout"):
                cap.principal(["--referencia-sysbench", "--conjuntos", "1,4,16,64",
                               "--json", str(saida)])
            base, pessimista = json.loads(saida.read_text())["estimativas"]
            self.assertAlmostEqual(base["campanha_h"], 10.73, delta=0.01)
            self.assertAlmostEqual(pessimista["campanha_h"], 12.43, delta=0.01)


if __name__ == "__main__":
    unittest.main()
