"""Saídas para CFO/analista: números contra o gabarito, invariante de totais (falha ruidosa) e formato dos CSV."""

import csv
import shutil
from dataclasses import replace
from decimal import Decimal

import pytest

from conftest import FILES
from helpers import C, T
from vantara.ingest import ingest
from vantara.matching import load_config, match
from vantara.matching.llm import CallLog, FunctionClient, apply_llm
from vantara.outputs import TotalsError, briefing, check_totals, fila_excecoes, nao_cobrar, summarize
from vantara.outputs.__main__ import main
from vantara.outputs.render import write_fila, write_nao_cobrar

D = Decimal


@pytest.fixture(scope="module")
def real(pack):
    ing = {s: ingest(pack / n, s) for s, n in FILES.items()}
    run = match(ing["protheus"].records + ing["omie"].records, ing["itau_extrato"].records)
    return run, ing["itau_extrato"].records


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


# ------------------------------------------------------------------ números do data pack

def test_briefing_numbers_match_the_case_golden(real):
    run, cr = real
    r = summarize(run, cr)
    assert (r.listado, r.devido) == (D("416150.50"), D("70620.00"))          # totais do briefing do case
    assert (r.n_titulos, r.n_com_dinheiro_confirmado, r.n_quitados, r.n_parciais) == (17, 12, 12, 0)
    assert (r.inv.n_conciliado, r.n_fila) == (11, 4)
    assert r.n_saldo_parcial == 1 and not r.parcial_automatico
    assert r.sob_decisao == D("83770.00") and r.duplicata == D("31250.00") and r.liquidado_confirmado == D("230510.50")
    assert r.devido_sem_pagamento + r.devido_saldo_parcial == r.devido
    assert r.devido_maximo == D("154390.00")
    inv = r.inv
    assert inv.total_creditos == inv.conciliado + inv.provavel + inv.nao_identificado == D("315808.50")


def test_briefing_text_states_the_invariant_and_the_numbers(real):
    run, cr = real
    md = briefing(summarize(run, cr, llm="Camada de linguagem desligada."), fila_excecoes(run))
    for needle in ("R$ 416.150,50", "R$ 70.620,00", "12 de 17", "**fecha** ✔", "R$ 315.808,50 (15)",
                   "Camada de linguagem desligada.", "A fila tem 5 caso(s): 4 créditos e 1 título duplicado"):
        assert needle in md, needle
    assert "ATENÇÃO" not in md                                  # sem quarentena, sem alarme


# ------------------------------------------------------------------ fila e "não cobrar"

def test_queue_has_one_row_per_case_with_action_evidence_and_reason(real, tmp_path):
    run, _ = real
    write_fila(tmp_path / "f.csv", fila_excecoes(run))
    rs = rows(tmp_path / "f.csv")
    assert [r["tipo_caso"] for r in rs].count("credito") == 4 and [r["tipo_caso"] for r in rs].count("titulo_duplicado") == 1
    assert len(rs) == 5 and [r["ordem"] for r in rs] == ["1", "2", "3", "4", "5"]
    for r in rs:
        assert r["acao_sugerida"] and r["motivo"] and r["evidencia"], r
    by = {r["id"]: r for r in rs}
    assert "Controller decide" in by["itau_extrato:9"]["acao_sugerida"] and by["itau_extrato:9"]["classe"] == "desconto"
    assert "apenas por valor" in by["itau_extrato:16"]["acao_sugerida"]
    assert "não baixar nenhum título" in by["itau_extrato:18"]["acao_sugerida"]
    assert not any(r["status"] == "confirmado" for r in rs)


def test_do_not_collect_list_has_receipt_for_every_row_and_only_paid_titles(real, tmp_path):
    run, _ = real
    write_nao_cobrar(tmp_path / "n.csv", nao_cobrar(run))
    rs = rows(tmp_path / "n.csv")
    assert len(rs) == 16                                          # 12 quitados + 3 em análise (inclui o parcial) + 1 duplicata
    assert {r["situacao"] for r in rs} == {"quitado", "em_analise", "duplicata"}
    for r in rs:
        assert r["cliente"] and r["titulo"] and r["comprovante"].startswith("extrato Itaú, linha"), r
    parcial = next(r for r in rs if r["titulo"] == "NF 104560")      # parcial: reservado, nunca confirmado sozinho
    assert (parcial["situacao"], parcial["pago_confirmado"], parcial["saldo_a_cobrar"]) == ("em_analise", "0.00", "62500.00")
    assert "segurar a cobrança" in parcial["observacao"]
    dup = next(r for r in rs if r["situacao"] == "duplicata")
    assert dup["titulo"] == "FAT-2026-0331" and dup["saldo_a_cobrar"] == "0.00" and "NF 104580" in dup["observacao"]
    assert "linha 11" in dup["comprovante"]                       # o comprovante é o do título gêmeo já pago
    titulos_pagos = {r["titulo"] for r in rs}
    devidos = [t.documento for t in (s.titulo for s in run.ledger.states.values()) if t.documento not in titulos_pagos]
    assert len(devidos) == 1                                       # só o único título sem nenhum pagamento fica de fora


def test_juros_payment_is_explained_in_the_list(real, tmp_path):
    run, _ = real
    nc = next(x for x in nao_cobrar(run) if x.titulo == "NF 104601")
    assert "juros" in nc.observacao and nc.confirmado == D("22900.00")


# ------------------------------------------------------------------ invariante de totais: falha ruidosa

def synthetic():
    ts = [T("NF1", 1000, nn="000000000001"), T("NF2", 700, cnpj="22222222222222", nome="Outro Ltda", linha=3)]
    cs = [C(2, 1000, "LIQ", nn="000000000001"), C(3, 333.33, "DEPOSITO NAO IDENTIFICADO", data="2026-07-16")]
    return match(ts, cs), cs


def test_invariant_closes_on_a_normal_run():
    run, cs = synthetic()
    assert check_totals(run, cs).soma == D("1333.33")


def test_dropped_credit_makes_the_invariant_fail_with_a_clear_message():
    run, cs = synthetic()
    run.resultados = run.resultados[:1]                          # o motor "perdeu" um crédito
    with pytest.raises(TotalsError, match=r"NÃO FECHA.*sem resultado no motor: \['itau_extrato:3'\].*diferença R\$ 333,33"):
        check_totals(run, cs)


def test_double_counted_credit_and_changed_amount_fail():
    run, cs = synthetic()
    run.resultados = run.resultados + [run.resultados[0]]
    with pytest.raises(TotalsError, match="repetido"):
        check_totals(run, cs)
    run, cs = synthetic()
    run.resultados[1] = replace(run.resultados[1], valor=D("300.00"))
    with pytest.raises(TotalsError, match=r"valor no extrato 333.33 ≠ valor no resultado 300.00"):
        check_totals(run, cs)


def test_unknown_status_and_extra_result_fail():
    run, cs = synthetic()
    run.resultados[0] = replace(run.resultados[0], status="sumido")
    with pytest.raises(TotalsError, match="status desconhecido"):
        check_totals(run, cs)
    run, cs = synthetic()
    with pytest.raises(TotalsError, match="sem crédito no extrato"):
        check_totals(run, cs[:1])


def test_devido_partition_does_not_false_alarm_on_partial_plus_reservation():
    # título de 10.000: 4.000 confirmados (parcial com nosso_numero) e 3.000 reservados a crédito provável
    ts = [T("NF1", 10000, nn="000000000001")]
    cs = [C(2, 4000, "LIQ", nn="000000000001"), C(3, 3000, "DEPOSITO NAO IDENTIFICADO", data="2026-07-16")]
    run = match(ts, cs)
    r = summarize(run, cs)
    assert r.listado == r.liquidado_confirmado + r.sob_decisao + r.duplicata + r.devido


def test_ledger_inconsistency_is_reported_as_totals_error(monkeypatch):
    import vantara.outputs.build as b
    run, cs = synthetic()
    monkeypatch.setattr(b, "ledger_summary", lambda r: (_ for _ in ()).throw(AssertionError("partição não fecha: 1 ≠ 2")))
    with pytest.raises(TotalsError, match="RAZÃO DE TÍTULOS NÃO FECHA"):
        summarize(run, cs)
    monkeypatch.undo()
    real_summary = b.ledger_summary
    monkeypatch.setattr(b, "ledger_summary", lambda r: {**real_summary(r), "devido_confirmado": D("1.00")})
    with pytest.raises(TotalsError, match="DEVIDO NÃO FECHA"):
        summarize(run, cs)


def test_cli_exits_5_and_writes_nothing_when_totals_do_not_close(pack, tmp_path, monkeypatch):
    import vantara.outputs.__main__ as m
    real_check = m.summarize

    def broken(run, cr, *a, **k):
        run.resultados = run.resultados[1:]
        return real_check(run, cr, *a, **k)
    monkeypatch.setattr(m, "summarize", broken)
    out = tmp_path / "out"
    assert main(["--pack", str(pack), "--out", str(out), "--no-llm"]) == 5
    assert not out.exists() or not any(out.iterdir())


# ------------------------------------------------------------------ CLI, segurança e reprodutibilidade

def test_cli_writes_three_files_is_reproducible_and_never_touches_inputs(pack, pack_hashes, tmp_path):
    out1, out2 = tmp_path / "a", tmp_path / "b"
    assert main(["--pack", str(pack), "--out", str(out1), "--no-llm"]) == 0
    assert main(["--pack", str(pack), "--out", str(out2), "--no-llm"]) == 0
    names = {"briefing_cfo.md", "fila_excecoes.csv", "nao_cobrar.csv"}
    assert {p.name for p in out1.iterdir()} == names
    for n in names:
        assert (out1 / n).read_bytes() == (out2 / n).read_bytes()
    assert {p.name: __import__("hashlib").sha256(p.read_bytes()).hexdigest()
            for p in pack.iterdir() if p.is_file()} == pack_hashes


def test_cli_refuses_to_write_inside_the_data_pack(pack, capsys):
    assert main(["--pack", str(pack), "--out", str(pack / "saidas")]) == 6
    assert not (pack / "saidas").exists()
    assert main(["--pack", str(pack), "--out", str(pack)]) == 6


def test_quarantined_rows_raise_a_loud_warning_and_exit_3(pack, tmp_path, capsys):
    p = tmp_path / "pack"
    p.mkdir()
    for n in FILES.values():
        shutil.copy(pack / n, p / n)
    with open(p / FILES["itau_extrato"], "a", encoding="utf-8") as f:
        f.write("32/13/2026;PIX RECEBIDO FANTASMA;;1.000,00;C\n")
    out = tmp_path / "out"
    assert main(["--pack", str(p), "--out", str(out), "--no-llm"]) == 3
    assert "números incompletos" in (out / "briefing_cfo.md").read_text(encoding="utf-8")
    assert any(r["tipo_caso"] == "linha_em_quarentena" for r in rows(out / "fila_excecoes.csv"))
    assert "quarentena" in capsys.readouterr().err


def test_csv_text_cannot_become_a_spreadsheet_formula(tmp_path):
    run = match([T("NF1", 1000)], [C(2, 999.99, "=HYPERLINK(\"http://x\")", data="2026-07-15"),
                                   C(3, 5, "-cmd|calc", data="2026-07-16")])
    write_fila(tmp_path / "f.csv", fila_excecoes(run))
    hist = {r["historico"] for r in rows(tmp_path / "f.csv")}
    assert all(h.startswith("'") for h in hist) and len(hist) == 2


def test_llm_suggestion_stays_in_the_queue_and_is_not_counted_as_conciliated(tmp_path):
    ts = [T("NF1", 5000, cnpj="11111111111111", nome="Padaria Vila Nova Ltda", nn="000000000001"),
          T("NF2", 5000, cnpj="22222222222222", nome="Padoca Central Ltda", nn="000000000002", linha=3)]
    cs = [C(2, 5000, "PIX RECEBIDO PADARIA V NOVA")]
    run = match(ts, cs)
    apply_llm(run, FunctionClient(lambda s, u: '{"titulo":"T1","confianca":0.95,"justificativa":"nome"}'),
              CallLog(tmp_path / "l.jsonl"))
    r = summarize(run, cs)
    assert (r.inv.n_conciliado, r.inv.n_provavel, r.n_fila) == (0, 1, 1)
    assert r.liquidado_confirmado == 0 and r.sob_decisao == D("5000.00")
    assert "Analista revisa a sugestão do modelo" in fila_excecoes(run)[0].acao_sugerida


def test_briefing_survives_an_empty_period_and_counts_every_kind_of_queue_case():
    from vantara.outputs.build import Invariant, Resumo, CasoFila
    from vantara.outputs.render import _casos, _d
    assert _d("") == "—" and _d("2026-07-10") == "10/07/2026"
    z = D("0.00")
    inv = Invariant(z, 0, z, 0, z, 0, z, 0, z, 0)
    r = Resumo(inv, z, 0, z, z, z, z, z, z, 0, 0, 0, 0, 0, 0, 0, z, ("", ""))
    md = briefing(r, [])
    assert "— a —" in md and "A fila tem 0 caso(s): nenhum" in md
    mk = lambda t: CasoFila(t, "i", "", z, "", "s", "", "a", "m", "e", "", "", "", "")
    assert _casos([mk("credito"), mk("credito"), mk("titulo_duplicado"), mk("linha_em_quarentena"),
                   mk("linha_em_quarentena")]) == "2 créditos, 1 título duplicado e 2 linhas em quarentena"
    assert _casos([mk("linha_em_quarentena")]) == "1 linha em quarentena"


def test_quarantine_cases_are_counted_in_the_queue_sentence(pack, tmp_path):
    import shutil
    p = tmp_path / "pack"; p.mkdir()
    for n in FILES.values():
        shutil.copy(pack / n, p / n)
    with open(p / FILES["itau_extrato"], "a", encoding="utf-8") as f:
        f.write("32/13/2026;PIX RECEBIDO FANTASMA;;1.000,00;C\n")
    out = tmp_path / "out"
    main(["--pack", str(p), "--out", str(out), "--no-llm"])
    assert "A fila tem 6 caso(s): 4 créditos, 1 título duplicado e 1 linha em quarentena" in (out / "briefing_cfo.md").read_text(encoding="utf-8")
