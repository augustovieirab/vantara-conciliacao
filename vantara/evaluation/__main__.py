"""python -m vantara.evaluation --pack <pasta> [--docs docs/limitacoes.md] [--json out.json] [--min-precisao 1.0]

Código de saída: 0 ok | 1 precisão abaixo do mínimo ou falha adversarial NÃO classificada como conhecida |
2 arquivo do data pack rejeitado | 6 destino de escrita dentro do data pack. Falhas conhecidas não derrubam, mas são listadas.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from ..ingest import IngestError
from . import avaliar, render_console, render_limitacoes


def _inside(p: Path, pack: Path) -> bool:
    p = p.resolve()
    return p == pack or pack in p.parents


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m vantara.evaluation")
    ap.add_argument("--pack", required=True)
    ap.add_argument("--golden")
    ap.add_argument("--config")
    ap.add_argument("--docs", help="onde gravar o limitacoes.md gerado")
    ap.add_argument("--json", dest="json_out", help="onde gravar as métricas em JSON")
    ap.add_argument("--min-precisao", default="1.0", help="precisão mínima dos confirmados no conjunto dourado")
    a = ap.parse_args(argv)
    pack = Path(a.pack).resolve()
    for dest in (a.docs, a.json_out):
        if dest and _inside(Path(dest), pack):
            print(f"DESTINO INVÁLIDO: {dest} está dentro do data pack, que é somente leitura.", file=sys.stderr)
            return 6
    try:
        av = avaliar(pack, a.golden, a.config)
    except IngestError as exc:
        print(f"REJEITADO NA INGESTÃO: {exc}", file=sys.stderr)
        return 2
    print(render_console(av))
    if a.docs:
        Path(a.docs).parent.mkdir(parents=True, exist_ok=True)
        Path(a.docs).write_text(render_limitacoes(av, "python -m vantara.evaluation " + " ".join(argv or sys.argv[1:])),
                                encoding="utf-8")
        print(f"\nescrito: {a.docs}")
    if a.json_out:
        Path(a.json_out).write_text(json.dumps({"dourado": av.m_dourado.to_dict(), "adversarial": av.m_adversarial.to_dict(),
                                                "total": av.m_total.to_dict(),
                                                "casos": [{"id": r.id, "situacao": r.situacao, "obtido": r.obtido,
                                                           "canal": r.canal} for r in av.adversariais]},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    prec = av.m_dourado.precisao
    if prec is None or prec < Decimal(a.min_precisao):
        print(f"FALHA: precisão dos confirmados {prec} < mínimo {a.min_precisao}", file=sys.stderr)
        return 1
    if av.falhas_inesperadas:
        print(f"FALHA: {len(av.falhas_inesperadas)} caso(s) adversarial(is) falharam sem estar marcados como conhecidos: "
              f"{[r.id for r in av.falhas_inesperadas]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
