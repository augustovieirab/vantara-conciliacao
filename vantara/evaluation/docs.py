"""Gera docs/limitacoes.md a partir de uma execução real. Nada aqui é escrito à mão sobre números: tudo vem de `Avaliacao`."""

from __future__ import annotations

from ..matching.engine import brl
from ..matching.models import CONFIRMADO
from ..outputs.build import fila_excecoes, sugerir_acao
from .metrics import pct
from .run import Avaliacao

CANAL = {
    "fila": "aparece em `fila_excecoes.csv` e em “O que a fila pede” no briefing",
    "rejeicao": "a ingestão para: mensagem “REJEITADO NA INGESTÃO” com a coluna, código de saída 2, nenhuma saída é gerada",
    "quarentena": "código de saída 3, alarme no topo do briefing e caso `linha_em_quarentena` na fila; os totais ficam incompletos",
    "silencioso": "**não descobre sozinha**: o resultado parece normal e entra nos totais",
    "nenhum": "não há falha a descobrir (o caso passou sem intervenção)",
}


CUSTO = {
    "fila": "um humano decide cada caso; sem ele o crédito não é aplicado e o título segue reservado ou em aberto",
    "rejeicao": "nenhuma saída do dia até alguém corrigir ou reexportar o arquivo (as linhas boas também não são usadas)",
    "quarentena": "o crédito (ou título) daquela linha fica fora dos totais até a origem ser corrigida",
}


def _tabela(rows: list[list[str]], header: list[str]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in r) + " |" for r in rows]
    return out


def _metricas(m) -> list[str]:
    return _tabela([[f"{m.creditos}", f"{m.confirmados}", f"{m.corretos}", f"{m.falsos_confirmados}", pct(m.precisao),
                     pct(m.taxa_automatica), pct(m.taxa_excecao), pct(m.cobertura)]],
                   ["créditos", "confirmados", "corretos", "confirmados errados", "precisão dos confirmados",
                    "casamento automático", "exceção (fila)", "cobertura"])


def render_limitacoes(a: Avaliacao, comando: str) -> str:
    run = a.run
    fila = {c.id: (i, c) for i, c in enumerate(fila_excecoes(run), 1)}
    L = ["# Limitações da solução", "",
         f"> Gerado por `{comando}`. Não edite à mão: rode de novo. Os números abaixo vêm de uma execução real sobre o "
         "data pack, sem camada de linguagem (resultado 100% determinístico).", "",
         "## 1. Execução", ""]
    L += _tabela([[n, h[:12]] for n, h in a.hashes.items()] + [["config/matching.yaml", a.config_sha[:12]]],
                 ["arquivo (somente leitura)", "sha256 (12 primeiros)"])
    L += ["", "## 2. Métricas", "",
          "**Conjunto dourado** (os 15 créditos do data pack contra o gabarito do briefing):", ""] + _metricas(a.m_dourado)
    L += ["", f"**Casos adversariais de casamento** ({a.m_adversarial.creditos} casos sintéticos, verdade declarada antes de rodar):", ""]
    L += _metricas(a.m_adversarial)
    L += ["", "**Os dois juntos:**", ""] + _metricas(a.m_total)
    L += ["", "Definições: *precisão* = confirmados corretos ÷ confirmados (confirmar o que o gabarito manda para a fila conta "
          "como erro); *casamento automático* = confirmados ÷ créditos; *exceção* = (provável + exceção + não identificado) "
          "÷ créditos; *cobertura* = confirmados corretos ÷ créditos que deveriam ser confirmados.", "",
          "**Leia com cuidado:** o gabarito dourado foi transcrito do briefing que eu li antes de desenhar o motor, então "
          "100% de precisão ali **não** prova que o motor generaliza. A informação nova está nos casos adversariais, e eles "
          "foram escritos por mim: cobrem o que eu pensei em testar, não o que a Vantara vai mandar.", "",
          "## 3. O que a solução não resolve no data pack, e como a operação descobre", ""]
    if a.divergencias:
        L[-2:-2] = ["**Divergência declarada do briefing (decisão do autor, não erro do motor):** "
                    + "; ".join(a.divergencias) + ". O gabarito dourado deste repositório segue a regra do autor "
                    "(pagamento parcial nunca é confirmado sozinho); o briefing original o confirmava. Para reproduzir o "
                    "briefing, `partial.confirm_with_nosso_numero: true` em `config/matching.yaml`, só com autorização escrita do Controller.", ""]
    rows = []
    for r in run.resultados:
        if r.status == CONFIRMADO:
            continue
        i, c = fila[r.credito_id]
        rows.append([f"{r.data.isoformat()} {brl(r.valor)}", f"`{r.historico}`", r.status, r.motivo,
                     (", ".join(r.titulo_ids) + " (reservado: não aparece como devido)") if r.titulo_ids else "nenhum título tocado",
                     f"fila, linha {i}: {sugerir_acao(r)}"])
    for d in run.duplicatas:
        i, c = fila[f"{d.a} = {d.b}"]
        rows.append([f"vencimento {d.vencimento.isoformat()} {brl(d.valor)}", f"`{d.a}` e `{d.b}`", "duplicata_suspeita",
                     c.motivo, "o título sem comprovante sai do devido", f"fila, linha {i}: {c.acao_sugerida}"])
    L += _tabela(rows, ["caso", "texto", "status", "por quê", "o que acontece com o título", "como a operação descobre"])
    pol = [r for r in run.resultados if r.status == CONFIRMADO and r.classe in ("juros", "parcial")]
    if pol:
        L += ["", "**Decisões automáticas por política, que a operação não vê como exceção** (confirmadas sem humano, "
              "mas sujeitas a regra de negócio que você definiu e eu não validei com a Vantara):", ""]
        L += [f"- {r.data.isoformat()} {brl(r.valor)} → {', '.join(r.titulo_ids)}: **{r.classe}** "
              f"({brl(r.diferenca)}, {r.diferenca_pct * 100:+.2f}%). Descoberta: só lendo o briefing ou o `nao_cobrar.csv`; "
              "não há alerta." for r in pol]
    L += ["", "## 4. Casos adversariais: onde passou e onde falhou", ""]
    L += _tabela([[r.id, r.grupo, r.descricao, r.esperado, r.obtido, r.situacao.upper() if r.situacao != "passou" else "passou"]
                  for r in a.adversariais], ["caso", "tipo", "descrição", "esperado", "obtido", "situação"])
    L += ["", "### 4.1 Falhas e como a operação descobre", ""]
    if not a.falhas_conhecidas and not a.falhas_inesperadas:
        L += ["Nenhuma falha nesta execução."]
    for r in a.falhas_inesperadas + a.falhas_conhecidas:
        L += [f"- **{r.id} — {r.descricao}** ({r.situacao}). Obtido: {r.obtido}. "
              + (f"Por quê: {r.conhecida} " if r.conhecida else "Falha **não** classificada como conhecida: corrigir ou documentar. ")
              + f"Como a operação descobre: {CANAL[r.canal]}."]
    L += ["", "### 4.2 Casos que passaram porque o sistema se recusou ou encaminhou (e o custo disso)", ""]
    for canal, titulo in (("fila", "foram para a fila (trabalho humano)"), ("rejeicao", "rejeitaram o arquivo inteiro"),
                          ("quarentena", "puseram a linha em quarentena")):
        ids = [r.id for r in a.adversariais if r.ok and r.canal == canal]
        if ids:
            L.append(f"- {', '.join(ids)} {titulo}. Descoberta: {CANAL[canal]}. Custo: {CUSTO[canal]}.")
    L += ["", "## 5. Limites que esta execução não mede", "",
          "Já cobertos por testes (`tests/test_known_limitations.py`), não reexecutados aqui: qualquer número de 14 dígitos no "
          "histórico é lido como CNPJ; o dígito verificador do CNPJ não é validado; linhas duplicadas no mesmo arquivo "
          "não são detectadas na ingestão; valores implausíveis passam; no modo `reject` uma linha ruim descarta o arquivo; "
          "no modo `quarantine` o valor da linha é desconhecido a jusante (o briefing alerta, os totais ficam incompletos).", "",
          "Sem evidência nenhuma neste repositório: desempenho com dados reais da Vantara (o data pack tem 15 créditos e "
          "17 títulos), calibração das confianças, qualidade do modelo de linguagem com provedor real, volume e latência, "
          "e a regra de negócio de desconto, parcial e juros (premissas minhas em `ASSUMPTIONS.md`).", "",
          "Título reservado a crédito provável ou exceção não tem fluxo de liberação: se a analista rejeitar o casamento, "
          "o sistema não recebe essa decisão. A decisão humana volta ao ERP fora daqui, e uma nova execução recalcula tudo "
          "do zero a partir dos arquivos.", ""]
    return "\n".join(L)


def render_console(a: Avaliacao) -> str:
    out = ["== conjunto dourado ==", _linha(a.m_dourado), "== adversariais (casamento) ==", _linha(a.m_adversarial),
           "== total ==", _linha(a.m_total), "", "== casos =="]
    out += [f"{r.id:3} {r.situacao:16} {r.grupo:36} {r.obtido[:70]}" for r in a.adversariais]
    out += ["", f"falhas inesperadas: {len(a.falhas_inesperadas)} | falhas conhecidas: {len(a.falhas_conhecidas)}"]
    return "\n".join(out)


def _linha(m) -> str:
    return (f"créditos {m.creditos} | confirmados {m.confirmados} (errados {m.falsos_confirmados}) | precisão {pct(m.precisao)} | "
            f"automático {pct(m.taxa_automatica)} | exceção {pct(m.taxa_excecao)} | cobertura {pct(m.cobertura)}")
