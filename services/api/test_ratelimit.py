"""Unit tests with a fake clock: no database, no waiting."""
from ratelimit import FailureLimiter


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(clock):
    return FailureLimiter(max_per_pair=3, max_per_ip=5, window_seconds=60, clock=clock)


def fail(limiter, ip, email, times):
    for _ in range(times):
        limiter.record_failure(ip, email)


def test_below_limit_is_not_blocked():
    lim = make(Clock())
    fail(lim, "1.1.1.1", "a@x.com", 2)
    assert lim.blocked("1.1.1.1", "a@x.com") == 0


def test_blocked_at_limit():
    lim = make(Clock())
    fail(lim, "1.1.1.1", "a@x.com", 3)
    assert lim.blocked("1.1.1.1", "a@x.com") > 0


def test_retry_after_counts_down():
    clock = Clock()
    lim = make(clock)
    fail(lim, "1.1.1.1", "a@x.com", 3)
    assert lim.blocked("1.1.1.1", "a@x.com") == 60
    clock.t += 10
    assert lim.blocked("1.1.1.1", "a@x.com") == 50


def test_block_expires_after_window():
    clock = Clock()
    lim = make(clock)
    fail(lim, "1.1.1.1", "a@x.com", 3)
    clock.t += 61
    assert lim.blocked("1.1.1.1", "a@x.com") == 0


def test_pairs_are_isolated():
    lim = make(Clock())
    fail(lim, "1.1.1.1", "a@x.com", 3)
    assert lim.blocked("1.1.1.1", "b@x.com") == 0   # same ip, other account
    assert lim.blocked("2.2.2.2", "a@x.com") == 0   # same account, other ip


def test_ip_limit_blocks_all_emails_from_that_ip():
    lim = make(Clock())
    for i in range(5):
        lim.record_failure("1.1.1.1", f"user{i}@x.com")   # no single pair reaches its limit
    assert lim.blocked("1.1.1.1", "anyone@x.com") > 0
    assert lim.blocked("2.2.2.2", "anyone@x.com") == 0


def test_reset_clears_pair_but_not_ip():
    lim = make(Clock())
    fail(lim, "1.1.1.1", "a@x.com", 2)
    lim.reset("1.1.1.1", "a@x.com")
    assert lim.blocked("1.1.1.1", "a@x.com") == 0
    for i in range(3):
        lim.record_failure("1.1.1.1", f"user{i}@x.com")   # 2 kept + 3 new = 5 for this ip
    assert lim.blocked("1.1.1.1", "anyone@x.com") > 0