"""Generate contract-compliant sensor payloads and optionally publish them over MQTT.

Examples:
    python -m sim.mqtt_simulator --dry-run --scenario normal --count 3
    python -m sim.mqtt_simulator --scenario flood --device-id node-01
    python -m sim.mqtt_simulator --scenario fault --duration 3600 --interval 0.2
"""
import argparse
import json
import math
import os
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Sequence

from sim.scenarios import FLOOD, STEP_MIN, build as build_flood

REPO_ROOT = Path(__file__).resolve().parents[1]
TOPIC_RAW = "uplink/raw"
DEFAULT_COUNT = 10
DEFAULT_TIMESTAMP_CADENCE = 300.0
FLOOD_DURATION_SECONDS = FLOOD[-1][0] * 60

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(REPO_ROOT / ".env")


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def positive_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return parsed


def non_negative_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than or equal to zero")
    return parsed


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="print JSON payloads without MQTT")
    ap.add_argument("--scenario", choices=("normal", "flood", "fault"), default="normal")
    ap.add_argument("--device-id", default="node-01", help="device_id in each raw payload")
    ap.add_argument("--seed", type=int, default=1, help="random seed for reproducible normal readings")
    limits = ap.add_mutually_exclusive_group()
    limits.add_argument("--count", type=positive_int, help="number of payloads to generate")
    limits.add_argument(
        "--duration",
        type=non_negative_float,
        help="simulated time span in seconds (sample count follows timestamp cadence)",
    )
    ap.add_argument(
        "--interval", "--cadence", dest="interval", type=non_negative_float, default=0.5,
        help="seconds between MQTT publishes (default: 0.5)",
    )
    ap.add_argument(
        "--timestamp-cadence", type=positive_float, default=DEFAULT_TIMESTAMP_CADENCE,
        help="seconds between normal-scenario timestamps (default: 300)",
    )
    ap.add_argument("--mount-height-cm", type=positive_float, default=300.0)
    ap.add_argument("--mqtt-host", default=os.getenv("MQTT_HOST", "localhost"))
    ap.add_argument("--mqtt-port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    ap.add_argument("--mqtt-username", default=os.getenv("MQTT_USERNAME"))
    ap.add_argument("--mqtt-password", default=os.getenv("MQTT_PASSWORD"))
    ap.add_argument("--mqtt-client-id", default=os.getenv("MQTT_CLIENT_ID"))
    return ap


def _normal_messages(
    device_id: str,
    count: int,
    seed: int,
    timestamp_cadence: float,
    mount_height_cm: float,
    end: datetime,
) -> list[dict]:
    rng = random.Random(seed)
    start = end - timedelta(seconds=(count - 1) * timestamp_cadence)
    water_level = 8.0
    messages = []
    for index in range(count):
        water_level = max(1.0, water_level + rng.uniform(-0.4, 0.6))
        raining = rng.random() < 0.08
        messages.append({
            "device_id": device_id,
            "ts": (start + timedelta(seconds=index * timestamp_cadence)).isoformat(),
            "water_distance_cm": round(mount_height_cm - water_level, 1),
            "temp_c": round(rng.uniform(17.0, 28.0), 1),
            "battery_v": round(3.95 - index * 0.0005 + rng.uniform(-0.01, 0.01), 2),
            "rain_digital": raining,
            "rain_analog": rng.randint(650, 900) if raining else rng.randint(0, 100),
            "status_flags": 0,
        })
    return messages


def build_messages(
    scenario: str,
    device_id: str,
    seed: int = 1,
    count: Optional[int] = None,
    duration: Optional[float] = None,
    timestamp_cadence: float = DEFAULT_TIMESTAMP_CADENCE,
    mount_height_cm: float = 300.0,
    now: Optional[datetime] = None,
) -> list[dict]:
    """Build raw uplink messages; duration represents simulated, not wall-clock, time."""
    if scenario not in ("normal", "flood", "fault"):
        raise ValueError("scenario must be 'normal', 'flood' or 'fault'")
    if count is not None and duration is not None:
        raise ValueError("count and duration are mutually exclusive")
    if count is not None and count <= 0:
        raise ValueError("count must be greater than zero")
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device ID must be a non-empty string")
    device_id = device_id.strip()
    if duration is not None and (not math.isfinite(duration) or duration < 0):
        raise ValueError("duration must be a finite number greater than or equal to zero")
    if not math.isfinite(timestamp_cadence) or timestamp_cadence <= 0:
        raise ValueError("timestamp cadence must be a finite number greater than zero")
    if not math.isfinite(mount_height_cm) or mount_height_cm <= 0:
        raise ValueError("mount height must be a finite number greater than zero")

    end = now or datetime.now(timezone.utc)
    if end.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    end = end.astimezone(timezone.utc).replace(microsecond=0)

    if scenario == "normal":
        if duration is not None:
            count = math.floor(duration / timestamp_cadence) + 1
        count = count or DEFAULT_COUNT
        return _normal_messages(
            device_id, count, seed, timestamp_cadence, mount_height_cm, end,
        )

    start = end - timedelta(seconds=FLOOD_DURATION_SECONDS)
    messages = list(build_flood(scenario, device_id, mount_height_cm, start))
    if duration is not None:
        messages = messages[: math.floor(duration / (STEP_MIN * 60)) + 1]
    if count is not None:
        messages = messages[:count]
    return messages


def publish_messages(
    messages: Sequence[dict],
    host: str,
    port: int,
    username: Optional[str] = None,
    password: Optional[str] = None,
    client_id: Optional[str] = None,
    interval: float = 0.5,
) -> None:
    import paho.mqtt as paho_mqtt
    import paho.mqtt.client as mqtt

    if not 1 <= port <= 65535:
        raise ValueError("MQTT port must be between 1 and 65535")
    if not math.isfinite(interval) or interval < 0:
        raise ValueError("publish interval must be a finite number greater than or equal to zero")
    client_id = client_id or f"pluvia-simulator-{uuid.uuid4().hex[:12]}"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    if username is not None:
        client.username_pw_set(username, password)

    loop_started = False
    connected = False
    try:
        client.connect(host, port, keepalive=30)
        connected = True
        client.loop_start()
        loop_started = True
        for index, message in enumerate(messages):
            info = client.publish(TOPIC_RAW, json.dumps(message), qos=1)
            info.wait_for_publish(timeout=10)
            if not info.is_published() or info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"MQTT publish failed for {message['device_id']}")
            print(f"published {message['device_id']} at {message['ts']} to {TOPIC_RAW}")
            if index + 1 < len(messages):
                time.sleep(interval)
    except (OSError, paho_mqtt.MQTTException) as exc:
        raise RuntimeError(f"MQTT connection or publish failed: {exc}") from exc
    finally:
        if connected:
            client.disconnect()
        if loop_started:
            client.loop_stop()


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = parser()
    args = ap.parse_args(argv)
    if not 1 <= args.mqtt_port <= 65535:
        ap.error("--mqtt-port must be between 1 and 65535")
    if args.scenario != "normal" and args.count is not None and args.count > FLOOD_DURATION_SECONDS // (STEP_MIN * 60) + 1:
        ap.error("--count cannot exceed the 25 samples in the flood/fault scenario")

    messages = build_messages(
        args.scenario,
        args.device_id,
        seed=args.seed,
        count=args.count,
        duration=args.duration,
        timestamp_cadence=args.timestamp_cadence,
        mount_height_cm=args.mount_height_cm,
    )
    if args.dry_run:
        for message in messages:
            print(json.dumps(message))
        return 0

    try:
        publish_messages(
            messages,
            host=args.mqtt_host,
            port=args.mqtt_port,
            username=args.mqtt_username,
            password=args.mqtt_password,
            client_id=args.mqtt_client_id,
            interval=args.interval,
        )
    except (OSError, RuntimeError) as exc:
        print(f"MQTT simulator failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
