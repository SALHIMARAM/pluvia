"""Sends a fake rising flood for node-01, one message per second."""
import json
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

import config

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pluvia-test-sender")
client.connect(config.MQTT_HOST, config.MQTT_PORT)
client.loop_start()

for step in range(12):
    msg = {
        "device_id": "node-01",
        "ts": datetime.now(timezone.utc).isoformat(),
        "water_distance_cm": 250 - step * 12,   # water rises, so the distance shrinks
        "temp_c": 23.0,
        "battery_v": 3.9,
        "rain_digital": step > 3,
        "rain_analog": 100 + step * 40,
        "status_flags": 0,
    }
    client.publish(config.TOPIC_RAW, json.dumps(msg), qos=1).wait_for_publish()
    print("sent distance", msg["water_distance_cm"])
    time.sleep(1)

client.loop_stop()
client.disconnect()