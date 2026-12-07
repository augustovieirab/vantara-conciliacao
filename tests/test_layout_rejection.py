"""Arquivos com layout ou dados inesperados: rejeição ruidosa, com a causa na mensagem."""

from dataclasses import replace
from pathlib import Path

import pytest

from conftest import FILES
from vantara.ingest import (DataError, FileFormatError, LayoutError, MappingConfigError, ingest, load_mapping)

FIXTURES = Path(__file__).parent / "fixtures"
def reject(path, src):
    """Linha inválida rejeita o arquivo (modo reject explícito; os YAMLs usam quarentena)."""
    return ingest(path, src, on_row_error="reject")


PROTHEUS_HEADER = "cliente;cnpj;unidade;documento;nosso_numero;tipo;emissao;vencimento;valor;status\n"
PROTHEUS_ROW = "Padaria X Ltda;12.345.678/0001-90;SP;NF 1;000012345678;Produto;01/07/2026;10/07/2026;18.450,00;Aberto\n"


# ---------- arquivo propositalmente quebrado ----------

def test_broken_fixture_is_rejected_naming_the_missing_columns():
    with pytest.raises(LayoutError) as ei:
        ingest(FIXTURES / "protheus_quebrado.csv", "protheus")
    e = ei.value
    assert e.missing == ["vencimento", "valor"]
    msg = str(e)
    assert "'vencimento'" in msg and "'valor'" in msg and "vlr" in msg      # sugere a renomeação
    assert "protheus_quebrado.csv" in msg and "rejeitado" in msg


@pytest.mark.parametrize("src,wrong", [("protheus", "omie"), ("omie", "protheus"), ("itau_extrato", "omie")])
def test_file_given_to_the_wrong_parser_is_rejected(pack, src, wrong):
    with pytest.raises(LayoutError) as ei:
        ingest(pack / FILES[wrong], src)
    assert ei.value.missing


# ---------- dados inválidos: nunca pular a linha ----------

def test_bad_value_rejects_whole_file_with_line_column_and_value(write):
    p = write("p.csv", PROTHEUS_HEADER + PROTHEUS_ROW + PROTHEUS_ROW.replace("18.450,00", "18450.00")
              .replace("10/07/2026", "31/02/2026"))
    with pytest.raises(DataError) as ei:
        reject(p, "protheus")
    errs = ei.value.errors
    assert {(e.line, e.field) for e in errs} == {(3, "vencimento"), (3, "valor")}   # acumula, não para no primeiro
    assert "18450.00" in str(ei.value) and "31/02/2026" in str(ei.value)


@pytest.mark.parametrize("nosso,why", [
    ("12345678", "zeros à esquerda"), ("1,23457E+11", "apenas dígitos"), ("0000123456789012", "16 dígitos"),
])
def test_nosso_numero_damaged_by_spreadsheet_is_rejected(write, nosso, why):
    p = write("p.csv", PROTHEUS_HEADER + PROTHEUS_ROW.replace("000012345678", nosso))
    with pytest.raises(DataError, match=why):
        reject(p, "protheus")


def test_cnpj_with_lost_leading_zero_is_rejected_not_padded(write):
    p = write("p.csv", PROTHEUS_HEADER + PROTHEUS_ROW.replace("12.345.678/0001-90", "2.345.678/0001-90"))
    with pytest.raises(DataError, match="13 dígitos"):
        reject(p, "protheus")


def test_required_value_empty_is_rejected(write):
    p = write("p.csv", PROTHEUS_HEADER + PROTHEUS_ROW.replace("Padaria X Ltda", ""))
    with pytest.raises(DataError, match="obrigatório vazio"):
        reject(p, "protheus")


def test_row_with_wrong_field_count_is_rejected(write):
    p = write("p.csv", PROTHEUS_HEADER + PROTHEUS_ROW.rstrip("\n") + ";sobrando\n")
    with pytest.raises(DataError, match="11 campo"):
        reject(p, "protheus")


def test_omie_amount_in_brazilian_format_is_rejected(write):
    p = write("o.csv", "customer_name,tax_id,invoice_ref,due_date,amount,paid_flag\n"
                       "X,55666777000144,FAT-1,2026-07-20,\"31.250,00\",N\n")
    with pytest.raises(DataError, match="ponto decimal"):
        reject(p, "omie")


def test_extrato_rejects_negative_value_and_unknown_sentido(write):
    p = write("e.csv", "data;historico;documento;valor;tipo\n"
                       "10/07/2026;PIX X;;-5,00;C\n11/07/2026;PIX Y;;5,00;X\n")
    with pytest.raises(DataError) as ei:
        reject(p, "itau_extrato")
    assert {e.field for e in ei.value.errors} == {"valor", "sentido"}


def test_extrato_two_distinct_cnpjs_in_historico_gives_warning_not_silence(write):
    p = write("e.csv", "data;historico;documento;valor;tipo\n"
                       "10/07/2026;PIX 11222333000166 REF 66777888000199;;5,00;C\n")
    r = ingest(p, "itau_extrato")
    assert r.records[0].cnpj is None
    assert any("2 CNPJs distintos" in w for w in r.warnings)


# ---------- arquivo ilegível ----------

def test_empty_file_and_binary_file_are_rejected(write):
    with pytest.raises(FileFormatError, match="vazio"):
        ingest(write("a.csv", ""), "protheus")
    with pytest.raises(FileFormatError, match="binário"):
        ingest(write("b.csv", b"PK\x03\x04\x00\x00xl/workbook.xml"), "protheus")


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(FileFormatError, match="não encontrado"):
        ingest(tmp_path / "nao_existe.csv", "protheus")


def test_header_only_file_is_accepted_with_a_warning(write):
    r = ingest(write("h.csv", PROTHEUS_HEADER), "protheus")
    assert r.records == [] and any("nenhuma linha de dados" in w for w in r.warnings)


# ---------- colunas ----------

def test_extra_column_is_a_warning_by_default_and_an_error_when_strict(write):
    p = write("x.csv", PROTHEUS_HEADER.rstrip("\n") + ";novacol\n" + PROTHEUS_ROW.rstrip("\n") + ";z\n")
    r = ingest(p, "protheus")
    assert len(r.records) == 1 and any("novacol" in w for w in r.warnings)
    strict = replace(load_mapping("protheus"), strict_extra_columns=True)
    with pytest.raises(LayoutError, match="novacol"):
        ingest(p, strict)


def test_duplicate_header_column_is_rejected(write):
    p = write("d.csv", PROTHEUS_HEADER.replace("tipo", "valor") + PROTHEUS_ROW)
    with pytest.raises(LayoutError, match="duplicada"):
        ingest(p, "protheus")


def test_column_order_does_not_matter(write):
    cols = PROTHEUS_HEADER.strip().split(";")
    vals = PROTHEUS_ROW.strip().split(";")
    order = list(reversed(range(len(cols))))
    p = write("r.csv", ";".join(cols[i] for i in order) + "\n" + ";".join(vals[i] for i in order) + "\n")
    t = ingest(p, "protheus").records[0]
    assert t.nosso_numero == "000012345678" and str(t.valor) == "18450.00"


# ---------- encoding e separador ----------

def test_latin1_and_bom_are_detected(write):
    row = PROTHEUS_ROW.replace("Padaria X", "Padaria Açaí São João")
    r = ingest(write("l.csv", PROTHEUS_HEADER + row, "cp1252"), "protheus")
    assert r.encoding == "cp1252" and r.records[0].cliente_nome == "Padaria Açaí São João Ltda"
    r = ingest(write("b.csv", b"\xef\xbb\xbf" + (PROTHEUS_HEADER + PROTHEUS_ROW).encode()), "protheus")
    assert r.encoding == "utf-8-sig" and r.records[0].documento == "NF 1"


def test_configured_wrong_encoding_is_rejected(write):
    p = write("l.csv", PROTHEUS_HEADER + PROTHEUS_ROW.replace("Padaria X", "Açaí"), "cp1252")
    with pytest.raises(FileFormatError, match="utf-8"):
        ingest(p, replace(load_mapping("protheus"), encoding="utf-8"))


def test_delimiter_autodetected_and_wrong_configured_delimiter_fails_loudly(write):
    p = write("t.csv", (PROTHEUS_HEADER + PROTHEUS_ROW).replace(";", "\t"))
    assert ingest(p, "protheus").delimiter == "\t"
    p2 = write("c.csv", (PROTHEUS_HEADER + PROTHEUS_ROW).replace(";", "|"))
    with pytest.raises(LayoutError, match="Separador configurado"):
        ingest(p2, replace(load_mapping("protheus"), delimiter=";"))


# ---------- YAML de mapeamento inválido ----------

def _yaml(write, body: str):
    return write("m.yaml", body)


GOOD = ("source: s\nkind: titulo\nfields:\n"
        "  cliente_nome: {column: a, type: text}\n  cnpj: {column: b, type: cnpj}\n"
        "  documento: {column: c, type: text}\n  vencimento: {column: d, type: date_br}\n"
        "  valor: {column: e, type: decimal_br}\n")


def test_good_minimal_mapping_loads(write):
    assert load_mapping(_yaml(write, GOOD)).source == "s"


@pytest.mark.parametrize("mutation,match", [
    (lambda s: s.replace("type: cnpj}", "type: cnpjj}"), "type 'cnpjj'"),
    (lambda s: s.replace("cliente_nome", "cliente_xyz"), "não existe"),
    (lambda s: s.replace("  valor: {column: e, type: decimal_br}\n", ""), "sem mapeamento"),
    (lambda s: s.replace("kind: titulo", "kind: foo"), "kind 'foo'"),
    (lambda s: s + "extra: 1\n", "chaves desconhecidas"),
    (lambda s: s.replace("type: text}", "type: text, lenght: 3}", 1), "chaves desconhecidas"),
    (lambda s: s.replace("type: decimal_br}", "type: decimal_br, length: 3}"), "length"),
    (lambda s: "source: [", "YAML inválido"),
])
def test_invalid_mapping_is_rejected(write, mutation, match):
    with pytest.raises(MappingConfigError, match=match):
        load_mapping(_yaml(write, mutation(GOOD)))


# ---------- quarentena ----------

def _protheus_with(rows_ok: int, bad: list[str]) -> str:
    return PROTHEUS_HEADER + PROTHEUS_ROW * rows_ok + "".join(bad)


def test_quarantine_isolates_bad_rows_and_keeps_good_ones(write):
    bad = PROTHEUS_ROW.replace("18.450,00", "18450.00").replace("10/07/2026", "31/02/2026")
    p = write("q.csv", _protheus_with(30, [bad]))
    r = ingest(p, "protheus", on_row_error="quarantine")
    assert len(r.records) == 30 and len(r.quarantined) == 1
    q = r.quarantined[0]
    assert q.line == 32 and {e.field for e in q.errors} == {"vencimento", "valor"}      # TODOS os motivos
    assert "18450.00" in q.cells and "31/02/2026" in q.cells                            # conteúdo original guardado
    assert r.rows_read == len(r.records) + len(r.quarantined)                          # invariante
    assert any("QUARENTENA" in w and "[32]" in w for w in r.warnings)                  # nunca silencioso
    assert q.to_dict()["erros"][0]["motivo"]


def test_yaml_default_for_the_three_sources_is_quarantine():
    from vantara.ingest import load_mapping
    assert {load_mapping(s).on_row_error for s in ("protheus", "omie", "itau_extrato")} == {"quarantine"}


def test_mapping_without_the_key_defaults_to_reject(write):
    from vantara.ingest import load_mapping
    assert load_mapping(write("m.yaml", GOOD)).on_row_error == "reject"


def test_quarantine_over_the_ratio_rejects_the_file_as_format_drift(write):
    # 10 boas + 3 ruins = 23% > 10%: parece mudança de formato, não exceção pontual
    bad = PROTHEUS_ROW.replace("18.450,00", "18450.00")
    p = write("q.csv", _protheus_with(10, [bad] * 3))
    with pytest.raises(DataError, match="excedem o limite"):
        ingest(p, "protheus", on_row_error="quarantine")


def test_quarantine_all_rows_bad_is_rejected(write):
    p = write("q.csv", _protheus_with(0, [PROTHEUS_ROW.replace("18.450,00", "x")]))
    with pytest.raises(DataError, match="excedem o limite"):
        ingest(p, "protheus", on_row_error="quarantine")


def test_quarantine_wrong_field_count_goes_to_quarantine(write):
    p = write("q.csv", _protheus_with(30, [PROTHEUS_ROW.rstrip("\n") + ";sobrando\n"]))
    r = ingest(p, "protheus", on_row_error="quarantine")
    assert len(r.quarantined) == 1 and "11 campo" in r.quarantined[0].errors[0].message


def test_quarantine_never_softens_layout_errors(write):
    with pytest.raises(LayoutError):
        ingest(FIXTURES / "protheus_quebrado.csv", "protheus", on_row_error="quarantine")


def test_ratio_is_configurable(write):
    bad = PROTHEUS_ROW.replace("18.450,00", "18450.00")
    p = write("q.csv", _protheus_with(10, [bad] * 3))
    lenient = replace(load_mapping("protheus"), max_quarantine_ratio=0.5)
    assert len(ingest(p, lenient).quarantined) == 3


@pytest.mark.parametrize("body,match", [("on_row_error: talvez\n", "on_row_error"),
                                        ("max_quarantine_ratio: 2\n", "entre 0 e 1"),
                                        ("max_quarantine_ratio: true\n", "entre 0 e 1")])
def test_invalid_quarantine_config_is_rejected(write, body, match):
    with pytest.raises(MappingConfigError, match=match):
        load_mapping(write("m.yaml", GOOD + body))


def test_invalid_override_value_is_rejected(write):
    with pytest.raises(ValueError):
        ingest(write("p.csv", PROTHEUS_HEADER + PROTHEUS_ROW), "protheus", on_row_error="ignore")


def test_cli_reports_quarantine_and_exit_codes(write, capsys):
    from vantara.ingest.__main__ import main
    p = write("q.csv", _protheus_with(30, [PROTHEUS_ROW.replace("18.450,00", "18450.00")]))
    assert main(["protheus", str(p)]) == 3          # aceito, mas com quarentena: não pode passar por "ok"
    out = capsys.readouterr().out
    assert "quarentena=1" in out and "QUARENTENA linha 32" in out and "18450.00" in out
    assert main(["protheus", str(p), "--on-row-error", "reject"]) == 2
    assert "REJEITADO" in capsys.readouterr().err
    assert main(["protheus", str(FIXTURES / "protheus_quebrado.csv")]) == 2
    clean = write("ok.csv", PROTHEUS_HEADER + PROTHEUS_ROW)
    assert main(["protheus", str(clean)]) == 0
