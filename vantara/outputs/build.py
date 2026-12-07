"""Constrói, a partir do resultado do motor, os números do briefing, a fila de exceções e a lista "não cobrar".

Nada aqui decide casamento: só lê `MatchRun`. A invariante de totais é conferida AQUI, antes de qualquer arquivo ser
escrito: se não fechar, `TotalsError` impede a geração das saídas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..ingest.schema import Lancamento
from ..matching.engine import MatchRun, brl, credit_id, pct
from ..matching.models import CONFIRMADO, EXCECAO, NAO_IDENTIFICADO, PROVAVEL, Resultado
from ..matching.report import ledger_summary

ZERO = Decimal("0.00")


class TotalsError(Exception):
    """A invariante de totais não fechou: as saídas NÃO são geradas."""


# ------------------------------------------------------------------ invariante de totais

@dataclass(frozen=True)
class Invariant:
    total_creditos: Decimal
    n_creditos: int
    conciliado: Decimal
    n_conciliado: int
    provavel: Decimal
    n_provavel: int
    nao_identificado: Decimal          # inclui exceção (crédito identificado, mas que exige decisão)
    n_nao_identificado: int
    de_excecao: Decimal
    n_excecao: int

    @property
    def soma(self) -> Decimal:
        return self.conciliado + self.provavel + self.nao_identificado


def check_totals(run: MatchRun, creditos: list[Lancamento]) -> Invariant:
    """créditos do extrato (lidos na ingestão) = conciliado + provável + não identificado.

    O lado esquerdo vem dos registros de entrada, não dos resultados do motor; assim um crédito que o motor
    perdesse, duplicasse ou contasse em dois status faz a conta não fechar. Falha com a diferença e os ids.
    """
    entrada = {credit_id(c): c.valor for c in creditos if c.sentido == "C"}
    res = {r.credito_id: r for r in run.resultados}
    problemas: list[str] = []
    if len(res) != len(run.resultados):
        problemas.append("há crédito repetido nos resultados do motor")
    ausentes = sorted(set(entrada) - set(res))
    extras = sorted(set(res) - set(entrada))
    if ausentes:
        problemas.append(f"créditos do extrato sem resultado no motor: {ausentes}")
    if extras:
        problemas.append(f"resultados do motor sem crédito no extrato: {extras}")
    for cid in sorted(set(entrada) & set(res)):
        if entrada[cid] != res[cid].valor:
            problemas.append(f"{cid}: valor no extrato {entrada[cid]} ≠ valor no resultado {res[cid].valor}")

    def soma(*sts: str) -> tuple[Decimal, int]:
        rs = [r for r in run.resultados if r.status in sts]
        return sum((r.valor for r in rs), ZERO), len(rs)

    conc, n_conc = soma(CONFIRMADO)
    prov, n_prov = soma(PROVAVEL)
    ni, n_ni = soma(NAO_IDENTIFICADO, EXCECAO)
    exc, n_exc = soma(EXCECAO)
    outros = [r.credito_id for r in run.resultados if r.status not in (CONFIRMADO, PROVAVEL, EXCECAO, NAO_IDENTIFICADO)]
    if outros:
        problemas.append(f"créditos com status desconhecido: {outros}")
    inv = Invariant(sum(entrada.values(), ZERO), len(entrada), conc, n_conc, prov, n_prov, ni, n_ni, exc, n_exc)
    if inv.soma != inv.total_creditos or inv.n_conciliado + inv.n_provavel + inv.n_nao_identificado != inv.n_creditos:
        problemas.append(f"créditos {brl(inv.total_creditos)} ({inv.n_creditos}) ≠ conciliado {brl(conc)} + provável "
                         f"{brl(prov)} + não identificado {brl(ni)} = {brl(inv.soma)} "
                         f"({n_conc + n_prov + n_ni} créditos); diferença {brl(inv.total_creditos - inv.soma)}")
    if problemas:
        raise TotalsError("INVARIANTE DE TOTAIS NÃO FECHA; nenhuma saída foi gerada. " + " | ".join(problemas))
    return inv


# ------------------------------------------------------------------ títulos

@dataclass(frozen=True)
class TituloLinha:
    id: str
    cliente: str
    cnpj: str
    fonte: str
    documento: str
    vencimento: str
    valor: Decimal
    confirmado: Decimal
    sob_decisao: Decimal
    saldo: Decimal                      # o que ainda pode ser cobrado/baixado (disponível no razão)
    situacao: str                       # quitado | parcial | em_analise | duplicata | sem_pagamento
    creditos: tuple[str, ...]
    duplicata_de: tuple[str, ...]


def titulos_linhas(run: MatchRun) -> list[TituloLinha]:
    out = []
    for tid, st in run.ledger.states.items():
        t = st.titulo
        dups = tuple(sorted(f.split(":", 1)[1] for f in run.flags.get(tid, []) if f.startswith("duplicata_suspeita:")))
        creditos = tuple(dict.fromkeys(m.credito_id for m in st.movs))
        if dups:
            sit = "duplicata"
        elif st.sob_decisao > 0:
            sit = "em_analise"
        elif st.confirmado >= st.valor:
            sit = "quitado"
        elif st.confirmado > 0:
            sit = "parcial"
        else:
            sit = "sem_pagamento"
        out.append(TituloLinha(tid, t.cliente_nome, t.cnpj, t.fonte, t.documento, t.vencimento.isoformat(), st.valor,
                               st.confirmado, st.sob_decisao, st.disponivel, sit, creditos, dups))
    return sorted(out, key=lambda x: (x.fonte, x.id))


# ------------------------------------------------------------------ resumo para o CFO

@dataclass(frozen=True)
class Resumo:
    inv: Invariant
    listado: Decimal
    n_titulos: int
    liquidado_confirmado: Decimal
    sob_decisao: Decimal
    duplicata: Decimal
    devido: Decimal
    devido_sem_pagamento: Decimal
    devido_saldo_parcial: Decimal
    n_quitados: int
    n_parciais: int
    n_em_analise: int
    n_duplicatas: int
    n_sem_pagamento: int
    n_com_dinheiro_confirmado: int
    n_fila: int
    valor_fila: Decimal
    periodo: tuple[str, str]
    quarentena: dict[str, int] = field(default_factory=dict)
    llm: str = ""
    avisos: tuple[str, ...] = ()
    n_saldo_parcial: int = 0            # títulos com saldo aberto que já têm parte paga ou reservada
    parcial_automatico: bool = False    # a política deixa confirmar parcial sem humano (padrão: não)

    @property
    def devido_maximo(self) -> Decimal:
        """Se tudo o que está sob decisão acabar não pago, o devido sobe até aqui (exclui a duplicata)."""
        return self.devido + self.sob_decisao


def summarize(run: MatchRun, creditos: list[Lancamento], quarentena: dict[str, int] | None = None,
              llm: str = "") -> Resumo:
    inv = check_totals(run, creditos)
    try:
        led = ledger_summary(run)
    except AssertionError as exc:
        raise TotalsError(f"INVARIANTE DO RAZÃO DE TÍTULOS NÃO FECHA; nenhuma saída foi gerada. {exc}") from exc
    tl = titulos_linhas(run)
    cont = lambda s: sum(1 for t in tl if t.situacao == s)
    sem_pag = sum((t.saldo for t in tl if t.situacao == "sem_pagamento"), ZERO)
    # tudo o que não é duplicata e ainda tem saldo cobrável; o que não é "sem pagamento" é saldo de título já mexido
    # (pago em parte, ou com parte reservada a crédito provável/exceção)
    devido_tl = sum((t.saldo for t in tl if t.situacao != "duplicata"), ZERO)
    saldo_parc = devido_tl - sem_pag
    if devido_tl != led["devido_confirmado"]:
        raise TotalsError(f"INVARIANTE DO DEVIDO NÃO FECHA: soma dos saldos por título {brl(devido_tl)} ≠ devido do "
                          f"razão {brl(led['devido_confirmado'])}; nenhuma saída foi gerada.")
    fila = [r for r in run.resultados if r.status != CONFIRMADO]
    datas = sorted(r.data.isoformat() for r in run.resultados)
    avisos = list(run.ledger.warnings)
    q = {k: v for k, v in (quarentena or {}).items() if v}
    return Resumo(inv, led["listado"], len(tl), led["liquidado_confirmado"], led["sob_decisao"],
                  led["duplicata_suspeita"], led["devido_confirmado"], sem_pag, saldo_parc,
                  cont("quitado"), cont("parcial"), cont("em_analise"), cont("duplicata"), cont("sem_pagamento"),
                  sum(1 for t in tl if t.confirmado > 0), len(fila), sum((r.valor for r in fila), ZERO),
                  (datas[0], datas[-1]) if datas else ("", ""), q, llm, tuple(avisos),
                  sum(1 for t in tl if t.situacao in ("parcial", "em_analise") and t.saldo > 0),
                  bool(run.cfg.partial_confirm_with_nn))


# ------------------------------------------------------------------ fila de exceções

def sugerir_acao(r: Resultado) -> str:
    ids = ", ".join(r.titulo_ids)
    if r.status == NAO_IDENTIFICADO:
        return ("Identificar o pagador (comprovante do Pix/banco ou contato com o cliente). "
                "Enquanto isso, manter como recebimento não aplicado; não baixar nenhum título.")
    if r.status == PROVAVEL:
        if r.camada.startswith("L7"):
            return f"Analista revisa a sugestão do modelo ({ids}) e confirma ou rejeita; o modelo não decide."
        if r.camada.startswith("L3b"):
            return (f"Analista confirma com o cliente que este crédito paga {ids}: casou apenas por valor, "
                    "sem CNPJ, nosso_numero nem nome.")
        return f"Analista revisa e confirma ou rejeita o casamento com {ids}."
    if r.classe == "desconto":
        return (f"Controller decide: aprovar o desconto de {brl(abs(r.diferenca))} ({abs(r.diferenca_pct) * 100:.2f}% do título) e "
                f"baixar {ids}, ou cobrar a diferença do cliente. Até lá o título fica reservado.")
    if r.classe == "parcial":
        return (f"Controller/analista decide: tratar como pagamento parcial de {ids} (o saldo de "
                f"{brl(abs(r.diferenca))} segue aberto e deve ser cobrado) ou devolver/identificar o crédito. "
                f"Pela regra, parcial nunca é confirmado sozinho; o título fica reservado e fora da cobrança até a decisão.")
    if r.classe in ("fora_da_tolerancia", "excedente", "juros"):
        return (f"Contas a receber contata o cliente sobre a diferença de {brl(r.diferenca)}; "
                f"não baixar {ids} até a decisão.")
    return f"Analista escolhe o título correto entre os candidatos ({ids or 'ver evidência'}) e registra a decisão."


@dataclass(frozen=True)
class CasoFila:
    tipo_caso: str
    id: str
    data: str
    valor: Decimal
    historico: str
    status: str
    titulos: str
    acao_sugerida: str
    motivo: str
    evidencia: str
    diferenca: str
    classe: str
    confianca: str
    camada: str


def fila_excecoes(run: MatchRun, quarentenadas: dict[str, list] | None = None) -> list[CasoFila]:
    """Um caso por linha: crédito fora do automático, título duplicado e linha de arquivo em quarentena."""
    casos: list[CasoFila] = []
    for r in run.resultados:
        if r.status == CONFIRMADO:
            continue
        ev = " | ".join(f"{e.tipo}: {e.detalhe}" for e in r.evidencias)
        if r.descartados:
            ev += (" | " if ev else "") + "descartados: " + "; ".join(r.descartados)
        casos.append(CasoFila(
            "credito", r.credito_id, r.data.isoformat(), r.valor, r.historico, r.status, ", ".join(r.titulo_ids),
            sugerir_acao(r), r.motivo, ev,
            "" if r.diferenca is None or r.diferenca == 0 else f"{r.diferenca} ({pct(r.diferenca_pct)})",
            r.classe or "", f"{r.confianca:.2f}", r.camada))
    for d in run.duplicatas:
        ev = " | ".join(f"{e.tipo}: {e.detalhe}" for e in d.evidencias)
        casos.append(CasoFila(
            "titulo_duplicado", f"{d.a} = {d.b}", d.vencimento.isoformat(), d.valor, "", "duplicata_suspeita",
            f"{d.a}, {d.b}",
            "Cobrança: não cobrar o título sem comprovante. Confirmar com a unidade e cancelar o título duplicado "
            "na origem (decisão humana; este sistema não escreve no ERP).",
            "mesmo CNPJ, valor e vencimento em fontes diferentes", ev, "", "", f"{d.confianca:.2f}", "L6 duplicata"))
    for fonte, linhas in sorted((quarentenadas or {}).items()):
        for q in linhas:
            motivos = "; ".join(e.message for e in q.errors)
            casos.append(CasoFila(
                "linha_em_quarentena", f"{fonte}:{q.line}", "", ZERO, ",".join(q.cells)[:120], "fora_do_calculo", "",
                "Corrigir a linha na origem e reexportar; enquanto isso os totais estão incompletos.", motivos,
                f"linha {q.line} do arquivo de {fonte}", "", "", "", "ingestão"))
    return sorted(casos, key=lambda c: (-c.valor, c.tipo_caso, c.id))


# ------------------------------------------------------------------ lista "não cobrar"

@dataclass(frozen=True)
class NaoCobrar:
    situacao: str
    cliente: str
    cnpj: str
    fonte: str
    titulo: str
    vencimento: str
    valor_titulo: Decimal
    confirmado: Decimal
    saldo_a_cobrar: Decimal
    comprovante: str
    creditos: str
    observacao: str


def _comprovante(run: MatchRun, cid: str) -> str:
    r = next(x for x in run.resultados if x.credito_id == cid)
    linha = cid.split(":")[-1]
    return f"extrato Itaú, linha {linha}, {r.data.isoformat()}, {brl(r.valor)}, “{r.historico}”"


def nao_cobrar(run: MatchRun) -> list[NaoCobrar]:
    """Quem NÃO deve receber cobrança: quitado, parcial (só o saldo), em análise e duplicata de título quitado.

    Só entra no comprovante dinheiro que o motor viu no extrato. Em análise = reservado a um crédito provável ou
    exceção: a recomendação é segurar a cobrança até a decisão humana.
    """
    tl = {t.id: t for t in titulos_linhas(run)}
    status = {r.credito_id: r.status for r in run.resultados}
    rows: list[NaoCobrar] = []
    for t in tl.values():
        if t.situacao == "sem_pagamento":
            continue
        if t.situacao == "duplicata":
            gemeos = [tl[g] for g in t.duplicata_de if g in tl]
            comp = [c for g in gemeos for c in g.creditos]
            obs = ("duplicata do título " + ", ".join(t.duplicata_de) +
                   (": o gêmeo já tem dinheiro no banco; cobrar este seria cobrança em dobro" if any(
                       g.situacao in ("quitado", "parcial") for g in gemeos)
                    else ": o gêmeo ainda não tem comprovante; segurar a cobrança dos dois até decidir"))
            rows.append(NaoCobrar("duplicata", t.cliente, t.cnpj, t.fonte, t.documento, t.vencimento, t.valor,
                                  ZERO, ZERO, " + ".join(_comprovante(run, c) for c in comp) or "—",
                                  ", ".join(comp), obs))
            continue
        juros = [c for c in t.creditos if next(x for x in run.resultados if x.credito_id == c).classe == "juros"]
        obs = {"quitado": "quitado por crédito confirmado" + ("; o crédito pagou a mais (juros dentro da tolerância)" if juros else ""),
               "parcial": "pago em parte (confirmado): cobrar apenas o saldo",
               "em_analise": "reservado a crédito ainda não confirmado (" +
                             ", ".join(f"{c}: {status[c]}" for c in t.creditos) + "): segurar a cobrança até a decisão"}[t.situacao]
        rows.append(NaoCobrar(t.situacao, t.cliente, t.cnpj, t.fonte, t.documento, t.vencimento, t.valor, t.confirmado,
                              t.saldo, " + ".join(_comprovante(run, c) for c in t.creditos), ", ".join(t.creditos), obs))
    ordem = {"quitado": 0, "parcial": 1, "em_analise": 2, "duplicata": 3}
    return sorted(rows, key=lambda x: (ordem[x.situacao], x.cliente, x.titulo))
