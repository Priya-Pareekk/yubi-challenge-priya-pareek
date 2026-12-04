# Python 3.11.9, pinned by tag and multi-arch index digest.
FROM python:3.11.9-slim@sha256:8fb099199b9f2d70342674bd9dbccd3ed03a258f26bbd1d556822c6dfc60c317 AS base

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1     PYTHONPATH=/app/src     PIP_NO_CACHE_DIR=1     PIP_DISABLE_PIP_VERSION_CHECK=1     HYPOTHESIS_STORAGE_DIRECTORY=/tmp/hypothesis     REQUIRE_QUANTLIB=1

WORKDIR /app

# Dependency layers come before the source so code edits do not reinstall them.
FROM base AS core-deps
COPY requirements-core.lock ./
# The lock is complete, so each pin can be fetched in its own process (--no-deps);
# the two large wheels then download side by side. The offline install fails if the
# lock misses a dependency.
RUN grep -E '^[A-Za-z]' requirements-core.lock | grep -v win32 | tr -d '\r' \
    | xargs -P 6 -n 1 pip download --quiet --no-deps --only-binary=:all: -d /tmp/wheels \
    && pip install --no-index --find-links=/tmp/wheels -r requirements-core.lock \
    && rm -rf /tmp/wheels

FROM core-deps AS ui-deps
COPY requirements.lock requirements-dev.lock ./
RUN pip install --only-binary=:all: -r requirements-dev.lock

# Web UI image (`make ui`).
FROM ui-deps AS ui
COPY . .
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p results \
    && chown -R appuser:appuser data results \
    && chmod -R a+rwX data results
USER appuser
CMD ["python", "-m", "uvicorn", "bondengine.api:app", "--host", "0.0.0.0", "--port", "8000"]

# Lean pipeline image (`make run`). Last stage, so a plain `docker build .` yields it.
FROM core-deps AS core
ENV HYPOTHESIS_PROFILE=ci
COPY . .
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p results \
    && chown -R appuser:appuser data results \
    && chmod -R a+rwX data results
USER appuser
# Tests (parity included), data generation, pricing, quick benchmark.
CMD ["sh", "-ec", "\
  python -m pytest -p no:cacheprovider; \
  python scripts/generate_data.py; \
  python -m bondengine price --bonds data/sample_bonds.csv --quotes data/sample_quotes.csv --out results/; \
  python bench/benchmark.py --quick"]
