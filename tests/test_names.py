from vantara.matching import load_config
from vantara.matching import names as nm

CFG = load_config()


def score(payer_hist: str, title_name: str):
    p = nm.payer_tokens(nm.payer_text(payer_hist, CFG), CFG)
    s, pairs = nm.name_match(p, nm.title_tokens(title_name, CFG))
    return s, len(p), pairs


def test_payer_text_strips_payment_method_prefix():
    assert nm.payer_text("PIX RECEBIDO PADARIA VILA NOVA LT", CFG) == "PADARIA VILA NOVA LT"
    assert nm.payer_text("TED RECEBIDA CNPJ 66777888000199", CFG) == "66777888000199"
    assert nm.payer_text("DEPOSITO NAO IDENTIFICADO", CFG) == ""
    assert nm.payer_tokens(nm.payer_text("PIX RECEBIDO 11222333000166", CFG), CFG) == []


REAL = [   # (histórico do extrato, nome no cadastro) que DEVEM casar, nomes reais do data pack
    ("PIX RECEBIDO PADARIA VILA NOVA LT", "Padaria Vila Nova Ltda"),
    ("TED RECEBIDA DOCE PONTO COM ALIME", "Doce Ponto Comercio de Alimentos"),
    ("PIX RECEBIDO CANTINHO MINEIRO FRA", "Cantinho Mineiro Franquias Ltda"),
    ("PIX RECEBIDO SABOR CIA", "Rede Sabor & Cia Ltda"),
    ("PIX RECEBIDO NORTE PANIFICADOS EI", "NORTE PANIFICADOS EIRELI"),
    ("PIX RECEBIDO EMPORIO BELA VISTA A", "Emporio Bela Vista Alimentos SA"),
    ("PIX RECEBIDO EMPORIO BELA VISTA A", "BELA VISTA EMPORIO S/A"),    # ordem trocada, sem "Alimentos"
]


def test_real_names_match():
    for hist, name in REAL:
        s, n, pairs = score(hist, name)
        assert s >= CFG.name_min_score and len(pairs) >= CFG.name_min_tokens, (hist, name, s, pairs)


FALSE_FRIENDS = [
    ("PIX RECEBIDO SABOR CIA", "Sabor Express Delivery ME"),
    ("PIX RECEBIDO PADARIA VILA NOVA LT", "Padoca Central Ltda"),
    ("PIX RECEBIDO PADARIA VILA NOVA LT", "Casa do Pao Franqueado ME"),
    ("PIX RECEBIDO NORTE PANIFICADOS EI", "TRIGO E CIA NORTE LTDA"),
    ("PIX RECEBIDO EMPORIO BELA VISTA A", "Grao Nobre Comercio Ltda"),
    # 2 de 3 tokens (0,67): só o limiar de score separa isto de um casamento
    ("PIX RECEBIDO PADARIA VILA NOVA", "Padaria Vila Sul Ltda"),
]


def test_false_friends_do_not_match():
    for hist, name in FALSE_FRIENDS:
        s, n, pairs = score(hist, name)
        assert not (s >= CFG.name_min_score and len(pairs) >= CFG.name_min_tokens), (hist, name, s, pairs)


def test_single_generic_token_never_identifies_anyone():
    s, n, pairs = score("PIX RECEBIDO PADARIA", "Padaria Vila Nova Ltda")
    assert n == 1 and len(pairs) < CFG.name_min_tokens


def test_accents_case_and_punctuation_are_ignored():
    s, n, pairs = score("PIX RECEBIDO ACOUGUE SAO JOAO", "Açougue São João S.A.")
    assert s == 1 and n == 3
