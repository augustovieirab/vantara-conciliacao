"""Schema canônico. Datas são `date` (serializadas em ISO), dinheiro é `Decimal`, códigos são `str`.

`raw` guarda as células originais da linha, para toda decisão posterior poder citar evidência.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


class _Canonical:
    def to_dict(self) -> dict[str, Any]:
        return {f.name: (dict(getattr(self, f.name)) if f.name == "raw" else _ser(getattr(self, f.name)))
                for f in dataclasses.fields(self)}  # type: ignore[arg-type]


@dataclass(frozen=True)
class Titulo(_Canonical):
    """Título a receber (Protheus ou Omie)."""
    fonte: str
    linha_origem: int
    cliente_nome: str
    cnpj: str                      # 14 dígitos
    documento: str                 # como veio: "NF 104521", "FAT-2026-0331"
    vencimento: date
    valor: Decimal
    nosso_numero: str | None = None  # texto, zeros preservados
    unidade: str | None = None
    tipo: str | None = None
    emissao: date | None = None
    status_origem: str | None = None  # status/flag do ERP, sem interpretação (não é confiável)
    raw: dict[str, str] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class Lancamento(_Canonical):
    """Lançamento do extrato bancário. `valor` é sempre positivo; o sentido está em `sentido`."""
    fonte: str
    linha_origem: int
    data: date
    historico: str
    valor: Decimal
    sentido: str                   # "C" crédito | "D" débito
    nosso_numero: str | None = None  # coluna `documento` do banco, como texto (premissa A1)
    cnpj: str | None = None          # extraído do histórico, quando houver exatamente um
    raw: dict[str, str] = field(default_factory=dict, compare=False, repr=False)


KINDS: dict[str, type] = {"titulo": Titulo, "lancamento": Lancamento}


def canonical_fields(kind: str) -> set[str]:
    return {f.name for f in dataclasses.fields(KINDS[kind])} - {"fonte", "linha_origem", "raw"}


def required_canonical_fields(kind: str) -> set[str]:
    return {
        f.name for f in dataclasses.fields(KINDS[kind])
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    } - {"fonte", "linha_origem"}
