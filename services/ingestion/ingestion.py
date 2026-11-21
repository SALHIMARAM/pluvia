"""Listens to uplink/raw, checks and saves each reading, publishes it on readings/validated."""
import json
import logging

import paho.mqtt.client as mqtt

import config
import db
from processing import compute_level, parse_payload

log = logging.getLogger("ingestion")


def process(conn, raw: bytes):
    """Handle one message. Return the validated message (dict), or None if rejected or duplicate."""
    try:
        data = parse_payload(raw)
    except ValueError as e:
        log.warning("Rejected message (%s): %r", e, raw[:200])
        return None

    device = db.get_device_site(conn, data["device_id"])
    if device is None:
        log.warning("Unknown device: %s", data["device_id"])
        return None

    reading = dict(data)
    reading["site_id"] = device["site_id"]
    reading["water_level_cm"] = compute_level(device["mounting_height_cm"], data["water_distance_cm"])

    inserted = db.insert_reading(conn, reading)
    db.touch_device(conn, data["device_id"])
    if not inserted:
        log.info("Duplicate ignored: %s at %s", data["device_id"], data["time"].isoformat())
        return None

    log.info("Saved %s: distance=%s level=%s", data["device_id"],
             data["water_distance_cm"], reading["water_level_cm"])
    out = dict(reading)
    out["time"] = reading["time"].isoformat()
    return out


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = db.Database()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pluvia-ingestion")

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT connection refused: %s", reason_code)
            return
        log.info("Connected to MQTT, listening on %s", config.TOPIC_RAW)
        client.subscribe(config.TOPIC_RAW, qos=1)  # subscribe here so it also works after a reconnect

    def on_message(client, userdata, msg):
        nonlocal conn
        try:
            result = process(conn, msg.payload)
        except db.CONNECTION_ERRORS:
            log.error("Database connection lost, reconnecting")
            try:
                conn = db.Database()
                result = process(conn, msg.payload)
            except Exception:
                log.exception("Could not recover, message dropped")
                return
        except Exception:
            log.exception("Unexpected error, message dropped")
            return
        if result:
            client.publish(config.TOPIC_VALIDATED, json.dumps(result), qos=1)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(config.MQTT_HOST, config.MQTT_PORT)
    client.loop_forever()


if __name__ == "__main__":
    main()