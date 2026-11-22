import pytest

import ratelimit


@pytest.fixture(autouse=True)
def _reset_login_limiter():
    """Every test starts and ends with empty login counters, so tests never block each other."""
    ratelimit.login_limiter.clear()
    yield
    ratelimit.login_limiter.clear()