"""Erros de ingestão. Toda rejeição de arquivo vira uma destas exceções, com mensagem acionável."""

from __future__ import annotations

from dataclasses import dataclass


class IngestError(Exception):
    """Base: o arquivo foi rejeitado. Nada é retornado parcialmente."""


class MappingConfigError(IngestError):
    """O YAML de mapeamento está inválido (erro nosso, não do arquivo de dados)."""


class FileFormatError(IngestError):
    """Arquivo ilegível: vazio, binário, encoding não reconhecido, CSV malformado."""


class LayoutError(IngestError):
    """O cabeçalho não bate com o mapeamento (coluna ausente, duplicada ou extra em modo estrito)."""

    def __init__(self, message: str, *, missing: list[str] | None = None,
                 extra: list[str] | None = None, found: list[str] | None = None):
        super().__init__(message)
        self.missing = missing or []
        self.extra = extra or []
        self.found = found or []


@dataclass(frozen=True)
class RowError:
    line: int            # linha física no arquivo (1 = cabeçalho)
    field: str           # campo canônico
    column: str          # coluna de origem
    value: str
    message: str

    def __str__(self) -> str:
        return (f"linha {self.line}, campo '{self.field}' (coluna '{self.column}'): "
                f"{self.message} [valor: {self.value!r}]")


class DataError(IngestError):
    """Linhas com valores inválidos. O arquivo inteiro é rejeitado, com todos os erros listados."""

    MAX_SHOWN = 20

    def __init__(self, source: str, name: str, errors: list[RowError], reason: str | None = None):
        self.source = source
        self.errors = errors
        shown = "\n".join(f"  - {e}" for e in errors[: self.MAX_SHOWN])
        more = (f"\n  ... e mais {len(errors) - self.MAX_SHOWN} erro(s)"
                if len(errors) > self.MAX_SHOWN else "")
        head = reason or f"{len(errors)} erro(s) de dados"
        super().__init__(f"Fonte '{source}' ({name}): {head}; arquivo rejeitado.\n{shown}{more}")
