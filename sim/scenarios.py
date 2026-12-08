"""Shared deterministic sensor scenarios used by the CLI and risk replay."""
from datetime import datetime, timedelta
from typing import Iterator

FLOOD = (
    (0, 5), (15, 5), (20, 20), (25, 38), (30, 62), (35, 92), (40, 122),
    (45, 155), (50, 170), (55, 162), (60, 142), (65, 118), (70, 95),
    (75, 72), (80, 50), (85, 35), (90, 22), (95, 12), (100, 8), (120, 5),
)
STEP_MIN = 5


def level_at(minute: int) -> float:
    for (m0, l0), (m1, l1) in zip(FLOOD, FLOOD[1:]):
        if m0 <= minute <= m1:
            return l0 + (l1 - l0) * (minute - m0) / (m1 - m0)
    raise ValueError(f"minute must be between 0 and {FLOOD[-1][0]}")


def build(scenario: str, device: str, mount: float, start: datetime) -> Iterator[dict]:
    if scenario not in ("flood", "fault"):
        raise ValueError("scenario must be 'flood' or 'fault'")

    for minute in range(0, FLOOD[-1][0] + 1, STEP_MIN):
        level = level_at(minute)
        raining = 10 <= minute <= 60
        distance, flags = mount - level, 0
        if scenario == "fault":
            if minute == 25:
                distance = 30
            if 40 <= minute <= 60:
                distance, flags = 0, 1
        yield {
            "device_id": device,
            "ts": (start + timedelta(minutes=minute)).isoformat(),
            "water_distance_cm": round(distance, 1),
            "temp_c": 14.0,
            "battery_v": 3.8,
            "rain_digital": raining,
            "rain_analog": 750 if raining else 30,
            "status_flags": flags,
        }
