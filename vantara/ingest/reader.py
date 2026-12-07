"""Leitura de bytes -> texto (encoding) e escolha do separador. Somente leitura."""

from __future__ import annotations

import codecs
import csv
import io

from .errors import FileFormatError

_CANDIDATE_DELIMS = [";", ",", "\t", "|"]


def decode_bytes(data: bytes, configured: str, label: str) -> tuple[str, str]:
    """Devolve (texto, encoding usado). `configured='auto'` tenta BOM, utf-8 estrito e cp1252."""
    if not data.strip():
        raise FileFormatError(f"{label}: arquivo vazio.")
    if configured != "auto":
        try:
            codecs.lookup(configured)
        except LookupError as exc:
            raise FileFormatError(f"{label}: encoding configurado desconhecido: '{configured}'.") from exc
        try:
            return data.decode(configured), configured
        except UnicodeDecodeError as exc:
            raise FileFormatError(
                f"{label}: não foi possível ler como '{configured}' (byte inválido na posição {exc.start}). "
                f"Corrija 'encoding' no YAML ou use 'auto'."
            ) from exc

    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig"), "utf-8-sig"
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16"), "utf-16"
    if b"\x00" in data:
        raise FileFormatError(f"{label}: contém bytes nulos; parece binário (xlsx/pdf?), não texto delimitado.")
    for enc in ("utf-8", "cp1252"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise FileFormatError(
        f"{label}: encoding não reconhecido (nem utf-8 nem cp1252). Configure 'encoding' no YAML."
    )


def first_nonblank_line(text: str) -> str | None:
    for line in text.splitlines():
        if line.strip():
            return line
    return None


def detect_delimiter(header_line: str, expected_columns: list[str]) -> str:
    """Escolhe o separador que melhor reproduz as colunas esperadas; desempata por nº de campos."""
    best, best_score = ";", (-1, -1)
    for d in _CANDIDATE_DELIMS:
        cells = [c.strip() for c in next(csv.reader(io.StringIO(header_line), delimiter=d))]
        score = (sum(1 for c in expected_columns if c in cells), len(cells))
        if score > best_score:
            best, best_score = d, score
    return best
