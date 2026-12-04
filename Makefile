# Targets: make run (Docker) | make local | make venv | make test | make bench
# Works from PowerShell (GNU make for Windows) and from Linux/macOS shells.

IMAGE ?= bondengine:latest

ifeq ($(OS),Windows_NT)
VENV_PY := .venv/Scripts/python.exe
SYS_PY := python
else
VENV_PY := .venv/bin/python
SYS_PY := python3
endif

# Prefer the project venv; fall back to the system interpreter on PATH (e.g. inside Docker).
PYTHON ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),$(SYS_PY))

export PYTHONPATH := src

.PHONY: help venv test data price bench bench-full run local clean

help:
	@echo "make venv       - create .venv and install pinned dev dependencies"
	@echo "make test       - run the full pytest suite (unit, edge-case, invariant, parity)"
	@echo "make data       - regenerate the synthetic sample data (fixed seed)"
	@echo "make price      - price the sample data into results/"
	@echo "make bench      - latency/throughput benchmark at 1k/10k bonds"
	@echo "make bench-full - benchmark including 100k bonds"
	@echo "make run        - build the Docker image; test, data, price, bench inside it"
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
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

local:
	$(MAKE) test
	$(MAKE) data
	$(MAKE) price
	$(MAKE) bench

clean:
	$(PYTHON) -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('.pytest_cache', '.hypothesis', 'build', 'dist', 'results')]"
