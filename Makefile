# Targets: make venv | make test | make run | make bench
# Works from PowerShell (GNU make for Windows) and from Linux/macOS shells.

IMAGE ?= bondengine:latest

ifeq ($(OS),Windows_NT)
VENV_PY := .venv/Scripts/python.exe
else
VENV_PY := .venv/bin/python
endif

# Prefer the project venv; fall back to whatever `python` is on PATH (e.g. inside Docker).
PYTHON ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),python)

.PHONY: help venv test run bench clean

help:
	@echo "make venv   - create .venv and install pinned dev dependencies"
	@echo "make test   - run the full pytest suite (unit, edge-case, invariant, parity)"
	@echo "make run    - build the Docker image and run the pipeline on sample data"
	@echo "make bench  - latency/throughput benchmark at 1k/10k/100k bonds"

venv:
	python -m venv .venv
	$(VENV_PY) -m pip install --upgrade pip
	$(VENV_PY) -m pip install -r requirements-dev.lock

test:
	$(PYTHON) -m pytest

run:
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

bench:
	$(PYTHON) bench/benchmark.py

clean:
	$(PYTHON) -c "import shutil; [shutil.rmtree(p, ignore_errors=True) for p in ('.pytest_cache', '.hypothesis', 'build', 'dist')]"
