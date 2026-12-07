# Vantara — conciliação de recebíveis, 10/07/2026 a 30/07/2026

## Em uma frase

Os sistemas listam **R$ 416.150,50** em aberto em 17 títulos, mas só **R$ 70.620,00** são realmente devidos hoje. O restante já tem dinheiro no banco, está sob decisão ou é duplicata.

## Os números

| | Valor | Títulos |
|---|--:|--:|
| Listado como em aberto (Protheus + Omie) | R$ 416.150,50 | 17 |
| − Já pago, confirmado no extrato | R$ 230.510,50 | 12 |
| − Duplicata entre sistemas (não cobrar) | R$ 31.250,00 | 1 |
| − Sob decisão (crédito provável ou exceção) | R$ 83.770,00 | 3 |
| **= Realmente devido** | **R$ 70.620,00** | 2 |

O devido é R$ 8.120,00 em 1 título(s) sem nenhum pagamento mais R$ 62.500,00 de saldo em 1 título(s) com parte paga ou reservada. Se tudo o que está sob decisão acabar sem pagamento, o devido sobe até R$ 154.390,00.

**Títulos com dinheiro no banco:** 12 de 17 (12 quitados); mais 3 sob decisão.

## Créditos do extrato

| | Créditos | Valor |
|---|--:|--:|
| Casados sem humano (confirmado) | 11 | R$ 230.968,50 |
| Foram para a fila | 4 | R$ 84.840,00 |
| &nbsp;&nbsp;provável (casou, mas precisa de confirmação) | 1 | R$ 5.670,00 |
| &nbsp;&nbsp;exceção (identificado, exige decisão) | 2 | R$ 77.320,00 |
| &nbsp;&nbsp;não identificado | 1 | R$ 1.850,00 |

A fila tem 5 caso(s): 4 créditos e 1 título duplicado (detalhe no CSV). Os créditos confirmados superam os títulos pagos em R$ 458,00 (juros dentro da tolerância).

## Verificação de totais

créditos R$ 315.808,50 (15) = conciliado R$ 230.968,50 + provável R$ 5.670,00 + não identificado R$ 79.170,00 (inclui a exceção) = R$ 315.808,50 — **fecha** ✔

Razão de títulos: R$ 416.150,50 = pago R$ 230.510,50 + sob decisão R$ 83.770,00 + duplicata R$ 31.250,00 + devido R$ 70.620,00 — **fecha** ✔

## O que a fila pede

- **R$ 62.500,00** (exceção): Controller/analista decide: tratar como pagamento parcial de protheus:NF 104560 (o saldo de R$ 62.500,00 segue aberto e deve ser cobrado) ou devolver/identificar o crédito. Pela regra, parcial nunca é confirmado sozinho; o título fica reservado e fora da cobrança até a decisão.
- **R$ 14.820,00** (exceção): Controller decide: aprovar o desconto de R$ 780,00 (5.00% do título) e baixar protheus:NF 104571, ou cobrar a diferença do cliente. Até lá o título fica reservado.
- **R$ 5.670,00** (provável): Analista confirma com o cliente que este crédito paga omie:FAT-2026-0340: casou apenas por valor, sem CNPJ, nosso_numero nem nome.
- **R$ 1.850,00** (não identificado): Identificar o pagador (comprovante do Pix/banco ou contato com o cliente). Enquanto isso, manter como recebimento não aplicado; não baixar nenhum título.
- **R$ 31.250,00** (duplicata): Cobrança: não cobrar o título sem comprovante. Confirmar com a unidade e cancelar o título duplicado na origem (decisão humana; este sistema não escreve no ERP).

## O que você precisa saber antes de usar estes números

- Os números vêm só dos arquivos fornecidos; nada foi escrito no Protheus ou no Omie.
- “Casado sem humano” inclui os casos que a política aprova sozinha: juros dentro da tolerância. Pagamento parcial e desconto NUNCA são confirmados sozinhos. A confiança é regra do motor, não probabilidade calibrada.
- Crédito provável, exceção e sugestão de modelo de linguagem **não** contam como recebido.
- Camada de linguagem desligada nesta execução (--no-llm): resultado 100% determinístico.

Detalhe: `fila_excecoes.csv` (uma linha por caso) e `nao_cobrar.csv` (cliente, título e comprovante).
