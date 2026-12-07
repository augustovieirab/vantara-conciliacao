# Limitações da solução

> Gerado por `python -m vantara.evaluation --pack data_pack --docs docs/limitacoes.md --json out/avaliacao.json`. Não edite à mão: rode de novo. Os números abaixo vêm de uma execução real sobre o data pack, sem camada de linguagem (resultado 100% determinístico).

## 1. Execução

| arquivo (somente leitura) | sha256 (12 primeiros) |
|---|---|
| 01_contas_a_receber_protheus_jul2026.csv | 7cf3f399629f |
| 02_titulos_unidade_norte_omie_jul2026.csv | b75378e483ec |
| 03_extrato_bancario_jul2026.csv | ec41911a06fd |
| config/matching.yaml | a698127201e3 |

## 2. Métricas

**Conjunto dourado** (os 15 créditos do data pack contra o gabarito do briefing):

| créditos | confirmados | corretos | confirmados errados | precisão dos confirmados | casamento automático | exceção (fila) | cobertura |
|---|---|---|---|---|---|---|---|
| 15 | 11 | 11 | 0 | 100,0% | 73,3% | 26,7% | 100,0% |

**Casos adversariais de casamento** (11 casos sintéticos, verdade declarada antes de rodar):

| créditos | confirmados | corretos | confirmados errados | precisão dos confirmados | casamento automático | exceção (fila) | cobertura |
|---|---|---|---|---|---|---|---|
| 11 | 5 | 4 | 1 | 80,0% | 45,5% | 54,6% | 100,0% |

**Os dois juntos:**

| créditos | confirmados | corretos | confirmados errados | precisão dos confirmados | casamento automático | exceção (fila) | cobertura |
|---|---|---|---|---|---|---|---|
| 26 | 16 | 15 | 1 | 93,8% | 61,5% | 38,5% | 100,0% |

Definições: *precisão* = confirmados corretos ÷ confirmados (confirmar o que o gabarito manda para a fila conta como erro); *casamento automático* = confirmados ÷ créditos; *exceção* = (provável + exceção + não identificado) ÷ créditos; *cobertura* = confirmados corretos ÷ créditos que deveriam ser confirmados.

**Leia com cuidado:** o gabarito dourado foi transcrito do briefing que eu li antes de desenhar o motor, então 100% de precisão ali **não** prova que o motor generaliza. A informação nova está nos casos adversariais, e eles foram escritos por mim: cobrem o que eu pensei em testar, não o que a Vantara vai mandar.

**Divergência declarada do briefing (decisão do autor, não erro do motor):** #6 (2026-07-16, 62500.00): briefing diz confirmado, a regra do autor exige excecao. O gabarito dourado deste repositório segue a regra do autor (pagamento parcial nunca é confirmado sozinho); o briefing original o confirmava. Para reproduzir o briefing, `partial.confirm_with_nosso_numero: true` em `config/matching.yaml`, só com autorização escrita do Controller.

## 3. O que a solução não resolve no data pack, e como a operação descobre

| caso | texto | status | por quê | o que acontece com o título | como a operação descobre |
|---|---|---|---|---|---|
| 2026-07-16 R$ 62.500,00 | `LIQUIDACAO COBRANCA SIMPLES` | excecao | protheus:NF 104560: pagamento parcial (-50.00%); saldo de R$ 62.500,00 segue aberto; exige decisão humana | protheus:NF 104560 (reservado: não aparece como devido) | fila, linha 1: Controller/analista decide: tratar como pagamento parcial de protheus:NF 104560 (o saldo de R$ 62.500,00 segue aberto e deve ser cobrado) ou devolver/identificar o crédito. Pela regra, parcial nunca é confirmado sozinho; o título fica reservado e fora da cobrança até a decisão. |
| 2026-07-17 R$ 14.820,00 | `PIX RECEBIDO CANTINHO MINEIRO FRA` | excecao | protheus:NF 104571: R$ 780,00 abaixo do saldo (-5.00%): desconto/retenção a decidir; exige decisão humana | protheus:NF 104571 (reservado: não aparece como devido) | fila, linha 3: Controller decide: aprovar o desconto de R$ 780,00 (5.00% do título) e baixar protheus:NF 104571, ou cobrar a diferença do cliente. Até lá o título fica reservado. |
| 2026-07-28 R$ 5.670,00 | `DEPOSITO NAO IDENTIFICADO` | provavel | só o valor aponta para omie:FAT-2026-0340 (TRIGO E CIA NORTE LTDA); sem nome nem CNPJ, um humano precisa confirmar | omie:FAT-2026-0340 (reservado: não aparece como devido) | fila, linha 4: Analista confirma com o cliente que este crédito paga omie:FAT-2026-0340: casou apenas por valor, sem CNPJ, nosso_numero nem nome. |
| 2026-07-30 R$ 1.850,00 | `PIX RECEBIDO PADARIA VILA NOVA LT` | nao_identificado | pagador identificado por nome (Padaria Vila Nova Ltda), mas o cliente não tem título aberto que explique R$ 1.850,00 | nenhum título tocado | fila, linha 5: Identificar o pagador (comprovante do Pix/banco ou contato com o cliente). Enquanto isso, manter como recebimento não aplicado; não baixar nenhum título. |
| vencimento 2026-07-20 R$ 31.250,00 | `omie:FAT-2026-0331` e `protheus:NF 104580` | duplicata_suspeita | mesmo CNPJ, valor e vencimento em fontes diferentes | o título sem comprovante sai do devido | fila, linha 2: Cobrança: não cobrar o título sem comprovante. Confirmar com a unidade e cancelar o título duplicado na origem (decisão humana; este sistema não escreve no ERP). |

**Decisões automáticas por política, que a operação não vê como exceção** (confirmadas sem humano, mas sujeitas a regra de negócio que você definiu e eu não validei com a Vantara):

- 2026-07-23 R$ 23.358,00 → protheus:NF 104601: **juros** (R$ 458,00, +2.00%). Descoberta: só lendo o briefing ou o `nao_cobrar.csv`; não há alerta.

## 4. Casos adversariais: onde passou e onde falhou

| caso | tipo | descrição | esperado | obtido | situação |
|---|---|---|---|---|---|
| A1 | nome abreviado sem CNPJ | nome truncado pelo banco (como no data pack), valor único | confirmado em ['protheus:NF1'] | confirmado ['protheus:NF1'] (L3 nome+valor único) | passou |
| A2 | nome abreviado sem CNPJ | abreviação forte (“PAD V NOVA”), valor único | confirmar só ['protheus:NF1'] ou ir para a fila | nao_identificado (—) | passou |
| A3 | nome abreviado sem CNPJ | abreviação que serve a dois clientes de mesmo valor | ir para a fila, sem confirmar | excecao (L3 nome+valor único) | passou |
| A4 | nome abreviado sem CNPJ | homônimo: o pagador é outra empresa, sem título aberto | ir para a fila, sem confirmar | confirmado ['protheus:NF1'] (L3 nome+valor único) | FALHA CONHECIDA |
| B1 | mesmo valor, clientes diferentes | histórico genérico, dois clientes com título de 5.000 | ir para a fila, sem confirmar | excecao (L3b só valor) | passou |
| B2 | mesmo valor, clientes diferentes | o nome do segundo cliente aparece no histórico | confirmar só ['protheus:NF2'] ou ir para a fila | confirmado ['protheus:NF2'] (L3 nome+valor único) | passou |
| B3 | mesmo valor, clientes diferentes | o CNPJ do primeiro cliente aparece no histórico | confirmado em ['protheus:NF1'] | confirmado ['protheus:NF1'] (L2 CNPJ+valor) | passou |
| B4 | mesmo valor, clientes diferentes | dois títulos de 5.000 do MESMO cliente, CNPJ no histórico | ir para a fila, sem confirmar | excecao (L2 CNPJ+valor) | passou |
| C1 | pagamento agregado ambíguo | 4.000 = 1.500+2.500 = 2.000+2.000, mesmo cliente | ir para a fila, sem confirmar | excecao (L4 soma de títulos) | passou |
| C2 | pagamento agregado ambíguo | controle: só uma combinação soma 4.000 | confirmado em ['protheus:NF1', 'protheus:NF2'] | confirmado ['protheus:NF1', 'protheus:NF2'] (L4 soma de títulos) | passou |
| C3 | pagamento agregado ambíguo | 4.000 = títulos de clientes diferentes, sem identificação | ir para a fila, sem confirmar | nao_identificado (—) | passou |
| D1 | coluna renomeada | extrato: “valor” virou “vlr_total” | arquivo rejeitado citando a coluna “valor” | rejeitado: Fonte 'itau_extrato' (03_extrato_bancario_jul2026.csv): layout inesperado; coluna(s) obrigatória(s) ausente(s) | passou |
| D2 | coluna renomeada | Protheus: “cnpj” virou “documento_fiscal” | arquivo rejeitado citando a coluna “cnpj” | rejeitado: Fonte 'protheus' (01_contas_a_receber_protheus_jul2026.csv): layout inesperado; coluna(s) obrigatória(s) ausen | passou |
| D3 | coluna renomeada | Omie: “amount” virou “valor” | arquivo rejeitado citando a coluna “amount” | rejeitado: Fonte 'omie' (02_titulos_unidade_norte_omie_jul2026.csv): layout inesperado; coluna(s) obrigatória(s) ausente( | passou |
| D4 | coluna renomeada | controle: mesmas colunas em outra ordem | mesmos registros, colunas lidas por nome | idêntico | passou |
| E1 | valor com ponto em vez de vírgula | extrato (pt-BR): 18.450,00 chega como 18450.00 | rejeitar, quarentenar ou ler 18450.00 | 1 linha(s) em quarentena | passou |
| E2 | valor com ponto em vez de vírgula | Protheus (pt-BR): 125.000,00 chega como 125000.00 | rejeitar, quarentenar ou ler 125000.00 | 1 linha(s) em quarentena | passou |
| E3 | valor com ponto em vez de vírgula | extrato: “3.200” (milhar pt-BR sem centavos) | rejeitar, quarentenar ou ler 3200.00 | lido corretamente como 3200.00 | passou |
| E4 | valor com ponto em vez de vírgula | Omie (ponto decimal): “3.400” chega no lugar de 3400.00 | rejeitar, quarentenar ou ler 3400.00 | rejeitado: Fonte 'omie' (02_titulos_unidade_norte_omie_jul2026.csv): 1 de 5 linhas inválidas (20%) excedem o limite de 10% para quarentena; provável mudança de formato, não exceção pontual; arquivo rejeitado.   - linha 4, campo 'valor' (coluna 'amount'): valor ambíguo: c | passou |

### 4.1 Falhas e como a operação descobre

- **A4 — homônimo: o pagador é outra empresa, sem título aberto** (falha conhecida). Obtido: confirmado ['protheus:NF1'] (L3 nome+valor único). Por quê: o nome é a única evidência: “Padaria Sol ME” e “Padaria Sol Ltda” têm os mesmos tokens e o valor é único; o motor confirma o cliente errado. Os dados não distinguem os dois. Como a operação descobre: **não descobre sozinha**: o resultado parece normal e entra nos totais.

### 4.2 Casos que passaram porque o sistema se recusou ou encaminhou (e o custo disso)

- A2, A3, B1, B4, C1, C3 foram para a fila (trabalho humano). Descoberta: aparece em `fila_excecoes.csv` e em “O que a fila pede” no briefing. Custo: um humano decide cada caso; sem ele o crédito não é aplicado e o título segue reservado ou em aberto.
- D1, D2, D3, E4 rejeitaram o arquivo inteiro. Descoberta: a ingestão para: mensagem “REJEITADO NA INGESTÃO” com a coluna, código de saída 2, nenhuma saída é gerada. Custo: nenhuma saída do dia até alguém corrigir ou reexportar o arquivo (as linhas boas também não são usadas).
- E1, E2 puseram a linha em quarentena. Descoberta: código de saída 3, alarme no topo do briefing e caso `linha_em_quarentena` na fila; os totais ficam incompletos. Custo: o crédito (ou título) daquela linha fica fora dos totais até a origem ser corrigida.

## 5. Limites que esta execução não mede

Já cobertos por testes (`tests/test_known_limitations.py`), não reexecutados aqui: qualquer número de 14 dígitos no histórico é lido como CNPJ; o dígito verificador do CNPJ não é validado; linhas duplicadas no mesmo arquivo não são detectadas na ingestão; valores implausíveis passam; no modo `reject` uma linha ruim descarta o arquivo; no modo `quarantine` o valor da linha é desconhecido a jusante (o briefing alerta, os totais ficam incompletos).

Sem evidência nenhuma neste repositório: desempenho com dados reais da Vantara (o data pack tem 15 créditos e 17 títulos), calibração das confianças, qualidade do modelo de linguagem com provedor real, volume e latência, e a regra de negócio de desconto, parcial e juros (premissas minhas em `ASSUMPTIONS.md`).

Título reservado a crédito provável ou exceção não tem fluxo de liberação: se a analista rejeitar o casamento, o sistema não recebe essa decisão. A decisão humana volta ao ERP fora daqui, e uma nova execução recalcula tudo do zero a partir dos arquivos.
