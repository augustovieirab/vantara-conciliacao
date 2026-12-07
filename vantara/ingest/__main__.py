"""CLI de leitura: python -m vantara.ingest <fonte|mapeamento.yaml> <arquivo> [--format summary|jsonl]

Só escreve em stdout/stderr. Código de saída: 0 limpo | 3 aceito COM linhas em quarentena | 2 arquivo rejeitado.
Linhas em quarentena SEMPRE aparecem na saída (stderr no modo jsonl).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from . import IngestError, ingest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m vantara.ingest")
    ap.add_argument("source", help="protheus | omie | itau_extrato, ou caminho de um YAML de mapeamento")
    ap.add_argument("path", help="arquivo de entrada (somente leitura)")
    ap.add_argument("--format", choices=["summary", "jsonl"], default="summary")
    ap.add_argument("--on-row-error", choices=["reject", "quarantine"], default=None,
                    help="sobrescreve o YAML: reject = 1 linha inválida rejeita o arquivo")
    args = ap.parse_args(argv)
    try:
        res = ingest(args.path, args.source, on_row_error=args.on_row_error)
    except IngestError as exc:
        print(f"REJEITADO: {exc}", file=sys.stderr)
        return 2
    if args.format == "jsonl":
        for r in res.records:
            print(json.dumps(r.to_dict(), ensure_ascii=False))
        for q in res.quarantined:
            print("QUARENTENA " + json.dumps(q.to_dict(), ensure_ascii=False), file=sys.stderr)
        return 3 if res.quarantined else 0
    print(f"fonte={res.source} tipo={res.kind} linhas_lidas={res.rows_read} registros={len(res.records)} "
          f"quarentena={len(res.quarantined)} encoding={res.encoding} separador={res.delimiter!r} "
          f"sha256={res.sha256[:12]}")
    if res.kind == "lancamento":
        print("sentidos:", dict(Counter(r.sentido for r in res.records)))
    for q in res.quarantined:
        print(f"QUARENTENA linha {q.line}: " + "; ".join(f"{e.field}: {e.message} [{e.value!r}]" for e in q.errors))
    for w in res.warnings:
        print(f"AVISO: {w}")
    return 3 if res.quarantined else 0


if __name__ == "__main__":
    raise SystemExit(main())
