# Python 3.11.9, pinned by tag and multi-arch index digest.
FROM python:3.11.9-slim@sha256:8fb099199b9f2d70342674bd9dbccd3ed03a258f26bbd1d556822c6dfc60c317

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1     PYTHONPATH=/app/src     PIP_NO_CACHE_DIR=1     PIP_DISABLE_PIP_VERSION_CHECK=1     HYPOTHESIS_STORAGE_DIRECTORY=/tmp/hypothesis     REQUIRE_QUANTLIB=1

WORKDIR /app

COPY requirements.lock requirements-dev.lock ./
RUN pip install --only-binary=:all: -r requirements-dev.lock

COPY . .

RUN useradd --create-home --uid 10001 appuser     && mkdir -p results     && chown -R appuser:appuser data results     && chmod -R a+rwX data results
USER appuser

# Tests (parity included), data generation, pricing, benchmark.
CMD ["sh", "-ec", "  python -m pytest -p no:cacheprovider;   python scripts/generate_data.py;   python -m bondengine price --bonds data/sample_bonds.csv --quotes data/sample_quotes.csv --out results/;   python bench/benchmark.py"]
