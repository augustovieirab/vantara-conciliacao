"""Leituras do resultado do motor: tabela, partição do razão e comparação com o gabarito dourado."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import yaml

from .engine import MatchRun, brl, pct
from .models import CONFIRMADO, STATUSES

ZERO = Decimal("0.00")


def ledger_summary(run: MatchRun) -> dict[str, Decimal]:
    """Particiona o valor de TODOS os títulos listados; a soma das partes tem de fechar com o total."""
    parts = {"listado": ZERO, "liquidado_confirmado": ZERO, "sob_decisao": ZERO, "duplicata_suspeita": ZERO,
             "devido_confirmado": ZERO}
    for tid, st in run.ledger.states.items():
        parts["listado"] += st.valor
        parts["liquidado_confirmado"] += st.confirmado
        parts["sob_decisao"] += st.sob_decisao
        if any(f.startswith("duplicata_suspeita") for f in run.flags.get(tid, [])):
            parts["duplicata_suspeita"] += st.disponivel
        else:
            parts["devido_confirmado"] += st.disponivel
    check = (parts["liquidado_confirmado"] + parts["sob_decisao"] + parts["duplicata_suspeita"]
             + parts["devido_confirmado"])
    if check != parts["listado"]:
        raise AssertionError(f"partição do razão não fecha: {check} ≠ {parts['listado']}")
    return parts


def render_results(run: MatchRun) -> str:
    rows = [("#", "data", "valor", "status", "camada", "títulos", "diferença", "classe", "conf")]
    for i, r in enumerate(run.resultados, 1):
        d = "" if r.diferenca is None or r.diferenca == 0 else f"{brl(r.diferenca)} ({pct(r.diferenca_pct)})"
        rows.append((str(i), r.data.isoformat(), brl(r.valor), r.status, r.camada, ", ".join(r.titulo_ids) or "—",
                     d, r.classe or "", f"{r.confianca:.2f}"))
    widths = [max(len(row[c]) for row in rows) for c in range(len(rows[0]))]
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows)


@dataclass(frozen=True)
class GoldenRow:
    n: int
    data: str
    valor: str
    esperado: str
    obtido: str
    ok: bool
    detalhe: str


def load_golden(path: str | Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def compare_golden(run: MatchRun, golden: dict) -> list[GoldenRow]:
    by_key = {(r.data.isoformat(), str(r.valor)): r for r in run.resultados}
    rows: list[GoldenRow] = []
    seen = set()
    for g in golden["creditos"]:
        key = (g["data"], g["valor"])
        r = by_key.get(key)
        exp = f"{g['status']} {sorted(g['titulos']) or '—'}" + (f" [{g['classe']}]" if g.get("classe") else "")
        if r is None:
            rows.append(GoldenRow(g["n"], g["data"], g["valor"], exp, "(crédito não encontrado)", False, "ausente"))
            continue
        seen.add(key)
        got = f"{r.status} {sorted(r.titulo_ids) or '—'}" + (f" [{r.classe}]" if r.classe else "")
        problems = []
        if r.status != g["status"]:
            problems.append("status")
        if sorted(r.titulo_ids) != sorted(g["titulos"]):
            problems.append("títulos")
        if g.get("classe") and r.classe != g["classe"]:
            problems.append("classe")
        if "saldo_apos" in g:
            saldo = run.ledger.states[g["titulos"][0]].disponivel
            if str(saldo) != g["saldo_apos"]:
                problems.append(f"saldo_apos {saldo} ≠ {g['saldo_apos']}")
        for dup in g.get("duplicata_suspeita", []):
            if not any(f.startswith("duplicata_suspeita") for f in run.flags.get(dup, [])):
                problems.append(f"{dup} não marcado como duplicata")
        rows.append(GoldenRow(g["n"], g["data"], g["valor"], exp, got, not problems, ",".join(problems)))
    for key, r in by_key.items():
        if key not in seen:
            rows.append(GoldenRow(0, key[0], key[1], "(fora do gabarito)", f"{r.status}", False, "extra"))
    return rows


def render_golden(rows: list[GoldenRow]) -> str:
    out = [f"{'#':>2}  {'data':10}  {'valor':>10}  {'ok':3}  esperado  →  obtido"]
    for r in rows:
        out.append(f"{r.n:>2}  {r.data}  {r.valor:>10}  {'OK' if r.ok else 'DIF':3}  {r.esperado}  →  {r.obtido}"
                   + (f"   <<< {r.detalhe}" if not r.ok else ""))
    bad = [r for r in rows if not r.ok]
    out.append(f"\n{len(rows) - len(bad)}/{len(rows)} iguais ao gabarito; {len(bad)} diferença(s).")
    return "\n".join(out)


def divergencias_briefing(golden: dict) -> list[str]:
    """Créditos em que a regra do autor difere do briefing transcrito (`status_briefing`)."""
    return [f"#{g['n']} ({g['data']}, {g['valor']}): briefing diz {g['status_briefing']}, a regra do autor exige {g['status']}"
            for g in golden["creditos"] if g.get("status_briefing") and g["status_briefing"] != g["status"]]


def status_counts(run: MatchRun) -> dict[str, int]:
    return {s: len(rs) for s, rs in run.por_status().items()}


__all__ = ["ledger_summary", "render_results", "compare_golden", "render_golden", "load_golden", "status_counts",
           "GoldenRow", "CONFIRMADO", "STATUSES", "divergencias_briefing"]
