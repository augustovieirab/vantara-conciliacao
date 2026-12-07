"""Fábricas de dados sintéticos para testar o motor sem passar pela ingestão."""

from datetime import date
from decimal import Decimal

from vantara.ingest.schema import Lancamento, Titulo

D = Decimal


def T(doc, valor, cnpj="11111111111111", nome="Cliente Alfa Ltda", venc="2026-07-10", fonte="protheus", nn=None,
      linha=2, unidade=None):
    return Titulo(fonte=fonte, linha_origem=linha, cliente_nome=nome, cnpj=cnpj, documento=doc,
                  vencimento=date.fromisoformat(venc), valor=D(str(valor)), nosso_numero=nn, unidade=unidade)


def C(linha, valor, historico="PIX RECEBIDO CLIENTE ALFA", data="2026-07-15", nn=None, cnpj=None, sentido="C"):
    return Lancamento(fonte="itau_extrato", linha_origem=linha, data=date.fromisoformat(data), historico=historico,
                      valor=D(str(valor)), sentido=sentido, nosso_numero=nn, cnpj=cnpj)
