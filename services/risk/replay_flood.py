"""Replays one flash flood on a site with simulated timestamps (5 minutes apart), to try the risk engine.

This is NOT the full node simulator (a separate task): it only sends one scenario to uplink/raw.
send_test.py cannot be used for the risk engine because it sends one message per second with real time
stamps, which looks like an impossible 700 cm/min rise (the engine rightly rejects it).

Start ingestion.py and risk_service.py first, then, from services/risk:
    python replay_flood.py --scenario flood     # rain, rise to critical, recession
    python replay_flood.py --scenario fault     # same flood + one spike + a sensor fault in the middle
    python replay_flood.py --dry-run            # only print what would be sent
Defaults match seed site 1 (node-01, mounting height 300 cm). The last message is stamped "now", the
first one two hours earlier.
"""
import argparse
import json
import time
from datetime import datetime, timedelta, timezone

# (minute, water level in cm): the water is flat, rises to 170 cm and goes back down
FLOOD = [(0, 5), (15, 5), (20, 20), (25, 38), (30, 62), (35, 92), (40, 122), (45, 155), (50, 170),
         (55, 162), (60, 142), (65, 118), (70, 95), (75, 72), (80, 50), (85, 35), (90, 22), (95, 12),
         (100, 8), (120, 5)]
STEP_MIN = 5


def level_at(minute):
    for (m0, l0), (m1, l1) in zip(FLOOD, FLOOD[1:]):
        if m0 <= minute <= m1:
            return l0 + (l1 - l0) * (minute - m0) / (m1 - m0)


def build(scenario, device, mount, start):
    for minute in range(0, FLOOD[-1][0] + 1, STEP_MIN):
        level = level_at(minute)
        raining = 10 <= minute <= 60
        distance, flags = mount - level, 0
        if scenario == "fault":
            if minute == 25:
                distance = 30                       # one wild reading (looks like 270 cm of water)
            if 40 <= minute <= 60:
                distance, flags = 0, 1              # node reports a sensor fault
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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", choices=["flood", "fault"], default="flood")
    ap.add_argument("--device", default="node-01")
    ap.add_argument("--mount", type=float, default=300.0, help="mounting height of the site in cm")
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between two messages")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    start = (datetime.now(timezone.utc) - timedelta(minutes=FLOOD[-1][0])).replace(microsecond=0)
    messages = list(build(args.scenario, args.device, args.mount, start))

    if args.dry_run:
        for m in messages:
            print(json.dumps(m))
        return

    import paho.mqtt.client as mqtt
    import config

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pluvia-replay-flood")
    client.connect(config.MQTT_HOST, config.MQTT_PORT)
    client.loop_start()
    for m in messages:
        client.publish("uplink/raw", json.dumps(m), qos=1).wait_for_publish()
        print(f"{m['ts']}  distance={m['water_distance_cm']:>6}  rain={m['rain_digital']!s:<5}  flags={m['status_flags']}")
        time.sleep(args.delay)
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
