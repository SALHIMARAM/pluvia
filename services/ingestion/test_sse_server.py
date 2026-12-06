import asyncio

import sse_server
from sse_server import broadcast, events, health, subscribers


def test_broadcast_preserves_messages_for_subscribers_with_capacity():
    queue = asyncio.Queue(maxsize=2)
    subscribers.add(queue)
    try:
        broadcast('{"level":"watch"}')
        broadcast('{"level":"warning"}')

        assert queue.get_nowait() == '{"level":"watch"}'
        assert queue.get_nowait() == '{"level":"warning"}'
    finally:
        subscribers.discard(queue)


def test_broadcast_disconnects_slow_subscriber_instead_of_silently_dropping():
    queue = asyncio.Queue(maxsize=1)
    subscribers.add(queue)
    try:
        queue.put_nowait('{"level":"watch"}')
        broadcast('{"level":"warning"}')

        assert queue not in subscribers
        assert queue.get_nowait() is None
    finally:
        subscribers.discard(queue)


def test_events_frames_multiline_payload_as_one_sse_event():
    async def read_stream():
        response = await events()
        stream = response.body_iterator
        assert await stream.__anext__() == "retry: 3000\n\n"

        pending = asyncio.create_task(stream.__anext__())
        await asyncio.sleep(0)
        broadcast('{\n  "level": "warning"\n}')

        assert await pending == 'data: {\ndata:   "level": "warning"\ndata: }\n\n'
        await stream.aclose()

    asyncio.run(read_stream())


def test_health_reports_mqtt_connectivity():
    original = sse_server.mqtt_connected
    original_subscription = sse_server.mqtt_subscribed
    try:
        sse_server.mqtt_connected = False
        sse_server.mqtt_subscribed = False
        assert asyncio.run(health()) == {
            "status": "degraded",
            "clients": len(subscribers),
            "mqtt_connected": False,
            "mqtt_subscribed": False,
        }

        sse_server.mqtt_connected = True
        assert asyncio.run(health())["status"] == "degraded"

        sse_server.mqtt_subscribed = True
        assert asyncio.run(health())["status"] == "ok"
    finally:
        sse_server.mqtt_connected = original
        sse_server.mqtt_subscribed = original_subscription
