"""Ingestão: arquivo + mapeamento YAML -> registros canônicos. Nunca escreve em disco.

Contrato: ou devolve todas as linhas convertidas, ou levanta IngestError. Não existe "pulei a linha ruim".
Tudo que é tolerado (coluna extra, linha em branco, vários CNPJs no histórico) vira aviso em `result.warnings`.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import io
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from . import normalize as nz
from .errors import DataError, FileFormatError, LayoutError, RowError
from .mapping import ROW_ERROR_MODES, FieldSpec, Mapping, load_mapping
from .reader import decode_bytes, detect_delimiter, first_nonblank_line
from .schema import KINDS, Lancamento, Titulo


@dataclass(frozen=True)
class QuarantinedRow:
    """Linha que não virou registro. Guarda o conteúdo original e TODOS os motivos."""
    line: int
    cells: tuple[str, ...]
    errors: tuple[RowError, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"linha_origem": self.line, "celulas": list(self.cells),
                "erros": [{"campo": e.field, "coluna": e.column, "valor": e.value, "motivo": e.message}
                          for e in self.errors]}


@dataclass
class IngestResult:
    source: str
    kind: str
    path: str
    sha256: str
    encoding: str
    delimiter: str
    records: list[Titulo | Lancamento]
    warnings: list[str] = field(default_factory=list)
    rows_read: int = 0          # invariante: rows_read == len(records) + len(quarantined)
    blank_lines: int = 0
    quarantined: list[QuarantinedRow] = field(default_factory=list)


def _convert(spec: FieldSpec, raw: str, line: int, warnings: list[str]) -> Any:
    """Converte uma célula. Levanta ValueError com a razão; o chamador anexa linha/coluna/valor."""
    s = raw.strip()
    if spec.type == "cnpj_in_text":
        found = nz.find_cnpjs(raw)
        if len(found) > 1:
            warnings.append(f"linha {line}, campo '{spec.canonical}': {len(found)} CNPJs distintos no texto "
                            f"({', '.join(found)}); nenhum foi usado.")
            return None
        if not found:
            if spec.required:
                raise ValueError("nenhum CNPJ encontrado no texto")
            return None
        return found[0]

    if s == "":
        if spec.required:
            raise ValueError("valor obrigatório vazio")
        return None

    if spec.type == "text":
        return s
    if spec.type == "code":
        return nz.normalize_code(s, spec.length)
    if spec.type == "cnpj":
        return nz.normalize_cnpj(s)
    if spec.type == "decimal_br":
        d = nz.parse_decimal_br(s)
    elif spec.type == "decimal_us":
        d = nz.parse_decimal_us(s)
    elif spec.type == "date_br":
        return nz.parse_date_br(s)
    elif spec.type == "date_iso":
        return nz.parse_date_iso(s)
    elif spec.type == "enum":
        if s not in spec.values:
            raise ValueError(f"valor fora do domínio {list(spec.values)}")
        return s
    else:  # pragma: no cover - o YAML já foi validado
        raise ValueError(f"tipo desconhecido {spec.type}")
    if spec.non_negative and d < 0:
        raise ValueError("valor negativo; o sentido deve vir em coluna própria")
    return d


def ingest(path: str | Path, mapping: Mapping | str | Path, on_row_error: str | None = None) -> IngestResult:
    """`on_row_error` ('reject'|'quarantine') sobrescreve o valor do YAML. Erros de layout sempre rejeitam."""
    p = Path(path)
    m = mapping if isinstance(mapping, Mapping) else load_mapping(mapping)
    if on_row_error is not None:
        if on_row_error not in ROW_ERROR_MODES:
            raise ValueError(f"on_row_error deve ser um de {list(ROW_ERROR_MODES)}")
        m = replace(m, on_row_error=on_row_error)
    label = f"Fonte '{m.source}' ({p.name})"
    if not p.is_file():
        raise FileFormatError(f"{label}: arquivo não encontrado: {p}")

    data = p.read_bytes()                      # única operação de I/O: leitura
    sha = hashlib.sha256(data).hexdigest()
    text, encoding = decode_bytes(data, m.encoding, label)

    header_line = first_nonblank_line(text)
    assert header_line is not None             # decode_bytes já rejeitou arquivo vazio
    delimiter = (detect_delimiter(header_line, m.columns) if m.delimiter == "auto" else m.delimiter)

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    warnings: list[str] = []
    blank = 0
    header: list[str] | None = None
    header_line_no = 0
    rows: list[tuple[int, list[str]]] = []
    try:
        for row in reader:
            if not any(c.strip() for c in row):
                blank += 1
                continue
            if header is None:
                header = [c.strip() for c in row]
                header_line_no = reader.line_num
            else:
                rows.append((reader.line_num, row))
    except csv.Error as exc:
        raise FileFormatError(f"{label}: CSV malformado perto da linha {reader.line_num}: {exc}") from exc
    assert header is not None

    _check_layout(m, header, label, encoding, delimiter)
    extra = [h for h in header if h and h not in m.columns]
    if extra:
        warnings.append(f"colunas não mapeadas foram ignoradas: {extra}")
    unnamed = [i for i, h in enumerate(header) if not h
               and any(len(r) == len(header) and r[i].strip() for _, r in rows)]
    if unnamed:
        warnings.append(f"coluna(s) SEM NOME na posição {[i + 1 for i in unnamed]} contêm dados e foram ignoradas")
    if blank:
        warnings.append(f"{blank} linha(s) em branco ignorada(s)")
    if not rows:
        warnings.append("o arquivo tem cabeçalho mas nenhuma linha de dados")

    idx = {h: i for i, h in enumerate(header)}
    cls = KINDS[m.kind]
    records: list[Any] = []
    quarantined: list[QuarantinedRow] = []
    for line, row in rows:
        if len(row) != len(header):
            err = RowError(line, "-", "-", ",".join(row)[:60], f"{len(row)} campo(s), o cabeçalho tem {len(header)}")
            quarantined.append(QuarantinedRow(line, tuple(row), (err,)))
            continue
        raw = {h: row[i] for h, i in idx.items() if h}
        values: dict[str, Any] = {}
        row_errors: list[RowError] = []
        for spec in m.fields:
            cell = row[idx[spec.column]]
            try:
                values[spec.canonical] = _convert(spec, cell, line, warnings)
            except ValueError as exc:
                row_errors.append(RowError(line, spec.canonical, spec.column, cell, str(exc)))
        if row_errors:
            quarantined.append(QuarantinedRow(line, tuple(row), tuple(row_errors)))
        else:
            records.append(cls(fonte=m.source, linha_origem=line, raw=raw, **values))

    if quarantined:
        all_errors = [e for q in quarantined for e in q.errors]
        if m.on_row_error == "reject":
            raise DataError(m.source, p.name, all_errors)
        ratio = len(quarantined) / len(rows)
        if ratio > m.max_quarantine_ratio:
            raise DataError(
                m.source, p.name, all_errors,
                reason=(f"{len(quarantined)} de {len(rows)} linhas inválidas ({ratio:.0%}) excedem o limite de "
                        f"{m.max_quarantine_ratio:.0%} para quarentena; provável mudança de formato, não "
                        f"exceção pontual"),
            )
        warnings.append(f"{len(quarantined)} de {len(rows)} linha(s) em QUARENTENA (não viraram registro): "
                        f"linhas {[q.line for q in quarantined]}")

    return IngestResult(
        source=m.source, kind=m.kind, path=str(p), sha256=sha, encoding=encoding, delimiter=delimiter,
        records=records, warnings=warnings, rows_read=len(rows), blank_lines=blank, quarantined=quarantined,
    )


def _check_layout(m: Mapping, header: list[str], label: str, encoding: str, delimiter: str) -> None:
    dupes = sorted({h for h in header if h and header.count(h) > 1})
    if dupes:
        raise LayoutError(f"{label}: cabeçalho com coluna(s) duplicada(s): {dupes}.", found=header)
    missing = [c for c in m.columns if c not in header]
    if missing:
        parts = []
        unmapped = [h for h in header if h and h not in m.columns]
        by_lower = {h.lower(): h for h in unmapped}
        for c in missing:
            near = by_lower.get(c.lower()) or next(iter(difflib.get_close_matches(c, unmapped, n=1, cutoff=0.75)), None)
            parts.append(f"'{c}'" + (f" (existe '{near}'; foi renomeada?)" if near else ""))
        sep = "" if m.delimiter == "auto" else f" Separador configurado: {m.delimiter!r}."
        raise LayoutError(
            f"{label}: layout inesperado; coluna(s) obrigatória(s) ausente(s): {', '.join(parts)}. "
            f"Colunas encontradas: {header}. Separador usado: {delimiter!r}; encoding: {encoding}.{sep} "
            f"Arquivo rejeitado.",
            missing=missing, found=header,
        )
    extra = [h for h in header if h and h not in m.columns]
    if extra and m.strict_extra_columns:
        raise LayoutError(f"{label}: coluna(s) fora do mapeamento em modo estrito: {extra}. Arquivo rejeitado.",
                          extra=extra, found=header)
