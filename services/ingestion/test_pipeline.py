"""Integration tests: need `docker compose up -d` (database running)."""
from datetime import datetime, timezone

import pytest

import db
from ingestion import process

TS = datetime(2000, 1, 1, tzinfo=timezone.utc)
RAW = (b'{"device_id":"node-08","ts":"2000-01-01T00:00:00Z","water_distance_cm":100,'
       b'"temp_c":20,"battery_v":3.7,"rain_digital":false,"rain_analog":0,"status_flags":0}')
CLEAN = "DELETE FROM readings WHERE device_id = 'node-08' AND time = :ts"


@pytest.fixture
def conn():
    c = db.Database()
    original_last_seen = c.one(
        "SELECT last_seen FROM devices WHERE device_id = 'node-08'"
    )["last_seen"]
    try:
        c.execute(CLEAN, ts=TS)
        yield c
    finally:
        c.execute(CLEAN, ts=TS)
        c.execute(
            "UPDATE devices SET last_seen = :last_seen WHERE device_id = 'node-08'",
            last_seen=original_last_seen,
        )
        c.close()


def test_good_reading_is_saved_with_level(conn):
    height = conn.one("SELECT mounting_height_cm FROM sites WHERE id = 8")["mounting_height_cm"]
    result = process(conn, RAW)
    assert result is not None
    assert result["site_id"] == 8
    assert result["water_level_cm"] == height - 100
    row = conn.one("SELECT water_level_cm FROM readings WHERE device_id = 'node-08' AND time = :ts", ts=TS)
    assert row["water_level_cm"] == height - 100


def test_duplicate_is_ignored(conn):
    assert process(conn, RAW) is not None
    assert process(conn, RAW) is None
    n = conn.one("SELECT count(*) AS n FROM readings WHERE device_id = 'node-08' AND time = :ts", ts=TS)["n"]
    assert n == 1


def test_bad_json_is_rejected(conn):
    assert process(conn, b"not json") is None


def test_unknown_device_is_rejected(conn):
    assert process(conn, b'{"device_id":"node-99","water_distance_cm":100}') is None


def test_last_seen_is_updated(conn):
    process(conn, RAW)
    row = conn.one("SELECT last_seen FROM devices WHERE device_id = 'node-08'")
    assert row["last_seen"] is not None