"""Real-time push: forwards every message of the risk/events topic to the dashboards (SSE)."""
import asyncio
import logging
from contextlib import asynccontextmanager

import paho.mqtt.client as mqtt
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

import config

log = logging.getLogger("sse")
subscribers = set()  # one queue per connected browser
mqtt_connected = False
mqtt_subscribed = False


def broadcast(message: str):
    for q in list(subscribers):
        try:
            q.put_nowait(message)
        except asyncio.QueueFull:
            subscribers.discard(q)
            while True:
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    break
            q.put_nowait(None)
            log.warning("Disconnected slow SSE client after its queue filled")


@asynccontextmanager
async def lifespan(app):
    loop = asyncio.get_running_loop()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pluvia-sse")

    def on_connect(c, userdata, flags, reason_code, properties):
        global mqtt_connected, mqtt_subscribed
        if reason_code.is_failure:
            mqtt_connected = False
            mqtt_subscribed = False
            log.error("SSE server MQTT connection refused: %s", reason_code)
            return
        mqtt_connected = True
        mqtt_subscribed = False
        log.info("SSE server connected to MQTT")
        result, _ = c.subscribe(config.TOPIC_RISK, qos=1)
        if result != mqtt.MQTT_ERR_SUCCESS:
            log.error("Failed to subscribe to %s: MQTT error %s", config.TOPIC_RISK, result)

    def on_subscribe(c, userdata, mid, reason_codes, properties):
        global mqtt_subscribed
        if any(reason_code.is_failure for reason_code in reason_codes):
            mqtt_subscribed = False
            log.error("Broker rejected SSE subscription: %s", reason_codes)
        else:
            mqtt_subscribed = True
            log.info("SSE server subscribed to %s", config.TOPIC_RISK)

    def on_disconnect(c, userdata, disconnect_flags, reason_code, properties):
        global mqtt_connected, mqtt_subscribed
        mqtt_connected = False
        mqtt_subscribed = False
        if reason_code.is_failure:
            log.warning("SSE server disconnected from MQTT: %s", reason_code)

    def on_message(c, userdata, msg):
        text = msg.payload.decode("utf-8", errors="replace")
        loop.call_soon_threadsafe(broadcast, text)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect_async(config.MQTT_HOST, config.MQTT_PORT)
    client.loop_start()
    try:
        yield
    finally:
        client.disconnect()
        client.loop_stop()


app = FastAPI(title="Pluvia real-time", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])  # dev only


@app.get("/health")
async def health():
    return {
        "status": "ok" if mqtt_connected and mqtt_subscribed else "degraded",
        "clients": len(subscribers),
        "mqtt_connected": mqtt_connected,
        "mqtt_subscribed": mqtt_subscribed,
    }


@app.get("/events")
async def events():
    queue = asyncio.Queue(maxsize=100)
    subscribers.add(queue)

    async def stream():
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                    if message is None:
                        return
                    lines = message.splitlines() or [""]
                    yield "".join(f"data: {line}\n" for line in lines) + "\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # keeps the connection open
        finally:
            subscribers.discard(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )