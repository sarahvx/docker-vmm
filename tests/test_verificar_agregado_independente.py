import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts import verificar_agregado_independente as verificador


class VerificarAgregadoIndependenteTests(unittest.TestCase):
    def criar_rodada(self, pasta, n=2):
        pasta.mkdir(parents=True)
        valores = {
            segundo: [1000.0 + indice * 100 + segundo / 10 for indice in range(1, n + 1)]
            for segundo in range(11, 71)
        }
        for indice in range(1, n + 1):
            linhas = ["T_START 1.0", "Threads started!"]
            linhas.extend(
                f"[ {segundo}s ] thds: 1 eps: {valores[segundo][indice - 1]:.2f}"
                for segundo in range(11, 71)
            )
            (pasta / f"container_{indice:03d}.log").write_text(
                "\n".join(linhas) + "\n", encoding="utf-8"
            )

        soma = {segundo: sum(valores[segundo]) for segundo in range(11, 71)}
        media = round(sum(soma.values()) / 60, 3)
        (pasta / "resultado_rodada.json").write_text(
            json.dumps({"containers": n, "status": "ok_tecnico", "valida": True}),
            encoding="utf-8",
        )
        (pasta / "sincronizacao.json").write_text(
            json.dumps({
                "status": "ok_tecnico",
                "janela": [11, 70],
                "eps_agregado_medio_diagnostico": media,
            }),
            encoding="utf-8",
        )
        with (pasta / "throughput_janela.csv").open("w", newline="", encoding="utf-8") as arquivo:
            escritor = csv.writer(arquivo)
            escritor.writerow(["segundo", "eps_agregado", "containers_validos"])
            escritor.writerows(
                (segundo, f"{soma[segundo]:.2f}", n)
                for segundo in range(11, 71)
            )
        return media

    def test_recalcula_soma_por_indice_e_mede_60_indices_em_cada_worker(self):
        with tempfile.TemporaryDirectory() as temporario:
            pasta = Path(temporario) / "bloco01_pos01_N2"
            media = self.criar_rodada(pasta)

            resultado = verificador.verificar_rodada(pasta)

        self.assertEqual(resultado["n_workers"], 2)
        self.assertEqual(resultado["indices_por_worker"], 60)
        self.assertEqual(resultado["eps_independente"], media)
        self.assertEqual(resultado["eps_orquestrador"], media)
        self.assertEqual(resultado["diferenca"], 0)

    def test_rejeita_indice_duplicado_ou_ausente_no_log_bruto(self):
        with tempfile.TemporaryDirectory() as temporario:
            pasta = Path(temporario) / "bloco01_pos01_N1"
            self.criar_rodada(pasta, n=1)
            log = pasta / "container_001.log"
            texto = log.read_text(encoding="utf-8")
            log.write_text(texto.replace("[ 70s ]", "[ 69s ]", 1), encoding="utf-8")

            with self.assertRaisesRegex(verificador.FalhaVerificacao, "duplicado"):
                verificador.verificar_rodada(pasta)

    def test_rejeita_divergencia_no_agregado_por_segundo(self):
        with tempfile.TemporaryDirectory() as temporario:
            pasta = Path(temporario) / "bloco01_pos01_N1"
            self.criar_rodada(pasta, n=1)
            caminho = pasta / "throughput_janela.csv"
            linhas = caminho.read_text(encoding="utf-8").splitlines()
            campos = linhas[1].split(",")
            campos[1] = "999999"
            linhas[1] = ",".join(campos)
            caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")

            with self.assertRaisesRegex(verificador.FalhaVerificacao, "divergente"):
                verificador.verificar_rodada(pasta)

    def test_rejeita_worker_ausente(self):
        with tempfile.TemporaryDirectory() as temporario:
            pasta = Path(temporario) / "bloco01_pos01_N2"
            self.criar_rodada(pasta, n=2)
            (pasta / "container_002.log").unlink()

            with self.assertRaisesRegex(verificador.FalhaVerificacao, "esperados 2 logs"):
                verificador.verificar_rodada(pasta)


if __name__ == "__main__":
    unittest.main()
