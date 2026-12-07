"""python -m vantara.matching --pack <pasta do data pack> [--golden golden/gabarito_briefing.yaml] [--json]

Somente leitura (única escrita: o log local de chamadas ao LLM, quando a camada está ligada). Código de saída: 0 ok | 1 diferença contra o gabarito | 2 arquivo rejeitado na ingestão | 4 invariante violada.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..ingest import IngestError, ingest
from . import InvariantError, load_config, match
from .llm import CallLog, LLMConfigError, apply_llm, client_from_env
from .report import (compare_golden, divergencias_briefing, ledger_summary, load_golden, render_golden, render_results,
                     status_counts)
from .engine import brl

FILES = {"protheus": "01_contas_a_receber_protheus_jul2026.csv", "omie": "02_titulos_unidade_norte_omie_jul2026.csv",
         "itau_extrato": "03_extrato_bancario_jul2026.csv"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m vantara.matching")
    ap.add_argument("--pack", required=True, help="pasta com os 3 arquivos do data pack (somente leitura)")
    ap.add_argument("--config", help="config/matching.yaml alternativo")
    ap.add_argument("--golden", help="YAML do gabarito dourado para comparar")
    ap.add_argument("--json", action="store_true", help="imprime o resultado completo em JSON")
    ap.add_argument("--no-llm", action="store_true",
                    help="desliga a camada de LLM (zero chamada de rede); sem VANTARA_LLM_PROVIDER ela já fica desligada")
    ap.add_argument("--llm-log", help="log JSONL das chamadas ao LLM (padrão: $VANTARA_LLM_LOG ou logs/llm_calls.jsonl)")
    a = ap.parse_args(argv)
    pack = Path(a.pack)
    try:
        ing = {src: ingest(pack / name, src) for src, name in FILES.items()}
    except IngestError as exc:
        print(f"REJEITADO NA INGESTÃO: {exc}", file=sys.stderr)
        return 2
    quarantined = {s: len(r.quarantined) for s, r in ing.items() if r.quarantined}
    titulos = ing["protheus"].records + ing["omie"].records
    try:
        run = match(titulos, ing["itau_extrato"].records, load_config(a.config))
    except InvariantError as exc:
        print(f"INVARIANTE VIOLADA: {exc}", file=sys.stderr)
        return 4
    llm_line = "LLM: desligado (--no-llm)"
    report = None
    if not a.no_llm:
        try:
            client = client_from_env()
        except LLMConfigError as exc:
            print(f"CONFIGURAÇÃO DO LLM INVÁLIDA: {exc}", file=sys.stderr)
            return 2
        if client is None:
            llm_line = "LLM: desligado (VANTARA_LLM_PROVIDER não definido)"
        else:
            report = apply_llm(run, client, CallLog(a.llm_log))
            llm_line = (f"LLM: {report.provider}/{report.model}; {report.calls} chamada(s); "
                        f"resultados: {report.counts() or 'resíduo vazio'}")
    if a.json:
        print(json.dumps({"llm": llm_line, "resultados": [r.to_dict() for r in run.resultados],
                          "duplicatas": [d.to_dict() for d in run.duplicatas], "flags": run.flags,
                          "razao": {k: str(v) for k, v in ledger_summary(run).items()}}, ensure_ascii=False, indent=1))
        return 0
    print(render_results(run))
    print("\n" + llm_line)
    for o in (report.outcomes if report else []):
        print(f"  {o.credito_id}: {o.outcome} {o.detail}")
    print("\nstatus:", status_counts(run), "| valores:", {k: brl(v) for k, v in run.totais().items()})
    print("razão :", {k: brl(v) for k, v in ledger_summary(run).items()})
    for d in run.duplicatas:
        print(f"duplicata entre sistemas: {d.a} ↔ {d.b} ({brl(d.valor)}, venc. {d.vencimento}); flags: "
              f"{ {k: v for k, v in run.flags.items()} }")
    if quarantined:
        print(f"ATENÇÃO: linhas em quarentena na ingestão (fora do cálculo): {quarantined}")
    if a.golden:
        golden = load_golden(a.golden)
        rows = compare_golden(run, golden)
        print("\n" + render_golden(rows))
        for d in divergencias_briefing(golden):
            print("DIVERGÊNCIA DECLARADA DO BRIEFING:", d)
        return 0 if all(r.ok for r in rows) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
