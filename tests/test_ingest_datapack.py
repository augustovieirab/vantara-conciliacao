"""Ingestão dos arquivos REAIS do data pack, como vêm, sem nenhuma limpeza."""

import hashlib
import json
from datetime import date
from decimal import Decimal

import pytest

from conftest import FILES
from vantara.ingest import ingest


@pytest.fixture(scope="module")
def res(pack):
    return {src: ingest(pack / name, src) for src, name in FILES.items()}


def _no_float(obj):
    if isinstance(obj, float):
        return False
    if isinstance(obj, dict):
        return all(_no_float(v) for v in obj.values())
    if isinstance(obj, (list, tuple)):
        return all(_no_float(v) for v in obj)
    return True


def test_counts_and_detection(res):
    assert [len(res[s].records) for s in ("protheus", "omie", "itau_extrato")] == [12, 5, 18]
    assert res["protheus"].delimiter == ";" and res["omie"].delimiter == "," and res["itau_extrato"].delimiter == ";"
    assert {r.encoding for r in res.values()} == {"utf-8"}
    assert all(r.warnings == [] for r in res.values()), {s: r.warnings for s, r in res.items()}


def test_nosso_numero_is_text_with_leading_zeros(res):
    first = res["protheus"].records[0]
    assert first.nosso_numero == "000012345678" and isinstance(first.nosso_numero, str)
    assert all(len(t.nosso_numero) == 12 for t in res["protheus"].records)
    assert all(t.nosso_numero is None for t in res["omie"].records)       # Omie não tem nosso_numero


def test_money_is_decimal_and_totals_match_gabarito(res):
    first = res["protheus"].records[0]
    assert first.valor == Decimal("18450.00") and isinstance(first.valor, Decimal)
    assert sum(t.valor for t in res["protheus"].records) == Decimal("354730.50")
    assert sum(t.valor for t in res["omie"].records) == Decimal("61420.00")
    ext = res["itau_extrato"].records
    assert sum(r.valor for r in ext if r.sentido == "C") == Decimal("315808.50")
    assert sum(r.valor for r in ext if r.sentido == "D") == Decimal("20229.00")
    assert {r.sentido for r in ext} == {"C", "D"} and all(r.valor >= 0 for r in ext)
    # briefing: 17 títulos listados = R$ 416.150,50
    assert sum(t.valor for s in ("protheus", "omie") for t in res[s].records) == Decimal("416150.50")


def test_dates_are_iso_and_typed(res):
    first = res["protheus"].records[0]
    assert first.vencimento == date(2026, 7, 10) and first.emissao == date(2026, 7, 1)
    assert res["omie"].records[0].vencimento == date(2026, 7, 20)
    assert res["omie"].records[0].emissao is None
    d = first.to_dict()
    assert d["vencimento"] == "2026-07-10" and d["valor"] == "18450.00"


def test_cnpj_same_customer_matches_across_systems(res):
    p = {t.cnpj for t in res["protheus"].records}
    o = {t.cnpj for t in res["omie"].records}
    assert all(len(c) == 14 and c.isdigit() for c in p | o)
    assert p & o == {"55666777000144", "22333444000155"}          # Grão Nobre e Empório Bela Vista


def test_cnpj_extracted_from_extrato_historico(res):
    by_line = {r.linha_origem: r for r in res["itau_extrato"].records}
    with_cnpj = {r.linha_origem: r.cnpj for r in res["itau_extrato"].records if r.cnpj}
    assert with_cnpj == {12: "11222333000166", 13: "66777888000199"}
    assert by_line[2].cnpj is None


def test_extrato_documento_becomes_text_nosso_numero(res):
    nn_extrato = {r.nosso_numero for r in res["itau_extrato"].records if r.nosso_numero}
    nn_protheus = {t.nosso_numero for t in res["protheus"].records}
    assert nn_extrato == {"000012345678", "000012345701", "000012345712", "000012345720", "000012345740"}
    assert nn_extrato <= nn_protheus
    assert sum(1 for r in res["itau_extrato"].records if r.nosso_numero is None) == 13


def test_raw_and_traceability_preserved(res):
    first = res["protheus"].records[0]
    assert first.linha_origem == 2                      # linha 1 é o cabeçalho
    assert first.raw["valor"] == "18.450,00" and first.raw["nosso_numero"] == "000012345678"
    assert res["omie"].records[0].raw["tax_id"] == "55666777000144"
    assert res["omie"].records[0].status_origem == "N"


def test_no_float_anywhere_and_json_roundtrip(res):
    for r in res.values():
        dicts = [x.to_dict() for x in r.records]
        assert _no_float(dicts)
        assert json.loads(json.dumps(dicts)) == dicts


def test_inputs_are_never_modified(pack, pack_hashes, res):
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in pack.iterdir() if p.is_file()}
    assert after == pack_hashes
    assert res["protheus"].sha256 == pack_hashes[FILES["protheus"]]


def test_explicit_delimiter_and_encoding_config_also_work(pack):
    from dataclasses import replace
    from vantara.ingest import load_mapping
    m = replace(load_mapping("protheus"), delimiter=";", encoding="utf-8")
    assert len(ingest(pack / FILES["protheus"], m).records) == 12
