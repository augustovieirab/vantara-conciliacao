# ASSUMPTIONS

Toda premissa que eu tomei, e o que a invalida. Nenhuma foi confirmada pelo cliente ou por você.

| # | Premissa | Base | Se estiver errada |
|---|---|---|---|
| A1 | `documento` do extrato nas liquidações = `nosso_numero` do Protheus. | 5 de 5 batem (12 dígitos, string). | Casamento por chave deixa de valer; cair para valor + nome. |
| A2 | Nome do pagador no extrato é truncado em 20 caracteres após o prefixo ("PIX RECEBIDO ", "TED RECEBIDA "). | 5 de 5 nomes cortados têm 20 chars. | Comparação por prefixo precisa de outra regra. |
| A3 | Os arquivos de entrada serão sempre lidos como vêm (separador, decimal, data e máscara diferentes por origem). | Regra 2 do projeto. | — |
| A4 | CNPJ do data pack não tem DV válido (sintético); não validar DV como pré-requisito. | Calculado para 15 CNPJs; 0 válidos. | Se o cliente real tiver DV válido, a checagem pode virar um sinal de confiança. |
| A5 | O Omie FAT-2026-0331 é provável duplicata da NF 104580. | Mesmo CNPJ, valor e vencimento; crédito liquida o boleto do Protheus. | Se forem duas faturas, há R$ 31.250 realmente em aberto. |
| A6 | A data de corte dos exports é desconhecida (em torno de 10/07 pelo conteúdo). | NF 104601 emitida em 10/07; títulos pagos em 10/07 ainda "Aberto". | Aging/DSO e o caso do Pix de 1.850 mudam. |
| A7 | Diferenças exatas de 5% (#7) e 2% (#10) são, respectivamente, retenção/desconto e multa. | Percentuais exatos. | Não são. Tratar como "diferença sem classificação". |
| A8 | Anexos citados nos e-mails (PDFs, `fretes_sem27.xlsx`) não existem; nada será inferido deles. | Não estão no pacote. | — |
| A9 | O extrato é uma das 4 contas da Vantara; ausência de débito não prova que não foi pago. | Instruções do case: 4 bancos. | — |
| A10 | Vencimento em dia não útil (12/07 domingo) prorroga para o próximo dia útil. | Convenção bancária brasileira. | Dias de atraso mudam em 1 dia. |

## Premissas da ingestão (etapa 2)

| # | Premissa | Consequência no código |
|---|---|---|
| I1 | `nosso_numero` tem 12 dígitos (`length: 12` nos YAMLs do Protheus e do extrato). | Valor com outro tamanho **rejeita o arquivo**. Protege contra zeros perdidos no Excel, mas rejeitaria um nosso_numero legítimo de outro banco/carteira. |
| I2 | Um CNPJ com 13 dígitos é zero à esquerda perdido, mas **não** é corrigido (padding). | Rejeita o arquivo. Corrigir em silêncio criaria CNPJ errado. |
| I3 | No extrato, a coluna `documento` vai para o campo canônico `nosso_numero` (premissa A1). O parser não interpreta; só guarda texto. | O motor decide se vale como chave. |
| I4 | CNPJ no histórico: exatamente 1 CNPJ distinto → usa; 0 → `None`; 2+ → `None` + aviso. | Qualquer número de 14 dígitos vira "CNPJ" (limite conhecido, A4). Tratar como pista, não como prova. |
| I5 | Cabeçalhos são comparados por texto exato (após `strip`), sem ignorar caixa. | `CLIENTE` ≠ `cliente`: rejeita e sugere a coluna. |
| I6 | Coluna extra ou sem nome com dados → **aviso** (default) ou rejeição (`strict_extra_columns: true`). | Decisão de produto; vale confirmar com a Controller. |
| I7 | **Quarentena (decidido):** linha com valor inválido vai para `result.quarantined`, com conteúdo original e todos os motivos; as demais seguem. Os 3 YAMLs usam `on_row_error: quarantine`; sem a chave, o código assume `reject`. Layout errado continua rejeitando o arquivo inteiro. | Teto `max_quarantine_ratio: 0.1`: acima de 10% das linhas inválidas o arquivo todo é rejeitado (formato mudou, não é exceção). **O 10% é um chute meu**, não vem do cliente. |
| I11 | Linha em quarentena não tem valor canônico, então totais sobre `records` ficam incompletos. CLI sai com código **3** (aceito com quarentena) para não passar como "ok". | Motor e relatório precisam carregar `quarantined` até a invariante de totais. Um crédito do extrato em quarentena é dinheiro no banco fora da conta. |
| I12 | O teto de 10% é sensível ao tamanho do arquivo: nas amostras do pacote, 1 linha ruim em 12 passa e 2 em 12 rejeitam; num mês real de 1.900 títulos, até ~190 linhas ruins passam. | Calibrar com dados reais ou trocar por limite absoluto. |
| I13 | No formato com ponto decimal (Omie), valor com 1 a 3 dígitos antes do ponto e exatamente 3 depois (“3.400”) é **rejeitado como ambíguo** com milhar pt-BR (decidido por você). Um valor legítimo com 3 casas (0.500) também é recusado; o esperado é 2 casas. | Se o Omie passar a exportar 3 casas, o arquivo é rejeitado até o mapeamento ser ajustado. |
| I8 | Valores monetários exigem ≤ 2 casas decimais; formato pt-BR não aceita `31250.00` e o do Omie não aceita `31.250,00`. | Troca de formato entre sistemas é erro, não interpretação. |
| I9 | Encoding `auto`: BOM → utf-8 estrito → cp1252. Os 4 arquivos do pacote são ASCII, então a detecção de cp1252/BOM só foi testada com arquivos sintéticos. | Exports reais podem trazer outro encoding. |
| I10 | `status_origem` (Protheus "Aberto", Omie `paid_flag`) é guardado sem interpretação. | Não serve como filtro de "em aberto" (gabarito 3.5/2.7). |

## Premissas do motor de casamento (etapa 3)

| # | Premissa | Se estiver errada |
|---|---|---|
| M1 | **Tolerância −5% / +2% é premissa de trabalho** (briefing), ainda sem resposta da Controller. `config/matching.yaml: tolerance.approved: true`. Com `false`, nenhuma diferença vira confirmada (testado). | O crédito 10 (+2%) passa de confirmado para provável e o "12 automáticos" vira 11. |
| M2 | **Desconto (diferença negativa) nunca se confirma sozinho; juros (positiva) sim**, se a evidência for forte (nosso_numero ou CNPJ). Assimetria vem do briefing (#7 exceção, #10 confirmado): conceder desconto é decisão de receita, cobrar juros não. É política em `policy.auto_confirm_classes`. | Se a Controller quiser aprovar descontos até 5%, basta incluir `desconto` na lista. |
| M3 | **Pagamento parcial NUNCA é confirmado sozinho; vai para exceção e um humano decide (crédito 6).** Regra do autor: diferença fora da tolerância nunca é confirmada, e −50% está fora. **REVISADO em 2026-12-06 pelo Augusto:** antes eu tinha confirmado parcial com nosso_numero (seguindo o gabarito do briefing); ele disse que tinha se confundido e que quer o modo conservador. Efeito: 11 automáticos, 4 na fila (briefing: 12 e 3). O título fica com 62.500 reservados (“em análise”) e fora da cobrança até a decisão. Um segundo crédito que fecharia o título sobre uma reserva não decidida também vai para exceção. O gabarito dourado diverge do briefing de propósito no #6 (`status_briefing`) e isso é impresso na execução e em `docs/limitacoes.md`. `partial.confirm_with_nosso_numero: true` reproduz o briefing, só com autorização escrita do Controller. **Ideias de endurecimento, não feitas:** categoria/alerta visível próprio para parciais; limite de valor ou segunda aprovação para parciais grandes; o teto de 90% (M4) segue sendo meu e precisa de validação. | Chave em `config/matching.yaml`. |
| M4 | **Faixa de parcial: crédito ≤ 90% do saldo.** Entre 90% e 95% do saldo (−5% a −10%) é "fora da tolerância" e vai para exceção. **O 90% é invenção minha**, para que −6% não seja chamado de parcial. | Ajustar `partial.max_ratio`. |
| M5 | Parcial **sem** nosso_numero (só CNPJ ou nome) nunca é confirmado. | — |
| M6 | A confiança (0,99 … 0,30) é um rótulo de regra, **não probabilidade calibrada**. Todos os valores são chute meu em `confidence:`. | Calibrar com dados rotulados antes de usar como limiar. |
| M7 | Nome: cada token do pagador deve ser igual ou prefixo de um token do cadastro (ordem livre), ≥ 75% dos tokens e ≥ 2 casados. Sufixos legais e "de/da/e" são ignorados; o último token do pagador pode vir cortado. **Limiares são meus.** | Ver limite L3 abaixo. |
| M8 | L3b ("só valor") só vale para crédito **sem nosso_numero, sem CNPJ e sem nenhum token de nome**. Crédito com nome nunca "adivinha" título de outro cliente por valor. | — |
| M9 | Título tocado por crédito provável/exceção fica **reservado** (nenhum outro crédito o usa), embora um humano possa rejeitar a proposta. | Se rejeitada, o título tem de ser liberado manualmente (ainda não existe esse fluxo). |
| M10 | Duplicata entre sistemas = mesmo CNPJ + valor + vencimento em fontes diferentes. Quando um gêmeo é liquidado, o outro **não é baixado automaticamente** e fica marcado `duplicata_suspeita`. Não decido qual é o "verdadeiro"; ter nosso_numero é só evidência. | Pode haver duas faturas legítimas coincidentes (dúvida do gabarito 3.2). |
| M11 | Ordem de processamento: por camada (L1, L1b, L2, L3, L4, L5, L3b), e dentro da camada por (data, linha). **L1b roda logo após L1** porque nosso_numero é evidência forte e não pode perder o título para camada fraca. | — |
| M12 | Soma de subconjunto: 2 a 4 títulos de um mesmo cliente, no máximo 20 candidatos; combinação única → confirmado, 2+ → exceção. | Acima disso não tenta e avisa. |
| M13 | Débitos do extrato não entram no motor (só contados). Linhas em quarentena na ingestão ficam **fora** do cálculo e o CLI avisa. | Créditos em quarentena = dinheiro fora da conta. |

## Etapa 4: camada de LLM (premissas minhas, a confirmar)

| # | Premissa | Se estiver errada |
|---|---|---|
| L1 | O LLM só vê o **resíduo**: crédito não identificado, ou exceção por ambiguidade de valor (não duplicata, não política de desconto). | Se a fila deve incluir mais casos, muda `residuo` no motor. |
| L2 | Candidatos = títulos abertos de **valor compatível** (mesma tolerância do motor), no máximo 5; acima disso não chama. | Candidato bom pode ficar de fora se o valor diferir além da tolerância. |
| L3 | Sugestão aceita vira **provável**, nunca confirmado, com confiança limitada a 0,70 (a autodeclarada pelo modelo não é calibrada). `accept_status: confirmado` existe, mas só vale para valor exato. | **Decidido por você: manter provável.** `accept_status: confirmado` fica no código, desligado. |
| L4 | Limiar mínimo 0,80 (inclusivo), teto de 50 chamadas por execução: valores meus, sem base empírica. | Calibrar com dados rotulados reais. |
| L5 | **Sem endpoint padrão.** Provedor, modelo e URL vêm de `VANTARA_LLM_*`; sem provider, a camada fica desligada. | Onde o LLM roda (nuvem externa, VPC, local) tem de ser definido com o CTO **antes** de usar API externa com dados da Vantara. |
| L6 | O prompt leva só data, valor, texto do pagador (documentos longos viram `[DOC]`) e, por candidato, ref opaca, nome do cliente, saldo e vencimento. Sem CNPJ, nosso_numero, id de título ou unidade. | Nome de cliente e pagador ainda são dados pessoais/comerciais enviados ao provedor. |
| L7 | O log (`logs/llm_calls.jsonl`) guarda prompt e resposta completos, é local, está no `.gitignore` e é fail-closed: sem conseguir gravar, não chama. Sem política de retenção definida. | Define retenção e acesso com o cliente. |

## Etapa 5: saídas (premissas minhas, a confirmar)

| # | Premissa | Se estiver errada |
|---|---|---|
| S1 | "Realmente devido" = saldo cobrável dos títulos que não têm dinheiro confirmado, não estão sob decisão nem são duplicata (R$ 70.620,00, igual ao briefing). O que está sob decisão aparece à parte e o briefing mostra o teto (devido + sob decisão). | Se a Vantara quiser contar o sob decisão como devido, muda a leitura do número principal. |
| S2 | A invariante pedida tem três termos; **exceção** (crédito identificado, mas que exige decisão) entra no termo "não identificado", e o briefing a abre à parte. O lado esquerdo vem dos lançamentos lidos na ingestão, não dos resultados do motor. | **Decidido por você: manter** (exceção dentro de não identificado, aberta à parte no briefing). |
| S3 | Fila de exceções = tudo o que não foi confirmado sem humano (provável, exceção, não identificado) + título duplicado + linha em quarentena. Ordenada por valor. | O CFO pode querer ver provável fora da fila. |
| S4 | "Não cobrar" = quitado, pago em parte (só cobrar o saldo), em análise (reservado a crédito não confirmado: segurar a cobrança) e duplicata de título quitado. Coluna `situacao` permite filtrar. Comprovante = linha do extrato Itaú (data, valor, histórico), não um documento do banco. | Quem usa a lista como "pode enviar cobrança" tem de filtrar `quitado`. |
| S5 | "Ação sugerida" é regra fixa por status/classe (texto meu, em português), não saída do LLM. Quem decide cada caso (Controller, analista) é suposição minha. | Papéis reais da Vantara podem ser outros. |
| S6 | CSV com `;`, UTF-8 com BOM e ponto decimal, para abrir no Excel. Textos livres que começam com `= + - @` ganham apóstrofo (injeção de fórmula). | Excel em outra configuração regional pode exigir outro separador. |

## Etapa 6: avaliação (premissas minhas, a confirmar)

| # | Premissa | Se estiver errada |
|---|---|---|
| V1 | "Taxa de exceção" = tudo fora do automático (provável + exceção + não identificado) ÷ créditos. A taxa só de "exceção" estrita sai de `fila_por_status` no JSON. | Se você quer só o status exceção, é troca de uma linha. |
| V2 | Precisão dos confirmados conta como **erro** confirmar o que o gabarito manda para a fila (mesmo que o título seja o provável). É mais rígida que "título certo". | Com a definição frouxa, a precisão sobe. |
| V3 | A verdade de cada caso adversarial é escrita por mim antes de rodar, sem dado real; "homônimo" (A4) e "ponto em vez de vírgula" (E4) são falhas que eu sabia e marquei como conhecidas, para não derrubar a execução. | Se a Vantara considerar isso aceitável ou inaceitável, muda a marcação e o limiar. |
| V4 | Limiar da execução: precisão ≥ 100% no conjunto dourado e nenhuma falha adversarial fora das conhecidas (exit 1 caso contrário). Mínimo ajustável por `--min-precisao`. | Com mais dados reais, 100% deixa de ser razoável. |

## Etapa 7: implantação (premissas minhas, a confirmar)

| # | Premissa | Se estiver errada |
|---|---|---|
| P1 | Imagem `python:3.14-slim`, porque 3.14 é a única versão em que testei (o `pyproject` aceita ≥3.11, não testado). `pyyaml>=6` sem versão fixa nem hash. | Em produção, fixar versão e hash antes de construir. |
| P2 | Arquitetura (job em lote em VPC da Vantara, volumes `:ro` e de saída) é proposta minha; não sei qual nuvem, orquestrador ou mecanismo de entrega dos CSV a Vantara usa. | Muda `docs/implantacao.md` e o agendamento, não o código. |
| P3 | A imagem foi executada pelo autor com `--network none --read-only --tmpfs /tmp` e entrada `:ro`: código 0 e saídas idênticas às locais. Não vi o log do build nem testei outra plataforma (ex.: Linux, onde o uid 10001 pode não gravar no volume de saída). | Se o volume de saída não for gravável, o `demo.sh` sai com 7 e uma mensagem clara. |

## Perguntas abertas (precisam de você ou do cliente, não de mim)

1. #6: o pagamento de 62.500 sobre a NF 104560 (125.000) é parcial legítimo? Saldo de 62.500 fica aberto?
2. #7: diferença de 780 no serviço é retenção, desconto ou erro?
3. #10: o 458 a mais é multa/juros, e qual é a política?
4. #13: aceito baixar por valor único, ou isso sempre vai para a analista?
5. Grão Nobre: SUL (Protheus) e Norte (Omie) são a mesma dívida?
6. Chat de 19/07: "pagou dia 20" se refere ao débito de 20/07? Qual é a hipótese correta?
7. A Controller aprova desconto de até 5% sem revisão (hoje vai para exceção)?
8. ~~Sugestões do LLM: provável ou confirmado?~~ Decidido: provável.
9. Onde o LLM roda em produção (CTO)? Há provedor aprovado pela Vantara para dados de franqueados?
10. ~~E4: ler “3.400” como 3,40?~~ Decidido por você: rejeitar (item I13).
11. ~~A4: homônimo, nome + valor único confirma?~~ Decidido por você: deixar como está. Limite aceito e documentado (confirma o cliente errado se houver homônimo; não é detectado sozinho).
