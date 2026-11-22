"""Needs: docker compose up -d, and JWT_SECRET in .env."""
from fastapi.testclient import TestClient

from main import app
from ratelimit import login_limiter

client = TestClient(app)
PASSWORD = "Test1234!"


def login(email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


def fail(email, times):
    for _ in range(times):
        assert login(email, "wrong").status_code == 401


def test_blocked_after_max_failures_even_with_correct_password():
    fail("admin@pluvia.test", login_limiter.max_per_pair)
    r = login("admin@pluvia.test", PASSWORD)
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0


def test_other_account_is_not_blocked():
    fail("admin@pluvia.test", login_limiter.max_per_pair)
    assert login("citizen@pluvia.test", PASSWORD).status_code == 200


def test_success_resets_the_counter():
    n = login_limiter.max_per_pair - 1
    fail("admin@pluvia.test", n)
    assert login("admin@pluvia.test", PASSWORD).status_code == 200
    fail("admin@pluvia.test", n)   # would be blocked here if the success had not reset the counter
    assert login("admin@pluvia.test", PASSWORD).status_code == 200


def test_email_case_does_not_bypass_the_limit():
    first = login_limiter.max_per_pair // 2
    fail("ADMIN@pluvia.test", first)
    fail("admin@pluvia.test", login_limiter.max_per_pair - first)
    assert login("admin@pluvia.test", PASSWORD).status_code == 429


def test_ip_limit_blocks_guessing_across_many_emails():
    for i in range(login_limiter.max_per_ip):
        assert login(f"nobody{i}@pluvia.test", "wrong").status_code == 401
    assert login("admin@pluvia.test", PASSWORD).status_code == 429