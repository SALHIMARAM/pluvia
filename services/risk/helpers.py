"""Small builders shared by the tests."""
from datetime import datetime, timedelta, timezone

import rules

T0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
MOUNT = 300.0
# Same numbers as seed site 1 (critical 150 cm): watch 75, warning 112.5, critical 150
TH = rules.Thresholds(watch_cm=75.0, warning_cm=112.5, critical_cm=150.0)


def reading(minute, level, mount=MOUNT, rain=False, flags=0, battery=3.8, temp=22.0, distance=None):
    """A reading `minute` minutes after T0 with the given water level (or an explicit distance)."""
    return {
        "site_id": 1,
        "device_id": "node-01",
        "time": T0 + timedelta(minutes=minute),
        "water_distance_cm": mount - level if distance is None else distance,
        "water_level_cm": level,
        "level": level,
        "temp_c": temp,
        "battery_v": battery,
        "rain_digital": rain,
        "rain_analog": 700 if rain else 20,
        "status_flags": flags,
    }


def series(levels, step=5, **kw):
    return [reading(i * step, lv, **kw) for i, lv in enumerate(levels)]
