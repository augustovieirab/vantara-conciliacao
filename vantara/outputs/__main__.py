"""python -m vantara.outputs --pack <pasta> --out <pasta de saída> [--no-llm]

Gera briefing_cfo.md, fila_excecoes.csv e nao_cobrar.csv. Lê o data pack (somente leitura) e se recusa a escrever
dentro dele. Se a invariante de totais não fechar, não escreve nada.
Código de saída: 0 ok | 2 arquivo rejeitado ou LLM mal configurado | 3 ok mas com linhas em quarentena
| 4 invariante do motor violada | 5 invariante de totais não fecha | 6 destino inválido.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..ingest import IngestError, ingest
from ..matching import InvariantError, load_config, match
from ..matching.__main__ import FILES
from ..matching.llm import CallLog, LLMConfigError, apply_llm, client_from_env
from . import TotalsError, briefing, fila_excecoes, nao_cobrar, summarize, write_fila, write_nao_cobrar


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m vantara.outputs")
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True, help="pasta de saída (criada se não existir; nunca dentro do --pack)")
    ap.add_argument("--config")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--llm-log")
    a = ap.parse_args(argv)
    pack, out = Path(a.pack).resolve(), Path(a.out).resolve()
    if out == pack or pack in out.parents:
        print(f"DESTINO INVÁLIDO: {out} está dentro do data pack, que é somente leitura.", file=sys.stderr)
        return 6
    try:
        ing = {s: ingest(pack / n, s) for s, n in FILES.items()}
    except IngestError as exc:
        print(f"REJEITADO NA INGESTÃO: {exc}", file=sys.stderr)
        return 2
    quarentena = {s: len(r.quarantined) for s, r in ing.items() if r.quarantined}
    try:
        run = match(ing["protheus"].records + ing["omie"].records, ing["itau_extrato"].records, load_config(a.config))
    except InvariantError as exc:
        print(f"INVARIANTE VIOLADA: {exc}", file=sys.stderr)
        return 4
    llm = "Camada de linguagem desligada nesta execução (--no-llm): resultado 100% determinístico."
    if not a.no_llm:
        try:
            client = client_from_env()
        except LLMConfigError as exc:
            print(f"CONFIGURAÇÃO DO LLM INVÁLIDA: {exc}", file=sys.stderr)
            return 2
        if client is None:
            llm = "Camada de linguagem não configurada (VANTARA_LLM_PROVIDER ausente): resultado 100% determinístico."
        else:
            rep = apply_llm(run, client, CallLog(a.llm_log))
            llm = (f"Camada de linguagem ligada ({rep.provider}/{rep.model}): {rep.calls} chamada(s); "
                   f"resultados {rep.counts() or 'resíduo vazio'}. Sugestões aceitas ficam como provável.")
    try:
        resumo = summarize(run, ing["itau_extrato"].records, quarentena, llm)
    except TotalsError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 5
    fila = fila_excecoes(run, {s: r.quarantined for s, r in ing.items() if r.quarantined})
    out.mkdir(parents=True, exist_ok=True)
    (out / "briefing_cfo.md").write_text(briefing(resumo, fila), encoding="utf-8")
    write_fila(out / "fila_excecoes.csv", fila)
    write_nao_cobrar(out / "nao_cobrar.csv", nao_cobrar(run))
    print(f"ok: {out}/briefing_cfo.md, fila_excecoes.csv ({len(fila)} casos), nao_cobrar.csv")
    if quarentena:
        print(f"ATENÇÃO: linhas em quarentena fora dos totais: {quarentena}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
