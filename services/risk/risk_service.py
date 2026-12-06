"""Listens to readings/validated, computes the risk level, saves it and publishes it on risk/events."""
import json
import logging

import paho.mqtt.client as mqtt

import config
import db
from engine import process

log = logging.getLogger("risk")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = db.Database()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pluvia-risk")

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT connection refused: %s", reason_code)
            return
        log.info("Connected to MQTT, listening on %s", config.TOPIC_VALIDATED)
        client.subscribe(config.TOPIC_VALIDATED, qos=1)  # subscribe here so it also works after a reconnect

    def on_message(client, userdata, msg):
        nonlocal conn
        try:
            event = process(conn, msg.payload, config.PARAMS)
        except db.CONNECTION_ERRORS:
            log.error("Database connection lost, reconnecting")
            try:
                conn = db.Database()
                event = process(conn, msg.payload, config.PARAMS)
            except Exception:
                log.exception("Could not recover, message dropped")
                return
        except Exception:
            log.exception("Unexpected error, message dropped")
            return
        if event:
            client.publish(config.TOPIC_RISK, json.dumps(event), qos=1)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(config.MQTT_HOST, config.MQTT_PORT)
    client.loop_forever()


if __name__ == "__main__":
    main()
