"""Regras duras e casos adversariais do motor, com dados sintéticos."""

from dataclasses import replace
from decimal import Decimal

import pytest

from helpers import C, D, T
from vantara.matching import ConfigError, check_invariants, load_config, match
from vantara.matching.config import MatchConfig

NN = "000000000001"
NN2 = "000000000002"
CNPJ = "11111111111111"


def run(titulos, creditos, **cfg):
    base = load_config()
    return match(titulos, creditos, replace(base, **cfg) if cfg else base)


def one(r):
    assert len(r.resultados) == 1
    return r.resultados[0]


# ---------------------------------------------------------------- título nunca é consumido duas vezes

def test_same_nosso_numero_twice_second_credit_is_exception(  ):
    r = run([T("NF1", 1000, nn=NN)],
            [C(2, 1000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-10"),
             C(3, 1000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-12")])
    a, b = r.resultados
    assert (a.status, b.status) == ("confirmado", "excecao") and "duplicidade" in b.motivo
    assert not b.aplicacoes
    assert len(r.ledger.states["protheus:NF1"].movs) == 1


def test_second_identical_pix_is_not_matched_to_the_already_paid_title():
    r = run([T("NF1", 1000)], [C(2, 1000, data="2026-07-10"), C(3, 1000, data="2026-07-11")])
    assert [x.status for x in r.resultados] == ["confirmado", "nao_identificado"]


def test_partial_then_remaining_balance_is_the_reference_for_the_next_credit():
    t = [T("NF1", 10000, nn=NN)]
    r = run(t, [C(2, 4000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-10"),
                C(3, 6000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-12")])
    # conservador (padrão): o 1º parcial vai para exceção; o 2º fecharia o título sobre uma reserva não decidida
    assert [x.status for x in r.resultados] == ["excecao", "excecao"]
    assert "ainda não confirmado" in r.resultados[1].motivo
    assert r.ledger.states["protheus:NF1"].confirmado == 0 and r.ledger.states["protheus:NF1"].sob_decisao == Decimal("10000.00")
    assert r.resultados[1].aplicacoes[0].saldo_antes == Decimal("6000.00")


def test_partial_then_remaining_balance_when_controller_authorized_partial_confirmation():
    t = [T("NF1", 10000, nn=NN)]
    r = run(t, [C(2, 4000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-10"),
                C(3, 6000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-12")], partial_confirm_with_nn=True)
    assert [x.status for x in r.resultados] == ["confirmado", "confirmado"]
    assert r.ledger.states["protheus:NF1"].disponivel == 0
    assert r.resultados[1].aplicacoes[0].saldo_antes == Decimal("6000.00")


# ---------------------------------------------------------------- tolerância: fronteiras exatas

@pytest.mark.parametrize("valor,status,classe", [
    ("10200.00", "confirmado", "juros"),          # +2,00% inclusive
    ("10200.01", "excecao", None),                # +2,01%: fora
    ("9500.00", "excecao", "desconto"),           # -5,00% inclusive na faixa, mas desconto é decisão humana
    ("9499.99", "excecao", None),                 # -5,01%: fora
    ("5000.00", "excecao", None),                 # 50% sem nosso_numero: nunca vira "parcial" confirmado
])
def test_tolerance_boundaries_with_cnpj_anchor(valor, status, classe):
    res = one(run([T("NF1", 10000)], [C(2, valor, "PIX RECEBIDO " + CNPJ, cnpj=CNPJ)]))
    assert (res.status, res.classe) == (status, classe)
    if res.classe is None:
        assert res.status != "confirmado"


@pytest.mark.parametrize("valor,status,classe", [
    ("5000.00", "excecao", "parcial"),             # conservador: parcial nunca é confirmado sozinho
    ("9000.00", "excecao", "parcial"),             # 90% inclusive
    ("9100.00", "excecao", "fora_da_tolerancia"),  # entre 90% e 95%: nem parcial nem tolerância
    ("9499.99", "excecao", "fora_da_tolerancia"),
    ("9500.00", "excecao", "desconto"),
    ("10200.00", "confirmado", "juros"),
    ("10200.01", "excecao", "excedente"),
])
def test_nosso_numero_anchor_classification(valor, status, classe):
    res = one(run([T("NF1", 10000, nn=NN)], [C(2, valor, "LIQUIDACAO COBRANCA SIMPLES", nn=NN)]))
    assert (res.status, res.classe) == (status, classe)


@pytest.mark.parametrize("valor", ["5000.00", "9000.00"])
def test_partial_is_confirmed_only_when_explicitly_enabled(valor):
    res = one(run([T("NF1", 10000, nn=NN)], [C(2, valor, "LIQUIDACAO COBRANCA SIMPLES", nn=NN)], partial_confirm_with_nn=True))
    assert (res.status, res.classe) == ("confirmado", "parcial")


def test_partial_default_is_conservative():
    assert load_config().partial_confirm_with_nn is False
    assert MatchConfig.__dataclass_fields__["partial_confirm_with_nn"].default is False   # o código sozinho também é conservador


def test_out_of_tolerance_is_never_confirmed_even_with_strong_key():
    res = one(run([T("NF1", 10000, nn=NN)], [C(2, 9300, "LIQUIDACAO COBRANCA SIMPLES", nn=NN)]))
    assert res.status == "excecao" and not res.aplicacoes        # nenhum título é reservado


def test_juros_with_name_only_is_probable_not_confirmed():
    res = one(run([T("NF1", 10000)], [C(2, 10200)]))
    assert (res.status, res.classe) == ("provavel", "juros")


def test_tolerance_not_approved_never_confirms_a_difference():
    res = one(run([T("NF1", 10000)], [C(2, 10200, "PIX RECEBIDO " + CNPJ, cnpj=CNPJ)], tolerance_approved=False))
    assert res.status == "provavel" and "NÃO aprovada" in res.motivo


def test_desconto_can_be_authorized_by_policy_but_only_inside_tolerance():
    cfg = dict(auto_confirm_classes=("juros", "desconto"))
    ok = one(run([T("NF1", 10000)], [C(2, 9500, "PIX RECEBIDO " + CNPJ, cnpj=CNPJ)], **cfg))
    no = one(run([T("NF1", 10000)], [C(2, 9499, "PIX RECEBIDO " + CNPJ, cnpj=CNPJ)], **cfg))
    assert ok.status == "confirmado" and ok.aplicacoes[0].ajuste == Decimal("500.00")
    assert no.status == "excecao"


# ---------------------------------------------------------------- soma de subconjunto (L4)

def _three(cnpj=CNPJ):
    return [T("A", 100, cnpj=cnpj), T("B", 200, cnpj=cnpj), T("C", 300, cnpj=cnpj)]


def test_subset_of_three_titles_unique_combination_confirmed():
    res = one(run(_three(), [C(2, 600)]))
    assert res.status == "confirmado" and res.camada.startswith("L4") and len(res.aplicacoes) == 3


def test_subset_limit_is_configurable_and_respected():
    assert one(run(_three(), [C(2, 600)], subset_max_titles=2)).status != "confirmado"
    assert one(run(_three(), [C(2, 600)], subset_max_titles=3)).status == "confirmado"


def test_ambiguous_subsets_are_an_exception_not_a_guess():
    ts = [T("A", 100), T("B", 200), T("C", 300), T("D", 400)]
    res = one(run(ts, [C(2, 500)]))                       # A+D e B+C
    assert res.status == "excecao" and "2 combinações" in res.motivo and not res.aplicacoes


def test_too_many_candidates_skips_subset_and_says_so():
    res = one(run(_three(), [C(2, 600)], subset_max_candidates=2))
    assert res.status != "confirmado" and any("NÃO tentada" in d for d in res.descartados)


def test_subset_never_mixes_customers():
    ts = [T("A", 100, cnpj="11111111111111"), T("B", 200, cnpj="22222222222222", nome="Outro Cliente Ltda")]
    assert one(run(ts, [C(2, 300)])).status != "confirmado"


# ---------------------------------------------------------------- duplicata entre sistemas (L6)

def _pair(venc2="2026-07-20"):
    return [T("NF9", 5000, nn=NN, venc="2026-07-20"),
            T("FAT-9", 5000, fonte="omie", nome="CLIENTE ALFA LTDA", venc=venc2)]


def test_duplicate_pair_detected_only_across_systems_with_same_cnpj_value_and_due_date():
    assert len(run(_pair(), []).duplicatas) == 1
    assert run(_pair("2026-07-21"), []).duplicatas == []
    same_source = [T("A", 5000, venc="2026-07-20"), T("B", 5000, venc="2026-07-20")]
    assert run(same_source, []).duplicatas == []


def test_credit_matching_both_twins_is_an_exception_naming_the_duplicate():
    res = one(run(_pair(), [C(2, 5000, "PIX RECEBIDO " + CNPJ, cnpj=CNPJ)]))
    assert res.status == "excecao" and "DUPLICATA" in res.motivo and not res.aplicacoes


def test_after_one_twin_is_settled_the_other_is_blocked_from_automatic_matching():
    r = run(_pair(), [C(2, 5000, "LIQUIDACAO COBRANCA SIMPLES", nn=NN, data="2026-07-10"),
                      C(3, 5000, data="2026-07-12")])
    assert r.resultados[0].status == "confirmado"
    second = r.resultados[1]
    assert second.status == "excecao" and "possível duplicata" in second.motivo
    assert r.flags == {"omie:FAT-9": ["duplicata_suspeita:protheus:NF9"]}


# ---------------------------------------------------------------- só valor e nomes

def test_value_only_is_probable_when_unique_and_exception_when_ambiguous():
    ts = [T("A", 777, cnpj="11111111111111"), T("B", 888, cnpj="22222222222222", nome="Outro Ltda")]
    assert one(run(ts, [C(2, 777, "DEPOSITO NAO IDENTIFICADO")])).status == "provavel"
    ts2 = ts + [T("C", 777, cnpj="33333333333333", nome="Terceiro Ltda")]
    assert one(run(ts2, [C(2, 777, "DEPOSITO NAO IDENTIFICADO")])).status == "excecao"


def test_named_payer_never_falls_back_to_value_only_on_someone_elses_title():
    ts = [T("A", 777, nome="Cliente Alfa Ltda")]
    res = one(run(ts, [C(2, 777, "PIX RECEBIDO FULANO DE TAL COMERCIO")]))
    assert res.status == "nao_identificado"


def test_false_friend_name_does_not_confirm_on_the_wrong_customer():
    ts = [T("NF1", 7100, cnpj="11111111111111", nome="Rede Sabor & Cia Ltda"),
          T("NF2", 7430, cnpj="22222222222222", nome="Sabor Express Delivery ME")]
    res = one(run(ts, [C(2, 7430, "PIX RECEBIDO SABOR CIA")]))
    assert res.status != "confirmado" and "NF2" not in "".join(res.titulo_ids)


def test_cnpj_not_in_portfolio_is_noted_and_not_guessed():
    res = one(run([T("NF1", 1000)], [C(2, 1000, "PIX RECEBIDO 99999999999999", cnpj="99999999999999")]))
    assert res.status == "nao_identificado" and any("não consta na carteira" in d for d in res.descartados)


def test_two_customers_with_similar_names_and_same_value_is_ambiguous():
    ts = [T("NF1", 3200, cnpj="11111111111111", nome="Padaria Vila Nova Ltda"),
          T("NF2", 3200, cnpj="22222222222222", nome="Padaria Vila Nova Sul Ltda")]
    res = one(run(ts, [C(2, 3200, "PIX RECEBIDO PADARIA VILA NOVA LT")]))
    assert res.status == "excecao" and "2 títulos candidatos" in res.motivo


def test_LIMIT_name_plus_unique_value_can_confirm_the_wrong_customer():
    """Limite conhecido da L3: se o pagador real tem nome parecido com outro cliente e SÓ o outro tem título com
    aquele valor, o motor confirma o outro. Nome nunca basta sozinho; a defesa é o valor único, que aqui falha."""
    ts = [T("NF1", 5000, cnpj="11111111111111", nome="Padaria Vila Nova Ltda"),
          T("NF2", 3200, cnpj="22222222222222", nome="Padaria Vila Nova Sul Ltda")]
    res = one(run(ts, [C(2, 3200, "PIX RECEBIDO PADARIA VILA NOVA LT")]))     # quem pagou foi a Vila Nova (5000)?
    assert res.status == "confirmado" and res.titulo_ids == ("protheus:NF2",)


def test_debits_are_ignored_and_counted():
    r = run([T("NF1", 1000)], [C(2, 1000), C(3, 50, "TARIFA PIX", sentido="D")])
    assert len(r.resultados) == 1 and len(r.debitos) == 1


def test_no_credits_or_no_titles_do_not_crash():
    assert run([], []).resultados == []
    assert one(run([], [C(2, 100)])).status == "nao_identificado"


def test_invariant_checker_catches_a_forged_confirmation():
    r = run([T("NF1", 10000)], [C(2, 9300, "PIX RECEBIDO " + CNPJ, cnpj=CNPJ)])
    forged = replace(r.resultados[0], status="confirmado", classe="desconto", diferenca=Decimal("-700"),
                     diferenca_pct=Decimal("-0.07"), aplicacoes=(object(),))
    r.resultados[0] = forged
    from vantara.matching import InvariantError
    with pytest.raises(InvariantError):
        check_invariants(r)


# ---------------------------------------------------------------- configuração

@pytest.mark.parametrize("body,match_", [
    ("secao_nova: {a: 1}\n", "seções desconhecidas"),
    ("tolerance: {approved: true, foo: 1}\n", "chaves desconhecidas"),
    ("tolerance: {min_pct: '0.01'}\n", "min_pct deve ser <= 0"),
    ("partial: {max_ratio: '0.99'}\n", "se sobrepõem"),
    ("policy: {auto_confirm_classes: [parcial, magia]}\n", "subconjunto"),
    ("subset: {max_titles: 1}\n", "max_titles"),
    ("tolerance: {max_pct: 'abc'}\n", "não é um número"),
])
def test_invalid_config_is_rejected(tmp_path, body, match_):
    p = tmp_path / "m.yaml"
    p.write_text(body)
    with pytest.raises(ConfigError, match=match_):
        load_config(p)


def test_default_config_file_loads_with_decimal_values():
    c = load_config()
    assert isinstance(c, MatchConfig) and c.tol_min == Decimal("-0.05") and c.tol_max == Decimal("0.02")
    assert all(isinstance(v, Decimal) for v in c.confidence.values())


# ---------------------------------------------------------------- defesa em profundidade (mutantes que sobreviveram)

def test_ledger_itself_refuses_to_overspend_a_title():
    from vantara.matching.models import Ledger, LedgerError
    led = Ledger([T("NF1", 1000)])
    led.apply("protheus:NF1", "c1", "confirmado", D("600.00"))
    with pytest.raises(LedgerError, match="excede o saldo"):
        led.apply("protheus:NF1", "c2", "provavel", D("600.00"))
    with pytest.raises(LedgerError):
        led.apply("protheus:NF1", "c3", "confirmado", D("0"))
    assert led.states["protheus:NF1"].disponivel == D("400.00")


def test_partial_is_only_confirmable_with_nosso_numero_at_the_policy_level():
    from vantara.matching.engine import Engine
    assert Engine([T("NF1", 1000)], [], load_config())._policy("parcial", "nn")[0] == "excecao"     # padrão conservador
    eng = Engine([T("NF1", 1000)], [], replace(load_config(), partial_confirm_with_nn=True))
    assert eng._policy("parcial", "nn")[0] == "confirmado"
    assert eng._policy("parcial", "cnpj")[0] == "excecao"
    assert eng._policy("parcial", "nome")[0] == "excecao"
    for k in ("excedente", "fora_da_tolerancia"):
        assert all(eng._policy(k, a)[0] == "excecao" for a in ("nn", "cnpj", "nome"))
