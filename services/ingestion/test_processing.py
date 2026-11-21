import pytest

from processing import compute_level, parse_payload

GOOD = (b'{"device_id":"node-01","ts":"2026-01-01T10:00:00Z","water_distance_cm":210,'
        b'"temp_c":23.5,"battery_v":3.88,"rain_digital":true,"rain_analog":512,"status_flags":0}')


def test_good_payload():
    d = parse_payload(GOOD)
    assert d["device_id"] == "node-01"
    assert d["water_distance_cm"] == 210.0
    assert d["time"].year == 2026
    assert d["rain_digital"] is True


def test_missing_timestamp_uses_now():
    d = parse_payload(b'{"device_id":"node-01","water_distance_cm":100}')
    assert d["time"] is not None
    assert d["status_flags"] == 0


def test_invalid_json():
    with pytest.raises(ValueError):
        parse_payload(b"not json")


def test_missing_device_id():
    with pytest.raises(ValueError):
        parse_payload(b'{"water_distance_cm":100}')


def test_missing_distance():
    with pytest.raises(ValueError):
        parse_payload(b'{"device_id":"node-01"}')


def test_distance_not_a_number():
    with pytest.raises(ValueError):
        parse_payload(b'{"device_id":"node-01","water_distance_cm":"abc"}')


def test_compute_level():
    assert compute_level(300, 210) == 90