"""O roteiro do container (scripts/demo.sh) sem Docker: entrada somente leitura, rede bloqueada, saída só no volume.

Isto NÃO prova a imagem Docker (não há Docker nesta máquina); prova que o roteiro que a imagem executa se comporta assim.
"""

import hashlib
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import FILES, ROOT

pytestmark = pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="precisa de POSIX e de um usuário não-root")

BLOCKER = '''
import socket
def _no(*a, **k):
    raise OSError("REDE BLOQUEADA PELO TESTE")
socket.socket.connect = _no
socket.socket.connect_ex = _no
socket.create_connection = _no
socket.getaddrinfo = _no
'''


def _tree(p: Path):
    return {str(x.relative_to(p)): hashlib.sha256(x.read_bytes()).hexdigest() for x in sorted(p.rglob("*")) if x.is_file()}


@pytest.fixture
def ro_pack(pack, tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    for n in FILES.values():
        shutil.copy(pack / n, d / n)
    for x in d.iterdir():
        x.chmod(0o444)
    d.chmod(0o555)
    yield d
    d.chmod(0o755)


def run(pack_dir, out_dir, tmp_path, extra_env=None):
    bl = tmp_path / "bl"
    bl.mkdir(exist_ok=True)
    (bl / "sitecustomize.py").write_text(BLOCKER)
    env = {**os.environ, "PACK_DIR": str(pack_dir), "OUT_DIR": str(out_dir), "PYTHON": sys.executable,
           "PYTHONPATH": f"{ROOT}:{bl}", "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(tmp_path / "tmp")}
    (tmp_path / "tmp").mkdir(exist_ok=True)
    env.update(extra_env or {})
    return subprocess.run([str(ROOT / "scripts" / "demo.sh")], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)


def test_the_network_blocker_really_blocks(tmp_path):
    (tmp_path / "sitecustomize.py").write_text(BLOCKER)
    r = subprocess.run([sys.executable, "-c", "import socket; socket.create_connection(('127.0.0.1', 9))"],
                       env={**os.environ, "PYTHONPATH": str(tmp_path)}, capture_output=True, text=True)
    assert r.returncode != 0 and "REDE BLOQUEADA" in r.stderr


def test_demo_runs_offline_on_a_read_only_pack_and_writes_only_to_the_output_volume(ro_pack, tmp_path):
    before = _tree(ro_pack)
    out = tmp_path / "out"
    r = run(ro_pack, out, tmp_path, {"VANTARA_LLM_PROVIDER": "openai_compatible", "VANTARA_LLM_MODEL": "m",
                                     "VANTARA_LLM_BASE_URL": "http://10.255.255.1"})   # configurado, mas o demo é --no-llm
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-800:]
    assert {p.name for p in out.iterdir()} == {"avaliacao.json", "briefing_cfo.md", "entradas.sha256", "fila_excecoes.csv",
                                               "limitacoes.md", "nao_cobrar.csv"}
    assert _tree(ro_pack) == before                                  # entrada intacta
    assert "LLM: desligado (--no-llm)" in r.stdout and "15/15 iguais ao gabarito" in r.stdout
    assert "REDE BLOQUEADA" not in r.stdout + r.stderr
    sums = (out / "entradas.sha256").read_text().split()
    assert sums[0] == before["01_contas_a_receber_protheus_jul2026.csv"] and len(sums) == 6
    assert not list(tmp_path.rglob("llm_calls.jsonl"))


def test_demo_outputs_match_the_committed_outputs(ro_pack, tmp_path):
    out = tmp_path / "out"
    assert run(ro_pack, out, tmp_path).returncode == 0
    for n in ("briefing_cfo.md", "fila_excecoes.csv", "nao_cobrar.csv"):
        assert (out / n).read_bytes() == (ROOT / "out" / n).read_bytes(), n


def test_demo_fails_clearly_without_input_or_output_volume(ro_pack, tmp_path):
    r = run(tmp_path / "nao_existe", tmp_path / "out", tmp_path)
    assert r.returncode == 7 and "monte o data pack" in r.stderr
    ro_out = tmp_path / "ro_out"
    ro_out.mkdir()
    ro_out.chmod(0o555)
    try:
        r = run(ro_pack, ro_out, tmp_path)
        assert r.returncode == 7 and "não é gravável" in r.stderr
    finally:
        ro_out.chmod(0o755)


def test_demo_propagates_quarantine_and_rejection_codes(pack, tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    for n in FILES.values():
        shutil.copy(pack / n, d / n)
    with open(d / FILES["itau_extrato"], "a", encoding="utf-8") as f:
        f.write("32/13/2026;PIX RECEBIDO FANTASMA;;1.000,00;C\n")
    assert run(d, tmp_path / "o1", tmp_path).returncode == 3
    p = d / FILES["itau_extrato"]
    p.write_text(p.read_text().replace("valor;", "vlr_total;", 1))
    assert run(d, tmp_path / "o2", tmp_path).returncode == 2


def test_dockerfile_declares_what_the_deployment_doc_promises():
    df = (ROOT / "Dockerfile").read_text()
    for needle in ("USER vantara", "ENTRYPOINT", "scripts/demo.sh", "--network none", ":ro", "COPY vantara", "COPY config",
                   "COPY golden", "COPY scripts", "pyyaml"):
        assert needle in df, needle
    assert "COPY tests" not in df and "EXPOSE" not in df           # nada de porta, nada de testes na imagem
    assert "docker run" in (ROOT / "Makefile").read_text() and "--network none" in (ROOT / "Makefile").read_text()
