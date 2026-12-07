"""Tipos de saída do motor e o razão de títulos (que impõe 'um título não é consumido duas vezes')."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from ..ingest.schema import Titulo

CONFIRMADO, PROVAVEL, EXCECAO, NAO_IDENTIFICADO = "confirmado", "provavel", "excecao", "nao_identificado"
STATUSES = (CONFIRMADO, PROVAVEL, EXCECAO, NAO_IDENTIFICADO)


def title_id(t: Titulo) -> str:
    return f"{t.fonte}:{t.documento}"


@dataclass(frozen=True)
class Evidencia:
    tipo: str          # nosso_numero | cnpj | nome | valor | soma | diferenca | duplicata | saldo
    detalhe: str


@dataclass(frozen=True)
class Aplicacao:
    titulo_id: str
    valor_titulo: Decimal
    saldo_antes: Decimal
    valor_aplicado: Decimal      # quanto do crédito baixa este título
    ajuste: Decimal              # parte do saldo que fica sob decisão (desconto), sem dinheiro correspondente
    saldo_depois: Decimal


@dataclass(frozen=True)
class Resultado:
    credito_id: str
    data: date
    valor: Decimal
    historico: str
    status: str
    camada: str
    aplicacoes: tuple[Aplicacao, ...]
    diferenca: Decimal | None        # crédito − saldo dos títulos (None se não há título)
    diferenca_pct: Decimal | None
    classe: str | None               # desconto | juros | parcial | excedente | fora_da_tolerancia
    confianca: Decimal
    motivo: str
    evidencias: tuple[Evidencia, ...]
    descartados: tuple[str, ...]     # candidatos considerados e por que não foram usados
    residuo: bool = False            # elegível à camada de LLM: ninguém resolveu e não é decisão de política

    @property
    def titulo_ids(self) -> tuple[str, ...]:
        return tuple(a.titulo_id for a in self.aplicacoes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "credito_id": self.credito_id, "data": self.data.isoformat(), "valor": str(self.valor),
            "historico": self.historico, "status": self.status, "camada": self.camada,
            "titulos": [{"id": a.titulo_id, "valor_titulo": str(a.valor_titulo), "saldo_antes": str(a.saldo_antes),
                         "valor_aplicado": str(a.valor_aplicado), "ajuste": str(a.ajuste),
                         "saldo_depois": str(a.saldo_depois)} for a in self.aplicacoes],
            "diferenca": None if self.diferenca is None else str(self.diferenca),
            "diferenca_pct": None if self.diferenca_pct is None else str(self.diferenca_pct),
            "classe": self.classe, "confianca": str(self.confianca), "motivo": self.motivo,
            "evidencias": [{"tipo": e.tipo, "detalhe": e.detalhe} for e in self.evidencias],
            "descartados": list(self.descartados), "residuo": self.residuo,
        }


@dataclass(frozen=True)
class DuplicataEntreSistemas:
    a: str
    b: str
    cnpj: str
    valor: Decimal
    vencimento: date
    confianca: Decimal
    evidencias: tuple[Evidencia, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"a": self.a, "b": self.b, "cnpj": self.cnpj, "valor": str(self.valor),
                "vencimento": self.vencimento.isoformat(), "confianca": str(self.confianca),
                "evidencias": [{"tipo": e.tipo, "detalhe": e.detalhe} for e in self.evidencias]}


class LedgerError(Exception):
    """Tentativa de violar uma regra dura (consumir título além do saldo)."""


@dataclass
class _Mov:
    credito_id: str
    status: str
    valor: Decimal
    ajuste: Decimal


@dataclass
class TituloEstado:
    titulo: Titulo
    id: str
    movs: list[_Mov] = field(default_factory=list)

    @property
    def valor(self) -> Decimal:
        return self.titulo.valor

    def _sum(self, pred) -> Decimal:
        return sum((m.valor + m.ajuste for m in self.movs if pred(m)), Decimal("0.00"))

    @property
    def disponivel(self) -> Decimal:
        """O que ainda pode ser baixado por um crédito novo."""
        return self.valor - self._sum(lambda m: True)

    @property
    def confirmado(self) -> Decimal:
        return sum((m.valor for m in self.movs if m.status == CONFIRMADO), Decimal("0.00"))

    @property
    def sob_decisao(self) -> Decimal:
        """Reservado por créditos provável/exceção, mais descontos ainda não aprovados."""
        return (sum((m.valor for m in self.movs if m.status != CONFIRMADO), Decimal("0.00"))
                + sum((m.ajuste for m in self.movs), Decimal("0.00")))


class Ledger:
    def __init__(self, titulos: list[Titulo]):
        counts: dict[str, int] = {}
        for t in titulos:
            counts[title_id(t)] = counts.get(title_id(t), 0) + 1
        self.warnings: list[str] = []
        self.states: dict[str, TituloEstado] = {}
        for t in sorted(titulos, key=lambda x: (title_id(x), x.linha_origem)):
            tid = title_id(t)
            if counts[tid] > 1:
                self.warnings.append(f"documento repetido no mesmo sistema: {tid} (linhas distintas ganham sufixo @L)")
                tid = f"{tid}@L{t.linha_origem}"
            self.states[tid] = TituloEstado(t, tid)

    def apply(self, tid: str, credito_id: str, status: str, valor: Decimal, ajuste: Decimal = Decimal("0.00")) -> Aplicacao:
        st = self.states[tid]
        if valor <= 0 or ajuste < 0:
            raise LedgerError(f"{tid}: valor/ajuste inválido ({valor}/{ajuste})")
        if valor + ajuste > st.disponivel:
            raise LedgerError(f"{tid}: aplicar {valor}+{ajuste} excede o saldo disponível {st.disponivel} "
                              f"(título já consumido por {[m.credito_id for m in st.movs]})")
        antes = st.disponivel
        st.movs.append(_Mov(credito_id, status, valor, ajuste))
        return Aplicacao(tid, st.valor, antes, valor, ajuste, st.disponivel)
