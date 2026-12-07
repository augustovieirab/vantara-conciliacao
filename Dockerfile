# Vantara — conciliação de recebíveis. Execução em lote, sem servidor, sem porta, sem rede.
# Construção (precisa de rede, uma vez):   docker build -t vantara .
# Demonstração (sem rede, entrada somente leitura):
#   docker run --rm --network none --read-only --tmpfs /tmp \
#     -v "$PWD/data_pack:/data/in:ro" -v "$PWD/out:/data/out" vantara
ARG PYTHON_VERSION=3.14
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app \
    PACK_DIR=/data/in OUT_DIR=/data/out PYTHON=python

# única dependência de execução (de pyproject.toml): pyyaml. pytest fica de fora da imagem.
RUN pip install --no-cache-dir "pyyaml>=6" \
 && useradd --system --uid 10001 --no-create-home vantara \
 && mkdir -p /data/in /data/out && chown vantara /data/out

WORKDIR /app
COPY pyproject.toml ./
COPY vantara ./vantara
COPY config ./config
COPY golden ./golden
COPY scripts ./scripts

USER vantara
VOLUME ["/data/out"]
ENTRYPOINT ["/app/scripts/demo.sh"]
