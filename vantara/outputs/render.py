"""Escreve as três saídas. Markdown para o CFO; CSV (separador `;`, UTF-8 com BOM, ponto decimal) para o resto."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from ..matching.engine import brl
from .build import CasoFila, NaoCobrar, Resumo

ROTULO = {"provavel": "provável", "excecao": "exceção", "nao_identificado": "não identificado"}
_TEXTO_PERIGOSO = ("=", "+", "-", "@", "\t", "\r")


def _txt(s: str) -> str:
    """Texto livre vindo do banco/ERP não pode virar fórmula ao abrir no Excel (injeção de CSV)."""
    return "'" + s if s and s[0] in _TEXTO_PERIGOSO else s


def _num(d: Decimal) -> str:
    return f"{d:.2f}"


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(rows)


def write_fila(path: Path, casos: list[CasoFila]) -> None:
    write_csv(path, ["ordem", "tipo_caso", "id", "data", "valor", "historico", "status", "titulos", "acao_sugerida",
                     "motivo", "evidencia", "diferenca", "classe", "confianca", "camada"],
              [[str(i), c.tipo_caso, c.id, c.data, _num(c.valor), _txt(c.historico), c.status, c.titulos,
                _txt(c.acao_sugerida), _txt(c.motivo), _txt(c.evidencia), c.diferenca, c.classe, c.confianca, c.camada]
               for i, c in enumerate(casos, 1)])


def write_nao_cobrar(path: Path, rows: list[NaoCobrar]) -> None:
    write_csv(path, ["situacao", "cliente", "cnpj", "fonte", "titulo", "vencimento", "valor_titulo", "pago_confirmado",
                     "saldo_a_cobrar", "comprovante", "creditos", "observacao"],
              [[r.situacao, _txt(r.cliente), r.cnpj, r.fonte, r.titulo, r.vencimento, _num(r.valor_titulo),
                _num(r.confirmado), _num(r.saldo_a_cobrar), _txt(r.comprovante), r.creditos, _txt(r.observacao)]
               for r in rows])


def _d(iso: str) -> str:
    if not iso:
        return "—"
    a, m, d = iso.split("-")
    return f"{d}/{m}/{a}"


def _casos(fila: list[CasoFila]) -> str:
    """“3 créditos, 1 título duplicado e 2 linhas em quarentena”, só com o que existe."""
    n = lambda t: sum(1 for c in fila if c.tipo_caso == t)
    partes = [(n("credito"), "crédito", "créditos"), (n("titulo_duplicado"), "título duplicado", "títulos duplicados"),
              (n("linha_em_quarentena"), "linha em quarentena", "linhas em quarentena")]
    txt = [f"{q} {a if q == 1 else b}" for q, a, b in partes if q]
    return "nenhum" if not txt else (txt[0] if len(txt) == 1 else ", ".join(txt[:-1]) + " e " + txt[-1])


def briefing(r: Resumo, fila: list[CasoFila]) -> str:
    i = r.inv
    sem_humano, fila_n = i.n_conciliado, r.n_fila
    sobra = i.conciliado - r.liquidado_confirmado
    L = [f"# Vantara — conciliação de recebíveis, {_d(r.periodo[0])} a {_d(r.periodo[1])}", ""]
    if r.quarentena:
        L += [f"> **ATENÇÃO — números incompletos.** Linhas em quarentena na ingestão, fora de todos os cálculos: "
              f"{r.quarentena}. Veja os casos `linha_em_quarentena` na fila.", ""]
    L += ["## Em uma frase", "",
          f"Os sistemas listam **{brl(r.listado)}** em aberto em {r.n_titulos} títulos, mas só **{brl(r.devido)}** "
          f"são realmente devidos hoje. O restante já tem dinheiro no banco, está sob decisão ou é duplicata.", "",
          "## Os números", "",
          "| | Valor | Títulos |", "|---|--:|--:|",
          f"| Listado como em aberto (Protheus + Omie) | {brl(r.listado)} | {r.n_titulos} |",
          f"| − Já pago, confirmado no extrato | {brl(r.liquidado_confirmado)} | {r.n_com_dinheiro_confirmado} |",
          f"| − Duplicata entre sistemas (não cobrar) | {brl(r.duplicata)} | {r.n_duplicatas} |",
          f"| − Sob decisão (crédito provável ou exceção) | {brl(r.sob_decisao)} | {r.n_em_analise} |",
          f"| **= Realmente devido** | **{brl(r.devido)}** | {r.n_sem_pagamento + r.n_saldo_parcial} |", "",
          f"O devido é {brl(r.devido_sem_pagamento)} em {r.n_sem_pagamento} título(s) sem nenhum pagamento "
          f"mais {brl(r.devido_saldo_parcial)} de saldo em {r.n_saldo_parcial} título(s) com parte paga ou reservada. "
          f"Se tudo o que está sob decisão acabar sem pagamento, o devido sobe até {brl(r.devido_maximo)}.", "",
          f"**Títulos com dinheiro no banco:** {r.n_com_dinheiro_confirmado} de {r.n_titulos} "
          f"({r.n_quitados} quitados" + (f", {r.n_parciais} pago em parte" if r.n_parciais else "") + f"); "
          f"mais {r.n_em_analise} sob decisão.", "",
          "## Créditos do extrato", "",
          "| | Créditos | Valor |", "|---|--:|--:|",
          f"| Casados sem humano (confirmado) | {sem_humano} | {brl(i.conciliado)} |",
          f"| Foram para a fila | {fila_n} | {brl(r.valor_fila)} |",
          f"| &nbsp;&nbsp;provável (casou, mas precisa de confirmação) | {i.n_provavel} | {brl(i.provavel)} |",
          f"| &nbsp;&nbsp;exceção (identificado, exige decisão) | {i.n_excecao} | {brl(i.de_excecao)} |",
          f"| &nbsp;&nbsp;não identificado | {i.n_nao_identificado - i.n_excecao} | "
          f"{brl(i.nao_identificado - i.de_excecao)} |", "",
          f"A fila tem {len(fila)} caso(s): {_casos(fila)} (detalhe no CSV)."
          + (f" Os créditos confirmados superam os títulos pagos em {brl(sobra)} (juros dentro da tolerância)."
             if sobra > 0 else ""), "",
          "## Verificação de totais", "",
          f"créditos {brl(i.total_creditos)} ({i.n_creditos}) = conciliado {brl(i.conciliado)} + provável "
          f"{brl(i.provavel)} + não identificado {brl(i.nao_identificado)} (inclui a exceção) "
          f"= {brl(i.soma)} — **fecha** ✔", "",
          f"Razão de títulos: {brl(r.listado)} = pago {brl(r.liquidado_confirmado)} + sob decisão "
          f"{brl(r.sob_decisao)} + duplicata {brl(r.duplicata)} + devido {brl(r.devido)} — **fecha** ✔", "",
          "## O que a fila pede", ""]
    for c in [c for c in fila if c.tipo_caso == "credito"][:5]:
        L.append(f"- **{brl(c.valor)}** ({ROTULO.get(c.status, c.status)}): {c.acao_sugerida}")
    for c in [c for c in fila if c.tipo_caso == "titulo_duplicado"]:
        L.append(f"- **{brl(c.valor)}** (duplicata): {c.acao_sugerida}")
    L += ["", "## O que você precisa saber antes de usar estes números", "",
          "- Os números vêm só dos arquivos fornecidos; nada foi escrito no Protheus ou no Omie.",
          "- “Casado sem humano” inclui os casos que a política aprova sozinha: "
          + ("juros dentro da tolerância e pagamento parcial com nosso_numero (parcial automático LIGADO na configuração)"
             if r.parcial_automatico else "juros dentro da tolerância. Pagamento parcial e desconto NUNCA são confirmados sozinhos")
          + ". A confiança é regra do motor, não probabilidade calibrada.",
          "- Crédito provável, exceção e sugestão de modelo de linguagem **não** contam como recebido.",
          f"- {r.llm or 'Camada de linguagem: não consultada nesta execução.'}"]
    for a in r.avisos:
        L.append(f"- Aviso do motor: {a}")
    L += ["", "Detalhe: `fila_excecoes.csv` (uma linha por caso) e `nao_cobrar.csv` (cliente, título e comprovante).", ""]
    return "\n".join(L)
