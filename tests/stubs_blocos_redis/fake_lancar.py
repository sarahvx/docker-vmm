"""Launcher falso da sessão Redis para os testes dos blocos (gera pastas e log)."""
import json, os, sys, subprocess, uuid
from pathlib import Path
args = sys.argv[1:]
def opt(nome, padrao=None):
    return args[args.index(nome)+1] if nome in args else padrao
repo = Path(os.environ["REPO_FAKE"])
categoria = opt("--categoria")
niveis = []
i = args.index("--niveis") + 1
while i < len(args) and not args[i].startswith("--"):
    niveis.append(int(args[i])); i += 1
reps = int(opt("--repeticoes"))
recuperacao = int(opt("--recuperacao-s", "30"))
pasta = repo / "dados" / categoria / "redis" / uuid.uuid4().hex[:8]
pasta.mkdir(parents=True)
(pasta / "configuracao_sessao.json").write_text(json.dumps({
    "backend_declarado": opt("--backend"), "sessao": {"sessao_id": opt("--sessao-id")}}))
limite_invalido = int(os.environ.get("FAKE_N_INVALIDO", "999"))
kib_por_par = int(os.environ.get("FAKE_KIB_POR_PAR", "40000"))
freio = int(os.environ.get("FAKE_FREIO_N", "999"))
sem_pico = int(os.environ.get("FAKE_SEM_PICO_N", "999"))
# FAKE_INFRA_N: as primeiras FAKE_INFRA_VEZES rodadas com esse N (somando todos os
# lançamentos; padrão 1) falham por TimeoutExpired do docker exec (falha de
# infraestrutura), como no L-QEMU N=4 de 07/12.
infra_n = int(os.environ.get("FAKE_INFRA_N", "0"))
infra_vezes = int(os.environ.get("FAKE_INFRA_VEZES", "1"))
marca_infra = repo.parent / "fake_infra_usada"
validas = tentadas = 0
parar = False
for b in range(1, reps + 1):
    for p, n in enumerate(niveis, 1):
        if parar:
            break
        r = pasta / f"rodada_b{b:02d}_p{p:02d}_N{n}"; r.mkdir()
        usadas = int(marca_infra.read_text()) if marca_infra.exists() else 0
        if n == infra_n and usadas < infra_vezes:
            marca_infra.write_text(str(usadas + 1))
            tentadas += 1
            (r / "resultado_rodada.json").write_text(json.dumps({
                "n": n, "valida": False, "duracao_rodada_s": 43, "recuperacao_s": recuperacao,
                "categorias_falha": ["falha_infraestrutura"], "falha_docker": True,
                "erro_execucao": "TimeoutExpired: Command '['docker', '--context', 'desktop-linux', "
                                 "'container', 'exec', ...]' timed out after 5 seconds",
                "memoria_vm_pos_preparo": {"memtotal_kib": 4000000,
                                           "memavailable_kib": 4000000 - kib_por_par * n}}))
            continue
        if n >= freio:
            # Freio do driver por % livre (capacidade): a rodada é inválida e a sessão acaba.
            parar = True
            tentadas += 1
            (r / "resultado_rodada.json").write_text(json.dumps({
                "n": n, "valida": False, "duracao_rodada_s": 60, "recuperacao_s": recuperacao,
                "freio_memoria": True, "categorias_falha": ["falha_workload", "freio_memoria"],
                "erro_execucao": "FreioMemoria: freio de memória: VM com 10% livre (< 15%) entre as fases",
                "memoria_vm_pos_preparo": {"memtotal_kib": 4000000, "memavailable_kib": 400000}}))
            continue
        valida = n < limite_invalido
        validas += valida; tentadas += 1
        (r / "resultado_rodada.json").write_text(json.dumps({
            "n": n, "valida": valida, "duracao_rodada_s": 135 + 5 * n + (recuperacao - 30),
            "recuperacao_s": recuperacao,
            "memoria_vm_pos_preparo": {"memtotal_kib": 4000000, "memavailable_kib": 4000000 - kib_por_par * n},
            # Sem pico: a leitura do aquecimento (melhor esforço) falhou; só fica registrada.
            **({"memoria_vm_aquecimento": {"erro": "TimeoutExpired: docker exec", "falha_docker": True},
                "leitura_aquecimento_ok": False} if n >= sem_pico else
               {"memoria_vm_aquecimento": {"memtotal_kib": 4000000,
                                           "memavailable_kib": 4000000 - kib_por_par * n}}),
            "memoria_host_carga": {"memtotal_kib": 4000000,
                                   "memavailable_min_kib_carga": 4000000 - kib_por_par * n,
                                   "livre_min_pct_carga": 100 * (4000000 - kib_por_par * n) / 4000000},
            "janela_vm": {"dispersao_inicio_ms": n, "dispersao_fim_ms": 1},
            **({"metricas": {"throughput": {"get_s_redis_agregado": 1000.0 * n}}} if valida else
               {"erro_validacao": "ValueError: Janelas de medição insuficientemente alinhadas",
                "categorias_falha": ["falha_workload"]})}))
if os.environ.get("FAKE_GATE"):
    # Sessão oficial bloqueada pelo gate do baseline de sessão: nenhuma rodada.
    for r in pasta.glob("rodada_*"):
        for f in r.iterdir():
            f.unlink()
        r.rmdir()
    (pasta / "resultado_sessao.json").write_text(json.dumps({
        "codigo": 1, "status": "bloqueado_por_gate_baseline",
        "motivo": "Sessão oficial bloqueada pelo gate de baseline: reprovado."}))
else:
    (pasta / "resultado_sessao.json").write_text(json.dumps({
        "status": ("freio_memoria" if max(niveis) >= freio else
                   "concluida" if validas == tentadas else "concluida_com_invalidas"),
        "rodadas_validas": validas, "rodadas_tentadas": tentadas, "etapa": None}))
subprocess.run(["sh", "-c", "sha256sum $(find . -type f ! -name SHA256SUMS | sort) > SHA256SUMS"], cwd=pasta, check=True)
log = Path.cwd() / f"lancamento_redis_{uuid.uuid4().hex[:6]}.log"
log.write_text(f"Pasta da sessão: {pasta}\n" + (
    "Sessão oficial bloqueada pelo gate de baseline: reprovado.\n" if os.environ.get("FAKE_GATE")
    else "Sessão Redis encerrada.\n") + f"Arquivos em: {pasta}\n")
# Um processo intermediário espera (e recolhe) o "sleep"; assim o PID impresso
# nunca fica zumbi e kill -0 reflete se a sessão falsa ainda roda.
vigia = subprocess.Popen(
    [sys.executable, "-c", "import subprocess, sys; p = subprocess.Popen(['/bin/sleep', sys.argv[1]]); "
     "print(p.pid, flush=True); p.wait()", os.environ.get("FAKE_DURA", "0")],
    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True,
    start_new_session=True)
pid = int(vigia.stdout.readline())
vigia.stdout.close()
print(f"PID: {pid}\nAcompanhar: tail -f {log}\nParar com segurança: kill -INT -- -{pid}")
