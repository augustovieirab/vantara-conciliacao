"""Carrega e valida o YAML de mapeamento de colunas de uma fonte.

Formato:

    source: protheus            # nome da fonte (aparece em mensagens e em `fonte` de cada registro)
    kind: titulo                # titulo | lancamento  (define o schema canônico)
    encoding: auto              # auto | utf-8 | cp1252 | ...
    delimiter: auto             # auto | ";" | "," | "\\t" | "|"
    strict_extra_columns: false # true = coluna não mapeada rejeita o arquivo; false = só avisa
    on_row_error: reject        # reject = 1 linha inválida rejeita o arquivo | quarantine = a linha vai para
                                # result.quarantined (com os motivos) e as demais seguem
    max_quarantine_ratio: 0.1   # em quarentena, acima desta fração de linhas o arquivo inteiro é rejeitado
                                # (formato trocado em massa não pode virar "quarentena de tudo")
    fields:
      <campo_canonico>:
        column: <coluna no arquivo>
        type: text|code|cnpj|cnpj_in_text|decimal_br|decimal_us|date_br|date_iso|enum
        required: true          # false = célula vazia vira None (a COLUNA continua obrigatória no cabeçalho)
        length: 12              # só type=code
        non_negative: true      # só decimal_*
        values: [C, D]          # só type=enum
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from .errors import MappingConfigError
from .schema import KINDS, canonical_fields, required_canonical_fields

TYPES = {"text", "code", "cnpj", "cnpj_in_text", "decimal_br", "decimal_us", "date_br", "date_iso", "enum"}
_TOP_KEYS = {"source", "kind", "encoding", "delimiter", "strict_extra_columns", "fields",
             "on_row_error", "max_quarantine_ratio"}
ROW_ERROR_MODES = ("reject", "quarantine")
_FIELD_KEYS = {"column", "type", "required", "length", "non_negative", "values"}
_VALID_DELIMS = {",", ";", "\t", "|"}


@dataclass(frozen=True)
class FieldSpec:
    canonical: str
    column: str
    type: str
    required: bool = True
    length: int | None = None
    non_negative: bool = False
    values: tuple[str, ...] = ()


@dataclass(frozen=True)
class Mapping:
    source: str
    kind: str
    encoding: str
    delimiter: str
    strict_extra_columns: bool
    fields: tuple[FieldSpec, ...]
    path: str = ""
    on_row_error: str = "reject"            # reject | quarantine
    max_quarantine_ratio: float = 0.1       # acima disso o arquivo todo é rejeitado mesmo em quarentena

    @property
    def columns(self) -> list[str]:
        seen: list[str] = []
        for f in self.fields:
            if f.column not in seen:
                seen.append(f.column)
        return seen


def default_mapping_dir() -> Path:
    env = os.environ.get("VANTARA_MAPPING_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "config" / "mappings"


def load_mapping(source_or_path: str | Path) -> Mapping:
    """Aceita o nome de uma fonte ('protheus') ou o caminho de um YAML."""
    p = Path(source_or_path)
    if not (p.suffix in {".yaml", ".yml"} or p.exists()):
        p = default_mapping_dir() / f"{source_or_path}.yaml"
    if not p.is_file():
        raise MappingConfigError(f"Mapeamento não encontrado: {p}")
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise MappingConfigError(f"{p}: YAML inválido: {exc}") from exc
    return _validate(doc, str(p))


def _fail(path: str, msg: str):
    raise MappingConfigError(f"{path}: {msg}")


def _validate(doc, path: str) -> Mapping:
    if not isinstance(doc, dict):
        _fail(path, "o arquivo deve ser um mapa YAML")
    unknown = set(doc) - _TOP_KEYS
    if unknown:
        _fail(path, f"chaves desconhecidas no topo: {sorted(unknown)}")
    for k in ("source", "kind", "fields"):
        if k not in doc:
            _fail(path, f"chave obrigatória ausente: '{k}'")
    kind = doc["kind"]
    if kind not in KINDS:
        _fail(path, f"kind '{kind}' inválido; use um de {sorted(KINDS)}")

    delimiter = doc.get("delimiter", "auto")
    if delimiter != "auto" and delimiter not in _VALID_DELIMS:
        _fail(path, f"delimiter '{delimiter}' inválido; use 'auto' ou um de {sorted(_VALID_DELIMS)}")
    strict = doc.get("strict_extra_columns", False)
    if not isinstance(strict, bool):
        _fail(path, "strict_extra_columns deve ser true/false")

    mode = doc.get("on_row_error", "reject")
    if mode not in ROW_ERROR_MODES:
        _fail(path, f"on_row_error '{mode}' inválido; use um de {list(ROW_ERROR_MODES)}")
    ratio = doc.get("max_quarantine_ratio", 0.1)
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not 0 <= ratio <= 1:
        _fail(path, "max_quarantine_ratio deve ser um número entre 0 e 1")

    raw_fields = doc["fields"]
    if not isinstance(raw_fields, dict) or not raw_fields:
        _fail(path, "'fields' deve ser um mapa não vazio")
    allowed = canonical_fields(kind)
    specs: list[FieldSpec] = []
    for canon, body in raw_fields.items():
        if canon not in allowed:
            _fail(path, f"campo canônico '{canon}' não existe em '{kind}'; válidos: {sorted(allowed)}")
        if not isinstance(body, dict):
            _fail(path, f"fields.{canon} deve ser um mapa")
        bad = set(body) - _FIELD_KEYS
        if bad:
            _fail(path, f"fields.{canon}: chaves desconhecidas {sorted(bad)}")
        if "column" not in body or "type" not in body:
            _fail(path, f"fields.{canon}: 'column' e 'type' são obrigatórios")
        t = body["type"]
        if t not in TYPES:
            _fail(path, f"fields.{canon}: type '{t}' inválido; use um de {sorted(TYPES)}")
        if "length" in body and t != "code":
            _fail(path, f"fields.{canon}: 'length' só vale para type=code")
        if body.get("non_negative") and not t.startswith("decimal"):
            _fail(path, f"fields.{canon}: 'non_negative' só vale para decimal_*")
        if t == "enum" and not body.get("values"):
            _fail(path, f"fields.{canon}: type=enum exige 'values'")
        if "values" in body and t != "enum":
            _fail(path, f"fields.{canon}: 'values' só vale para type=enum")
        specs.append(FieldSpec(
            canonical=canon, column=str(body["column"]), type=t,
            required=bool(body.get("required", True)),
            length=body.get("length"), non_negative=bool(body.get("non_negative", False)),
            values=tuple(str(v) for v in body.get("values", ())),
        ))
    missing = required_canonical_fields(kind) - {s.canonical for s in specs}
    if missing:
        _fail(path, f"campos canônicos obrigatórios de '{kind}' sem mapeamento: {sorted(missing)}")
    return Mapping(
        source=str(doc["source"]), kind=kind, encoding=str(doc.get("encoding", "auto")),
        delimiter=delimiter, strict_extra_columns=strict, fields=tuple(specs), path=path,
        on_row_error=mode, max_quarantine_ratio=float(ratio),
    )
