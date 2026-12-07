#!/bin/sh
# Demonstração de ponta a ponta, SEM rede e SEM LLM. Lê o data pack (somente leitura) e grava só em $OUT_DIR.
#   PACK_DIR  pasta com os 3 CSV (padrão /data/in)       OUT_DIR  pasta de saída (padrão /data/out)
#   PYTHON    interpretador (padrão python)              VANTARA_DEMO_LLM=1  permite a camada de LLM (padrão: desligada)
# Código de saída: 0 ok | 1 avaliação reprovada | 2 entrada rejeitada | 3 ok com linhas em quarentena |
#                  4/5 invariante violada | 6 destino inválido | 7 pasta de entrada/saída inutilizável
set -u
PACK_DIR="${PACK_DIR:-/data/in}"
OUT_DIR="${OUT_DIR:-/data/out}"
PY="${PYTHON:-python}"
LLM_FLAG="--no-llm"
[ "${VANTARA_DEMO_LLM:-0}" = "1" ] && LLM_FLAG=""

for f in 01_contas_a_receber_protheus_jul2026.csv 02_titulos_unidade_norte_omie_jul2026.csv 03_extrato_bancario_jul2026.csv; do
  [ -r "$PACK_DIR/$f" ] || { echo "ERRO: não consigo ler $PACK_DIR/$f (monte o data pack em $PACK_DIR)" >&2; exit 7; }
done
mkdir -p "$OUT_DIR" 2>/dev/null
[ -w "$OUT_DIR" ] || { echo "ERRO: $OUT_DIR não é gravável (monte um volume de saída)" >&2; exit 7; }

# trilha de auditoria: o que exatamente foi lido
( cd "$PACK_DIR" && for f in 01_*.csv 02_*.csv 03_*.csv; do
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$f"; else shasum -a 256 "$f"; fi; done ) > "$OUT_DIR/entradas.sha256"

worst=0
run() { "$@"; rc=$?; [ "$rc" -gt "$worst" ] && worst=$rc; return 0; }

echo "== 1/3 motor contra o gabarito do briefing"
run "$PY" -m vantara.matching --pack "$PACK_DIR" --golden golden/gabarito_briefing.yaml $LLM_FLAG
echo; echo "== 2/3 briefing, fila de exceções e lista 'não cobrar' -> $OUT_DIR"
run "$PY" -m vantara.outputs --pack "$PACK_DIR" --out "$OUT_DIR" $LLM_FLAG
echo; echo "== 3/3 avaliação (conjunto dourado + casos adversariais) e limitações"
run "$PY" -m vantara.evaluation --pack "$PACK_DIR" --docs "$OUT_DIR/limitacoes.md" --json "$OUT_DIR/avaliacao.json"
echo; echo "saídas em $OUT_DIR:"; ls -1 "$OUT_DIR"
echo "código de saída: $worst"
exit "$worst"
