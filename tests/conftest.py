"""Shared test configuration.

Hypothesis profiles are derandomized so runs are reproducible: "dev" (default,
thorough local runs) and "ci" (fewer examples, used by `make run`). Set
HYPOTHESIS_PROFILE=explore for a longer randomized search.
"""

import os

from hypothesis import HealthCheck, settings

settings.register_profile(
    "dev",
    derandomize=True,
    max_examples=300,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "ci",
    derandomize=True,
    max_examples=50,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("explore", max_examples=5000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))
