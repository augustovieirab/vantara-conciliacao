# Implantação (leitura de 2 minutos)

**Resumo.** Job em lote: lê 3 CSV de uma pasta somente leitura, grava 5 arquivos em outra. Sem servidor, porta, banco ou escrita em ERP. Por padrão, sem rede e sem LLM.

**Verificado vs. não verificado.** Verificado: o comando da seção 1, com `--network none --read-only --tmpfs /tmp`, entrada `:ro` e volume de saída, rodou numa máquina com Docker (execução do autor do projeto, não do assistente de IA) e terminou com código 0, com saídas idênticas às da execução local naquele momento. Essa execução foi **antes** do ajuste que passou o pagamento parcial para a fila; as saídas atuais mudaram e o container não foi rodado de novo. `scripts/demo.sh` também é testado com rede bloqueada (`tests/test_demo_script.py`). **Não verificado:** o log do `docker build` (só vi a execução), outras plataformas (Linux com permissões de volume, ARM/x86), e a reprodutibilidade do build, porque `pyyaml` não tem versão nem hash fixos.

## 1. Execução (proposta)

```
exportações Protheus/Omie/Itaú → [entrada :ro] → container vantara → [volume de saída]
                                  (sem rede, usuário sem privilégio, raiz somente leitura)
```
Roda na conta/VPC da Vantara, operado pela Barte. Sem estado: cada execução recalcula dos arquivos.
`docker run --rm --network none --read-only --tmpfs /tmp -v <entrada>:/data/in:ro -v <saida>:/data/out vantara`

## 2. Dados acessados

| Arquivo | Colunas lidas |
|---|---|
| `01_contas_a_receber_protheus_jul2026.csv` | `cliente`, `cnpj`, `unidade`, `documento`, `nosso_numero`, `tipo`, `emissao`, `vencimento`, `valor`, `status` |
| `02_titulos_unidade_norte_omie_jul2026.csv` | `customer_name`, `tax_id`, `invoice_ref`, `due_date`, `amount`, `paid_flag` |
| `03_extrato_bancario_jul2026.csv` | `data`, `historico`, `documento`, `valor`, `tipo` |

- **`04_caixa_de_entrada_contas_a_pagar.txt` é Fase 2 e não é lido na Fase 1** (nenhum código o referencia).
- Colunas extras no arquivo entram na memória, mas não são usadas nem gravadas.

## 3. Permissões

Leitura das 3 exportações; nenhuma credencial de Protheus, Omie ou Itaú (o job só vê arquivos). Escrita só no volume de saída.

## 4. LLM (opcional; padrão desligado)

| Modo | Como | Rede |
|---|---|---|
| **A. Desligado** (recomendado) | `--no-llm` (o `demo.sh` impõe) | nenhuma |
| **B. Local ou no tenant da Vantara** | `VANTARA_LLM_PROVIDER=openai_compatible` + `VANTARA_LLM_BASE_URL` + `VANTARA_LLM_MODEL` | só o endpoint interno |
| **C. API externa** | `anthropic` ou `openai_compatible` + chave em variável de ambiente | saída para o provedor, **só se a Vantara aprovar** |

- Sem URL explícita nada é chamado (não há endpoint padrão). A chave nunca vai para o log.
- O modelo recebe data, valor, texto do pagador (números longos viram `[DOC]`) e, por candidato, ref opaca, nome do cliente, saldo e vencimento. **Não recebe** CNPJ, nosso_numero, id do título nem unidade.
- Travas: ≤5 candidatos, ≤50 chamadas, título fora dos candidatos e confiança <0,80 são bloqueados, e a resposta aceita vira só "provável".
- **Limite:** texto hostil no pagador pode enganar um modelo pequeno entre os candidatos; o pior caso é um "provável" errado que um humano revisa.
- Para B/C use `python -m vantara.outputs` (não o `demo.sh`) e `VANTARA_LLM_LOG=/data/out/llm_calls.jsonl`. Decida com o CTO onde o modelo roda antes de qualquer API externa. No data pack real, nenhuma chamada ocorre.

## 5. O que sai do perímetro

**Nada.** O único código de rede é a camada de LLM, desligada por padrão. As saídas e o log contêm nomes, CNPJ e valores: mesma classificação dos dados de origem. Métricas agregadas só saem se alguém as copiar; proposta: contagens e taxas apenas. `avaliacao.json` também traz `valor_total`/`valor_automatico` em R$: ficam de fora.

## 6. Como desligar

1. LLM: remover `VANTARA_LLM_PROVIDER` ou `--no-llm` (zero rede, testado).
2. Rede: `--network none` ou bloquear a saída; qualquer chamada falha e o crédito vai para a fila.
3. Tudo: parar o container/agendamento. Não há estado nem escrita externa a desfazer.

## 7. Como auditar

- **Entradas:** `entradas.sha256` a cada execução.
- **LLM:** `llm_calls.jsonl` com prompt e resposta completos, `prompt_sha256`, provedor, modelo; gravado antes da chamada (se não grava, não chama). Reproduzível sem provedor.
- **Invariantes:** o briefing traz "Verificação de totais"; se não fechar, nenhuma saída é escrita.
- **Saída:** 0 ok · 1 avaliação reprovada · 2 entrada rejeitada · 3 quarentena (totais incompletos) · 4/5 invariante · 6/7 destino inválido.

## 8. Pendente com a Vantara

Onde o LLM roda · como os CSV chegam à pasta · quem agenda e opera · retenção das saídas e do log · se métricas agregadas podem sair · validação das regras de desconto, parcial e juros (`ASSUMPTIONS.md`).
