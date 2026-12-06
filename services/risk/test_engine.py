"""Scenario tests of evaluate() and process(). No database needed (the store is faked)."""
import json
from datetime import timedelta

import pytest

import db
import engine
from engine import evaluate, process, to_event
from helpers import MOUNT, T0, TH, reading
from rules import RANK

FLOOD = [(0, 5), (15, 5), (20, 20), (25, 38), (30, 62), (35, 92), (40, 122), (45, 155), (50, 170),
         (55, 162), (60, 142), (65, 118), (70, 95), (75, 72), (80, 50), (85, 35), (90, 22), (95, 12),
         (100, 8), (120, 5)]


def flood_level(minute):
    for (m0, l0), (m1, l1) in zip(FLOOD, FLOOD[1:]):
        if m0 <= minute <= m1:
            return l0 + (l1 - l0) * (minute - m0) / (m1 - m0)


def replay(make, minutes, window=30):
    """Feed readings one by one like the service does. Return [(minute, Evaluation)]."""
    history, prev, out = [], "normal", []
    for m in minutes:
        history.append(make(m))
        recent = [r for r in history if (history[-1]["time"] - r["time"]).total_seconds() <= window * 60]
        ev = evaluate(recent, MOUNT, TH, prev)
        prev = ev.level
        out.append((m, ev))
    return out


def test_flash_flood_scenario():
    rain = lambda m: 10 <= m <= 60
    result = replay(lambda m: reading(m, flood_level(m), rain=rain(m)), range(0, 125, 5))
    levels = {m: ev.level for m, ev in result}

    assert levels[15] == "normal"
    first_warning = min(m for m, lv in levels.items() if lv == "warning")
    first_critical = min(m for m, lv in levels.items() if lv == "critical")
    assert first_warning <= 30                      # early warning from the rise rate
    assert first_warning < first_critical
    assert first_critical <= 50                     # confirmed by two readings after crossing at ~44 min
    assert levels[120] == "normal"                  # the system comes back to normal

    ranks = [RANK[lv] for lv in levels.values()]
    peak = ranks.index(max(ranks))
    assert ranks[:peak + 1] == sorted(ranks[:peak + 1])                         # only goes up before the peak
    assert ranks[peak:] == sorted(ranks[peak:], reverse=True)                   # only goes down after it
    assert all(0 <= ev.confidence <= 1 for _, ev in result)


def test_sensor_fault_in_calm_weather_never_raises_the_level():
    def make(m):
        if m >= 20:
            return reading(m, 10, flags=1, distance=0)       # node reports a fault, distance 0
        return reading(m, 10)
    for m, ev in replay(make, range(0, 60, 5)):
        assert ev.level == "normal"
        if m >= 20:
            assert ev.confidence <= 0.1 and not ev.reading_accepted
            assert "rejected" in ev.reason


def test_sensor_fault_during_a_flood_keeps_the_level_with_low_confidence():
    def make(m):
        lv = flood_level(m)
        return reading(m, lv, rain=True) if m < 45 else reading(m, lv, flags=1, distance=0)
    result = dict(replay(make, range(0, 70, 5)))
    held = result[40].level
    assert held in ("warning", "critical")
    for m in range(45, 70, 5):
        assert result[m].level == held and result[m].confidence <= 0.1


def test_a_single_spike_does_not_change_the_level():
    levels = [10, 10, 10, 10, 270, 10, 10]
    result = replay(lambda m: reading(m, levels[m // 5]), range(0, 35, 5))
    assert {ev.level for _, ev in result} == {"normal"}
    assert not result[4][1].reading_accepted


def test_first_reading_has_a_lower_confidence():
    ev = evaluate([reading(0, 10)], MOUNT, TH, "normal")
    assert ev.confidence == 0.6 and ev.rate_of_rise is None


def test_confidence_grows_with_history():
    rs = [reading(m, 10) for m in (0, 5, 10)]
    assert evaluate(rs[:2], MOUNT, TH, "normal").confidence == 0.8
    assert evaluate(rs, MOUNT, TH, "normal").confidence == 1.0


def test_low_battery_is_mentioned_and_lowers_confidence():
    rs = [reading(m, 10, battery=3.1) for m in (0, 5, 10)]
    ev = evaluate(rs, MOUNT, TH, "normal")
    assert ev.confidence == 0.85 and "low battery" in ev.reason


# ------------------------------------------------------------------ process() with a fake store

class FakeStore:
    def __init__(self, site=True):
        self.site = None if not site else {
            "mounting_height_cm": 300.0, "h_crit_cm": 150.0, "watch_cm": 75.0, "warning_cm": 112.5,
            "critical_cm": 150.0, "rise_rate_watch": 2.0, "hysteresis_cm": 3.0}
        self.readings, self.states, self.saved = [], [], []

    def get_site_config(self, conn, site_id):
        return self.site

    def get_recent_readings(self, conn, site_id, since, until):
        return [r for r in self.readings if since <= r["time"] <= until]

    def get_latest_risk(self, conn, site_id):
        return max(self.states, key=lambda s: s["time"], default=None)

    def save_evaluation(self, conn, reading, ev):
        self.saved.append((reading, ev))
        self.states.append({"level": ev.level, "time": reading["time"]})


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()
    for name in ("get_site_config", "get_recent_readings", "get_latest_risk", "save_evaluation"):
        monkeypatch.setattr(db, name, getattr(s, name))
    return s


def message(minute, level, **kw):
    r = reading(minute, level, **kw)
    return json.dumps({
        "site_id": 1, "device_id": "node-01", "time": r["time"].isoformat(),
        "water_distance_cm": r["water_distance_cm"], "water_level_cm": level, "temp_c": 22.0,
        "battery_v": 3.8, "rain_digital": r["rain_digital"], "rain_analog": r["rain_analog"],
        "status_flags": r["status_flags"]}).encode()


def feed(store, minute, level, **kw):
    """Send a message through process() and remember the reading as ingestion would."""
    event = process(None, message(minute, level, **kw))
    store.readings.append(reading(minute, level, **kw))
    return event


def test_event_has_exactly_the_contract_fields(store):
    event = feed(store, 0, 10)
    assert set(event) == {"site_id", "time", "level", "confidence", "rate_of_rise", "probability", "reason"}
    assert event["site_id"] == 1 and event["level"] == "normal" and event["probability"] is None
    json.dumps(event)  # must be serialisable


def test_process_walks_through_a_slow_rise_and_saves_each_state(store):
    # +6 to +8 cm every 5 minutes: below the rise-rate threshold, so only the water height counts
    steps = [(0, 60), (5, 66), (10, 72), (15, 78), (20, 84), (25, 90), (30, 98), (35, 106), (40, 114), (45, 122)]
    levels = [feed(store, m, lv)["level"] for m, lv in steps]
    assert levels == ["normal"] * 4 + ["watch"] * 5 + ["warning"]   # each rise needs a 2nd reading
    assert len(store.saved) == len(steps)


def test_fast_rise_gives_an_early_warning_before_the_height_is_high(store):
    events = [feed(store, m, lv, rain=True) for m, lv in [(0, 10), (5, 40), (10, 80)]]
    assert [e["level"] for e in events] == ["normal", "normal", "warning"]
    assert events[2]["rate_of_rise"] >= 2.0
    assert "early warning" in events[2]["reason"] and "critical level expected" in events[2]["reason"]


def test_late_or_duplicate_message_is_skipped(store):
    assert feed(store, 10, 10) is not None
    assert process(None, message(5, 10)) is None        # older than the last evaluation
    assert process(None, message(10, 10)) is None       # delivered twice


def test_garbage_and_unknown_site_are_ignored(store):
    assert process(None, b"not json") is None
    assert process(None, b'{"site_id": 1}') is None
    assert process(None, b'{"site_id": "x", "device_id": "n", "time": "2026-01-01T00:00:00Z", "water_distance_cm": 1}') is None
    store.site = None
    assert process(None, message(0, 10)) is None
    assert store.saved == []


def test_null_thresholds_use_defaults(store):
    store.site["rise_rate_watch"] = None
    store.site["hysteresis_cm"] = None
    assert feed(store, 0, 10)["level"] == "normal"


def test_to_event_rounds_nothing_it_should_not():
    ev = evaluate([reading(0, 10)], MOUNT, TH, "normal")
    event = to_event(reading(0, 10), ev)
    assert event["time"] == T0.isoformat()
