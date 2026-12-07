"""Teste de propriedade: cenários aleatórios (semente fixa) em que SABEMOS a resposta certa.

Verifica (a) as invariantes duras em qualquer cenário, (b) reprodutibilidade sob embaralhamento e
(c) que nenhum crédito é confirmado no título errado quando os nomes dos clientes são distinguíveis.
"""

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from helpers import C, D, T
from vantara.matching import match

FIRST = ["PADARIA", "MERCADO", "ACOUGUE", "EMPORIO", "CONFEITARIA", "LANCHONETE", "TRANSPORTES", "DISTRIBUIDORA"]
SECOND = ["ESTRELA", "HORIZONTE", "CENTRAL", "MONTANHA", "RIO", "SOL", "VALE", "PORTO"]
THIRD = ["ALIMENTOS", "COMERCIO", "SERVICOS", "FRANQUIAS", "BEBIDAS"]


def scenario(seed: int):
    rnd = random.Random(seed)
    firsts = rnd.sample(FIRST, 6)                       # 1ª palavra única por cliente: nomes distinguíveis
    customers = []
    for i, f in enumerate(firsts):
        customers.append({"cnpj": f"{i + 1:014d}", "nome": f"{f.title()} {rnd.choice(SECOND).title()} "
                                                          f"{rnd.choice(THIRD).title()} Ltda", "key": f})
    titulos, truth, n = [], [], 0
    for c in customers:
        for _ in range(rnd.randint(1, 4)):
            n += 1
            valor = Decimal(rnd.randint(50, 5000)) * 10 + Decimal(rnd.choice([0, 25, 50]))
            nn = f"{n:012d}" if rnd.random() < 0.7 else None
            titulos.append(T(f"NF{n}", valor, cnpj=c["cnpj"], nome=c["nome"], nn=nn, linha=n + 1,
                             venc=(date(2026, 7, 1) + timedelta(days=rnd.randint(0, 28))).isoformat(),
                             fonte=rnd.choice(["protheus", "omie"]) if nn is None else "protheus"))
    cust = {c["cnpj"]: c for c in customers}
    pool = list(titulos)
    rnd.shuffle(pool)
    creditos, line = [], 1
    day = date(2026, 7, 10)
    while pool:
        t = pool.pop()
        kind = rnd.choice(["exact", "exact", "parcial", "juros", "desconto", "soma", "alheio"])
        group = [t]
        if kind == "soma":
            same = [p for p in pool if p.cnpj == t.cnpj]
            if same:
                other = rnd.choice(same)
                pool.remove(other)
                group.append(other)
            else:
                kind = "exact"
        base = sum((g.valor for g in group), Decimal("0.00"))
        valor = {"exact": base, "soma": base, "parcial": (base / 2).quantize(Decimal("0.01")),
                 "juros": (base * Decimal("1.02")).quantize(Decimal("0.01")),
                 "desconto": (base * Decimal("0.95")).quantize(Decimal("0.01")),
                 "alheio": Decimal(rnd.randint(1, 900)) * Decimal("1.37")}[kind]
        ident = rnd.choice(["nn", "cnpj", "nome", "nome", "nada"])
        c = cust[t.cnpj]
        hist = "PIX RECEBIDO " + (f"{c['key']} {c['nome'].split()[1]} {c['nome'].split()[2]}")[:20]
        nn = cnpj = None
        if ident == "nn" and t.nosso_numero and len(group) == 1:
            nn, hist = t.nosso_numero, "LIQUIDACAO COBRANCA SIMPLES"
        elif ident == "cnpj":
            cnpj, hist = t.cnpj, "PIX RECEBIDO " + t.cnpj
        elif ident == "nada":
            hist = "DEPOSITO NAO IDENTIFICADO"
        if kind == "alheio":
            hist, nn, cnpj = "PIX RECEBIDO FULANO SICRANO BELTRANO", None, None
        day += timedelta(days=rnd.choice([0, 1]))
        line += 1
        creditos.append((C(line, valor, hist, data=day.isoformat(), nn=nn, cnpj=cnpj),
                         [] if kind == "alheio" else [g.documento for g in group], kind, ident))
    return titulos, creditos


SEEDS = range(300)


@pytest.mark.parametrize("chunk", [range(i, i + 50) for i in range(0, 300, 50)])
def test_invariants_reproducibility_and_no_wrong_confirmation(chunk):
    wrong, confirmed = [], 0
    for seed in chunk:
        titulos, creditos = scenario(seed)
        lanc = [c for c, *_ in creditos]
        run = match(titulos, lanc)                                # check_invariants roda dentro
        truth = {f"itau_extrato:{c.linha_origem}": (set(docs), kind, ident) for c, docs, kind, ident in creditos}
        for r in run.resultados:
            if r.status != "confirmado":
                continue
            confirmed += 1
            docs, kind, ident = truth[r.credito_id]
            got = {t.split(":", 1)[1].split("@")[0] for t in r.titulo_ids}
            if got != docs:
                wrong.append((seed, r.credito_id, kind, ident, r.camada, sorted(got), sorted(docs), r.motivo))
        for st in run.ledger.states.values():
            assert st.disponivel >= 0 and sum(m.valor + m.ajuste for m in st.movs) <= st.valor
        base = [r.to_dict() for r in run.resultados]
        rnd = random.Random(seed)
        t2, l2 = list(titulos), list(lanc)
        rnd.shuffle(t2), rnd.shuffle(l2)
        assert [r.to_dict() for r in match(t2, l2).resultados] == base
    assert confirmed > 0
    assert not wrong, f"{len(wrong)} confirmação(ões) no título errado, p.ex.: {wrong[:3]}"
