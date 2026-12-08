"""Replays one flash flood on a site with simulated timestamps (5 minutes apart), to try the risk engine.

The reusable CLI sensor simulator lives at sim/mqtt_simulator.py. This script remains as a focused
compatibility entry point for the original risk replay workflow.

Start ingestion.py and risk_service.py first, then, from services/risk:
    python replay_flood.py --scenario flood     # rain, rise to critical, recession
    python replay_flood.py --scenario fault     # same flood + one spike + a sensor fault in the middle
    python replay_flood.py --dry-run            # only print what would be sent
Defaults match seed site 1 (node-01, mounting height 300 cm). The last message is stamped "now", the
first one two hours earlier.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sim.scenarios import FLOOD, STEP_MIN, build, level_at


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
