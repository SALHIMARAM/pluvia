"""Needs: docker compose up -d, and JWT_SECRET in .env."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import db
from main import app

client = TestClient(app)
PASSWORD = "Test1234!"
SITE = 7
DEVICE = "node-07"
T0 = datetime(2000, 1, 1, tzinfo=timezone.utc)
WINDOW = {"from": "2000-01-01T00:00:00Z", "to": "2000-01-02T00:00:00Z"}
READINGS = f"/sites/{SITE}/readings"
HEALTH = f"/sites/{SITE}/health"


def headers(email):
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


@pytest.fixture
def readings():
    """Three readings in the year 2000, so they never mix with real data."""
    conn = db.Database()
    clean = "DELETE FROM readings WHERE device_id = :d AND time < '2001-01-01'"
    conn.execute(clean, d=DEVICE)
    for i in range(3):
        conn.execute(
            """INSERT INTO readings (time, device_id, site_id, water_distance_cm, water_level_cm, battery_v)
               VALUES (:t, :d, :s, :dist, :lvl, 3.7)""",
            t=T0 + timedelta(minutes=5 * i), d=DEVICE, s=SITE,
            dist=200.0 - 10 * i, lvl=60.0 + 10 * i,
        )
    yield
    conn.execute(clean, d=DEVICE)
    conn.close()


@pytest.fixture
def device():
    """Lets a test change last_seen, then puts the old value back."""
    conn = db.Database()
    previous = conn.one("SELECT last_seen FROM devices WHERE device_id = :d", d=DEVICE)["last_seen"]
    yield conn
    conn.execute("UPDATE devices SET last_seen = :ts WHERE device_id = :d", ts=previous, d=DEVICE)
    conn.close()


# ---------- readings ----------
def test_readings_require_token():
    assert client.get(READINGS).status_code == 401


def test_readings_forbidden_for_citizen():
    assert client.get(READINGS, headers=headers("citizen@pluvia.test")).status_code == 403


def test_readings_newest_first_with_contract_fields(readings):
    r = client.get(READINGS, params=WINDOW, headers=headers("authority@pluvia.test"))
    assert r.status_code == 200
    data = r.json()
    assert [x["water_level_cm"] for x in data] == [80.0, 70.0, 60.0]
    assert set(data[0]) == {
        "time", "device_id", "water_distance_cm", "water_level_cm", "temp_c", "battery_v",
        "rain_digital", "rain_analog", "status_flags", "confidence",
    }


def test_readings_pagination(readings):
    h = headers("admin@pluvia.test")
    first = client.get(READINGS, params={**WINDOW, "limit": 2}, headers=h).json()
    rest = client.get(READINGS, params={**WINDOW, "limit": 2, "offset": 2}, headers=h).json()
    assert len(first) == 2
    assert [x["water_level_cm"] for x in rest] == [60.0]


def test_readings_time_filter(readings):
    narrow = {"from": "2000-01-01T00:05:00Z", "to": "2000-01-01T00:10:00Z"}
    data = client.get(READINGS, params=narrow, headers=headers("authority@pluvia.test")).json()
    assert [x["water_level_cm"] for x in data] == [80.0, 70.0]


def test_readings_validation():
    h = headers("authority@pluvia.test")
    assert client.get("/sites/999/readings", headers=h).status_code == 404
    assert client.get(READINGS, params={"limit": 0}, headers=h).status_code == 422
    assert client.get(READINGS, params={"limit": 5000}, headers=h).status_code == 422
    assert client.get(READINGS, params={"offset": -1}, headers=h).status_code == 422
    bad = {"from": "2000-01-02T00:00:00Z", "to": "2000-01-01T00:00:00Z"}
    assert client.get(READINGS, params=bad, headers=h).status_code == 422


# ---------- health ----------
def test_health_require_token():
    assert client.get(HEALTH).status_code == 401


def test_health_forbidden_for_citizen():
    assert client.get(HEALTH, headers=headers("citizen@pluvia.test")).status_code == 403


def test_health_online_when_seen_recently(device):
    device.execute("UPDATE devices SET last_seen = now() WHERE device_id = :d", d=DEVICE)
    r = client.get(HEALTH, headers=headers("authority@pluvia.test"))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"device_id", "last_seen", "battery_v", "online"}
    assert body["device_id"] == DEVICE
    assert body["online"] is True


def test_health_offline_when_old(device):
    device.execute("UPDATE devices SET last_seen = now() - interval '1 hour' WHERE device_id = :d", d=DEVICE)
    body = client.get(HEALTH, headers=headers("admin@pluvia.test")).json()
    assert body["online"] is False


def test_health_never_seen(device):
    device.execute("UPDATE devices SET last_seen = NULL WHERE device_id = :d", d=DEVICE)
    body = client.get(HEALTH, headers=headers("admin@pluvia.test")).json()
    assert body["last_seen"] is None
    assert body["online"] is False


def test_health_unknown_site():
    assert client.get("/sites/999/health", headers=headers("authority@pluvia.test")).status_code == 404