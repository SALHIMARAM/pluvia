"""Needs: docker compose up -d, and JWT_SECRET in .env."""
import pytest
from fastapi.testclient import TestClient

import db
from main import app

client = TestClient(app)
PASSWORD = "Test1234!"
SITE = 6
URL = f"/thresholds/{SITE}"
GOOD = {"watch_cm": 50.0, "warning_cm": 75.0, "critical_cm": 100.0,
        "rise_rate_watch": 2.5, "hysteresis_cm": 4.0}
KEYS = {"site_id", "watch_cm", "warning_cm", "critical_cm", "rise_rate_watch",
        "hysteresis_cm", "updated_at"}
FIELDS = "watch_cm, warning_cm, critical_cm, rise_rate_watch, hysteresis_cm"


def headers(email):
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


@pytest.fixture(autouse=True)
def original():
    """Puts the real thresholds of the site back after every test."""
    conn = db.Database()
    row = conn.one(f"SELECT {FIELDS}, updated_at FROM thresholds WHERE site_id = :s", s=SITE)
    yield row
    conn.execute(
        """UPDATE thresholds SET watch_cm = :w, warning_cm = :wa, critical_cm = :c,
           rise_rate_watch = :r, hysteresis_cm = :h, updated_at = :u WHERE site_id = :s""",
        w=row["watch_cm"], wa=row["warning_cm"], c=row["critical_cm"],
        r=row["rise_rate_watch"], h=row["hysteresis_cm"], u=row["updated_at"], s=SITE,
    )
    conn.close()


# ---------- GET ----------
def test_get_requires_token():
    assert client.get(URL).status_code == 401


def test_get_forbidden_for_non_admin():
    assert client.get(URL, headers=headers("authority@pluvia.test")).status_code == 403
    assert client.get(URL, headers=headers("citizen@pluvia.test")).status_code == 403


def test_get_returns_contract_fields(original):
    r = client.get(URL, headers=headers("admin@pluvia.test"))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == KEYS
    assert body["site_id"] == SITE
    assert body["watch_cm"] == original["watch_cm"]
    assert body["critical_cm"] == original["critical_cm"]


def test_get_unknown_site():
    assert client.get("/thresholds/999", headers=headers("admin@pluvia.test")).status_code == 404


# ---------- PUT ----------
def test_put_requires_token():
    assert client.put(URL, json=GOOD).status_code == 401


def test_put_forbidden_for_non_admin():
    assert client.put(URL, json=GOOD, headers=headers("authority@pluvia.test")).status_code == 403
    assert client.put(URL, json=GOOD, headers=headers("citizen@pluvia.test")).status_code == 403


def test_put_updates_and_persists():
    h = headers("admin@pluvia.test")
    r = client.put(URL, json=GOOD, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == KEYS
    for key, value in GOOD.items():
        assert body[key] == value
    assert client.get(URL, headers=h).json() == body


def test_put_without_optional_fields_keeps_current_values(original):
    body = {k: GOOD[k] for k in ("watch_cm", "warning_cm", "critical_cm")}
    r = client.put(URL, json=body, headers=headers("admin@pluvia.test"))
    assert r.status_code == 200
    assert r.json()["watch_cm"] == 50.0
    assert r.json()["rise_rate_watch"] == original["rise_rate_watch"]
    assert r.json()["hysteresis_cm"] == original["hysteresis_cm"]


def test_put_unknown_site():
    r = client.put("/thresholds/999", json=GOOD, headers=headers("admin@pluvia.test"))
    assert r.status_code == 404


BAD = [
    {**GOOD, "watch_cm": 75.0},                        # watch == warning
    {**GOOD, "warning_cm": 100.0},                     # warning == critical
    {**GOOD, "watch_cm": 90.0, "warning_cm": 80.0},    # wrong order
    {**GOOD, "watch_cm": 0},
    {**GOOD, "watch_cm": -5.0},
    {**GOOD, "critical_cm": 20000.0},                  # absurdly large
    {**GOOD, "rise_rate_watch": 0},
    {**GOOD, "hysteresis_cm": -1.0},
    {**GOOD, "watch_cm": "abc"},
    {k: v for k, v in GOOD.items() if k != "critical_cm"},   # missing field
]


@pytest.mark.parametrize("body", BAD)
def test_put_validation(body):
    r = client.put(URL, json=body, headers=headers("admin@pluvia.test"))
    assert r.status_code == 422


def test_put_critical_above_mounting_height():
    conn = db.Database()
    height = conn.one("SELECT mounting_height_cm FROM sites WHERE id = :s", s=SITE)["mounting_height_cm"]
    conn.close()
    body = {"watch_cm": height / 4, "warning_cm": height / 2, "critical_cm": height + 50}
    r = client.put(URL, json=body, headers=headers("admin@pluvia.test"))
    assert r.status_code == 422
    assert "mounting" in r.json()["detail"]


def test_rejected_put_changes_nothing(original):
    h = headers("admin@pluvia.test")
    bad = {**GOOD, "watch_cm": 90.0, "warning_cm": 80.0}
    assert client.put(URL, json=bad, headers=h).status_code == 422
    after = client.get(URL, headers=h).json()
    assert after["watch_cm"] == original["watch_cm"]
    assert after["warning_cm"] == original["warning_cm"]