import json
import os
import queue
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from sim.mqtt_simulator import TOPIC_RAW, build_messages, main, publish_messages

CONTRACT_FIELDS = {
    "device_id",
    "ts",
    "water_distance_cm",
    "temp_c",
    "battery_v",
    "rain_digital",
    "rain_analog",
    "status_flags",
}


@pytest.mark.parametrize("scenario", ("normal", "flood", "fault"))
def test_scenarios_emit_contract_payloads(scenario):
    start = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
    messages = build_messages(
        scenario,
        "sim-test-unit",
        seed=17,
        count=3 if scenario == "normal" else None,
        now=start,
    )

    assert messages
    for message in messages:
        assert set(message) == CONTRACT_FIELDS
        assert message["device_id"] == "sim-test-unit"
        timestamp = datetime.fromisoformat(message["ts"])
        assert timestamp.tzinfo is not None
        assert timestamp.utcoffset() == timedelta(0)
        assert isinstance(message["water_distance_cm"], (int, float))
        assert isinstance(message["temp_c"], (int, float))
        assert isinstance(message["battery_v"], (int, float))
        assert isinstance(message["rain_digital"], bool)
        assert isinstance(message["rain_analog"], int)
        assert isinstance(message["status_flags"], int)


def test_normal_count_seed_and_timestamp_cadence_are_reproducible():
    now = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
    first = build_messages("normal", "sim-test-unit", seed=4, count=3, now=now)
    second = build_messages("normal", "sim-test-unit", seed=4, count=3, now=now)

    assert first == second
    assert len(first) == 3
    assert [
        datetime.fromisoformat(later["ts"]) - datetime.fromisoformat(earlier["ts"])
        for earlier, later in zip(first, first[1:])
    ] == [timedelta(seconds=300)] * 2


def test_duration_uses_timestamp_cadence_to_choose_sample_count():
    messages = build_messages(
        "normal",
        "sim-test-unit",
        duration=600,
        timestamp_cadence=300,
        now=datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc),
    )

    assert len(messages) == 3


def test_fault_scenario_contains_spike_and_sensor_fault_flags():
    now = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
    messages = build_messages(
        "fault",
        "sim-test-unit",
        now=now,
    )

    spike_time = (now - timedelta(minutes=120) + timedelta(minutes=25)).isoformat()
    spike = next(message for message in messages if message["ts"] == spike_time)
    assert spike["water_distance_cm"] == 30
    faulty = [message for message in messages if message["status_flags"] != 0]
    assert len(faulty) == 5
    assert all(message["water_distance_cm"] == 0 for message in faulty)


def test_dry_run_prints_json_without_creating_mqtt_connection(monkeypatch, capsys):
    def fail_if_published(*args, **kwargs):
        raise AssertionError("dry-run attempted to publish")

    monkeypatch.setattr("sim.mqtt_simulator.publish_messages", fail_if_published)
    result = main([
        "--dry-run",
        "--scenario", "normal",
        "--device-id", "sim-test-unit",
        "--count", "2",
    ])

    assert result == 0
    output = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(output) == 2
    assert all(message["device_id"] == "sim-test-unit" for message in output)


def test_mqtt_connection_refusal_raises_clean_error(monkeypatch):
    mqtt = pytest.importorskip("paho.mqtt.client")

    class RefusingClient:
        def __init__(self, *args, **kwargs):
            pass

        def connect(self, *args, **kwargs):
            raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr(mqtt, "Client", RefusingClient)

    with pytest.raises(RuntimeError, match="MQTT connection or publish failed: connection refused") as exc:
        publish_messages([], host="localhost", port=1883)

    assert isinstance(exc.value.__cause__, ConnectionRefusedError)


def test_mqtt_broker_round_trip_uses_raw_topic_and_cleans_up_subscriber():
    mqtt = pytest.importorskip("paho.mqtt.client")
    host = os.getenv("MQTT_TEST_HOST", os.getenv("MQTT_HOST", "localhost"))
    port = int(os.getenv("MQTT_TEST_PORT", os.getenv("MQTT_PORT", "1883")))
    device_id = f"sim-test-{uuid.uuid4().hex}"
    connected = threading.Event()
    subscribed = threading.Event()
    received = queue.Queue()
    subscriber = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"pluvia-sim-test-sub-{uuid.uuid4().hex[:12]}",
    )
    username = os.getenv("MQTT_USERNAME")
    if username:
        subscriber.username_pw_set(username, os.getenv("MQTT_PASSWORD"))

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            return
        connected.set()

    def on_subscribe(client, userdata, mid, reason_code_list, properties):
        subscribed.set()

    def on_message(client, userdata, message):
        try:
            payload = json.loads(message.payload)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        if payload.get("device_id") == device_id:
            received.put((message.topic, payload))

    subscriber.on_connect = on_connect
    subscriber.on_subscribe = on_subscribe
    subscriber.on_message = on_message

    loop_started = False
    connected_to_broker = False
    try:
        try:
            subscriber.connect(host, port, keepalive=30)
            connected_to_broker = True
            subscriber.loop_start()
            loop_started = True
        except (OSError, mqtt.MQTTException) as exc:
            pytest.skip(f"MQTT broker is not reachable at {host}:{port}: {exc}")

        if not connected.wait(timeout=3):
            pytest.skip(f"MQTT broker did not accept a connection at {host}:{port}")
        subscriber.subscribe(TOPIC_RAW, qos=1)
        if not subscribed.wait(timeout=3):
            pytest.skip(f"MQTT broker did not subscribe to {TOPIC_RAW}")

        message = build_messages(
            "normal",
            device_id,
            count=1,
            now=datetime.now(timezone.utc),
        )
        publish_messages(
            message,
            host=host,
            port=port,
            username=username,
            password=os.getenv("MQTT_PASSWORD"),
            client_id=f"pluvia-sim-test-pub-{uuid.uuid4().hex[:12]}",
            interval=0,
        )

        topic, payload = received.get(timeout=5)
        assert topic == TOPIC_RAW
        assert payload["device_id"] == device_id
        assert set(payload) == CONTRACT_FIELDS
    finally:
        if connected_to_broker:
            subscriber.disconnect()
        if loop_started:
            subscriber.loop_stop()
