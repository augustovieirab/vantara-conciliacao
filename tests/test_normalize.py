from datetime import date
from decimal import Decimal

import pytest

from vantara.ingest import normalize as nz


@pytest.mark.parametrize("raw,expected", [
    ("18.450,00", "18450.00"), ("3.200,00", "3200.00"), ("89,00", "89.00"), ("1.850,00", "1850.00"),
    ("1850", "1850.00"), ("0,5", "0.50"), ("-780,00", "-780.00"), ("1.234.567,89", "1234567.89"),
])
def test_decimal_br_ok(raw, expected):
    v = nz.parse_decimal_br(raw)
    assert isinstance(v, Decimal) and v == Decimal(expected)


@pytest.mark.parametrize("raw", [
    "31250.00",        # formato do Omie lido com a regra do Protheus: deve ser rejeitado, não "interpretado"
    "18,450.00", "R$ 10,00", "1.2.3,00", "", "abc", "10,005", "1e3", "1.85",
])
def test_decimal_br_rejects(raw):
    with pytest.raises(ValueError):
        nz.parse_decimal_br(raw)


@pytest.mark.parametrize("raw,expected", [("31250.00", "31250.00"), ("5670.00", "5670.00"), ("12980", "12980.00")])
def test_decimal_us_ok(raw, expected):
    assert nz.parse_decimal_us(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["31.250,00", "31,250.00", "1.234.567", "x", "5670.005",
                                 "3.400", "12.980", "0.500", "-1.850"])   # 3 casas com ponto: ambíguo com milhar pt-BR
def test_decimal_us_rejects(raw):
    with pytest.raises(ValueError):
        nz.parse_decimal_us(raw)


def test_decimal_us_ambiguity_message_and_neighbours_that_stay_valid():
    with pytest.raises(ValueError, match="ambíguo"):
        nz.parse_decimal_us("3.400")
    for ok in ("3400.00", "3400", "34000.00", "3.40", "3.4", "1234.500"):
        assert nz.parse_decimal_us(ok) > 0, ok


def test_decimal_has_no_float_artifacts():
    # 0.1 + 0.2 != 0.3 em float; em Decimal tem que fechar.
    assert nz.parse_decimal_br("0,10") + nz.parse_decimal_br("0,20") == nz.parse_decimal_br("0,30")


def test_dates():
    assert nz.parse_date_br("10/07/2026") == date(2026, 7, 10)
    assert nz.parse_date_iso("2026-07-20") == date(2026, 7, 20)
    for bad in ("2026-07-20", "31/02/2026", "1/7/2026", "10-07-2026", ""):
        with pytest.raises(ValueError):
            nz.parse_date_br(bad)
    for bad in ("20/07/2026", "2026-13-01", "2026-7-1"):
        with pytest.raises(ValueError):
            nz.parse_date_iso(bad)


def test_cnpj_field():
    assert nz.normalize_cnpj("55.666.777/0001-44") == "55666777000144"
    assert nz.normalize_cnpj("55666777000144") == "55666777000144"
    assert nz.normalize_cnpj("00.000.000/0001-91") == "00000000000191"      # zeros à esquerda mantidos
    with pytest.raises(ValueError, match="13 dígitos.*zeros"):
        nz.normalize_cnpj("5.666.777/0001-44")
    with pytest.raises(ValueError):
        nz.normalize_cnpj("ABC66777000144")
    with pytest.raises(ValueError):
        nz.normalize_cnpj("")


def test_find_cnpjs_in_text():
    assert nz.find_cnpjs("PIX RECEBIDO 11222333000166") == ["11222333000166"]
    assert nz.find_cnpjs("TED RECEBIDA CNPJ 66.777.888/0001-99") == ["66777888000199"]
    assert nz.find_cnpjs("PIX RECEBIDO PADARIA VILA NOVA LT") == []
    # mesmo CNPJ com e sem máscara conta uma vez só
    assert nz.find_cnpjs("11222333000166 e 11.222.333/0001-66") == ["11222333000166"]
    # 15 dígitos colados não podem render um CNPJ falso
    assert nz.find_cnpjs("REF 112223330001667") == []
    # nosso_numero (12 dígitos) não é CNPJ
    assert nz.find_cnpjs("LIQUIDACAO 000012345678") == []


def test_code_keeps_leading_zeros_and_is_text():
    v = nz.normalize_code("000012345678", 12)
    assert v == "000012345678" and isinstance(v, str)
    with pytest.raises(ValueError, match="zeros à esquerda"):
        nz.normalize_code("12345678", 12)
    with pytest.raises(ValueError, match="apenas dígitos"):
        nz.normalize_code("1,23457E+11", 12)
    with pytest.raises(ValueError):
        nz.normalize_code("0000-1234567", 12)
