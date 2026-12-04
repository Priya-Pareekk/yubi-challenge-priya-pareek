# Targets: make run (Docker) | make local | make venv | make test | make bench
# Works from PowerShell (GNU make for Windows) and from Linux/macOS shells.

IMAGE ?= bondengine:latest
UI_IMAGE ?= bondengine-ui:latest
# Skip layer compression and provenance: the image is only run locally.
BUILD_FLAGS = --provenance=false --output type=image,name=$(IMAGE),compression=uncompressed,unpack=true

ifeq ($(OS),Windows_NT)
VENV_PY := .venv/Scripts/python.exe
SYS_PY := python
# Stop Git Bash from rewriting the container path in --mount.
export MSYS_NO_PATHCONV := 1
DOCKER_USER :=
MKDIR_RESULTS := $(SYS_PY) -c "import os; os.makedirs('results', exist_ok=True)"
else
VENV_PY := .venv/bin/python
SYS_PY := python3
# Run as the host user so the bind-mounted results/ is writable and host-owned.
DOCKER_USER := --user $(shell id -u):$(shell id -g)
MKDIR_RESULTS := mkdir -p results
endif

# Prefer the project venv; fall back to the system interpreter on PATH (e.g. inside Docker).
PYTHON ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),$(SYS_PY))

export PYTHONPATH := src

.PHONY: help venv test data price bench bench-full run ui local clean

help:
	@echo "make venv       - create .venv and install pinned dev dependencies"
	@echo "make test       - run the full pytest suite (unit, edge-case, invariant, parity)"
	@echo "make data       - regenerate the synthetic sample data (fixed seed)"
	@echo "make price      - price the sample data into results/"
	@echo "make bench      - latency/throughput benchmark at 1k/10k bonds"
	@echo "make bench-full - benchmark including 100k bonds"
	@echo "make run        - build the core image; test (ci profile), data, price, quick bench; outputs in results/"
	@echo "make ui         - build the UI image, run the API tests, serve the web UI on http://localhost:8000"
	@echo "make local      - the same pipeline on the local interpreter"

venv:
	$(SYS_PY) -m venv .venv
	$(VENV_PY) -m pip install -r requirements-dev.lock

test:
	$(PYTHON) -m pytest

data:
	$(PYTHON) scripts/generate_data.py

price:
	$(PYTHON) -m bondengine price --bonds data/sample_bonds.csv --quotes data/sample_quotes.csv --out results/

bench:
	$(PYTHON) bench/benchmark.py

bench-full:
	$(PYTHON) bench/benchmark.py --sizes 1000 10000 100000

run:
	docker build --target core $(BUILD_FLAGS) .
	$(MKDIR_RESULTS)
	docker run --rm $(DOCKER_USER) --mount "type=bind,source=$(CURDIR)/results,target=/app/results" $(IMAGE)

ui:
	docker build --target ui -t $(UI_IMAGE) .
	docker run --rm $(UI_IMAGE) python -m pytest -p no:cacheprovider -q tests/test_api.py
	docker run --rm --init -p 127.0.0.1:8000:8000 $(UI_IMAGE)

local:
	$(MAKE) test
	$(MAKE) data
	$(MAKE) price
	$(MAKE) bench

clean:
	$(PYTHON) -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('.pytest_cache', '.hypothesis', 'build', 'dist', 'results')]"
