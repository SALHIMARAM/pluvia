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


def broadcast(message: str):
    for q in list(subscribers):
        try:
            q.put_nowait(message)
        except asyncio.QueueFull:
            pass  # slow client: skip the message


@asynccontextmanager
async def lifespan(app):
    loop = asyncio.get_running_loop()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pluvia-sse")

    def on_connect(c, userdata, flags, reason_code, properties):
        log.info("SSE server connected to MQTT")
        c.subscribe(config.TOPIC_RISK, qos=1)

    def on_message(c, userdata, msg):
        text = msg.payload.decode("utf-8", errors="replace").replace("\n", " ")
        loop.call_soon_threadsafe(broadcast, text)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(config.MQTT_HOST, config.MQTT_PORT)
    client.loop_start()
    yield
    client.loop_stop()
    client.disconnect()


app = FastAPI(title="Pluvia real-time", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])  # dev only


@app.get("/health")
async def health():
    return {"status": "ok", "clients": len(subscribers)}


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
                    yield f"data: {message}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # keeps the connection open
        finally:
            subscribers.discard(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )