"""Shared test configuration.

Hypothesis runs derandomized by default so `make test` is reproducible run to
run. Set HYPOTHESIS_PROFILE=explore for a longer randomized search.
"""

import os

from hypothesis import HealthCheck, settings

settings.register_profile(
    "default",
    derandomize=True,
    max_examples=300,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("explore", max_examples=5000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
