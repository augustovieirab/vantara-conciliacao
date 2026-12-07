# make demo PACK=data_pack OUT=out   (Docker: sem rede, entrada :ro)
PACK ?= data_pack
OUT  ?= out

.PHONY: build demo demo-local test
build:
	docker build -t vantara .

demo: build
	mkdir -p $(OUT)
	docker run --rm --network none --read-only --tmpfs /tmp \
	  -v "$(abspath $(PACK)):/data/in:ro" -v "$(abspath $(OUT)):/data/out" vantara

# o mesmo roteiro sem Docker (usa o .venv)
demo-local:
	PACK_DIR=$(PACK) OUT_DIR=$(OUT) PYTHON=.venv/bin/python scripts/demo.sh

test:
	.venv/bin/python -m pytest -q
