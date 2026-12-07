# Vantara: conciliação de recebíveis (Fase 1)

Camada **somente leitura** que lê as exportações do Protheus, do Omie e o extrato do Itaú, casa cada crédito do banco com o título certo e entrega três coisas para a segunda-feira de manhã: um **briefing para o CFO**, uma **fila de exceções** para a analista e a lista de **quem não cobrar**. Nunca escreve nos arquivos de entrada nem no Protheus. Os dados vêm em `data_pack/`, exatamente como foram recebidos.

**Por que essa frente.** O financeiro pediu "uma IA que bate pagamento", mas o que trava a Vantara é que ninguém sabe quanto do que está listado como em aberto já foi pago: a cobrança liga para quem já pagou e o CFO decide com números velhos. A Fase 1 ataca isso, sem escrita no Protheus (o TI só libera leitura por 90 dias). Contas a pagar (`04_caixa_de_entrada_contas_a_pagar.txt`) é a Fase 2 e **não é lida** aqui.

## 1. O que é preciso ter

| Item | Necessário? |
|---|---|
| Python 3.11 ou mais novo (testado em 3.14) | Sim |
| Conexão à internet | Só para instalar as dependências (`pyyaml`, e `pytest` para os testes) |
| **Contas ou chaves de API** | **Nenhuma.** A camada de LLM vem desligada e a demo roda sem ela |
| Docker | Opcional, só para rodar em container sem rede |
| Ollama ou uma API de LLM | Opcional, só para testar a camada de LLM (seção 6) |

Nenhuma chave está incluída no projeto. Se for usar uma API de LLM, configure a sua em variável de ambiente (seção 6).

## 2. Instalar

Na pasta do projeto:

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

## 3. Rodar com o data pack

Demo completa (motor contra o gabarito, as três saídas em `out/`, avaliação e limitações), em um comando:

```bash
make demo-local
```

Sem `make`, os passos são estes:

```bash
python -m vantara.matching --pack data_pack --golden golden/gabarito_briefing.yaml --no-llm
```

```bash
python -m vantara.outputs --pack data_pack --out out --no-llm
```

```bash
python -m vantara.evaluation --pack data_pack --docs docs/limitacoes.md --json out/avaliacao.json
```

Testes (cerca de 6 segundos, 267 testes):

```bash
python -m pytest -q
```

Em container, sem rede e com a entrada somente leitura (precisa de Docker):

```bash
make demo
```

## 4. O que esperar

Resultado sobre os 15 créditos do extrato:

- **11 casados sem humano** e **4 na fila**, mais **1 título duplicado** entre Protheus e Omie. O motor bate 15/15 com o gabarito do briefing, com uma divergência declarada no crédito 6 (seção 7).
- Dos R$ 416.150,50 listados como em aberto, só **R$ 70.620,00 são realmente devidos**. A conta fecha: pago + sob decisão + duplicata + devido = listado. Se não fechar, nada é gravado e o programa sai com erro.

| Saída | Onde | Para quem |
|---|---|---|
| `briefing_cfo.md` | `out/` | CFO: listado, realmente devido, títulos com dinheiro no banco, casados sem humano, fila e a verificação de totais |
| `fila_excecoes.csv` | `out/` | Analista: uma linha por caso, com ação sugerida, evidência e motivo (separador `;`, UTF-8 com BOM) |
| `nao_cobrar.csv` | `out/` | Cobrança: cliente, título e comprovante de quem já pagou |
| `avaliacao.json` | `out/` | Métricas do conjunto dourado e dos casos adversariais |
| `limitacoes.md` | `docs/` (e `out/` na demo) | Onde a solução falha e como a operação descobre |
| `entradas.sha256` | `out/` | Hash dos arquivos lidos |

As saídas geradas com este data pack já estão em `out/`. Códigos de saída dos programas: 0 ok, 1 diferença contra o gabarito, 2 arquivo de entrada rejeitado, 3 aceito com linhas em quarentena (totais incompletos), 4 ou 5 invariante violada, 6 ou 7 destino de saída inválido.

## 5. Como funciona, e onde a IA atua

1. **Ingestão** (`vantara/ingest/`, mapeamentos em `config/`). Lê os CSV como vêm, sem limpeza manual (datas pt-BR, vírgula decimal, zeros à esquerda, CNPJ com e sem máscara). Layout inesperado é rejeitado dizendo qual coluna faltou. Linha com valor inválido vai para **quarentena**, com teto de 10%; acima disso, o arquivo é rejeitado. Valor ambíguo (como "3.400" no formato de ponto decimal) é rejeitado, não adivinhado.
2. **Motor determinístico** (`vantara/matching/`). Casa em camadas, da chave mais forte para a mais fraca: nosso número + valor, CNPJ + valor, nome + valor único, soma de vários títulos, diferença dentro de tolerância (−5% a +2%). Cada crédito sai com **status** (confirmado, provável, exceção, não identificado), título, **evidência**, **motivo** e **confiança**. Um título nunca é consumido duas vezes e o resultado é reproduzível.
3. **Camada de LLM** (opcional, desligada por padrão). Só vê os créditos que o motor não resolveu, com poucos campos e candidatos já filtrados. O código bloqueia título fora dos candidatos e confiança baixa; o máximo que ela produz é **"provável"**, nunca baixa. Cada chamada é gravada em log local. **No data pack real ela não é chamada:** nenhum crédito sobrou com candidato de valor compatível. Ela foi testada com respostas simuladas (inclusive alucinadas) e com um modelo local pequeno, em dados sintéticos.
4. **Saídas e avaliação** (`vantara/outputs/`, `vantara/evaluation/`). As três saídas, a invariante de totais, e um conjunto de casos adversariais sintéticos (nome abreviado, mesmo valor para clientes diferentes, pagamento agregado ambíguo, coluna renomeada, ponto no lugar de vírgula).

O que fica fora da automação, de propósito: pagamento parcial, desconto, valor só por semelhança, duplicata e qualquer crédito sem chave forte. Todos vão para a fila.

## 6. LLM (opcional)

Sem variáveis de ambiente, a camada fica desligada; `--no-llm` a desliga explicitamente. Não existe endpoint padrão: nada sai da máquina sem a URL ser configurada. Para testar com um modelo local (Ollama), com dados **sintéticos**:

```bash
VANTARA_LLM_PROVIDER=openai_compatible VANTARA_LLM_MODEL=llama3.2:3b \
VANTARA_LLM_BASE_URL=http://localhost:11434/v1 python scripts/demo_llm.py
```

Para uma API externa, defina `VANTARA_LLM_PROVIDER` (`anthropic` ou `openai_compatible`), `VANTARA_LLM_MODEL`, `VANTARA_LLM_BASE_URL` e `VANTARA_LLM_API_KEY`, e rode `python -m vantara.outputs` sem `--no-llm`. Os prompts e respostas vão para `logs/llm_calls.jsonl`. A política de uso em produção está em `docs/implantacao.md`.

## 7. Limitações conhecidas

- **Pagamento parcial nunca é confirmado sozinho.** O briefing o confirmava; por isso o crédito 6 (R$ 62.500 sobre a NF 104560) diverge do gabarito do briefing de propósito, e isso é impresso a cada execução. `partial.confirm_with_nosso_numero: true` em `config/matching.yaml` reproduz o briefing, só com autorização do Controller.
- **Homônimo:** "Padaria Sol ME" pode ser confirmado no título da "Padaria Sol Ltda" quando nome e valor batem, e a operação não descobre sozinha. É a falha conhecida do caso A4.
- **Confiança não calibrada**, e os limiares (por exemplo, o teto de 90% para parcial) são premissas a validar com a Vantara; estão em `ASSUMPTIONS.md`.
- **Só lê CSV.** Conectar ao Protheus e ao Omie em produção é trabalho futuro. Uma linha em quarentena deixa os totais incompletos e isso aparece no topo do briefing.
- **Container:** foi executado uma vez pelo autor, sem rede e com a entrada somente leitura, antes do ajuste do parcial; as saídas mudaram desde então. A lista completa de falhas e de como a operação as descobre está em `docs/limitacoes.md`.

## 8. Estrutura da pasta

| Caminho | O que é |
|---|---|
| `data_pack/` | Os arquivos de entrada, como recebidos (somente leitura) |
| `vantara/` | O código: `ingest`, `matching`, `outputs`, `evaluation` |
| `config/` | Mapeamentos de colunas por fonte e parâmetros do motor |
| `golden/` | Gabarito dourado transcrito do briefing |
| `tests/` | 267 testes |
| `scripts/` | `demo.sh` (usado pelo container) e `demo_llm.py` |
| `out/` | Saídas geradas a partir do data pack |
| `Dockerfile`, `Makefile` | Execução em container e atalhos |
| `docs/gabarito.md` | Leitura do data pack e ambiguidades encontradas |
| `docs/limitacoes.md` | Onde a solução falha, gerado de uma execução real |
| `docs/implantacao.md` | Onde roda em produção, dados acessados, permissões, como desligar e auditar |
| `docs/historico_sessoes_ia.md` | Histórico das sessões de IA (preparação e construção), com os momentos que importaram |
| `ASSUMPTIONS.md` | Premissas declaradas e perguntas em aberto |
| `NOTES.md` | Decisões e erros cometidos e corrigidos durante a construção |
