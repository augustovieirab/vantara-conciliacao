"""LIMITES CONHECIDOS da ingestão: cada teste fixa o comportamento ATUAL de algo que NÃO é tratado.

Se um destes testes passar a falhar porque alguém corrigiu o limite, ótimo: atualize o teste e o
ASSUMPTIONS.md. Eles existem para que o limite fique escrito e versionado, não escondido.
"""

from pathlib import Path

from vantara.ingest import ingest

H = "cliente;cnpj;unidade;documento;nosso_numero;tipo;emissao;vencimento;valor;status\n"
R = "Padaria X;12.345.678/0001-90;SP;NF 1;000012345678;Produto;01/07/2026;10/07/2026;18.450,00;Aberto\n"
EH = "data;historico;documento;valor;tipo\n"


def test_unnamed_column_with_data_is_reported_not_silent(write):
    r = ingest(write("u.csv", H.rstrip("\n") + ";\n" + R.rstrip("\n") + ";DADO\n"), "protheus")
    assert any("SEM NOME" in w for w in r.warnings)


def test_trailing_delimiter_without_data_is_not_noise(write):
    r = ingest(write("u.csv", H.rstrip("\n") + ";\n" + R.rstrip("\n") + ";\n"), "protheus")
    assert r.warnings == []


def test_case_only_rename_is_rejected_with_a_hint(write):
    import pytest
    from vantara.ingest import LayoutError
    with pytest.raises(LayoutError, match=r"'cliente' \(existe 'CLIENTE'"):
        ingest(write("c.csv", H.upper() + R), "protheus")


def test_LIMIT_any_14_digit_number_in_historico_is_taken_as_cnpj(write):
    # Sem validar o DV (premissa A4: o data pack tem CNPJs de DV inválido), não há como separar
    # um CNPJ de qualquer outro número de 14 dígitos (id de transação, p.ex.). O matching posterior
    # precisa tratar `cnpj` do extrato como PISTA e confrontá-lo com os CNPJs dos títulos.
    r = ingest(write("e.csv", EH + "10/07/2026;PIX RECEBIDO REF 20260710123456;;5,00;C\n"), "itau_extrato")
    assert r.records[0].cnpj == "20260710123456"


def test_LIMIT_cnpj_dv_is_not_validated(write):
    r = ingest(write("p.csv", H + R.replace("12.345.678/0001-90", "11.111.111/1111-11")), "protheus")
    assert r.records[0].cnpj == "11111111111111"


def test_LIMIT_duplicate_rows_are_not_detected_at_ingestion(write):
    r = ingest(write("p.csv", H + R + R), "protheus")
    assert len(r.records) == 2          # duplicidade (inclusive entre sistemas) é tarefa do motor, não do parser


def test_LIMIT_implausible_values_pass(write):
    r = ingest(write("p.csv", H + R.replace("10/07/2026", "10/07/2062").replace("18.450,00", "-18.450,00")), "protheus")
    assert r.records[0].vencimento.year == 2062 and r.records[0].valor < 0


def test_LIMIT_reject_mode_discards_500_good_rows_for_one_bad(write):
    import pytest
    from vantara.ingest import DataError
    body = R * 500 + R.replace("18.450,00", "18450.00")
    with pytest.raises(DataError) as ei:
        ingest(write("p.csv", H + body), "protheus", on_row_error="reject")
    assert len(ei.value.errors) == 1    # é por isso que os YAMLs usam quarentena


def test_LIMIT_quarantine_hides_nothing_but_its_value_is_unknown_downstream(write):
    # A linha em quarentena não tem valor canônico: qualquer total calculado sobre `records` está
    # INCOMPLETO por ela. O motor/relatório precisa carregar `quarantined` até o fim (ver invariante de totais).
    r = ingest(write("p.csv", H + R * 30 + R.replace("18.450,00", "18450.00")), "protheus")
    assert len(r.records) == 30 and len(r.quarantined) == 1
    assert sum(t.valor for t in r.records) == 30 * 18450       # 30 linhas; a 31ª sumiu do total
    assert r.rows_read == 31
