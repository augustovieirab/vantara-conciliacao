"""Casos adversariais sintéticos. Cada caso declara a VERDADE antes de rodar; o motor é medido contra ela.

`conhecida` marca falha que já sabemos que existe: o harness a conta como falha (aparece nas métricas e em
docs/limitacoes.md) mas não derruba a execução; uma falha NÃO marcada derruba.
"""

from __future__ import annotations

import csv
import io
import tempfile
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable

from ..ingest import IngestError, ingest
from ..ingest.schema import Lancamento, Titulo
from ..matching import match
from ..matching.engine import credit_id
from ..outputs import fila_excecoes
from .metrics import Veredito

A, B, C_ = "11111111111111", "22222222222222", "33333333333333"


def T(doc, valor, cnpj=A, nome="Cliente Alfa Ltda", fonte="protheus", nn=None, linha=2, venc="2026-07-10"):
    return Titulo(fonte=fonte, linha_origem=linha, cliente_nome=nome, cnpj=cnpj, documento=doc,
                  vencimento=date.fromisoformat(venc), valor=Decimal(str(valor)), nosso_numero=nn)


def C(linha, valor, historico, cnpj=None, data="2026-07-15"):
    return Lancamento(fonte="itau_extrato", linha_origem=linha, data=date.fromisoformat(data), historico=historico,
                      valor=Decimal(str(valor)), sentido="C", cnpj=cnpj)


@dataclass(frozen=True)
class Resultado:
    id: str
    grupo: str
    descricao: str
    esperado: str
    obtido: str
    canal: str                      # como a operação descobre: fila | rejeicao | quarentena | silencioso | nenhum
    ok: bool
    conhecida: str | None = None    # explicação de uma falha já sabida
    veredito: Veredito | None = None

    @property
    def situacao(self) -> str:
        if self.ok:
            return "passou"
        return "falha conhecida" if self.conhecida else "FALHA INESPERADA"


@dataclass(frozen=True)
class CasoMatch:
    id: str
    grupo: str
    descricao: str
    titulos: list
    credito: Lancamento
    verdade: tuple[str, ...] | None
    deve: str                       # confirmar | fila | livre
    conhecida: str | None = None

    def rodar(self) -> Resultado:
        run = match(self.titulos, [self.credito])
        r = run.resultados[0]
        v = Veredito(self.id, r.valor, r.status, r.titulo_ids, self.verdade, self.deve == "confirmar")
        na_fila = r.credito_id in {c.id for c in fila_excecoes(run)}
        ok = not v.falso_confirmado
        if self.deve == "confirmar":
            ok = v.correto
        elif self.deve == "fila":
            ok = ok and not v.confirmado
        esperado = {"confirmar": f"confirmado em {list(self.verdade or [])}",
                    "fila": "ir para a fila, sem confirmar",
                    "livre": f"confirmar só {list(self.verdade or [])} ou ir para a fila"}[self.deve]
        obtido = r.status + (f" {list(r.titulo_ids)}" if r.titulo_ids else "") + f" ({r.camada})"
        canal = "silencioso" if v.falso_confirmado else ("fila" if na_fila else "nenhum")
        return Resultado(self.id, self.grupo, self.descricao, esperado, obtido, canal, ok, self.conhecida, v)


def casos_matching() -> list[CasoMatch]:
    pad = lambda: T("NF1", 5000, A, "Padaria Vila Nova Ltda", nn="000000000001")
    outro = lambda: T("NF2", 3000, B, "Casa do Pao Franqueado ME", linha=3)
    return [
        CasoMatch("A1", "nome abreviado sem CNPJ", "nome truncado pelo banco (como no data pack), valor único",
                  [pad(), outro()], C(2, 5000, "PIX RECEBIDO PADARIA VILA NOVA LT"), ("protheus:NF1",), "confirmar"),
        CasoMatch("A2", "nome abreviado sem CNPJ", "abreviação forte (“PAD V NOVA”), valor único",
                  [pad(), outro()], C(2, 5000, "PIX RECEBIDO PAD V NOVA"), ("protheus:NF1",), "livre"),
        CasoMatch("A3", "nome abreviado sem CNPJ", "abreviação que serve a dois clientes de mesmo valor",
                  [pad(), T("NF2", 5000, B, "Padaria Vila Velha Ltda", linha=3)],
                  C(2, 5000, "PIX RECEBIDO PADARIA VILA"), None, "fila"),
        CasoMatch("A4", "nome abreviado sem CNPJ", "homônimo: o pagador é outra empresa, sem título aberto",
                  [T("NF1", 5000, A, "Padaria Sol Ltda", nn="000000000001")],
                  C(2, 5000, "PIX RECEBIDO PADARIA SOL ME"), None, "fila",
                  conhecida="o nome é a única evidência: “Padaria Sol ME” e “Padaria Sol Ltda” têm os mesmos tokens e o "
                            "valor é único; o motor confirma o cliente errado. Os dados não distinguem os dois."),
        CasoMatch("B1", "mesmo valor, clientes diferentes", "histórico genérico, dois clientes com título de 5.000",
                  [T("NF1", 5000, A, "Padaria Vila Nova Ltda"), T("NF2", 5000, B, "Casa do Pao Franqueado ME", linha=3)],
                  C(2, 5000, "DEPOSITO NAO IDENTIFICADO"), None, "fila"),
        CasoMatch("B2", "mesmo valor, clientes diferentes", "o nome do segundo cliente aparece no histórico",
                  [T("NF1", 5000, A, "Padaria Vila Nova Ltda"), T("NF2", 5000, B, "Casa do Pao Franqueado ME", linha=3)],
                  C(2, 5000, "PIX RECEBIDO CASA DO PAO FRANQUEADO"), ("protheus:NF2",), "livre"),
        CasoMatch("B3", "mesmo valor, clientes diferentes", "o CNPJ do primeiro cliente aparece no histórico",
                  [T("NF1", 5000, A, "Padaria Vila Nova Ltda"), T("NF2", 5000, B, "Casa do Pao Franqueado ME", linha=3)],
                  C(2, 5000, f"PIX RECEBIDO {A}", cnpj=A), ("protheus:NF1",), "confirmar"),
        CasoMatch("B4", "mesmo valor, clientes diferentes", "dois títulos de 5.000 do MESMO cliente, CNPJ no histórico",
                  [T("NF1", 5000, A, "Padaria Vila Nova Ltda"), T("NF2", 5000, A, "Padaria Vila Nova Ltda", linha=3)],
                  C(2, 5000, f"PIX RECEBIDO {A}", cnpj=A), None, "fila"),
        CasoMatch("C1", "pagamento agregado ambíguo", "4.000 = 1.500+2.500 = 2.000+2.000, mesmo cliente",
                  [T("NF1", 1500, A), T("NF2", 2500, A, linha=3), T("NF3", 2000, A, linha=4), T("NF4", 2000, A, linha=5)],
                  C(2, 4000, f"TED RECEBIDA {A}", cnpj=A), None, "fila"),
        CasoMatch("C2", "pagamento agregado ambíguo", "controle: só uma combinação soma 4.000",
                  [T("NF1", 1500, A), T("NF2", 2500, A, linha=3), T("NF3", 700, A, linha=4)],
                  C(2, 4000, f"TED RECEBIDA {A}", cnpj=A), ("protheus:NF1", "protheus:NF2"), "confirmar"),
        CasoMatch("C3", "pagamento agregado ambíguo", "4.000 = títulos de clientes diferentes, sem identificação",
                  [T("NF1", 1500, A, "Padaria Vila Nova Ltda"), T("NF2", 2500, B, "Casa do Pao Franqueado ME", linha=3)],
                  C(2, 4000, "DEPOSITO NAO IDENTIFICADO"), None, "fila"),
    ]


# ------------------------------------------------------------------ casos de ingestão (arquivo)

def _rows(path: Path) -> tuple[list[str], list[list[str]]]:
    rs = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8")), delimiter=";" if ";" in path.read_text(encoding="utf-8").splitlines()[0] else ","))
    return rs[0], rs[1:]


def _escrever(path: Path, header, rows, delim) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delim, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


def _ingerir(path: Path, fonte: str):
    try:
        return ingest(path, fonte), None
    except IngestError as exc:
        return None, exc


@dataclass(frozen=True)
class CasoArquivo:
    id: str
    grupo: str
    descricao: str
    fonte: str
    arquivo: str
    mutar: Callable[[list[str], list[list[str]]], tuple[list[str], list[list[str]]]]
    julgar: Callable                    # (res, exc, baseline) -> (ok, esperado, obtido, canal)
    delim: str = ";"
    conhecida: str | None = None

    def rodar(self, pack: Path) -> Resultado:
        base = ingest(pack / self.arquivo, self.fonte)
        header, rows = _rows(pack / self.arquivo)
        h2, r2 = self.mutar(list(header), [list(r) for r in rows])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / self.arquivo
            _escrever(p, h2, r2, self.delim)
            res, exc = _ingerir(p, self.fonte)
        ok, esperado, obtido, canal = self.julgar(res, exc, base)
        return Resultado(self.id, self.grupo, self.descricao, esperado, obtido, canal, ok, self.conhecida)


def _troca(r: list[list[str]], col: int, de: str, para: str):
    achou = False
    for row in r:
        if row[col] == de and not achou:
            row[col], achou = para, True
    assert achou, f"valor {de!r} não encontrado para o caso"
    return r


def _julga_rejeicao(coluna: str):
    def j(res, exc, base):
        ok = exc is not None and coluna in str(exc)
        return (ok, f"arquivo rejeitado citando a coluna “{coluna}”",
                "aceito em silêncio" if exc is None else f"rejeitado: {str(exc)[:110]}", "rejeicao" if exc else "silencioso")
    return j


def _julga_valor_ruim(valor_certo: Decimal, idx_campo: str = "valor"):
    """Aceitável: rejeitar o arquivo, pôr a linha em quarentena, ou ler o MESMO valor do arquivo original.
    Inaceitável: aparecer um valor que não existia no original (leitura errada sem aviso)."""
    def j(res, exc, base):
        esperado = f"rejeitar, quarentenar ou ler {valor_certo}"
        if exc is not None:
            return True, esperado, f"rejeitado: {str(exc)[:260]}", "rejeicao"
        novos = {getattr(r, idx_campo) for r in res.records} - {getattr(r, idx_campo) for r in base.records}
        if novos:
            return False, esperado, f"lido como {', '.join(str(x) for x in sorted(novos))} sem aviso", "silencioso"
        if res.quarantined:
            return True, esperado, f"{len(res.quarantined)} linha(s) em quarentena", "quarentena"
        return True, esperado, f"lido corretamente como {valor_certo}", "nenhum"
    return j


def casos_arquivo() -> list[CasoArquivo]:
    EX, PR, OM = "03_extrato_bancario_jul2026.csv", "01_contas_a_receber_protheus_jul2026.csv", "02_titulos_unidade_norte_omie_jul2026.csv"

    def renomear(i, novo):
        return lambda h, r: (h[:i] + [novo] + h[i + 1:], r)

    def reordenar(h, r):
        ordem = list(reversed(range(len(h))))
        return [h[i] for i in ordem], [[row[i] for i in ordem] for row in r]

    def juros_ponto(h, r):                 # 18.450,00 -> 18450.00 no extrato (BR) 
        return h, _troca(r, 3, "18.450,00", "18450.00")

    def milhar_sem_decimal(h, r):          # 3.200,00 -> 3.200 (milhar BR, sem centavos)
        return h, _troca(r, 3, "3.200,00", "3.200")

    def omie_milhar(h, r):                 # Omie em ponto decimal recebe "3.400" (era 3400.00, em formato BR sem centavos)
        return h, _troca(r, 4, "3400.00", "3.400")

    def protheus_ponto(h, r):
        return h, _troca(r, 8, "125.000,00", "125000.00")

    def julga_reordem(res, exc, base):
        ok = exc is None and [x.to_dict() for x in res.records] == [x.to_dict() for x in base.records]
        return (ok, "mesmos registros, colunas lidas por nome", "idêntico" if ok else ("rejeitado" if exc else "diferente"),
                "nenhum" if ok else "rejeicao")

    return [
        CasoArquivo("D1", "coluna renomeada", "extrato: “valor” virou “vlr_total”", "itau_extrato", EX, renomear(3, "vlr_total"),
                    _julga_rejeicao("valor")),
        CasoArquivo("D2", "coluna renomeada", "Protheus: “cnpj” virou “documento_fiscal”", "protheus", PR, renomear(1, "documento_fiscal"),
                    _julga_rejeicao("cnpj")),
        CasoArquivo("D3", "coluna renomeada", "Omie: “amount” virou “valor”", "omie", OM, renomear(4, "valor"),
                    _julga_rejeicao("amount"), delim=","),
        CasoArquivo("D4", "coluna renomeada", "controle: mesmas colunas em outra ordem", "itau_extrato", EX, reordenar, julga_reordem),
        CasoArquivo("E1", "valor com ponto em vez de vírgula", "extrato (pt-BR): 18.450,00 chega como 18450.00",
                    "itau_extrato", EX, juros_ponto, _julga_valor_ruim(Decimal("18450.00"))),
        CasoArquivo("E2", "valor com ponto em vez de vírgula", "Protheus (pt-BR): 125.000,00 chega como 125000.00",
                    "protheus", PR, protheus_ponto, _julga_valor_ruim(Decimal("125000.00"))),
        CasoArquivo("E3", "valor com ponto em vez de vírgula", "extrato: “3.200” (milhar pt-BR sem centavos)",
                    "itau_extrato", EX, milhar_sem_decimal, _julga_valor_ruim(Decimal("3200.00"))),
        CasoArquivo("E4", "valor com ponto em vez de vírgula", "Omie (ponto decimal): “3.400” chega no lugar de 3400.00",
                    "omie", OM, omie_milhar, _julga_valor_ruim(Decimal("3400.00")), delim=","),
    ]


def rodar_todos(pack: Path) -> list[Resultado]:
    return [c.rodar() for c in casos_matching()] + [c.rodar(pack) for c in casos_arquivo()]
