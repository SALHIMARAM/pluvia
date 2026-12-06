"""Risk engine: turns one validated reading into a risk level.

evaluate() is pure (easy to test). process() does the input and output around it:
read the message, load history and thresholds, save the new state, return the event to publish.
"""
import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import db
import features
import quality
import rules
from params import DEFAULT, Params

log = logging.getLogger("risk")


@dataclass(frozen=True)
class Evaluation:
    level: str
    confidence: float                       # trust in the risk estimate (0 to 1)
    reason: str
    rate_of_rise: Optional[float]           # cm per minute
    time_to_critical_min: Optional[float]
    reading_confidence: float               # data quality of the newest reading alone
    reading_accepted: bool


def evaluate(readings, mounting_height_cm, th: rules.Thresholds, prev_level, p: Params = DEFAULT) -> Evaluation:
    """Risk level after the newest reading of `readings` (chronological, each with a "level" key)."""
    qualities = quality.assess_series(readings, mounting_height_cm, p)
    newest = qualities[-1]

    if not newest.valid:
        # A faulty reading must never raise the level: keep the previous one, with a very low confidence
        reason = f"reading rejected ({'; '.join(newest.issues)}): keeping {prev_level}"
        return Evaluation(prev_level, newest.confidence, reason, None, None, newest.confidence, False)

    accepted = [r for r, q in zip(readings, qualities) if q.valid]
    points = [(r["time"], r["level"]) for r in accepted]
    rate = features.rate_of_rise(points, p)
    n_points = len(features.recent_points(points, p.rate_window_min))
    eta = features.time_to_critical(points[-1][1], rate, th.critical_cm)
    rain = features.rained_recently(accepted, p)

    decision = rules.decide(prev_level, [lv for _, lv in points], rate, eta, rain, th, n_points, p)

    history = 1.0 if n_points >= 3 else 0.8 if n_points == 2 else 0.6  # few points: the trend is uncertain
    reason = decision.reason
    if newest.issues:
        reason += f"; note: {'; '.join(newest.issues)}"
    return Evaluation(
        level=decision.level,
        confidence=round(newest.confidence * history, 2),
        reason=reason,
        rate_of_rise=None if rate is None else round(rate, 2),
        time_to_critical_min=eta,
        reading_confidence=newest.confidence,
        reading_accepted=True,
    )


# ---------------------------------------------------------------- input and output

def _num(data, key, required=False):
    v = data.get(key)
    if v is None:
        if required:
            raise ValueError(f"missing field: {key}")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{key} must be a finite number")
    return float(v)


def parse_validated(raw: bytes) -> dict:
    """Decode a message of readings/validated. Raise ValueError if it is unusable."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("invalid JSON")
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")

    site_id = data.get("site_id")
    if isinstance(site_id, bool) or not isinstance(site_id, int):
        raise ValueError("missing or invalid site_id")
    device_id = data.get("device_id")
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("missing or invalid device_id")
    ts = data.get("time")
    if not isinstance(ts, str):
        raise ValueError("missing or invalid time")
    try:
        when = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("time is not a valid ISO 8601 date")
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)

    rain_digital = data.get("rain_digital")
    if rain_digital is not None and not isinstance(rain_digital, bool):
        raise ValueError("rain_digital must be true or false")
    rain_analog = _num(data, "rain_analog")

    return {
        "site_id": site_id,
        "device_id": device_id.strip(),
        "time": when,
        "water_distance_cm": _num(data, "water_distance_cm", required=True),
        "water_level_cm": _num(data, "water_level_cm"),
        "temp_c": _num(data, "temp_c"),
        "battery_v": _num(data, "battery_v"),
        "rain_digital": rain_digital,
        "rain_analog": None if rain_analog is None else int(rain_analog),
        "status_flags": int(_num(data, "status_flags") or 0),
    }


def _with_level(reading, mounting_height_cm):
    r = dict(reading)
    if r.get("water_level_cm") is not None:
        r["level"] = float(r["water_level_cm"])
    elif r.get("water_distance_cm") is not None:
        r["level"] = mounting_height_cm - float(r["water_distance_cm"])
    else:
        r["level"] = None
    return r


def _merge(rows, msg):
    """History from the database plus the message itself (the message wins if both have it)."""
    by_key = {(r["device_id"], r["time"]): r for r in rows}
    by_key[(msg["device_id"], msg["time"])] = msg
    return sorted(by_key.values(), key=lambda r: r["time"])


def to_event(reading, ev: Evaluation) -> dict:
    """The event published on risk/events (fields fixed in CONTRACTS.md)."""
    return {
        "site_id": reading["site_id"],
        "time": reading["time"].isoformat(),
        "level": ev.level,
        "confidence": ev.confidence,
        "rate_of_rise": ev.rate_of_rise,
        "probability": None,  # filled later by the AI forecast (Part 3)
        "reason": ev.reason,
    }


def process(conn, raw: bytes, p: Params = DEFAULT):
    """Handle one message. Return the event to publish, or None if nothing should be published."""
    try:
        msg = parse_validated(raw)
    except ValueError as e:
        log.warning("Rejected message (%s): %r", e, raw[:200])
        return None

    site = db.get_site_config(conn, msg["site_id"])
    if site is None:
        log.warning("Unknown or inactive site, or no thresholds: %s", msg["site_id"])
        return None

    last = db.get_latest_risk(conn, msg["site_id"])
    if last is not None and last["time"] >= msg["time"]:
        log.info("Skipped site %s: already evaluated up to %s", msg["site_id"], last["time"].isoformat())
        return None  # late, out of order, or delivered twice: never move the state backwards

    mount = float(site["mounting_height_cm"])
    rows = db.get_recent_readings(conn, msg["site_id"],
                                  since=msg["time"] - timedelta(minutes=p.history_min), until=msg["time"])
    series = [_with_level(r, mount) for r in _merge(rows, msg)]

    th = rules.Thresholds(
        watch_cm=float(site["watch_cm"]),
        warning_cm=float(site["warning_cm"]),
        critical_cm=float(site["critical_cm"]),
        rise_rate_watch=2.0 if site["rise_rate_watch"] is None else float(site["rise_rate_watch"]),
        hysteresis_cm=3.0 if site["hysteresis_cm"] is None else float(site["hysteresis_cm"]),
    )
    prev_level = last["level"] if last is not None else "normal"

    ev = evaluate(series, mount, th, prev_level, p)
    db.save_evaluation(conn, msg, ev)
    log.info("Site %s: %s -> %s (confidence %.2f)", msg["site_id"], prev_level, ev.level, ev.confidence)
    return to_event(msg, ev)
