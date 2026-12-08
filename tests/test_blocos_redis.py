"""Blocos RP, RD e RE da campanha Redis com stubs (sem Docker, sem sudo, sem rede).

Copia os arquivos rastreados do repositório para um HOME temporário, troca o
launcher Redis e o preflight por versões falsas (commitadas só na cópia) e põe
stubs de docker, pgrep, energia e sleep no PATH.
"""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BLOCOS = RAIZ / "protocolo" / "blocos_redis"
STUBS = Path(__file__).resolve().parent / "stubs_blocos_redis"
SIMPLES = {
    "pgrep": '#!/bin/sh\nif [ -n "$QEMU" ] && [ "$*" = "-a qemu" ]; then '
             'echo "4242 /usr/bin/qemu-system-x86_64 -smp 4 docker-desktop"; exit 0; fi\nexit 1\n',
    "powerprofilesctl": "#!/bin/sh\necho balanced\n",
    "gsettings": ('#!/bin/sh\ncase "$*" in *idle-delay*) echo "uint32 0";; '
                  '*lock-enabled*|*idle-dim*) echo false;; *) echo "\'nothing\'";; esac\n'),
    "dpkg": "#!/bin/sh\nexit 0\n",
    "systemctl": "#!/bin/sh\necho inactive\n",
    "lsmod": "#!/bin/sh\nexit 0\n",
    "sleep": "#!/bin/sh\nexit 0\n",
    "uptime": ('#!/bin/sh\nif [ -n "$FAKE_BOOT_ANTIGO" ]; then echo "2000-01-01 00:00:00"; '
               'else date -d "+5 seconds" "+%Y-%m-%d %H:%M:%S"; fi\n'),
    "sudo": "#!/bin/sh\necho 'sudo não deveria ser chamado' >&2\nexit 99\n",
    "cat": '#!/bin/sh\ncase "$*" in *power_supply*) echo 1; exit 0;; esac\nexec /bin/cat "$@"\n',
}


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


class TestBlocosRedis(unittest.TestCase):
    def test_sintaxe_e_sha256sums_dos_blocos(self):
        nomes = sorted(p.name for p in BLOCOS.glob("bloco_*.sh"))
        self.assertEqual(nomes, ["bloco_RD.sh", "bloco_RE.sh", "bloco_RP.sh"])
        linhas = (BLOCOS / "SHA256SUMS").read_text().splitlines()
        esperado = {linha.split()[1]: linha.split()[0] for linha in linhas}
        self.assertEqual(sorted(esperado), nomes)
        for nome in nomes:
            with self.subTest(bloco=nome):
                subprocess.run(["bash", "-n", str(BLOCOS / nome)], check=True)
                self.assertEqual(hashlib.sha256((BLOCOS / nome).read_bytes()).hexdigest(),
                                 esperado[nome])

    def test_funcoes_comuns_iguais_as_do_bloco_b_do_sysbench(self):
        roteiro = subprocess.run(
            ["git", "show", "campanha-sysbench-concluida:"
             "protocolo/roteiro_manual_campanha.md"],
            cwd=RAIZ, check=True, capture_output=True, text=True,
        ).stdout
        bloco_b = roteiro[roteiro.index("## 6. BLOCO B"):roteiro.index("## 7. BLOCO C")]
        for funcao in ("pare() {", "checklist() {", "espera_assentamento() {", "preflight() {",
                       "esperar_fim() {", "conferir_backend_processos() {",
                       "conferir_mitigacao_tela() {", "etapa() {"):
            inicio = bloco_b.index("\n" + funcao)
            corpo = bloco_b[inicio:bloco_b.index("\n}\n", inicio) + 3]
            for nome in ("bloco_RP.sh", "bloco_RD.sh", "bloco_RE.sh"):
                with self.subTest(funcao=funcao, bloco=nome):
                    self.assertIn(corpo, (BLOCOS / nome).read_text())

    def preparar(self, raiz):
        home = raiz / "home"
        repo = home / "docker-vmm-redis"          # caminho padrão dos blocos (REPO_REDIS)
        arquivos = subprocess.run(["git", "ls-files"], cwd=RAIZ, check=True, capture_output=True,
                                  text=True).stdout.splitlines()
        for arquivo in arquivos:
            if arquivo in ("protocolo/niveis_redis.json", "protocolo/niveis_redis.json.sha256"):
                continue
            destino = repo / arquivo
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(RAIZ / arquivo, destino)
        (repo / "scripts" / "lancar_redis.sh").write_text(
            f'#!/bin/sh\nexec python3 "{STUBS / "fake_lancar.py"}" "$@"\n')
        (repo / "scripts" / "preflight_ambiente.py").write_text('print("Resultado: PASS")\n')
        for comando in (
            ["python3", "-B", "scripts/sortear_sessoes.py", "--semente", "777",
             "--saida", "protocolo/sorteio_sessoes_redis.json"],
            ["python3", "-B", "-m", "scripts.redis_registrar_niveis", "--niveis", "1", "4",
             "--origem", "teste"],
        ):
            subprocess.run(comando, cwd=repo, check=True, capture_output=True)
        _git("init", "-q", "-b", "redis", cwd=repo)
        _git("add", "-A", cwd=repo)
        _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "teste", cwd=repo)
        (repo / "config").mkdir(exist_ok=True)
        (repo / "config" / "limiares_L-DVMM.json").write_text("{}")
        blocos = home / "campanha_blocos_redis"
        blocos.mkdir()
        (home / "campanha_logs").mkdir()
        (home / "campanha_logs" / "mitigacao_tela.txt").write_text("aplicada\n")
        for arquivo in BLOCOS.iterdir():
            shutil.copy2(arquivo, blocos / arquivo.name)
        binarios = raiz / "bin"
        binarios.mkdir()
        shutil.copy2(STUBS / "docker", binarios / "docker")
        for nome, conteudo in SIMPLES.items():
            (binarios / nome).write_text(conteudo)
        for arquivo in binarios.iterdir():
            arquivo.chmod(0o755)
        ambiente = {k: v for k, v in os.environ.items()
                    if k not in ("QEMU", "FAKE_N_INVALIDO", "FAKE_KIB_POR_PAR", "FAKE_FREIO_N",
                                 "FAKE_SEM_PICO_N", "FAKE_BOOT_ANTIGO", "FAKE_INFRA_N",
                                 "FAKE_INFRA_VEZES")}
        ambiente.update(HOME=str(home), PATH=f"{binarios}:{os.environ['PATH']}",
                        REPO_FAKE=str(repo), DVMM_STUB_ESTADO=str(raiz / "docker_estado.json"),
                        FAKE_DURA="0")
        return home, repo, ambiente

    def rodar(self, home, ambiente, bloco, *args, entrada="s\ns\ns\n", **extra):
        processo = subprocess.run(
            ["bash", str(home / "campanha_blocos_redis" / bloco), *args], input=entrada,
            env={**ambiente, **extra}, capture_output=True, text=True, timeout=120)
        return processo.stdout + processo.stderr

    def test_piloto_sessao_e_fim_com_stubs(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            home, repo, ambiente = self.preparar(raiz)
            logs = home / "campanha_logs"

            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM", FAKE_N_INVALIDO="8")
            self.assertIn("BLOCO RP CONCLUÍDO", saida, saida[-2000:])
            self.assertIn("N=8 reprovado no piloto", saida)
            self.assertIn("N máximo aprovado em todos os backends: 4", saida)
            # No L-DVMM (N=8 reprovado) os extras vão para N=2 e N=4; sem exploratório.
            self.assertIn("[piloto_redis_L-DVMM_N4_extras]", saida)
            self.assertIn("N=64 exploratório NÃO rodado", saida)
            manifesto = home / "campanha_redis_imagens" / "manifesto_imagens_redis.json"
            self.assertTrue(manifesto.exists())

            # Segundo backend sem as imagens: o bloco carrega o tar conferido.
            (raiz / "docker_estado.json").write_text("{}")
            (repo / "config" / "limiares_L-QEMU.json").write_text("{}")
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", QEMU="1")
            self.assertIn("carregando o tar conferido", saida, saida[-2000:])
            self.assertIn("BLOCO RP CONCLUÍDO", saida)
            self.assertIn("L-QEMU | 32 | 64 | 5/5", saida)       # 2 + 3 extras
            # Duração da tabela com a recuperação oficial: 135 + 5·16 = 215 s, mesmo com 120 s.
            self.assertIn("L-QEMU | 16 | 32 | 5/5 | 215 |", saida)
            self.assertIn("recuperação de 120 s [piloto_redis_L-QEMU_N16]", saida)
            self.assertIn("recuperação de 30 s [piloto_redis_L-QEMU_N8]", saida)
            self.assertIn("L-QEMU | 8 | 16 | 2/2", saida)
            self.assertIn("EXPLORATÓRIO (fora do desenho oficial): válida", saida)
            self.assertRegex(saida, r"L-QEMU \| 64 \| 128 \| 1/1 .*\| EXPLORATÓRIO \|")

            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM")
            self.assertIn("já foi lançado antes", saida)
            # Curva de retorno da RAM: 120 s só nas rodadas de 16 e 32 pares do piloto.
            recuperacoes = {}
            for arquivo in (repo / "dados" / "piloto" / "redis").glob("*/rodada_*/resultado_rodada.json"):
                rodada = json.loads(arquivo.read_text())
                recuperacoes.setdefault(rodada["n"], set()).add(rodada["recuperacao_s"])
            self.assertEqual(recuperacoes[16], {120})
            self.assertEqual(recuperacoes[32], {120})
            self.assertEqual({r for n, rs in recuperacoes.items() if n not in (16, 32) for r in rs},
                             {30})

            # Na sessão o processo precisa estar vivo na conferência dos 2 min.
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1", FAKE_DURA="1")
            self.assertIn("BLOCO RD CONCLUÍDO", saida, saida[-2000:])
            self.assertIn("semente 778", saida)
            ultimo = (logs / "ultimo_lancamento_redis.txt").read_text()
            self.assertIn("SESSAO_ID=redis-sessao-1", ultimo)
            time.sleep(1.2)

            saida = self.rodar(home, ambiente, "bloco_RE.sh", "1")
            self.assertIn("BLOCO RE CONCLUÍDO", saida, saida[-2000:])
            self.assertIn("N=4: 15 válidas de 15 tentadas", saida)
            self.assertIn("trocar o Docker Desktop para QEMU", saida)
            self.assertFalse(list(logs.glob("PARE_bloco_RE_*")))

            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1")
            self.assertIn("já foi lançada antes", saida)
            sessao = next((repo / "dados" / "oficial" / "redis").iterdir())
            self.assertEqual(json.loads((sessao / "configuracao_sessao.json").read_text())
                             ["sessao"]["sessao_id"], "redis-sessao-1")

    def test_gate_reprovado_permite_uma_nova_tentativa_e_para_na_segunda(self):
        # DR6 (06/12/2026): 1 reprovação do gate do baseline de sessão → uma nova tentativa;
        # 2 reprovações seguidas → PARE (nova decisão com emenda).
        with tempfile.TemporaryDirectory() as temporario:
            home, _, ambiente = self.preparar(Path(temporario))
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM", FAKE_N_INVALIDO="2")
            self.assertIn("BLOCO RP CONCLUÍDO", saida, saida[-2000:])
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1", FAKE_GATE="1")
            self.assertIn("REPROVOU (1ª vez)", saida, saida[-2000:])
            # Sem reboot depois da tentativa bloqueada: PARE antes de lançar.
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1", FAKE_GATE="1",
                               FAKE_BOOT_ANTIGO="1")
            self.assertIn("sem reboot depois da tentativa bloqueada", saida, saida[-2000:])
            self.assertNotIn("Lançar redis-sessao-1", saida)
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1", FAKE_GATE="1")
            self.assertIn("2ª tentativa depois de 1 reprovação do gate", saida, saida[-2000:])
            # Checklist completo na nova tentativa: reboot conferido, 300 s e preflight.
            self.assertIn("reboot conferido depois da tentativa bloqueada", saida)
            self.assertIn("Espera de assentamento de 300 s", saida)
            self.assertIn("Resultado: PASS", saida)
            self.assertIn("REPROVOU de novo: PARE", saida)
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1")
            self.assertIn("reprovou 2 vezes seguidas", saida, saida[-2000:])
            self.assertNotIn("BLOCO RD CONCLUÍDO", saida)

        with tempfile.TemporaryDirectory() as temporario:
            home, _, ambiente = self.preparar(Path(temporario))
            self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM", FAKE_N_INVALIDO="2")
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1", FAKE_GATE="1")
            self.assertIn("REPROVOU (1ª vez)", saida, saida[-2000:])
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1", FAKE_DURA="1")
            self.assertIn("BLOCO RD CONCLUÍDO", saida, saida[-2000:])
            time.sleep(1.2)
            # A tentativa bloqueada pelo gate não atrapalha o fim da sessão.
            saida = self.rodar(home, ambiente, "bloco_RE.sh", "1")
            self.assertIn("BLOCO RE CONCLUÍDO", saida, saida[-2000:])
            saida = self.rodar(home, ambiente, "bloco_RD.sh", "1")
            self.assertIn("já foi lançada antes", saida)

    def test_reboot_sem_lancamento_bloqueado_da_pare_claro(self):
        # LANCAMENTO_BLOQUEADO vazio ou inexistente: PARE com mensagem clara, sem erro de bash.
        with tempfile.TemporaryDirectory() as temporario:
            home = Path(temporario)
            (home / "campanha_logs").mkdir()
            bloco = (BLOCOS / "bloco_RD.sh").read_text()
            self.assertTrue(bloco.rstrip().endswith('principal "$@"'))
            funcoes = home / "funcoes.sh"
            funcoes.write_text(bloco.rstrip()[:-len('principal "$@"')])
            for argumento in ("", str(home / "nao_existe_lancamento.txt")):
                with self.subTest(argumento=argumento):
                    processo = subprocess.run(
                        ["bash", "-c", f'source "{funcoes}"; '
                         'conferir_reboot_depois_da_tentativa_bloqueada "$1"; echo "codigo=$?"',
                         "_", argumento],
                        env={**os.environ, "HOME": str(home)}, capture_output=True, text=True,
                        timeout=30)
                    self.assertIn("não achei o arquivo de lançamento da tentativa bloqueada",
                                  processo.stdout, processo.stdout + processo.stderr)
                    self.assertIn("codigo=1", processo.stdout)
                    self.assertNotIn("syntax error", processo.stderr)
                    self.assertNotIn("unbound variable", processo.stderr)

    def test_falha_de_infraestrutura_e_reposta_sem_parar_a_escalada(self):
        with tempfile.TemporaryDirectory() as temporario:
            home, _, ambiente = self.preparar(Path(temporario))
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", QEMU="1", FAKE_INFRA_N="4")
            self.assertIn("BLOCO RP CONCLUÍDO", saida, saida[-2000:])
            self.assertIn("1 FALHA(S) DE INFRAESTRUTURA (Docker), não capacidade: excluída(s)", saida)
            self.assertIn("[piloto_redis_L-QEMU_N4_reposicao]", saida)
            self.assertIn("Piloto N=4 (8 containers), 1 rodada(s)", saida)
            self.assertIn("N=4 aprovado (2 válidas; 1 falha(s) de infraestrutura excluída(s)", saida)
            self.assertNotIn("capacidade atingida", saida)
            self.assertNotIn("reprovado", saida)
            self.assertRegex(saida, r"L-QEMU \| 4 \| 8 \| 2/3 \(1 infra\) \|.*\| SIM \|")
            self.assertIn("[piloto_redis_L-QEMU_N32_extras]", saida)

    def test_falha_de_infraestrutura_persistente_e_continuacoes(self):
        with tempfile.TemporaryDirectory() as temporario:
            home, repo, ambiente = self.preparar(Path(temporario))
            logs = home / "campanha_logs"
            # 7 falhas no N=4: o piloto usa 2 + 2 reposições; a 1ª continuação, 2 + 2 (1 válida);
            # a 2ª continuação só precisa de 1 rodada.
            infra = dict(QEMU="1", FAKE_INFRA_N="4", FAKE_INFRA_VEZES="7")
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", **infra)
            self.assertIn("BLOCO RP CONCLUÍDO", saida, saida[-2000:])
            self.assertIn("N=4 NÃO avaliado: FALHA DE INFRAESTRUTURA (Docker) também nas reposições", saida)
            self.assertIn("[falha de infraestrutura, excluída] TimeoutExpired", saida)
            self.assertNotIn("capacidade atingida", saida)
            self.assertNotIn("N=4 reprovado", saida)
            self.assertIn("bloco_RP.sh L-QEMU continuacao 4", saida)
            self.assertIn("[piloto_redis_L-QEMU_N2_extras]", saida)
            anteriores = {p: p.read_bytes() for p in logs.iterdir() if p.is_file()}

            # Continuação recusada fora do N em que a execução anterior parou.
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", "continuacao", "8", **infra)
            self.assertIn("nenhuma execução anterior de L-QEMU lançou N=8", saida, saida[-2000:])
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", "continuacao", "3", **infra)
            self.assertIn("informe o N em que o piloto parou", saida, saida[-2000:])

            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", "continuacao", "4", **infra)
            self.assertIn("CONTINUAÇÃO 1 do piloto de L-QEMU a partir de N=4", saida, saida[-2000:])
            self.assertIn("checklist OK", saida)
            self.assertIn("Espera de assentamento de 300 s", saida)
            self.assertIn("Resultado: PASS", saida)
            self.assertIn("das execuções anteriores: N aprovados 1 2", saida)
            self.assertNotIn("Piloto N=1 ", saida)
            self.assertIn("[piloto_redis_L-QEMU_continuacao_N4]", saida)
            self.assertIn("[piloto_redis_L-QEMU_continuacao_N4_reposicao]", saida)
            self.assertIn("N=4 NÃO avaliado: FALHA DE INFRAESTRUTURA", saida)
            for caminho, conteudo in anteriores.items():
                self.assertEqual(caminho.read_bytes(), conteudo, caminho.name)
            anteriores = {p: p.read_bytes() for p in logs.iterdir() if p.is_file()}

            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", "continuacao", "4", **infra)
            self.assertIn("BLOCO RP CONCLUÍDO", saida, saida[-2000:])
            self.assertIn("CONTINUAÇÃO 2 do piloto de L-QEMU a partir de N=4", saida)
            # A válida da 1ª continuação conta: falta só 1 rodada no N=4.
            self.assertIn("Piloto N=4 (8 containers), 1 rodada(s), recuperação de 30 s "
                          "[piloto_redis_L-QEMU_continuacao2_N4]", saida)
            self.assertIn("N=4 aprovado (2 válidas; 7 falha(s) de infraestrutura excluída(s)", saida)
            self.assertIn("[piloto_redis_L-QEMU_continuacao2_N32_extras]", saida)
            self.assertIn("[piloto_redis_L-QEMU_continuacao2_N64_exploratorio]", saida)
            # As extras de N=1 e N=2 já existiam: N=2 não roda de novo.
            self.assertNotIn("[piloto_redis_L-QEMU_continuacao2_N2_extras]", saida)
            self.assertRegex(saida, r"L-QEMU \| 4 \| 8 \| 2/9 \(7 infra\) \| 155 \|.*\| SIM \|")
            self.assertIn("L-QEMU | 1 | 2 | 5/5", saida)
            for caminho, conteudo in anteriores.items():
                self.assertEqual(caminho.read_bytes(), conteudo, caminho.name)
            self.assertTrue((logs / "piloto_redis_L-QEMU_continuacao2_pastas.txt").exists())
            self.assertTrue((logs / "piloto_redis_resumo_L-QEMU_continuacao2.txt").exists())

            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-QEMU", "continuacao", "4", **infra)
            self.assertIn("já passou do N=4", saida)

    def test_piloto_exige_mitigacao_de_tela(self):
        with tempfile.TemporaryDirectory() as temporario:
            home, _, ambiente = self.preparar(Path(temporario))
            (home / "campanha_logs" / "mitigacao_tela.txt").unlink()
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM")
            self.assertIn("PARE no BLOCO RP", saida)
            self.assertIn("mitigação de tela é obrigatória", saida)
            self.assertFalse(list((home / "campanha_logs").glob("*lancamento*")))

    def test_freio_de_memoria_para_a_escalada_do_piloto(self):
        with tempfile.TemporaryDirectory() as temporario:
            home, _, ambiente = self.preparar(Path(temporario))
            # VM no meio do aquecimento, 2,5 p.p. por par: N=16 deixa 60 % livre;
            # N=32 ficaria em 20 % (< 25 %).
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM", FAKE_KIB_POR_PAR="100000")
            self.assertIn("N=16: VM livre no pico projetada para N=32: 20%", saida, saida[-2000:])
            self.assertIn("FREIO DE MEMÓRIA (projeção) impede o N=32", saida)
            self.assertIn("N máximo aprovado em todos os backends: 16", saida)
            self.assertNotIn("Piloto N=32", saida)
            self.assertIn("BLOCO RP CONCLUÍDO", saida)

        with tempfile.TemporaryDirectory() as temporario:
            home, _, ambiente = self.preparar(Path(temporario))
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM", FAKE_FREIO_N="8")
            self.assertIn("N=8: FREIO DE MEMÓRIA do driver", saida, saida[-2000:])
            self.assertIn("N=8 reprovado no piloto", saida)
            self.assertNotIn("Piloto N=16", saida)
            self.assertIn("BLOCO RP CONCLUÍDO", saida)

        with tempfile.TemporaryDirectory() as temporario:
            # Emenda de 07/12: sem a leitura do aquecimento (melhor esforço que falhou), o
            # nível é avaliado pelas leituras ociosas menos a folga de 3 p.p. e não para.
            home, _, ambiente = self.preparar(Path(temporario))
            saida = self.rodar(home, ambiente, "bloco_RP.sh", "L-DVMM", FAKE_SEM_PICO_N="4")
            self.assertIn("N=4: tentadas=2 válidas=2 falhas de infraestrutura=0 VM livre mín=93% "
                          "leitura do aquecimento validada em 0/2 (sem ela: ociosas − 3 p.p.)",
                          saida, saida[-2000:])
            self.assertIn("N=4 aprovado", saida)
            self.assertIn("N máximo aprovado em todos os backends: 32", saida)
            self.assertRegex(saida, r"L-DVMM \| 4 \| 8 \| 2/2 \|.*\| \? \(0/2\) \|")
            self.assertIn("BLOCO RP CONCLUÍDO", saida)

    def test_max_reposicoes_igual_no_bloco_e_no_python(self):
        from scripts import redis_capacidade
        texto = (BLOCOS / "bloco_RP.sh").read_text(encoding="utf-8")
        self.assertIn(f"MAX_REPOSICOES={redis_capacidade.MAX_REPOSICOES} ", texto)


if __name__ == "__main__":
    unittest.main()
