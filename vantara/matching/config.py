"""Configuração do motor. Carregada de config/matching.yaml; valores monetários/percentuais em Decimal."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "matching.yaml"

_CONF_DEFAULT = {
    "l1_exact": "0.99", "l1_parcial": "0.90", "l2_cnpj": "0.95", "l3_name": "0.85", "l4_subset": "0.85",
    "l5_juros_cnpj": "0.85", "l5_juros_name": "0.60", "l5_desconto": "0.60",
    "l3b_value_only": "0.50", "ambiguous": "0.30", "none": "0.00",
}
_SCHEMA = {
    "tolerance": {"approved", "min_pct", "max_pct"},
    "partial": {"max_ratio", "confirm_with_nosso_numero"},
    "policy": {"auto_confirm_classes"},
    "subset": {"max_titles", "max_candidates"},
    "names": {"min_score", "min_tokens", "stopwords", "legal_suffixes", "historico_prefixes"},
    "confidence": set(_CONF_DEFAULT),
    "llm": {"min_confidence", "max_candidates", "max_calls", "accept_status", "confidence_cap"},
}
CLASSES = {"desconto", "juros", "parcial"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class MatchConfig:
    tolerance_approved: bool = True
    tol_min: Decimal = Decimal("-0.05")
    tol_max: Decimal = Decimal("0.02")
    partial_max_ratio: Decimal = Decimal("0.90")
    partial_confirm_with_nn: bool = False   # conservador por padrão: parcial vai para exceção (decisão do autor)
    auto_confirm_classes: tuple[str, ...] = ("juros",)
    subset_max_titles: int = 4
    subset_max_candidates: int = 20
    name_min_score: Decimal = Decimal("0.75")
    name_min_tokens: int = 2
    stopwords: tuple[str, ...] = ("DE", "DA", "DO", "DAS", "DOS", "E")
    legal_suffixes: tuple[str, ...] = ("LTDA", "ME", "EPP", "SA", "EIRELI", "SS", "MEI")
    historico_prefixes: tuple[str, ...] = ("TED RECEBIDA CNPJ", "TED RECEBIDA", "PIX RECEBIDO",
                                           "DEPOSITO NAO IDENTIFICADO", "LIQUIDACAO COBRANCA SIMPLES")
    confidence: dict[str, Decimal] = field(default_factory=lambda: {k: Decimal(v) for k, v in _CONF_DEFAULT.items()})
    llm_min_confidence: Decimal = Decimal("0.80")    # abaixo disso a sugestão do modelo é descartada
    llm_max_candidates: int = 5                      # mais que isso: não consulta (ambíguo demais para delegar)
    llm_max_calls: int = 50                          # teto de chamadas por execução
    llm_accept_status: str = "provavel"              # provavel | confirmado (só valor exato)
    llm_confidence_cap: Decimal = Decimal("0.70")    # a autoavaliação do modelo nunca passa deste valor no resultado


def _dec(v, where: str) -> Decimal:
    try:
        return Decimal(str(v))
    except InvalidOperation as exc:
        raise ConfigError(f"{where}: '{v}' não é um número decimal") from exc


def load_config(path: str | Path | None = None) -> MatchConfig:
    p = Path(path) if path else DEFAULT_PATH
    if not p.is_file():
        raise ConfigError(f"configuração não encontrada: {p}")
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ConfigError(f"{p}: deve ser um mapa YAML")
    unknown = set(doc) - set(_SCHEMA)
    if unknown:
        raise ConfigError(f"{p}: seções desconhecidas {sorted(unknown)}")
    for sec, body in doc.items():
        if not isinstance(body, dict):
            raise ConfigError(f"{p}: '{sec}' deve ser um mapa")
        bad = set(body) - _SCHEMA[sec]
        if bad:
            raise ConfigError(f"{p}: chaves desconhecidas em '{sec}': {sorted(bad)}")

    base = MatchConfig()
    t, pa, po, su, na, co, ll = (doc.get(k, {}) for k in ("tolerance", "partial", "policy", "subset", "names",
                                                          "confidence", "llm"))
    classes = tuple(po.get("auto_confirm_classes", base.auto_confirm_classes))
    if not set(classes) <= CLASSES:
        raise ConfigError(f"policy.auto_confirm_classes: use subconjunto de {sorted(CLASSES)}")
    cfg = MatchConfig(
        tolerance_approved=bool(t.get("approved", base.tolerance_approved)),
        tol_min=_dec(t.get("min_pct", base.tol_min), "tolerance.min_pct"),
        tol_max=_dec(t.get("max_pct", base.tol_max), "tolerance.max_pct"),
        partial_max_ratio=_dec(pa.get("max_ratio", base.partial_max_ratio), "partial.max_ratio"),
        partial_confirm_with_nn=bool(pa.get("confirm_with_nosso_numero", base.partial_confirm_with_nn)),
        auto_confirm_classes=classes,
        subset_max_titles=int(su.get("max_titles", base.subset_max_titles)),
        subset_max_candidates=int(su.get("max_candidates", base.subset_max_candidates)),
        name_min_score=_dec(na.get("min_score", base.name_min_score), "names.min_score"),
        name_min_tokens=int(na.get("min_tokens", base.name_min_tokens)),
        stopwords=tuple(na.get("stopwords", base.stopwords)),
        legal_suffixes=tuple(na.get("legal_suffixes", base.legal_suffixes)),
        historico_prefixes=tuple(sorted(na.get("historico_prefixes", base.historico_prefixes), key=len, reverse=True)),
        confidence={k: _dec(co.get(k, v), f"confidence.{k}") for k, v in _CONF_DEFAULT.items()},
        llm_min_confidence=_dec(ll.get("min_confidence", base.llm_min_confidence), "llm.min_confidence"),
        llm_max_candidates=int(ll.get("max_candidates", base.llm_max_candidates)),
        llm_max_calls=int(ll.get("max_calls", base.llm_max_calls)),
        llm_accept_status=str(ll.get("accept_status", base.llm_accept_status)),
        llm_confidence_cap=_dec(ll.get("confidence_cap", base.llm_confidence_cap), "llm.confidence_cap"),
    )
    if not (cfg.tol_min <= 0 <= cfg.tol_max):
        raise ConfigError("tolerance: min_pct deve ser <= 0 e max_pct >= 0")
    if not (0 < cfg.partial_max_ratio < 1):
        raise ConfigError("partial.max_ratio deve estar entre 0 e 1")
    if cfg.partial_max_ratio > 1 + cfg.tol_min:
        raise ConfigError("partial.max_ratio deve ser <= 1 + tolerance.min_pct (senão parcial e desconto se sobrepõem)")
    if not (0 < cfg.llm_min_confidence <= 1) or not (0 < cfg.llm_confidence_cap <= 1):
        raise ConfigError("llm.min_confidence e llm.confidence_cap devem estar em (0, 1]")
    if cfg.llm_accept_status not in ("provavel", "confirmado"):
        raise ConfigError("llm.accept_status deve ser 'provavel' ou 'confirmado'")
    if cfg.llm_max_candidates < 1 or cfg.llm_max_calls < 0:
        raise ConfigError("llm.max_candidates deve ser >= 1 e llm.max_calls >= 0")
    if cfg.subset_max_titles < 2:
        raise ConfigError("subset.max_titles deve ser >= 2")
    return cfg
