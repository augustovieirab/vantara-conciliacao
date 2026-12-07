"""Harness de avaliação: métricas, casos adversariais (com a verdade declarada antes) e docs/limitacoes.md gerado."""

import hashlib
from dataclasses import replace
from decimal import Decimal

import pytest

from vantara.evaluation import avaliar, calcular, casos_arquivo, casos_matching, render_limitacoes
from vantara.evaluation import cases as cases_mod
from vantara.evaluation import run as run_mod
from vantara.evaluation.__main__ import main
from vantara.evaluation.metrics import Veredito, vereditos_dourado
from vantara.matching import load_config, match
from vantara.matching.report import load_golden

D = Decimal
GOLDEN = "golden/gabarito_briefing.yaml"


def V(status, titulos=(), verdade=("a",), deve=True, valor=100):
    return Veredito("x", D(valor), status, tuple(titulos), None if verdade is None else tuple(verdade), deve)


@pytest.fixture(scope="module")
def av(pack):
    return avaliar(pack)


# ------------------------------------------------------------------ métricas

def test_metric_definitions_on_hand_built_verdicts():
    m = calcular([V("confirmado", ["a"]),                                   # correto
                  V("confirmado", ["b"]),                                   # confirmado no título errado
                  V("confirmado", ["a"], verdade=None, deve=False),         # confirmou o que devia ir para a fila
                  V("excecao", [], deve=True),                              # devia confirmar e foi para a fila
                  V("provavel", ["a"], verdade=None, deve=False)])          # fila certa
    assert (m.creditos, m.confirmados, m.corretos, m.falsos_confirmados) == (5, 3, 1, 2)
    assert m.precisao == D("0.3333") and m.taxa_automatica == D("0.6000") and m.taxa_excecao == D("0.4000")
    assert m.cobertura == D("0.3333")                                       # 1 de 3 que deviam ser confirmados
    assert m.fila_por_status == {"provavel": 1, "excecao": 1, "nao_identificado": 0}


def test_precision_is_undefined_not_100_when_nothing_is_confirmed():
    m = calcular([V("excecao", verdade=None, deve=False)])
    assert m.precisao is None and m.taxa_automatica == 0 and m.taxa_excecao == 1


def test_golden_metrics_on_the_real_data_pack(av):
    m = av.m_dourado
    assert (m.creditos, m.confirmados, m.corretos, m.falsos_confirmados) == (15, 11, 11, 0)
    assert (m.precisao, m.taxa_automatica, m.taxa_excecao, m.cobertura) == (D("1"), D("0.7333"), D("0.2667"), D("1"))
    assert m.valor_automatico == D("230968.50")


def test_golden_divergence_from_the_briefing_is_declared(av):
    assert len(av.divergencias) == 1 and av.divergencias[0].startswith("#6")


def test_a_wrong_confirmation_in_a_real_run_lowers_precision(pack):
    base = avaliar(pack).run
    golden = load_golden(GOLDEN)
    i = next(k for k, r in enumerate(base.resultados) if r.status == "confirmado")
    base.resultados[i] = replace(base.resultados[i], aplicacoes=base.resultados[i].aplicacoes[:0] or ())
    m = calcular(vereditos_dourado(base, golden))
    assert m.falsos_confirmados == 1 and m.precisao < 1                  # a métrica enxerga o erro


def test_confirming_what_the_golden_sends_to_the_queue_counts_as_wrong(pack):
    run = avaliar(pack).run
    golden = load_golden(GOLDEN)
    i = next(k for k, r in enumerate(run.resultados) if r.status == "excecao")
    run.resultados[i] = replace(run.resultados[i], status="confirmado")
    assert calcular(vereditos_dourado(run, golden)).falsos_confirmados == 1


def test_missing_or_extra_credit_vs_golden_is_loud(pack):
    run = avaliar(pack).run
    golden = load_golden(GOLDEN)
    with pytest.raises(LookupError, match="não existe no extrato"):
        vereditos_dourado(replace(run, resultados=run.resultados[1:]), golden)
    with pytest.raises(LookupError, match="não estão no gabarito"):
        vereditos_dourado(run, {"creditos": golden["creditos"][1:]})


# ------------------------------------------------------------------ casos adversariais

def test_adversarial_outcomes_are_pinned(av):
    got = {r.id: r.situacao for r in av.adversariais}
    assert {k for k, v in got.items() if v == "falha conhecida"} == {"A4"}
    assert not [k for k, v in got.items() if v == "FALHA INESPERADA"]
    assert len(got) == 19 and len(casos_matching()) == 11 and len(casos_arquivo()) == 8


def test_every_requested_adversarial_family_is_present():
    grupos = {c.grupo for c in casos_matching()} | {c.grupo for c in casos_arquivo()}
    assert {"nome abreviado sem CNPJ", "mesmo valor, clientes diferentes", "pagamento agregado ambíguo",
            "coluna renomeada", "valor com ponto em vez de vírgula"} <= grupos


def test_e4_is_now_detected_not_misread(av):
    e4 = next(r for r in av.adversariais if r.id == "E4")
    assert e4.ok and e4.canal in ("rejeicao", "quarentena") and "ambíguo" in e4.obtido


def test_known_failures_are_real_and_silent(av):
    for r in av.falhas_conhecidas:
        assert r.canal == "silencioso" and r.conhecida
    a4 = next(r for r in av.adversariais if r.id == "A4")
    assert a4.veredito.falso_confirmado


def test_truth_is_declared_independently_of_the_engine():
    # a verdade é dado do caso; um caso com a verdade trocada tem de FALHAR (o oráculo não é o motor)
    c = casos_matching()[0]
    errado = replace(c, verdade=("protheus:NF2",))
    assert c.rodar().ok and not errado.rodar().ok


def test_a_regression_in_the_engine_would_be_caught(monkeypatch):
    real = cases_mod.match

    def confirma_o_primeiro_sempre(titulos, creditos, *a, **k):
        run = real(titulos, creditos, *a, **k)
        r = run.resultados[0]
        ap = real(titulos[:1], [creditos[0]]).resultados[0].aplicacoes
        run.resultados[0] = replace(r, status="confirmado", aplicacoes=ap or r.aplicacoes)
        return run
    monkeypatch.setattr(cases_mod, "match", confirma_o_primeiro_sempre)
    b1 = next(c for c in casos_matching() if c.id == "B1")
    assert not b1.rodar().ok                                              # histórico genérico não pode ser confirmado


def test_file_cases_detect_a_silent_misread(pack, monkeypatch):
    # se a rejeição de valor com ponto desaparecesse, E1 e E2 passariam a falhar
    import vantara.ingest.normalize as nz
    monkeypatch.setattr(nz, "_BR_NUM", __import__("re").compile(r"^[+-]?[\d.]+(?:,\d+)?$"))
    r = next(c for c in casos_arquivo() if c.id == "E1").rodar(pack)
    assert not r.ok and r.canal == "silencioso"


def test_renamed_column_cases_name_the_column(av):
    for r in av.adversariais:
        if r.grupo == "coluna renomeada" and r.id != "D4":
            assert r.ok and "coluna" in r.obtido


# ------------------------------------------------------------------ docs/limitacoes.md e CLI

def test_limitacoes_is_generated_from_the_run(av):
    md = render_limitacoes(av, "cmd")
    for needle in ("100,0%", "73,3%", "26,7%", "Divergência declarada do briefing", "#6", "R$ 1.850,00", "R$ 5.670,00", "R$ 14.820,00", "FAT-2026-0331",
                   "A4", "E4", "valor ambíguo", "não descobre sozinha", "REJEITADO NA INGESTÃO", av.hashes["03_extrato_bancario_jul2026.csv"][:12]):
        assert needle in md, needle
    for r in av.falhas_conhecidas + av.falhas_inesperadas:
        assert r.id in md
    assert md.count("| passou |") == sum(1 for r in av.adversariais if r.situacao == "passou")


def test_cli_writes_docs_reproducibly_and_never_touches_the_pack(pack, pack_hashes, tmp_path, capsys):
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    assert main(["--pack", str(pack), "--docs", str(a), "--json", str(tmp_path / "m.json")]) == 0
    assert main(["--pack", str(pack), "--docs", str(b)]) == 0
    # o comando impresso no cabeçalho difere só pelo nome do arquivo; o resto é idêntico
    norm = lambda p: [l for l in p.read_text(encoding="utf-8").splitlines() if not l.startswith("> Gerado por")]
    assert norm(a) == norm(b)
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in pack.iterdir() if p.is_file()} == pack_hashes
    assert '"precisao": "1.0000"' in (tmp_path / "m.json").read_text()


def test_cli_refuses_to_write_inside_the_pack(pack):
    assert main(["--pack", str(pack), "--docs", str(pack / "limitacoes.md")]) == 6
    assert not (pack / "limitacoes.md").exists()


def test_cli_fails_below_minimum_precision_and_on_unexpected_failures(pack, monkeypatch, capsys):
    assert main(["--pack", str(pack), "--min-precisao", "1.01"]) == 1
    real = run_mod.rodar_todos

    def com_falha(p):
        rs = real(p)
        return rs + [replace(rs[0], id="Z9", ok=False, conhecida=None)]
    monkeypatch.setattr(run_mod, "rodar_todos", com_falha)
    assert main(["--pack", str(pack)]) == 1
    assert "Z9" in capsys.readouterr().err


def test_cli_rejects_a_broken_pack(tmp_path, capsys):
    assert main(["--pack", str(tmp_path)]) == 2


# ------------------------------------------------------------------ o oráculo dos casos também é testado

def test_a_fila_case_fails_even_when_the_confirmation_would_be_correct():
    b3 = next(c for c in casos_matching() if c.id == "B3")               # o motor confirma NF1, e NF1 é a verdade
    assert b3.rodar().ok
    assert not replace(b3, deve="fila").rodar().ok                       # mas se o esperado é "fila", confirmar falha


def test_rejection_case_requires_the_right_column_name(pack):
    d1 = next(c for c in casos_arquivo() if c.id == "D1")
    assert d1.rodar(pack).ok
    from vantara.evaluation.cases import _julga_rejeicao
    assert not replace(d1, julgar=_julga_rejeicao("outra_coluna")).rodar(pack).ok


def test_reorder_case_fails_if_the_records_change(pack):
    d4 = next(c for c in casos_arquivo() if c.id == "D4")
    assert d4.rodar(pack).ok

    def reordena_e_corrompe(h, r):
        h2, r2 = d4.mutar(h, r)
        r2[0][h2.index("historico")] = "OUTRO TEXTO"
        return h2, r2
    assert not replace(d4, mutar=reordena_e_corrompe).rodar(pack).ok
