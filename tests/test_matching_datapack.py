"""Motor contra o data pack real e o gabarito dourado (transcrito do briefing)."""

import json
import random
from decimal import Decimal

import pytest

from conftest import FILES, ROOT
from vantara.ingest import ingest
from vantara.matching import check_invariants, load_config, match
from vantara.matching.report import compare_golden, ledger_summary, load_golden

GOLDEN = ROOT / "golden" / "gabarito_briefing.yaml"


@pytest.fixture(scope="module")
def inputs(pack):
    ing = {s: ingest(pack / n, s) for s, n in FILES.items()}
    assert not any(r.quarantined for r in ing.values())
    return ing["protheus"].records + ing["omie"].records, ing["itau_extrato"].records


@pytest.fixture(scope="module")
def run(inputs):
    return match(*inputs)


def _res(run, n):
    return run.resultados[n - 1]       # credit número n da tabela do briefing, em ordem cronológica


def test_matches_golden_table_15_of_15(run):
    rows = compare_golden(run, load_golden(GOLDEN))
    bad = [r for r in rows if not r.ok]
    assert len(rows) == 15 and not bad, bad


def test_12_automatic_and_3_in_queue(run):
    c = {s: len(rs) for s, rs in run.por_status().items()}
    assert c == {"confirmado": 11, "provavel": 1, "excecao": 2, "nao_identificado": 1}
    queue = {i for i, r in enumerate(run.resultados, 1) if r.status != "confirmado"}
    assert queue == {6, 7, 13, 15}          # o 6 (parcial) entra por decisão do autor; o briefing o confirmava


def test_credit_13_is_never_confirmed_and_names_no_customer_evidence(run):
    r = _res(run, 13)
    assert r.status == "provavel" and r.camada.startswith("L3b")
    assert [e.tipo for e in r.evidencias] == ["valor"]          # só valor; nenhuma evidência de identidade


def test_credit_6_is_partial_and_leaves_62500_open(run):
    r = _res(run, 6)
    assert (r.status, r.classe, r.diferenca) == ("excecao", "parcial", Decimal("-62500.00"))   # conservador: parcial nunca é confirmado
    assert run.ledger.states["protheus:NF 104560"].disponivel == Decimal("62500.00")


def test_credit_14_does_not_land_on_the_125k_title_and_says_why(run):
    r = _res(run, 14)
    assert r.titulo_ids == ("omie:FAT-2026-0335",)
    why = [d for d in r.descartados if "NF 104560" in d]
    assert why and "62.500,00" in why[0] and "125.000,00" in why[0]


def test_credit_7_exception_and_credit_10_juros(run):
    r7, r10 = _res(run, 7), _res(run, 10)
    assert (r7.status, r7.classe, r7.diferenca_pct) == ("excecao", "desconto", Decimal("-0.05"))
    assert (r10.status, r10.classe, r10.diferenca_pct) == ("confirmado", "juros", Decimal("0.02"))
    assert r10.aplicacoes[0].valor_aplicado == Decimal("22900.00")      # o excedente de 458 não baixa título


def test_credit_15_is_unidentified_even_though_the_payer_is_known(run):
    r = _res(run, 15)
    assert r.status == "nao_identificado" and "Padaria Vila Nova" in r.motivo and not r.aplicacoes


def test_graonobre_duplicate_detected_and_not_chargeable(run):
    assert [(d.a, d.b) for d in run.duplicatas] == [("omie:FAT-2026-0331", "protheus:NF 104580")]
    assert run.flags == {"omie:FAT-2026-0331": ["duplicata_suspeita:protheus:NF 104580"]}
    d = run.duplicatas[0]
    assert d.valor == Decimal("31250.00") and any("nosso_numero" in e.detalhe for e in d.evidencias)


def test_totals_and_partition_match_briefing(run, inputs):
    golden = load_golden(GOLDEN)["totais"]
    s = ledger_summary(run)
    assert str(s["listado"]) == golden["listado"] == "416150.50"
    assert str(s["devido_confirmado"]) == golden["devido"] == "70620.00"
    assert s["liquidado_confirmado"] + s["sob_decisao"] + s["duplicata_suspeita"] + s["devido_confirmado"] == s["listado"]
    # invariante de créditos
    creditos = sum(l.valor for l in inputs[1] if l.sentido == "C")
    assert sum(run.totais().values()) == creditos == Decimal("315808.50")
    assert len(run.debitos) == 3


def test_every_result_carries_status_evidence_reason_confidence(run):
    for r in run.resultados:
        assert r.motivo and isinstance(r.confianca, Decimal)
        if r.status != "nao_identificado" or r.evidencias:
            assert r.evidencias
        if r.status in ("confirmado", "provavel"):
            assert r.aplicacoes and r.evidencias
    assert all(not isinstance(v, float) for r in run.resultados for v in (r.valor, r.confianca))


def test_no_title_consumed_twice(run):
    for st in run.ledger.states.values():
        assert sum(m.valor + m.ajuste for m in st.movs) <= st.valor
    used = [a.titulo_id for r in run.resultados if r.status != "nao_identificado" for a in r.aplicacoes]
    assert len(used) == len(set(used))            # neste pacote nenhum título recebe 2 créditos


def test_reproducible_across_runs_and_input_order(inputs):
    base = [r.to_dict() for r in match(*inputs).resultados]
    assert [r.to_dict() for r in match(*inputs).resultados] == base
    rnd = random.Random(7)
    for _ in range(10):
        t, l = list(inputs[0]), list(inputs[1])
        rnd.shuffle(t), rnd.shuffle(l)
        assert [r.to_dict() for r in match(t, l).resultados] == base


def test_inputs_not_mutated(inputs):
    t, l = list(inputs[0]), list(inputs[1])
    match(t, l)
    assert t == inputs[0] and l == inputs[1]


def test_json_serializable_without_floats(run):
    s = json.dumps([r.to_dict() for r in run.resultados])
    assert "e-" not in s and json.loads(s)


def test_tolerance_not_approved_demotes_juros_to_probable(inputs):
    from dataclasses import replace
    run = match(*inputs, replace(load_config(), tolerance_approved=False))
    r10 = _res(run, 10)
    assert r10.status == "provavel" and "NÃO aprovada" in r10.motivo
    assert {s: len(v) for s, v in run.por_status().items()}["confirmado"] == 10
