"""Normalizadores puros. Cada um é estrito: na dúvida, levanta ValueError (nunca "conserta" em silêncio).

Dinheiro é sempre Decimal com 2 casas; float nunca aparece neste módulo.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_BR_NUM = re.compile(r"^[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?$")   # 18.450,00 | 89,00 | 1850
_US_NUM = re.compile(r"^[+-]?\d+(?:\.\d+)?$")                          # 31250.00 (sem milhar)
_US_AMBIGUOUS = re.compile(r"^[+-]?\d{1,3}\.\d{3}$")                    # 3.400: milhar pt-BR ou 3,400? não dá para saber
_CENT = Decimal("0.01")

_DATE_BR = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_DATE_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_CNPJ_MASKED = r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)"
_CNPJ_PLAIN = r"(?<!\d)\d{14}(?!\d)"
_CNPJ_IN_TEXT = re.compile(f"{_CNPJ_MASKED}|{_CNPJ_PLAIN}")
_CNPJ_FIELD_CHARS = re.compile(r"^[\d./\-\s]+$")
_DIGITS = re.compile(r"^[0-9]+$")


def _money(txt: str, original: str) -> Decimal:
    try:
        d = Decimal(txt)
        q = d.quantize(_CENT)
    except InvalidOperation as exc:
        raise ValueError(f"valor monetário fora do intervalo suportado: {original!r}") from exc
    if d != q:
        raise ValueError(f"mais de 2 casas decimais (perderia precisão): {original!r}")
    return q


def parse_decimal_br(raw: str) -> Decimal:
    s = raw.strip()
    if not _BR_NUM.match(s):
        raise ValueError("número inválido para o formato pt-BR (esperado algo como 18.450,00 ou 89,00)")
    return _money(s.replace(".", "").replace(",", "."), raw)


def parse_decimal_us(raw: str) -> Decimal:
    s = raw.strip()
    if not _US_NUM.match(s):
        raise ValueError("número inválido para o formato com ponto decimal e sem milhar (esperado algo como 31250.00)")
    if _US_AMBIGUOUS.match(s):
        raise ValueError("valor ambíguo: com ponto e exatamente 3 casas pode ser milhar pt-BR (3.400 = 3400,00) ou decimal; "
                         "o formato esperado tem 2 casas (3400.00)")
    return _money(s, raw)


def parse_date_br(raw: str) -> date:
    s = raw.strip()
    if not _DATE_BR.match(s):
        raise ValueError("data inválida; esperado dd/mm/aaaa")
    try:
        return datetime.strptime(s, "%d/%m/%Y").date()
    except ValueError as exc:
        raise ValueError(f"data inexistente no calendário: {exc}") from exc


def parse_date_iso(raw: str) -> date:
    s = raw.strip()
    if not _DATE_ISO.match(s):
        raise ValueError("data inválida; esperado aaaa-mm-dd")
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"data inexistente no calendário: {exc}") from exc


def normalize_cnpj(raw: str) -> str:
    """Campo dedicado a CNPJ: aceita máscara, devolve 14 dígitos. Não valida o DV (premissa A4)."""
    s = raw.strip()
    if not _CNPJ_FIELD_CHARS.match(s):
        raise ValueError("CNPJ com caracteres que não são dígitos nem pontuação (. / -)")
    digits = re.sub(r"\D", "", s)
    if len(digits) != 14:
        hint = " (zeros à esquerda perdidos?)" if len(digits) == 13 else ""
        raise ValueError(f"CNPJ com {len(digits)} dígitos, esperado 14{hint}")
    return digits


def find_cnpjs(text: str) -> list[str]:
    """Todos os CNPJs distintos em um texto livre (14 dígitos soltos ou com máscara), em ordem de aparição."""
    found: list[str] = []
    for m in _CNPJ_IN_TEXT.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if digits not in found:
            found.append(digits)
    return found


def normalize_code(raw: str, length: int | None = None) -> str:
    """Código numérico que precisa ser TEXTO (nosso_numero). Preserva zeros à esquerda."""
    s = raw.strip()
    if not _DIGITS.match(s):
        raise ValueError("deve conter apenas dígitos (notação científica ou formatação de planilha?)")
    if length is not None and len(s) != length:
        raise ValueError(f"tem {len(s)} dígitos, esperado {length} (zeros à esquerda perdidos?)")
    return s
