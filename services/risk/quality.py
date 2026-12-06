"""Data quality: can a reading be used, and how much do we trust it? Pure functions.

A reading is REJECTED (not used for the risk level) when:
  - status_flags is not 0 (the node reports a sensor fault),
  - the distance is missing, inside the sensor dead zone, or beyond the mounting height,
  - the level jumped faster than physically possible (a glitch). A real step change is accepted
    as soon as a second reading confirms it.
Otherwise it is accepted, with a confidence between 0 and 1 (lower for low battery, odd temperature).
"""
import math
from dataclasses import dataclass

from params import DEFAULT, Params

REJECTED_CONFIDENCE = 0.1


@dataclass(frozen=True)
class Quality:
    valid: bool
    confidence: float
    issues: tuple = ()


def minutes_between(a, b) -> float:
    return (b - a).total_seconds() / 60.0


def _hard_issues(r, mounting_height_cm, p: Params) -> list:
    issues = []
    if r.get("status_flags"):
        issues.append(f"sensor fault (flags={r['status_flags']})")
    d = r.get("water_distance_cm")
    if d is None or not math.isfinite(d):
        issues.append("no distance measure")
    elif d < p.min_distance_cm:
        issues.append(f"distance {d:g} cm is inside the sensor dead zone")
    elif d > mounting_height_cm + p.overshoot_cm:
        issues.append(f"distance {d:g} cm is beyond the mounting height")
    return issues


def _is_jump(r, ref, p: Params) -> bool:
    dt = minutes_between(ref["time"], r["time"])
    if dt <= 0:
        return False
    return abs(r["level"] - ref["level"]) / dt > p.max_rate_cm_min


def assess_series(readings, mounting_height_cm, p: Params = DEFAULT) -> list:
    """Quality of each reading of a chronological series (one Quality per reading).

    A reading needs a "level" key (water level in cm) and a "time" (datetime).
    """
    out = []
    last_accepted = None   # last reading that passed every check
    previous = None        # last reading that passed the basic checks (even if it looked like a jump)
    for r in readings:
        issues = _hard_issues(r, mounting_height_cm, p)
        if issues:
            out.append(Quality(False, REJECTED_CONFIDENCE, tuple(issues)))
            continue

        refs = [x for x in (last_accepted, previous) if x is not None]
        if refs and all(_is_jump(r, ref, p) for ref in refs):
            ref = refs[0]
            dt = minutes_between(ref["time"], r["time"])
            out.append(Quality(False, REJECTED_CONFIDENCE,
                               (f"level jumped {abs(r['level'] - ref['level']):.0f} cm in {dt:.1f} min",)))
            previous = r
            continue

        confidence, notes = 1.0, []
        battery = r.get("battery_v")
        if battery is not None and battery < p.low_battery_v:
            confidence *= 0.85
            notes.append(f"low battery ({battery:g} V)")
        temp = r.get("temp_c")
        if temp is not None and not (p.temp_min_c <= temp <= p.temp_max_c):
            confidence *= 0.8
            notes.append(f"temperature {temp:g} C out of range")
        out.append(Quality(True, round(confidence, 2), tuple(notes)))
        previous = last_accepted = r
    return out
