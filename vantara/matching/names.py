"""Normalização e comparação de nomes. Determinística, sem biblioteca de similaridade.

O pagador no extrato vem truncado em 20 caracteres e abreviado ("COM ALIME" = "Comercio de Alimentos"), então a
comparação é por PREFIXO de token, sem ordem, e o nome sozinho nunca basta: sempre exige valor (ver engine).
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from .config import MatchConfig


def fold(text: str) -> str:
    s = unicodedata.normalize("NFKD", text)
    return "".join(c for c in s if not unicodedata.combining(c)).upper()


def _raw_tokens(text: str) -> list[str]:
    s = fold(text)
    for variant in ("S/A", "S.A.", "S.A"):
        s = s.replace(variant, "SA")
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    return s.split()


def payer_text(historico: str, cfg: MatchConfig) -> str:
    """Remove o texto do meio de pagamento ("PIX RECEBIDO ...") e devolve só o que identifica o pagador."""
    s = fold(historico).strip()
    for prefix in cfg.historico_prefixes:          # já ordenados do mais longo para o mais curto
        if s.startswith(prefix):
            return s[len(prefix):].strip()
    return s


def title_tokens(name: str, cfg: MatchConfig) -> list[str]:
    drop = set(cfg.stopwords) | set(cfg.legal_suffixes)
    return [t for t in _raw_tokens(name) if t not in drop and not t.isdigit()]


def payer_tokens(payer: str, cfg: MatchConfig) -> list[str]:
    toks = [t for t in _raw_tokens(payer) if t not in cfg.stopwords and not t.isdigit()]
    toks = [t for t in toks if t not in cfg.legal_suffixes]
    # o banco corta no meio da palavra: "LT" (LTDA), "EI" (EIRELI). Só o último token pode ser cortado.
    if toks and len(toks[-1]) >= 2 and any(s.startswith(toks[-1]) for s in cfg.legal_suffixes):
        toks = toks[:-1]
    return toks


def name_match(p_tokens: list[str], t_tokens: list[str]) -> tuple[Decimal, list[tuple[str, str]]]:
    """Cada token do pagador tem de ser igual a, ou prefixo de, um token distinto do cadastro (ordem livre)."""
    used: set[int] = set()
    pairs: list[tuple[str, str]] = []
    for i, c in enumerate(p_tokens):
        minlen = 1 if i == len(p_tokens) - 1 else 2          # só o último token pode vir truncado a 1 letra
        idx = next((j for j, t in enumerate(t_tokens) if j not in used and t == c), None)
        if idx is None and len(c) >= minlen:
            idx = next((j for j, t in enumerate(t_tokens) if j not in used and t.startswith(c)), None)
        if idx is not None:
            used.add(idx)
            pairs.append((c, t_tokens[idx]))
    score = Decimal(len(pairs)) / Decimal(len(p_tokens)) if p_tokens else Decimal(0)
    return score, pairs
