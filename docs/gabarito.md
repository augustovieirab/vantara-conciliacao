# Gabarito — data pack Vantara (jul/2026)

Documento de **conferência manual**: o que um humano concluiria lendo os quatro arquivos. Não é saída de código e não usa similaridade de texto. Onde a leitura depende de nome (truncado, abreviado), a regra é marcada como **[NOME]** e fica para uma etapa posterior. Onde não sei, digo **DÚVIDA**.

Fontes (somente leitura, não alteradas — mtime 13/ago): `01` Protheus (12 títulos), `02` Omie (5), `03` extrato (15 créditos, 3 débitos), `04` e-mails e WhatsApp.

Verificações numéricas (soma de subconjuntos, DV de CNPJ, DV de boleto, dia da semana) foram feitas com um script descartável fora do repositório; o que está aqui é o resultado, não código de produção.

---

## 1. Gabarito dos créditos do extrato

Convenções: Δ = crédito − soma dos títulos esperados. "Dias" = data do crédito − vencimento (corridos). Confiança: **A** alta, **M** média, **B** baixa, **?** dúvida real.

Regras:
- **R1** `documento` do extrato = `nosso_numero` do Protheus (12 dígitos, string) + valor.
- **R2** CNPJ de 14 dígitos dentro do histórico = CNPJ do título (normalizado) + valor.
- **R3** **[NOME]** nome do pagador truncado/abreviado + valor.
- **R4** só valor, sem nenhum identificador do pagador.

| # | Data | Histórico (como veio) | Valor | Título(s) esperado(s) | Regra | Δ | Dias | Conf. |
|---|---|---|---:|---|---|---:|---:|:--:|
| 1 | 10/07 | LIQUIDACAO COBRANCA SIMPLES · doc `000012345678` | 18.450,00 | Protheus NF 104521 (Padaria Vila Nova, Produto) | R1 | 0,00 | 0 | A |
| 2 | 10/07 | PIX RECEBIDO PADARIA VILA NOVA LT | 3.200,00 | Protheus NF 104522 (Padaria Vila Nova, Royalty) | R3 + valor único | 0,00 | 0 | M |
| 3 | 13/07 | LIQUIDACAO COBRANCA SIMPLES · doc `000012345701` | 9.870,00 | Protheus NF 104540 (Casa do Pao Franqueado) | R1 | 0,00 | 0 | A |
| 4 | 14/07 | TED RECEBIDA DOCE PONTO COM ALIME | 47.630,50 | Protheus NF 104533 (42.780,50) **+** NF 104588 (4.850,00) | R3 + soma de 2 títulos do mesmo cliente | 0,00 | +2 / −6 | M |
| 5 | 15/07 | LIQUIDACAO COBRANCA SIMPLES · doc `000012345712` | 66.300,00 | Protheus NF 104551 (Rede Sabor, Produto) | R1 | 0,00 | 0 | A |
| 6 | 16/07 | LIQUIDACAO COBRANCA SIMPLES · doc `000012345720` | 62.500,00 | Protheus NF 104560 (Empório Bela Vista, 125.000,00) — **pagamento parcial** | R1 (chave) com valor divergente | **−62.500,00** (saldo em aberto) | 0 | M |
| 7 | 17/07 | PIX RECEBIDO CANTINHO MINEIRO FRA | 14.820,00 | Protheus NF 104571 (Cantinho Mineiro, Serviço, 15.600,00) | R3 | **−780,00** (= 5,00% exato) | 0 | M |
| 8 | 21/07 | LIQUIDACAO COBRANCA SIMPLES · doc `000012345740` | 31.250,00 | Protheus NF 104580 (Grão Nobre, SUL). **Omie FAT-2026-0331 provável duplicata** (ver 3.2) | R1 | 0,00 | +1 | A (Protheus) / ? (Omie) |
| 9 | 22/07 | PIX RECEBIDO 11222333000166 | 7.430,00 | Protheus NF 104595 (Sabor Express Delivery, CNPJ 11.222.333/0001-66) | R2 | 0,00 | +1 | A |
| 10 | 23/07 | TED RECEBIDA CNPJ 66777888000199 | 23.358,00 | Protheus NF 104601 (Padoca Central, 22.900,00, CNPJ 66.777.888/0001-99) | R2 com valor divergente | **+458,00** (= 2,00% exato) | +1 | M |
| 11 | 24/07 | PIX RECEBIDO SABOR CIA | 7.100,00 | Protheus NF 104552 (Rede Sabor & Cia, Royalty) | R3 + valor único | 0,00 | +9 | M |
| 12 | 27/07 | PIX RECEBIDO NORTE PANIFICADOS EI | 12.980,00 | Omie FAT-2026-0332 (Norte Panificados EIRELI) | R3 + valor único | 0,00 | +13 | M |
| 13 | 28/07 | DEPOSITO NAO IDENTIFICADO | 5.670,00 | Omie FAT-2026-0340 (Trigo e Cia Norte) — **só pelo valor** | R4 | 0,00 | +4 | **B / ?** |
| 14 | 29/07 | PIX RECEBIDO EMPORIO BELA VISTA A | 3.400,00 | Omie FAT-2026-0335 (Bela Vista Emporio S/A) | R3 + valor único | 0,00 | +13 | M / ? |
| 15 | 30/07 | PIX RECEBIDO PADARIA VILA NOVA LT | 1.850,00 | **nenhum título no pacote** | — | +1.850,00 | — | ? |

Contagem por regra: R1 5 (4 exatos + 1 parcial) · R2 2 · R3 6 · R4 1 · sem título 1 = 15.
Total creditado: **R$ 315.808,50**. Soma dos títulos abertos: Protheus R$ 354.730,50; Omie R$ 61.420,00.

### 1.1 Notas por linha (onde estou em dúvida)

- **#2 e #15 (mesmo pagador, dois Pix).** O Pix de 3.200 fecha exatamente com a NF 104522; o de 1.850 não fecha com nada. Descarto "soma de dois Pix" porque 3.200 + 1.850 = 5.050 não existe. **DÚVIDA:** o título de 1.850 pode ter sido emitido depois do corte do export (ver 3.5), pode ser adiantamento, ou pode ser crédito indevido. Os dados não distinguem. Destino esperado: fila de exceções, nunca baixa automática.
- **#4.** Única decomposição exata: Doce Ponto só tem esses dois títulos, e 47.630,50 − 42.780,50 = 4.850,00. A NF 104588 (royalty, vence 20/07) foi paga seis dias antes do vencimento, junto com a NF 104533, que vencia no domingo 12/07 (pago na terça 14/07, um dia útil após o vencimento prorrogado para 13/07). Não vejo problema, mas é um pagamento agrupado: baixa de 2 títulos por 1 crédito.
- **#6 (armadilha de aritmética).** Existe uma segunda combinação exata para 62.500,00: NF 104580 (31.250) + Omie FAT-0331 (31.250). A chave `nosso_numero` 000012345720 aponta para a NF 104560, e 62.500 é exatamente 50% de 125.000. Escolho a chave. Mas **DÚVIDA:** é pagamento parcial (saldo de 62.500 em aberto) ou o banco liquidou o boleto por valor menor? O extrato não diz. O que o pacote suporta: título segue com saldo de 62.500,00, não "pago". **Atualização (2026-12-06):** o briefing confirmava este crédito; por decisão do autor o sistema o trata como exceção (parcial nunca é confirmado sozinho). Ver ASSUMPTIONS M3.
- **#7.** 780,00 = 5% exato de 15.600. O título é do tipo Serviço, então **retenção de imposto** (por exemplo ISS) é plausível; desconto comercial também. **DÚVIDA:** não consigo distinguir. Sem a regra de retenção do cliente, a diferença é "pendente de classificação".
- **#8.** O crédito liquida o boleto emitido no Protheus (tem `nosso_numero`). O Omie FAT-2026-0331 tem mesmo CNPJ, mesmo valor e mesmo vencimento, mas não tem `nosso_numero`. Ver 3.2.
- **#10.** 458,00 = 2,00% exato de 22.900 (multa por atraso de 1 dia?). **DÚVIDA:** os créditos #8 e #9 também pagaram com 1 dia de atraso e **sem** acréscimo; #11, #12 e #14 pagaram com 9 a 13 dias de atraso e sem acréscimo. A multa de 2% não é uma política aplicada de forma consistente nos dados. Portanto "2% exato" é sugestivo, mas não prova que seja multa. Pode ser outro título de 458,00 fora do pacote.
- **#11.** "SABOR CIA" é fragmento de "Rede Sabor & Cia Ltda" (o "&" e o "Rede" sumiram) e também contém o token "SABOR" de "Sabor Express Delivery". O desempate é o valor: 7.100 só existe na NF 104552. Sem o valor, o nome sozinho seria ambíguo.
- **#13.** Nenhum nome, nenhum CNPJ. O 5.670 é único entre os títulos, e nenhuma combinação de até 4 títulos soma 5.670. Mas valor único numa amostra de 17 títulos não é evidência em uma carteira de ~1.900. **Não é para baixar sozinho.** Sugestão de comportamento: propor o par com confiança baixa e exigir confirmação humana.
- **#14.** Mesmo CNPJ do Empório Bela Vista do Protheus (22.333.444/0001-55). O valor 3.400 bate exatamente com o Omie FAT-0335 (3.400), mas o pagador também tem saldo de 62.500 no Protheus (#6). **DÚVIDA:** é o pagamento do título Omie ou um abatimento do saldo Protheus que coincide em valor? Escolho o Omie pela igualdade exata de valor, com confiança média.

### 1.2 Títulos sem crédito correspondente (posição em 31/07)

| Título | Valor | Venc. | Situação |
|---|---:|---|---|
| Protheus NF 104560 | 62.500,00 de saldo | 16/07 | Pago 50% (#6). Saldo em aberto. |
| Protheus NF 104571 | 780,00 de saldo (se não for retenção/desconto) | 17/07 | Depende da classificação do #7. |
| Omie FAT-2026-0331 | 31.250,00 | 20/07 | Provável duplicata da NF 104580 (já liquidada). Não cobrar. |
| Omie FAT-2026-0340 | 5.670,00 | 24/07 | Só tem o candidato fraco #13. |
| Omie FAT-2026-0341 | 8.120,00 | 28/07 | Sem crédito. Vencido há 3 dias em 31/07. Legitimamente em aberto, pelo que vejo. |

### 1.3 Débitos do extrato (fora do escopo de "casar com título a receber")

| Data | Histórico | Valor | Observação |
|---|---|---:|---|
| 15/07 | TARIFA PACOTE COBRANCA JUL | 1.240,00 | Tarifa bancária. Sem contrapartida no pacote. |
| 20/07 | PAGAMENTO FORNECEDOR NF 88231 | 18.900,00 | Contas a pagar. Casa com o e-mail 1 (ver seção 4). |
| 31/07 | TARIFA PIX EMISSAO JUL | 89,00 | Tarifa bancária. |

Observação: a conta é descrita como "conta principal de cobrança" e mesmo assim tem um pagamento a fornecedor. **DÚVIDA:** a ausência de um débito de 34.117,82 (e-mail 3) ou de 19.278,00 (e-mail 2) neste extrato **não** prova que não foram pagos, porque a Vantara tem 4 contas.

---

## 2. Problemas de formato (observados nos bytes)

Os quatro arquivos são ASCII/UTF-8 puro, terminação LF, sem BOM. O `04` tem um travessão UTF-8 ("—") na linha 2. Nenhum acento nos CSVs ("Comercio", "Servico", "Emporio").
**DÚVIDA:** num export real do Protheus/Itaú eu esperaria cp1252/latin-1 com acentos. O pacote não permite saber qual será a codificação real. O leitor precisa detectar, não presumir.

| Tema | `01` Protheus | `02` Omie | `03` Extrato |
|---|---|---|---|
| Separador de campo | `;` | `,` | `;` |
| Decimal / milhar | vírgula / ponto (`18.450,00`) | ponto / sem milhar (`31250.00`) | vírgula / ponto (`18.450,00`) |
| Data | `dd/mm/aaaa` | `aaaa-mm-dd` | `dd/mm/aaaa` |
| Nomes de colunas | pt-BR | inglês | pt-BR |
| CNPJ | com máscara | 14 dígitos, sem máscara | **não existe coluna**; 2 de 15 créditos trazem CNPJ sem máscara dentro do histórico |
| Nome | Title Case, sem acento | MAIÚSCULAS | texto livre, **pagador truncado em 20 caracteres** |
| Identificador do título | `documento` ("NF 104521") + `nosso_numero` | `invoice_ref` ("FAT-2026-0331"), **sem nosso_numero** | `documento` preenchido só nas 5 liquidações; vazio nos 10 Pix/TED |
| Sinal do valor | positivo | positivo | positivo + coluna `tipo` C/D (sinal fora do valor) |
| Campos ausentes | — | tipo, emissão, unidade | saldo, id da transação Pix, conta |
| Status | sempre "Aberto" | `paid_flag` sempre `N` | — |

Pontos específicos:

1. **Zeros à esquerda.** `nosso_numero` e `documento` do extrato têm 12 dígitos com zeros à esquerda (`000012345678`). Lidos como número viram `12345678` e deixam de ser iguais ao texto original. Têm de ser lidos como string. Os cinco documentos do extrato batem com cinco `nosso_numero` do Protheus (5/5).
   No e-mail 2 a NF é "088231" (com zero) e no e-mail 1, no WhatsApp e no extrato é "88231".
2. **CNPJ com e sem máscara.** Protheus `22.333.444/0001-55` = Omie `22333444000155`. Só funciona depois de normalizar para dígitos.
3. **CNPJ no histórico do extrato** em texto livre (`PIX RECEBIDO 11222333000166`, `TED RECEBIDA CNPJ 66777888000199`). Os dois batem com Protheus depois de normalizar.
4. **DV dos CNPJs.** Calculei o dígito verificador de todos os CNPJs distintos (13 nos títulos, 2 no extrato) e **nenhum é válido**. São dados sintéticos. Consequência: se o código validar o DV, rejeita tudo. **Não usar validação de DV como filtro.** Em produção, a validação faria sentido, mas aqui não pode ser pré-requisito.
5. **Truncamento a 20 caracteres.** Os nomes dos pagadores nos Pix/TED têm exatamente 20 caracteres quando cortados (`PADARIA VILA NOVA LT`, `DOCE PONTO COM ALIME`, `CANTINHO MINEIRO FRA`, `NORTE PANIFICADOS EI`, `EMPORIO BELA VISTA A`). `SABOR CIA` (9 caracteres) **não** é truncamento; é um nome diferente no cadastro do banco.
6. **Ruído nos nomes.** "&" some (`Rede Sabor & Cia` → `SABOR CIA`); sufixos variam (`S/A` × `SA`, `COM` × `Comercio`, `Ltda`/`EIRELI`/`ME`); a ordem das palavras muda (`BELA VISTA EMPORIO S/A` × `Emporio Bela Vista Alimentos SA`); palavras sumiram (`Alimentos`); "Franqueado/Franquias" são descritores de cadastro, não parte do nome fiscal.
7. **`paid_flag` e `status` não são confiáveis.** Todos os 5 títulos Omie têm `N` e todos os 12 do Protheus têm "Aberto", mas 14 desses 17 têm crédito no extrato (12 do Protheus, 2 do Omie; um 15º, a FAT-0340, só em candidato fraco). O export é um retrato de uma data desconhecida (ver 3.5). Nunca usar o status do ERP como verdade.
8. **Dia da semana.** O vencimento do título 104533 (12/07) cai num domingo e o do boleto atualizado do e-mail 2 (25/07) num sábado. Vencimento em dia não útil precisa de regra de prorrogação. Todos os 18 lançamentos do extrato caem em dias úteis.

---

## 3. Ambiguidades de identidade e de duplicidade

### 3.1 Mesmo cliente nos dois sistemas

Dois CNPJs estão em Protheus **e** Omie:

| CNPJ | Protheus | Omie |
|---|---|---|
| 55.666.777/0001-44 | `Grao Nobre Comercio Ltda` (SUL) | `GRAO NOBRE COM LTDA` |
| 22.333.444/0001-55 | `Emporio Bela Vista Alimentos SA` (SP-Capital) | `BELA VISTA EMPORIO S/A` |

Só o CNPJ liga os cadastros. Os nomes diferem. Se a identidade do cliente for por nome, são quatro clientes; por CNPJ, são dois.

### 3.2 Títulos duplicados entre Protheus e Omie

- **Grão Nobre:** Protheus NF 104580 = Omie FAT-2026-0331: mesmo CNPJ, R$ 31.250,00, vencimento 20/07/2026. Só existe **um** crédito de 31.250 no extrato (#8), e ele liquida o boleto do Protheus (tem `nosso_numero`).
  - **Mais provável (minha leitura):** a mesma dívida registrada em dois sistemas, com o Omie como espelho que ninguém baixa.
  - **Contra:** as unidades diferem (Protheus "SUL"; o arquivo Omie é da "unidade Norte"), e os números de documento não se parecem. Podem ser duas faturas legítimas coincidentes. **DÚVIDA, não resolvível com este pacote.**
  - **Efeito prático:** se for duplicata, o Omie 0331 fica "em aberto" para sempre e alguém cobra quem já pagou, que é exatamente a queixa do Head de Operações de Franquias.
- **Empório Bela Vista:** títulos de **valores diferentes** (125.000 no Protheus, 3.400 no Omie). Não é duplicata, e sim a mesma entidade devendo nos dois sistemas. Ver #14.
- **Colisão de subconjunto:** 62.500 = 2 × 31.250 (#6). A duplicata do Grão Nobre cria uma combinação falsa que bate em valor. Um algoritmo baseado em valor erraria aqui; um baseado em chave acerta.

### 3.3 Mesmo cliente com vários títulos

Padaria Vila Nova (2), Rede Sabor (2), Doce Ponto (2), Norte Panificados (2, Omie). Ao casar por cliente + valor, é preciso evitar usar o mesmo título duas vezes e conferir se um único crédito cobre mais de um (#4).

### 3.4 Falsos amigos de nome

`SABOR CIA` ∩ {Rede Sabor & Cia, Sabor Express Delivery}; `BELA VISTA` ∩ {Empório Bela Vista (Protheus), Bela Vista Emporio (Omie)}; `PADARIA` / `PADOCA` / `PANIFICADOS` / `PAO` são palavras do ramo, não distinguem ninguém.

### 3.5 Data de corte do export

Os títulos `Aberto` incluem os liquidados em 10/07 e a NF 104601 foi emitida em 10/07, então o export foi tirado em torno de 10/07 (ou depois, sem atualizar status). O extrato vai até 31/07. **DÚVIDA:** a data exata do export não consta em lugar nenhum. Consequências: (a) títulos emitidos depois de ~10/07 não estão no pacote, o que pode explicar o #15; (b) não dá para calcular aging/DSO com o que há aqui.

---

## 4. Contas a pagar — cronologia do arquivo `04`

Dias da semana conferidos: 06/07 segunda, 09/07 quinta, 18/07 sábado, 19/07 domingo, 20/07 segunda, 25/07 sábado.

| Quando | Fonte | O que diz |
|---|---|---|
| 06/07 09:14 | E-mail 1 (`financeiro@embalagenssaojorge…`, "Marcia") | NF 88231, PC 4471, R$ 18.900,00, venc. 20/07. Dados bancários no corpo do e-mail. Só a NF em anexo (sem boleto). |
| 06/07 11:02–14:19 | WhatsApp | Rafael pergunta; Bia pergunta se "entrou o material completo"; Rafael: "acho que sim, o João confirmou"; Bia: "aprovado" **um minuto depois**. A aprovação se apoia em informação de terceira mão, sem evidência. João não está no grupo. |
| 09/07 07:41 | E-mail 3 (transportadora) | "46 CT-e da semana", total R$ 34.117,82, "vencimento 5 dias após o recebimento", "favor confirmar recebimento". Anexo `fretes_sem27.xlsx` **ausente**. |
| **18/07 16:52 (sábado)** | E-mail 2 (`marcia.rocha@…`, outro remetente do mesmo domínio) | "Não identificamos o pagamento". Reenvia boleto atualizado: R$ 19.278,00, venc. 25/07. Informa **entrega parcial: 12 de 15 volumes**. |
| **19/07 08:33 (domingo)** | WhatsApp, Camila | "cobrando **de novo** a 88231, já pagamos?" |
| **19/07 08:35** | WhatsApp, Camila | "achei, **pagou dia 20**. era outra nota então?" |
| 19/07 09:02 | WhatsApp, Bia | "não sei, alguém confere?" (sem resolução no pacote) |
| 20/07 (segunda) | Extrato | Débito `PAGAMENTO FORNECEDOR NF 88231` R$ 18.900,00. |

### 4.1 Inconsistências cronológicas

1. **Pagamento no futuro.** Em 19/07 Camila diz que "pagou dia 20", mas o débito é de 20/07, um dia **depois** da mensagem. Hipóteses que não consigo separar:
   a. Data do log errada (a mensagem foi de 20/07 ou depois);
   b. pagamento agendado em 19/07 para 20/07, descrito com o verbo no passado;
   c. "dia 20" do mês anterior, outra nota de mesmo valor ("era outra nota então?" sugere que ela mesma achou isso). Contra: o extrato de julho só tem um débito, o de 20/07, citando a NF 88231;
   d. o débito de 20/07 é de outra obrigação que apenas cita o número da nota.
   **DÚVIDA, em aberto.** Evidência suficiente para sustentar: há um único débito com 88231 em 31/07, e nenhum débito de 19.278,00.
2. **Cobrança com juros antes do vencimento.** O e-mail 2 (18/07) cobra "valor atualizado com juros" por um título cujo vencimento original era 20/07, ou seja, ainda a vencer. 19.278,00 = 18.900 × 1,02 exatamente (2% de multa, zero de juros de mora). Com o prazo ainda correndo, nenhum acréscimo seria devido. Ou o fornecedor cobrou indevidamente, ou o vencimento original no e-mail 1 não é o que consta no sistema do fornecedor.
3. **"De novo" e "reenvio".** Só há uma cobrança no pacote (e-mail 2), mas Camila fala em "de novo", e o e-mail 2 diz "reenvio o boleto". Há cobranças/boletos anteriores fora da amostra. **Declaro: faltam e-mails.**
4. **Pagamento integral com entrega parcial.** Em 18/07 o fornecedor diz que entregou 12 de 15 volumes. O débito de 20/07 é integral (18.900,00). Se o valor fosse proporcional, seriam 15.120,00 (12/15), mas **DÚVIDA:** volumes podem ter preços diferentes. O ponto operacional é que a aprovação de 06/07 foi dada com "acho que sim" para material completo.
5. **Remetentes diferentes** (`financeiro@` no e-mail 1, `marcia.rocha@` no e-mail 2), mesmo domínio. O e-mail 1 traz dados bancários no corpo; **não há como validar a conta** (`033 / 1234 / 56789-0`) contra o débito, que não informa o destino. Risco clássico de troca de dados bancários. Não afirmo fraude; afirmo que o pacote não permite confirmar.

### 4.2 Linha digitável do boleto "atualizado"

Linha digitável informada: `03399.87654 32100.123456 78901.234567 8 91230000019278`. Pelos meus cálculos (módulo 10 por campo, módulo 11 geral; **não validados por ferramenta externa**):

- os DVs dos três campos e o DV geral **não conferem** (esperado 3/7/3 e 3; informado 4/6/7 e 8);
- o campo de valor `0000019278` equivale a **R$ 192,78**, não R$ 19.278,00 (faltam dois zeros);
- o fator de vencimento `9123` dá 29/09/2022 no ciclo antigo; para 25/07/2026 o esperado seria **1518** (ciclo reiniciado em 22/02/2025).

**DÚVIDA:** é provavelmente artefato do dado sintético, não fraude. Mas se o sistema extrair valor ou vencimento da linha digitável, vai divergir do texto do e-mail. Tratar a linha digitável como evidência **que pode contradizer** o corpo do e-mail.

### 4.3 Duplicidade de NF: o que o dado sustenta

- A mesma NF aparece como "NF 88231" e "Nota fiscal 088231". Normalizar zeros à esquerda é obrigatório para detectar duplicidade.
- Chave de duplicidade: o pacote **não tem CNPJ do fornecedor** em nenhum lugar (só o domínio do e-mail). A chave possível é (domínio/fornecedor, NF normalizada, PC), com valor como conferência, e o valor **muda** (18.900 → 19.278).
- Dois valores para a mesma NF = risco de pagamento em dobro. O extrato mostra que, até 31/07, só o de 18.900 saiu (nesta conta).
- E-mail 3: NF não identificada; o total tem centavos (34.117,82) e depende de um xlsx que não temos; "5 dias após o recebimento" é ambíguo (do e-mail? da confirmação? corridos ou úteis?); "semana 27" pela numeração ISO seria 29/06–05/07, e o e-mail é de 09/07 (semana 28). **DÚVIDA** sobre todos.

---

## 5. O que este gabarito não prova

- Não prova que os casos R3 estão certos; só que são a leitura mais razoável com valor + nome.
- Não resolve #6, #7, #10, #13, #14, #15 e a duplicata do Grão Nobre. Todos viram fila de exceção para a analista na solução, com a evidência.
- Uma amostra de 17 títulos e 15 créditos: o valor único que ajuda aqui deixa de ser único em ~1.900 títulos.
- Os anexos citados nos e-mails (NF88231.pdf, boleto, fretes_sem27.xlsx) não existem no pacote.
