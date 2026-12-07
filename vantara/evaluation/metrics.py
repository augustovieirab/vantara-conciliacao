"""Métricas do harness. Uma só definição para o conjunto dourado e para os casos adversariais.

- precisão dos confirmados = confirmados corretos / confirmados. Um confirmado só é correto se os títulos forem
  exatamente os da verdade E a verdade for "confirmável". Confirmar o que o gabarito manda para a fila é erro.
- taxa de casamento automático = confirmados / créditos.
- taxa de exceção = créditos fora do automático (provável + exceção + não identificado) / créditos.
- cobertura = confirmados corretos / créditos que deveriam ser confirmados.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from ..matching.engine import MatchRun
from ..matching.models import CONFIRMADO, EXCECAO, NAO_IDENTIFICADO, PROVAVEL

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Veredito:
    id: str
    valor: Decimal
    status: str                    # o que o motor decidiu
    titulos: tuple[str, ...]
    verdade: tuple[str, ...] | None  # títulos corretos; None = não há título correto/identificável
    deveria_confirmar: bool

    @property
    def confirmado(self) -> bool:
        return self.status == CONFIRMADO

    @property
    def correto(self) -> bool:
        return self.confirmado and self.verdade is not None and sorted(self.titulos) == sorted(self.verdade)

    @property
    def falso_confirmado(self) -> bool:
        return self.confirmado and not self.correto


@dataclass(frozen=True)
class Metricas:
    creditos: int
    confirmados: int
    corretos: int
    falsos_confirmados: int
    precisao: Decimal | None            # None quando nada foi confirmado
    taxa_automatica: Decimal | None
    taxa_excecao: Decimal | None
    cobertura: Decimal | None
    fila_por_status: dict[str, int]
    valor_total: Decimal
    valor_automatico: Decimal

    def to_dict(self) -> dict:
        f = lambda x: None if x is None else str(x)
        return {"creditos": self.creditos, "confirmados": self.confirmados, "corretos": self.corretos,
                "falsos_confirmados": self.falsos_confirmados, "precisao": f(self.precisao),
                "taxa_automatica": f(self.taxa_automatica), "taxa_excecao": f(self.taxa_excecao),
                "cobertura": f(self.cobertura), "fila_por_status": self.fila_por_status,
                "valor_total": str(self.valor_total), "valor_automatico": str(self.valor_automatico)}


def _ratio(a: int, b: int) -> Decimal | None:
    return None if b == 0 else (Decimal(a) / Decimal(b)).quantize(Decimal("0.0001"))


def calcular(vs: list[Veredito]) -> Metricas:
    conf = [v for v in vs if v.confirmado]
    corretos = [v for v in conf if v.correto]
    deveria = [v for v in vs if v.deveria_confirmar]
    fila = {s: sum(1 for v in vs if v.status == s) for s in (PROVAVEL, EXCECAO, NAO_IDENTIFICADO)}
    return Metricas(len(vs), len(conf), len(corretos), len(conf) - len(corretos), _ratio(len(corretos), len(conf)),
                    _ratio(len(conf), len(vs)), _ratio(len(vs) - len(conf), len(vs)),
                    _ratio(sum(1 for v in deveria if v.correto), len(deveria)), fila,
                    sum((v.valor for v in vs), ZERO), sum((v.valor for v in conf), ZERO))


def pct(x: Decimal | None) -> str:
    return "n/d" if x is None else f"{(x * 100).quantize(Decimal('0.1'), ROUND_HALF_UP)}%".replace(".", ",")


def vereditos_dourado(run: MatchRun, golden: dict) -> list[Veredito]:
    """Casa por (data, valor), como `compare_golden`. Crédito do gabarito ausente do extrato vira erro ruidoso."""
    by = {(r.data.isoformat(), str(r.valor)): r for r in run.resultados}
    out = []
    for g in golden["creditos"]:
        r = by.get((g["data"], g["valor"]))
        if r is None:
            raise LookupError(f"crédito do gabarito #{g['n']} ({g['data']}, {g['valor']}) não existe no extrato lido")
        confirmavel = g["status"] == CONFIRMADO
        out.append(Veredito(f"#{g['n']} {r.credito_id}", r.valor, r.status, r.titulo_ids,
                            tuple(g["titulos"]) if confirmavel else None, confirmavel))
    extras = len(run.resultados) - len(out)
    if extras:
        raise LookupError(f"{extras} crédito(s) do extrato não estão no gabarito dourado")
    return out
