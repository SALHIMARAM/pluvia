"""Pure functions: decode and check a sensor message. No MQTT, no database."""
import json
from datetime import datetime, timezone


def _num(data, key, required=False):
    v = data.get(key)
    if v is None:
        if required:
            raise ValueError(f"missing field: {key}")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{key} must be a number")
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError(f"{key} is not a finite number")
    return float(v)


def _int(data, key, default=None):
    v = _num(data, key)
    if v is None:
        return default
    if not v.is_integer():
        raise ValueError(f"{key} must be an integer")
    return int(v)


def _parse_ts(value):
    if value is None:
        return datetime.now(timezone.utc)  # no timestamp sent: use reception time
    if not isinstance(value, str):
        raise ValueError("ts must be a string")
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("ts is not a valid ISO 8601 date")
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def parse_payload(raw: bytes) -> dict:
    """Decode the MQTT payload. Raise ValueError if the message is unusable."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("invalid JSON")
    if not isinstance(data, dict):
        raise ValueError("payload must be a JSON object")

    device_id = data.get("device_id")
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("missing or invalid device_id")

    rain_digital = data.get("rain_digital")
    if rain_digital is not None and not isinstance(rain_digital, bool):
        raise ValueError("rain_digital must be true or false")

    return {
        "device_id": device_id.strip(),
        "time": _parse_ts(data.get("ts")),
        "water_distance_cm": _num(data, "water_distance_cm", required=True),
        "temp_c": _num(data, "temp_c"),
        "battery_v": _num(data, "battery_v"),
        "rain_digital": rain_digital,
        "rain_analog": _int(data, "rain_analog"),
        "status_flags": _int(data, "status_flags", default=0),
    }


def compute_level(mounting_height_cm: float, distance_cm: float) -> float:
    """The sensor points down at the water: level = sensor height - measured distance."""
    return round(mounting_height_cm - distance_cm, 1)