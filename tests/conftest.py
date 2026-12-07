import hashlib
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA_PACK = Path(os.environ.get("VANTARA_DATA_PACK", ROOT / "data_pack"))

FILES = {
    "protheus": "01_contas_a_receber_protheus_jul2026.csv",
    "omie": "02_titulos_unidade_norte_omie_jul2026.csv",
    "itau_extrato": "03_extrato_bancario_jul2026.csv",
}


@pytest.fixture(scope="session")
def pack() -> Path:
    # Falha ruidosa (não skip): sem os arquivos reais, os testes principais não provam nada.
    missing = [n for n in FILES.values() if not (DATA_PACK / n).is_file()]
    if missing:
        pytest.fail(f"data pack não encontrado em {DATA_PACK}: faltam {missing}. "
                    f"Defina VANTARA_DATA_PACK.", pytrace=False)
    return DATA_PACK


@pytest.fixture(scope="session")
def pack_hashes(pack):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in pack.iterdir() if p.is_file()}


@pytest.fixture
def write(tmp_path):
    def _write(name: str, content: str | bytes, encoding: str = "utf-8") -> Path:
        p = tmp_path / name
        p.write_bytes(content if isinstance(content, bytes) else content.encode(encoding))
        return p
    return _write
