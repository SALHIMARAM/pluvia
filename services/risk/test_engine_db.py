"""Integration tests: need `docker compose up -d` (database running), skipped otherwise.

They create a temporary site (year 2000 readings) and remove it at the end, so real data is never touched.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

import db
from engine import process

BASE = datetime(2000, 1, 1, 10, 0, tzinfo=timezone.utc)
MOUNT = 300


@pytest.fixture
def site():
    try:
        conn = db.Database()
    except Exception as e:  # database not started
        pytest.skip(f"database not reachable: {e}")
    sid = conn.one(
        """INSERT INTO sites (name, lat, lon, site_type, vulnerability, mounting_height_cm, h_crit_cm)
           VALUES ('TEST risk engine', 36.8, 10.2, 'test', 0.5, :mount, 150) RETURNING id""",
        mount=MOUNT,
    )["id"]
    device = f"test-risk-{sid}"
    conn.execute("INSERT INTO thresholds (site_id, watch_cm, warning_cm, critical_cm) VALUES (:id, 75, 112.5, 150)", id=sid)
    conn.execute("INSERT INTO devices (device_id, site_id) VALUES (:d, :id)", d=device, id=sid)
    yield conn, sid, device
    conn.execute("DELETE FROM risk_states WHERE site_id = :id", id=sid)
    conn.execute("DELETE FROM readings WHERE site_id = :id", id=sid)
    conn.execute("DELETE FROM sites WHERE id = :id", id=sid)  # devices and thresholds follow (ON DELETE CASCADE)
    conn.close()


def send(conn, sid, device, minute, level, flags=0, distance=None):
    """Store a reading like ingestion does, then hand the validated message to the risk engine."""
    t = BASE + timedelta(minutes=minute)
    dist = MOUNT - level if distance is None else distance
    conn.execute(
        """INSERT INTO readings (time, device_id, site_id, water_distance_cm, water_level_cm,
                                 temp_c, battery_v, rain_digital, rain_analog, status_flags)
           VALUES (:t, :d, :s, :dist, :lvl, 22, 3.8, false, 20, :flags)""",
        t=t, d=device, s=sid, dist=dist, lvl=MOUNT - dist, flags=flags,
    )
    msg = {"site_id": sid, "device_id": device, "time": t.isoformat(), "water_distance_cm": dist,
           "water_level_cm": MOUNT - dist, "temp_c": 22.0, "battery_v": 3.8, "rain_digital": False,
           "rain_analog": 20, "status_flags": flags}
    return process(conn, json.dumps(msg).encode())


def test_slow_rise_is_saved_and_visible_in_the_site_view(site):
    conn, sid, device = site
    steps = [(0, 60), (5, 66), (10, 72), (15, 78), (20, 84), (25, 90), (30, 98), (35, 106), (40, 114), (45, 122)]
    events = [send(conn, sid, device, m, lv) for m, lv in steps]
    assert [e["level"] for e in events] == ["normal"] * 4 + ["watch"] * 5 + ["warning"]

    states = conn.query("SELECT level FROM risk_states WHERE site_id = :id ORDER BY time", id=sid)
    assert len(states) == len(steps) and states[-1]["level"] == "warning"
    unset = conn.one("SELECT count(*) AS n FROM readings WHERE site_id = :id AND confidence IS NULL", id=sid)["n"]
    assert unset == 0  # every reading got its data-quality confidence
    view = conn.one("SELECT risk_level FROM latest_site_status WHERE site_id = :id", id=sid)
    assert view["risk_level"] == "warning"  # the map colour used by the dashboard


def test_sensor_fault_is_saved_with_low_confidence_and_no_escalation(site):
    conn, sid, device = site
    for m in (0, 5, 10):
        send(conn, sid, device, m, 20)
    event = send(conn, sid, device, 15, 20, flags=1, distance=0)
    assert event["level"] == "normal" and event["confidence"] <= 0.1
    row = conn.one("SELECT confidence FROM readings WHERE device_id = :d AND time = :t",
                   d=device, t=BASE + timedelta(minutes=15))
    assert row["confidence"] == pytest.approx(0.1)


def test_a_message_delivered_twice_creates_one_state(site):
    conn, sid, device = site
    send(conn, sid, device, 0, 20)
    t = BASE
    msg = {"site_id": sid, "device_id": device, "time": t.isoformat(), "water_distance_cm": 280}
    assert process(conn, json.dumps(msg).encode()) is None
    assert conn.one("SELECT count(*) AS n FROM risk_states WHERE site_id = :id", id=sid)["n"] == 1
