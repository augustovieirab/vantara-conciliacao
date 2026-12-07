"""Motor de casamento em camadas, em ordem de confiança. Determinístico e sem escrita.

Passes (cada crédito só chega a uma camada se as anteriores não o resolveram):

  L1   nosso_numero + valor exato                       -> confirmado
  L1b  nosso_numero + valor diferente (parcial/juros/…) -> política da classe   (evidência forte: roda cedo, antes de
                                                           qualquer camada fraca poder consumir o título)
  L2   CNPJ + valor exato                               -> confirmado
  L3   nome normalizado + valor único                   -> confirmado
  L4   soma de 2..N títulos do mesmo cliente            -> confirmado se a combinação é única
  L5   diferença dentro da tolerância (desconto/juros)  -> política da classe
  L3b  só valor, para crédito sem NENHUMA identificação -> provável
  —    o resto                                          -> não identificado

L6 (duplicata entre sistemas) é calculado antes, sobre os títulos, e bloqueia o consumo automático do "gêmeo".

Regras duras (impostas pelo Ledger e conferidas por check_invariants):
  * título nunca é baixado além do saldo, nem consumido duas vezes;
  * confirmado só com diferença zero, dentro da tolerância e classe autorizada, ou parcial com nosso_numero;
  * ordem de processamento e desempates não dependem da ordem de entrada.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ..ingest.schema import Lancamento, Titulo
from . import names as nm
from .config import MatchConfig
from .models import (CONFIRMADO, EXCECAO, NAO_IDENTIFICADO, PROVAVEL, STATUSES, DuplicataEntreSistemas, Evidencia,
                     Ledger, Resultado, TituloEstado)

ZERO = Decimal("0.00")
L1, L1B, L2, L3, L4, L5, L3B = ("L1 nosso_numero+valor", "L1b nosso_numero+diferença", "L2 CNPJ+valor",
                                "L3 nome+valor único", "L4 soma de títulos", "L5 diferença/tolerância",
                                "L3b só valor")


class InvariantError(Exception):
    pass


def brl(d: Decimal) -> str:
    return "R$ " + f"{d:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(p: Decimal) -> str:
    return f"{p * 100:+.2f}%"


def credit_id(c: Lancamento) -> str:
    return f"{c.fonte}:{c.linha_origem}"


@dataclass
class _Customer:
    cnpj: str
    aliases: list[str]
    title_ids: list[str]


@dataclass
class MatchRun:
    resultados: list[Resultado]
    debitos: list[Lancamento]
    duplicatas: list[DuplicataEntreSistemas]
    ledger: Ledger
    flags: dict[str, list[str]]
    warnings: list[str]
    cfg: MatchConfig
    creditos_ignorados: int = 0
    engine: Any = None                 # o Engine que produziu o resultado (a camada de LLM reutiliza o razão)

    def por_status(self) -> dict[str, list[Resultado]]:
        return {s: [r for r in self.resultados if r.status == s] for s in STATUSES}

    def totais(self) -> dict[str, Decimal]:
        return {s: sum((r.valor for r in rs), ZERO) for s, rs in self.por_status().items()}


class Engine:
    def __init__(self, titulos: list[Titulo], lancamentos: list[Lancamento], cfg: MatchConfig):
        self.cfg = cfg
        self.ledger = Ledger(list(titulos))
        self.creditos = sorted((l for l in lancamentos if l.sentido == "C"),
                               key=lambda l: (l.data, l.linha_origem, l.fonte, l.valor))
        self.debitos = [l for l in lancamentos if l.sentido == "D"]
        self.results: dict[str, Resultado] = {}
        self.notes: dict[str, list[str]] = {}
        self.customers = self._build_customers()
        self.duplicatas = detect_duplicates(self.ledger.states)
        self.sibs: dict[str, set[str]] = {}
        for d in self.duplicatas:
            self.sibs.setdefault(d.a, set()).add(d.b)
            self.sibs.setdefault(d.b, set()).add(d.a)

    # ------------------------------------------------------------------ infraestrutura

    def _build_customers(self) -> dict[str, _Customer]:
        by: dict[str, _Customer] = {}
        for tid, st in self.ledger.states.items():
            c = by.setdefault(st.titulo.cnpj, _Customer(st.titulo.cnpj, [], []))
            if st.titulo.cliente_nome not in c.aliases:
                c.aliases.append(st.titulo.cliente_nome)
            c.title_ids.append(tid)
        for c in by.values():
            c.aliases.sort()
        return dict(sorted(by.items()))

    def _open(self, cnpj: str) -> list[TituloEstado]:
        return [self.ledger.states[t] for t in self.customers[cnpj].title_ids if self.ledger.states[t].disponivel > 0]

    def _note(self, cid: str, text: str) -> None:
        if text not in self.notes.setdefault(cid, []):
            self.notes[cid].append(text)

    def _blocked(self, st: TituloEstado) -> str | None:
        """Gêmeo (duplicata entre sistemas) já liquidado: este título não pode ser baixado automaticamente."""
        for sid in sorted(self.sibs.get(st.id, ())):
            sib = self.ledger.states[sid]
            if sib.confirmado >= sib.valor and st.confirmado == 0:
                return sid
        return None

    def _are_dups(self, cands: list[TituloEstado]) -> bool:
        ids = [c.id for c in cands]
        return len(ids) > 1 and all(b in self.sibs.get(a, ()) for a, b in itertools.combinations(ids, 2))

    def _classify(self, valor: Decimal, saldo: Decimal) -> str:
        diff = valor - saldo
        if diff == 0:
            return "exato"
        if saldo * self.cfg.tol_min <= diff <= saldo * self.cfg.tol_max:
            return "juros" if diff > 0 else "desconto"
        if diff > 0:
            return "excedente"
        if valor <= saldo * self.cfg.partial_max_ratio:
            return "parcial"
        return "fora_da_tolerancia"

    def _policy(self, klass: str, anchor: str) -> tuple[str, str]:
        """(status, chave de confiança) para uma diferença classificada. `anchor`: nn | cnpj | nome."""
        c = self.cfg
        strong = anchor in ("nn", "cnpj")
        if klass == "juros":
            key = "l5_juros_cnpj" if strong else "l5_juros_name"
            ok = c.tolerance_approved and "juros" in c.auto_confirm_classes
            return (CONFIRMADO if ok and strong else PROVAVEL), key
        if klass == "desconto":
            if "desconto" in c.auto_confirm_classes and c.tolerance_approved:
                return (CONFIRMADO if strong else PROVAVEL), "l5_desconto"
            return EXCECAO, "l5_desconto"
        if klass == "parcial":
            if anchor == "nn" and c.partial_confirm_with_nn:
                return CONFIRMADO, "l1_parcial"
            return EXCECAO, "ambiguous"
        return EXCECAO, "ambiguous"

    def _emit(self, cr: Lancamento, status: str, camada: str, *, motivo: str, conf_key: str,
              apps: list[tuple[str, Decimal, Decimal]] = (), klass: str | None = None,
              evid: list[Evidencia] = (), descartados: list[str] = (), ref_saldo: Decimal | None = None,
              conf_value: Decimal | None = None, residuo: bool = False) -> Resultado:
        cid = credit_id(cr)
        if status == CONFIRMADO:
            # Um título com valor reservado a crédito NÃO confirmado não pode ser "fechado" por outro crédito confirmado:
            # o saldo disponível só parece exato por causa da reserva, e o título ficaria parcialmente quitado sem decisão humana.
            pend = [tid for tid, _, _ in apps if self.ledger.states[tid].sob_decisao > 0]
            if pend:
                status = EXCECAO
                motivo = (f"{', '.join(pend)} tem valor reservado a crédito ainda não confirmado; confirmar este crédito "
                          f"deixaria o título parcialmente quitado sem decisão humana. " + motivo)
        applied = [self.ledger.apply(tid, cid, status, v, aj) for tid, v, aj in apps]
        saldo = sum((a.saldo_antes for a in applied), ZERO) if applied else ref_saldo
        diff = None if saldo is None else cr.valor - saldo
        res = Resultado(
            credito_id=cid, data=cr.data, valor=cr.valor, historico=cr.historico, status=status, camada=camada,
            aplicacoes=tuple(applied), diferenca=diff,
            diferenca_pct=None if (diff is None or not saldo) else diff / saldo,
            classe=klass, confianca=conf_value if conf_value is not None else self.cfg.confidence[conf_key],
            motivo=motivo, evidencias=tuple(evid),
            descartados=tuple(list(descartados) + self.notes.get(cid, [])), residuo=residuo,
        )
        self.results[cid] = res
        return res

    # ------------------------------------------------------------------ âncora (quem pagou?)

    def _name_candidates(self, cr: Lancamento) -> list[tuple[str, Decimal, str, list[tuple[str, str]]]]:
        ptoks = nm.payer_tokens(nm.payer_text(cr.historico, self.cfg), self.cfg)
        if len(ptoks) < self.cfg.name_min_tokens:
            return []
        out = []
        for cnpj, cust in self.customers.items():
            best = None
            for alias in cust.aliases:
                score, pairs = nm.name_match(ptoks, nm.title_tokens(alias, self.cfg))
                if best is None or score > best[0]:
                    best = (score, alias, pairs)
            if best and best[0] >= self.cfg.name_min_score and len(best[2]) >= self.cfg.name_min_tokens:
                out.append((cnpj, best[0], best[1], best[2]))
        return sorted(out, key=lambda x: (-x[1], x[0]))

    def _anchor(self, cr: Lancamento) -> tuple[str | None, list[str], list[Evidencia]]:
        if cr.cnpj and cr.cnpj in self.customers:
            c = self.customers[cr.cnpj]
            return "cnpj", [cr.cnpj], [Evidencia("cnpj", f"CNPJ {cr.cnpj} no histórico = cliente '{c.aliases[0]}'")]
        if cr.cnpj:
            self._note(credit_id(cr), f"CNPJ {cr.cnpj} do histórico não consta na carteira de títulos")
        cands = self._name_candidates(cr)
        if cands:
            ev = [Evidencia("nome", f"pagador '{nm.payer_text(cr.historico, self.cfg)}' ≈ '{alias}' "
                                    f"({len(pairs)}/{len(nm.payer_tokens(nm.payer_text(cr.historico, self.cfg), self.cfg))} "
                                    f"tokens: {', '.join(f'{a}→{b}' for a, b in pairs)})")
                  for _, _, alias, pairs in cands]
            return "nome", [c[0] for c in cands], ev
        return None, [], []

    # ------------------------------------------------------------------ resolução de candidatos com valor igual

    def _ambiguous(self, cr: Lancamento, camada: str, cands: list[TituloEstado], evid: list[Evidencia],
                   desc: list[str]) -> Resultado:
        ids = [c.id for c in cands]
        if self._are_dups(cands):
            motivo = (f"{len(cands)} títulos candidatos são possível DUPLICATA entre sistemas ({', '.join(ids)}); "
                      f"resolver a duplicidade antes de baixar")
            evid = evid + [Evidencia("duplicata", f"{a} ↔ {b}: mesmo CNPJ, valor e vencimento")
                           for a, b in itertools.combinations(ids, 2)]
        else:
            motivo = f"{len(cands)} títulos candidatos com o mesmo valor ({', '.join(ids)}); sem como desempatar"
        return self._emit(cr, EXCECAO, camada, motivo=motivo, conf_key="ambiguous", evid=evid, descartados=desc,
                          residuo=not self._are_dups(cands))

    def _unique_value(self, cr: Lancamento, camada: str, cands: list[TituloEstado], conf_key: str, evid: list[Evidencia],
                      desc: list[str], why: str) -> Resultado:
        if len(cands) > 1:
            return self._ambiguous(cr, camada, cands, evid, desc)
        st = cands[0]
        evid = evid + [Evidencia("valor", f"crédito {brl(cr.valor)} = saldo de {st.id} ({brl(st.disponivel)}), diferença zero")]
        twin = self._blocked(st)
        if twin:
            return self._emit(cr, EXCECAO, camada, apps=[], conf_key="ambiguous", evid=evid, descartados=desc,
                              motivo=f"{st.id} é possível duplicata de {twin}, que já foi liquidado; não baixar automaticamente")
        return self._emit(cr, CONFIRMADO, camada, apps=[(st.id, cr.valor, ZERO)], conf_key=conf_key, evid=evid,
                          descartados=desc, motivo=why.format(t=st.id))

    # ------------------------------------------------------------------ camadas

    def _by_nn(self, cr: Lancamento) -> list[TituloEstado]:
        if not cr.nosso_numero:
            return []
        return [s for s in self.ledger.states.values() if s.titulo.nosso_numero == cr.nosso_numero]

    def step_l1(self, cr: Lancamento) -> Resultado | None:
        hits = self._by_nn(cr)
        if not hits:
            return None
        ev = [Evidencia("nosso_numero", f"documento do extrato {cr.nosso_numero} = nosso_numero de "
                                        f"{', '.join(h.id for h in hits)}")]
        if len(hits) > 1:
            return self._ambiguous(cr, L1, hits, ev, [])
        st = hits[0]
        if st.disponivel == 0:
            return self._emit(cr, EXCECAO, L1, conf_key="ambiguous", evid=ev,
                              motivo=f"{st.id} já está liquidado por {[m.credito_id for m in st.movs]}; "
                                     f"novo crédito com o mesmo nosso_numero (pagamento em duplicidade?)")
        if cr.valor == st.disponivel:
            ev.append(Evidencia("valor", f"crédito {brl(cr.valor)} = saldo de {st.id}, diferença zero"))
            return self._emit(cr, CONFIRMADO, L1, apps=[(st.id, cr.valor, ZERO)], conf_key="l1_exact", evid=ev,
                              motivo=f"nosso_numero e valor exatos liquidam {st.id}")
        return None

    def step_l1b(self, cr: Lancamento) -> Resultado | None:
        hits = self._by_nn(cr)
        if len(hits) != 1 or hits[0].disponivel == 0:
            return None
        if cr.valor == hits[0].disponivel:
            # o saldo mudou depois do passe L1 (pagamento parcial anterior no mesmo título): agora é exato
            return self.step_l1(cr)
        st = hits[0]
        saldo = st.disponivel
        klass = self._classify(cr.valor, saldo)
        diff = cr.valor - saldo
        ev = [Evidencia("nosso_numero", f"documento do extrato {cr.nosso_numero} = nosso_numero de {st.id}"),
              Evidencia("diferenca", f"crédito {brl(cr.valor)} vs saldo {brl(saldo)}: {brl(diff)} ({pct(diff / saldo)}) → {klass}")]
        status, key = self._policy(klass, "nn")
        return self._by_class(cr, L1B, st, klass, status, key, "nn", ev)

    def _by_class(self, cr: Lancamento, camada: str, st: TituloEstado, klass: str, status: str, key: str,
                  anchor: str, ev: list[Evidencia], desc: list[str] = ()) -> Resultado:
        saldo = st.disponivel
        diff = cr.valor - saldo
        p = pct(diff / saldo)
        if klass == "juros":
            apps, resto = [(st.id, saldo, ZERO)], f"{brl(diff)} acima do saldo tratado como juros/multa ({p})"
        elif klass == "desconto":
            apps, resto = [(st.id, cr.valor, saldo - cr.valor)], f"{brl(-diff)} abaixo do saldo ({p}): desconto/retenção a decidir"
        elif klass == "parcial":
            apps, resto = [(st.id, cr.valor, ZERO)], f"pagamento parcial ({p}); saldo de {brl(saldo - cr.valor)} segue aberto"
        else:
            apps, resto = [], f"diferença {p} fora da tolerância ({pct(self.cfg.tol_min)} a {pct(self.cfg.tol_max)}) e fora da faixa de parcial"
        if status == CONFIRMADO:
            motivo = f"{st.id}: {resto}"
        elif status == PROVAVEL:
            motivo = f"{st.id}: {resto}; evidência fraca ou tolerância não aprovada, aguarda confirmação"
        else:
            motivo = f"{st.id}: {resto}; exige decisão humana"
        if klass in ("desconto", "juros") and not self.cfg.tolerance_approved:
            motivo += " [tolerância ainda NÃO aprovada pelo Controller]"
        return self._emit(cr, status, camada, apps=apps, klass=klass, conf_key=key, evid=ev, descartados=desc,
                          motivo=motivo, ref_saldo=saldo)

    def step_l2(self, cr: Lancamento) -> Resultado | None:
        if not cr.cnpj or cr.cnpj not in self.customers:
            return None
        cands = [s for s in self._open(cr.cnpj) if s.disponivel == cr.valor]
        if not cands:
            return None
        ev = [Evidencia("cnpj", f"CNPJ {cr.cnpj} no histórico = cliente '{self.customers[cr.cnpj].aliases[0]}'")]
        return self._unique_value(cr, L2, cands, "l2_cnpj", ev, [], "CNPJ e valor exatos liquidam {t}")

    def step_l3(self, cr: Lancamento) -> Resultado | None:
        if cr.cnpj and cr.cnpj in self.customers:
            return None                       # ancorado por CNPJ: L2/L4/L5 cuidam
        kind, custs, ev = self._anchor(cr)
        if kind != "nome":
            return None
        cands: list[TituloEstado] = []
        desc: list[str] = []
        for cnpj in custs:
            for tid in self.customers[cnpj].title_ids:
                st = self.ledger.states[tid]
                if st.disponivel == 0:
                    desc.append(f"{tid}: já liquidado (saldo zero)")
                elif st.disponivel != cr.valor:
                    orig = f" (título original {brl(st.valor)})" if st.valor != st.disponivel else ""
                    desc.append(f"{tid}: valor {brl(cr.valor)} ≠ saldo {brl(st.disponivel)}{orig}")
                else:
                    cands.append(st)
        if not cands:
            return None
        return self._unique_value(cr, L3, cands, "l3_name", ev, desc, "nome do pagador e valor único liquidam {t}")

    def step_l4(self, cr: Lancamento) -> Resultado | None:
        kind, custs, ev = self._anchor(cr)
        if kind is None:
            return None
        sols: list[tuple[TituloEstado, ...]] = []
        for cnpj in custs:
            open_ = self._open(cnpj)
            if len(open_) < 2:
                continue
            if len(open_) > self.cfg.subset_max_candidates:
                self._note(credit_id(cr), f"soma de títulos NÃO tentada: {len(open_)} títulos abertos de {cnpj} "
                                          f"> limite {self.cfg.subset_max_candidates}")
                continue
            for k in range(2, min(self.cfg.subset_max_titles, len(open_)) + 1):
                for combo in itertools.combinations(open_, k):
                    if sum((s.disponivel for s in combo), ZERO) == cr.valor:
                        sols.append(combo)
        if not sols:
            return None
        if len(sols) > 1:
            listing = " | ".join("+".join(s.id for s in c) for c in sols[:5])
            return self._emit(cr, EXCECAO, L4, conf_key="ambiguous", evid=ev,
                              motivo=f"{len(sols)} combinações de títulos somam {brl(cr.valor)}: {listing}")
        combo = sols[0]
        blocked = [(s.id, self._blocked(s)) for s in combo if self._blocked(s)]
        ev = ev + [Evidencia("soma", f"{' + '.join(f'{s.id} ({brl(s.disponivel)})' for s in combo)} = {brl(cr.valor)}; "
                                     f"única combinação de até {self.cfg.subset_max_titles} títulos do cliente")]
        if blocked:
            return self._emit(cr, EXCECAO, L4, conf_key="ambiguous", evid=ev,
                              motivo=f"a combinação inclui possível duplicata já liquidada: {blocked}")
        return self._emit(cr, CONFIRMADO, L4, apps=[(s.id, s.disponivel, ZERO) for s in combo], conf_key="l4_subset",
                          evid=ev, motivo=f"um pagamento liquida {len(combo)} títulos do mesmo cliente: "
                                          f"{' + '.join(s.id for s in combo)}")

    def step_l5(self, cr: Lancamento) -> Resultado | None:
        kind, custs, ev = self._anchor(cr)
        if kind is None:
            return None
        opens = [s for cnpj in custs for s in self._open(cnpj)]
        if not opens:
            return None
        rows = [(s, self._classify(cr.valor, s.disponivel)) for s in opens]
        inband = [(s, k) for s, k in rows if k in ("juros", "desconto")]
        desc = [f"{s.id}: saldo {brl(s.disponivel)}, diferença {pct((cr.valor - s.disponivel) / s.disponivel)} → {k}"
                for s, k in rows]
        if len(inband) > 1:
            return self._emit(cr, EXCECAO, L5, conf_key="ambiguous", evid=ev, descartados=desc,
                              motivo=f"{len(inband)} títulos do cliente ficam dentro da tolerância; sem como desempatar")
        if not inband:
            return self._emit(cr, EXCECAO, L5, conf_key="ambiguous", evid=ev, descartados=desc,
                              motivo=f"cliente identificado por {kind}, mas {brl(cr.valor)} não fecha com nenhum título "
                                     f"aberto nem dentro da tolerância")
        st, klass = inband[0]
        diff = cr.valor - st.disponivel
        ev = ev + [Evidencia("diferenca", f"crédito {brl(cr.valor)} vs saldo {brl(st.disponivel)} de {st.id}: "
                                          f"{brl(diff)} ({pct(diff / st.disponivel)}) → {klass}")]
        twin = self._blocked(st)
        if twin:
            return self._emit(cr, EXCECAO, L5, conf_key="ambiguous", evid=ev, descartados=desc,
                              motivo=f"{st.id} é possível duplicata de {twin}, já liquidado")
        status, key = self._policy(klass, kind if kind == "cnpj" else "nome")
        return self._by_class(cr, L5, st, klass, status, key, kind, ev, desc)

    def step_l3b(self, cr: Lancamento) -> Resultado | None:
        if cr.nosso_numero or cr.cnpj:
            return None
        if nm.payer_tokens(nm.payer_text(cr.historico, self.cfg), self.cfg):
            return None                       # tem nome: não é "sem identificação", não vale adivinhar por valor
        cands = [s for s in self.ledger.states.values() if s.disponivel == cr.valor]
        if not cands:
            return None
        ev = [Evidencia("valor", f"crédito sem nosso_numero, CNPJ ou nome; {brl(cr.valor)} coincide com o saldo de "
                                 f"{len(cands)} título(s) aberto(s) de {len(self.ledger.states)}")]
        if len(cands) > 1:
            return self._ambiguous(cr, L3B, cands, ev, [])
        st = cands[0]
        twin = self._blocked(st)
        if twin:
            return self._emit(cr, EXCECAO, L3B, conf_key="ambiguous", evid=ev,
                              motivo=f"{st.id} é possível duplicata de {twin}, já liquidado")
        return self._emit(cr, PROVAVEL, L3B, apps=[(st.id, cr.valor, ZERO)], conf_key="l3b_value_only", evid=ev,
                          motivo=f"só o valor aponta para {st.id} ({st.titulo.cliente_nome}); sem nome nem CNPJ, "
                                 f"um humano precisa confirmar")

    # ------------------------------------------------------------------ execução

    def run(self) -> MatchRun:
        steps = [self.step_l1, self.step_l1b, self.step_l2, self.step_l3, self.step_l4, self.step_l5, self.step_l3b]
        for step in steps:
            for cr in self.creditos:
                if credit_id(cr) not in self.results:
                    step(cr)
        for cr in self.creditos:
            if credit_id(cr) not in self.results:
                self._unidentified(cr)
        ordered = [self.results[credit_id(c)] for c in self.creditos]
        return MatchRun(ordered, self.debitos, self.duplicatas, self.ledger, self._flags(), list(self.ledger.warnings),
                        self.cfg, engine=self)

    def _unidentified(self, cr: Lancamento) -> None:
        kind, custs, ev = self._anchor(cr)
        if kind:
            names = ", ".join(self.customers[c].aliases[0] for c in custs)
            motivo = f"pagador identificado por {kind} ({names}), mas o cliente não tem título aberto que explique {brl(cr.valor)}"
        elif cr.nosso_numero:
            motivo = f"nosso_numero {cr.nosso_numero} não existe nos títulos carregados"
        else:
            motivo = "sem nosso_numero, CNPJ conhecido, nome compatível ou valor que identifique um título"
        self._emit(cr, NAO_IDENTIFICADO, "—", conf_key="none", evid=ev, motivo=motivo, residuo=True)

    def _flags(self) -> dict[str, list[str]]:
        flags: dict[str, list[str]] = {}
        for tid, st in self.ledger.states.items():
            twin = self._blocked(st)
            if twin:
                flags.setdefault(tid, []).append(f"duplicata_suspeita:{twin}")
            elif tid in self.sibs and st.confirmado == 0:
                flags.setdefault(tid, []).append("possivel_duplicata_nao_resolvida:" + ",".join(sorted(self.sibs[tid])))
        return flags


def detect_duplicates(states: dict[str, TituloEstado]) -> list[DuplicataEntreSistemas]:
    """L6: mesmo CNPJ, mesmo valor e mesmo vencimento em fontes DIFERENTES."""
    groups: dict[tuple, list[TituloEstado]] = {}
    for st in states.values():
        t = st.titulo
        groups.setdefault((t.cnpj, t.valor, t.vencimento), []).append(st)
    out = []
    for (cnpj, valor, venc), members in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][2], kv[0][1])):
        for a, b in itertools.combinations(sorted(members, key=lambda s: s.id), 2):
            if a.titulo.fonte == b.titulo.fonte:
                continue
            ev = [Evidencia("duplicata", f"mesmo CNPJ {cnpj}, mesmo valor {brl(valor)}, mesmo vencimento {venc.isoformat()}"),
                  Evidencia("duplicata", f"fontes diferentes: {a.titulo.fonte} × {b.titulo.fonte}; documentos "
                                         f"'{a.titulo.documento}' × '{b.titulo.documento}'"),
                  Evidencia("duplicata", f"unidade: {a.titulo.unidade or '—'} × {b.titulo.unidade or '—'}; nosso_numero: "
                                         f"{a.titulo.nosso_numero or 'ausente'} × {b.titulo.nosso_numero or 'ausente'}")]
            out.append(DuplicataEntreSistemas(a.id, b.id, cnpj, valor, venc, Decimal("0.70"), tuple(ev)))
    return out


def match(titulos: list[Titulo], lancamentos: list[Lancamento], cfg: MatchConfig | None = None) -> MatchRun:
    from .config import load_config
    run = Engine(titulos, lancamentos, cfg or load_config()).run()
    check_invariants(run)
    return run


def check_invariants(run: MatchRun) -> None:
    """Falha ruidosamente se qualquer regra dura ou de totais for violada."""
    cfg = run.cfg
    ids = [r.credito_id for r in run.resultados]
    if len(ids) != len(set(ids)):
        raise InvariantError("crédito com mais de um resultado")
    for st in run.ledger.states.values():
        if st.confirmado + st.sob_decisao + st.disponivel != st.valor or st.disponivel < 0:
            raise InvariantError(f"{st.id}: confirmado+sob_decisão+disponível ≠ valor ({st.valor})")
    for r in run.resultados:
        if r.status == CONFIRMADO:
            if not r.aplicacoes:
                raise InvariantError(f"{r.credito_id}: confirmado sem título")
            if r.classe is None:
                if r.diferenca != 0:
                    raise InvariantError(f"{r.credito_id}: confirmado com diferença {r.diferenca} sem classe")
            elif r.classe in ("juros", "desconto"):
                lo, hi = cfg.tol_min, cfg.tol_max
                if not (cfg.tolerance_approved and lo <= r.diferenca_pct <= hi and r.classe in cfg.auto_confirm_classes):
                    raise InvariantError(f"{r.credito_id}: confirmado como {r.classe} fora da política/tolerância")
            elif r.classe == "parcial":
                if not (cfg.partial_confirm_with_nn and any(e.tipo == "nosso_numero" for e in r.evidencias)):
                    raise InvariantError(f"{r.credito_id}: parcial confirmado sem nosso_numero")
            else:
                raise InvariantError(f"{r.credito_id}: confirmado com classe {r.classe}")
    tot = run.totais()
    if sum(tot.values(), ZERO) != sum((r.valor for r in run.resultados), ZERO):
        raise InvariantError("créditos ≠ confirmado + provável + exceção + não identificado")
