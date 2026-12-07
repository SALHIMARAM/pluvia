"""The Twilio provider is tested against a tiny fake web server running on this computer:
no real SMS is sent and no account is needed."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import pytest

from providers import MockProvider, SendResult, TwilioProvider, make_provider
from config import load_settings


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        self.server.requests.append({"path": self.path, "headers": dict(self.headers), "fields": parse_qs(body)})
        status, payload = self.server.reply
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    srv.requests, srv.reply = [], (201, {"sid": "SM123", "status": "queued"})
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def provider(server, sender="+15005550006"):
    return TwilioProvider("ACtest", "secret", sender, base_url=f"http://127.0.0.1:{server.server_port}", timeout=3)


def test_success_sends_the_right_request(server):
    result = provider(server).send("+21620123456", "Hello flood")
    assert result.ok and result.message_id == "SM123"
    req = server.requests[0]
    assert req["path"] == "/2010-04-01/Accounts/ACtest/Messages.json"
    assert req["headers"]["Authorization"] == "Basic " + base64.b64encode(b"ACtest:secret").decode()
    assert req["fields"] == {"To": ["+21620123456"], "Body": ["Hello flood"], "From": ["+15005550006"]}


def test_a_messaging_service_id_is_sent_as_such(server):
    provider(server, sender="MG123abc").send("+21620123456", "x")
    fields = server.requests[0]["fields"]
    assert fields["MessagingServiceSid"] == ["MG123abc"] and "From" not in fields


def test_bad_number_is_a_permanent_failure(server):
    server.reply = (400, {"code": 21211, "message": "Invalid 'To' Phone Number", "status": 400})
    result = provider(server).send("+21620123456", "x")
    assert not result.ok and result.permanent
    assert "21211" in result.error


def test_bad_credentials_are_a_permanent_failure(server):
    server.reply = (401, {"code": 20003, "message": "Authenticate"})
    assert provider(server).send("+21620123456", "x").permanent


@pytest.mark.parametrize("status", [429, 500, 503])
def test_provider_trouble_is_retried(server, status):
    server.reply = (status, {"message": "try later"})
    result = provider(server).send("+21620123456", "x")
    assert not result.ok and not result.permanent


def test_unreachable_provider_is_retried():
    p = TwilioProvider("ACtest", "secret", "+1500", base_url="http://127.0.0.1:9", timeout=2)
    result = p.send("+21620123456", "x")
    assert not result.ok and not result.permanent and "network" in result.error


def test_unreadable_success_answer_is_not_retried(server):
    server.reply = (200, b"<html>not json</html>")
    result = provider(server).send("+21620123456", "x")
    assert result.ok and result.message_id is None      # retrying could send the SMS twice


# ---------- mock provider and factory ----------
def test_mock_remembers_messages():
    m = MockProvider()
    assert m.send("+216200", "hi").ok
    assert m.sent == [("+216200", "hi")]


def test_mock_can_fail_on_purpose():
    m = MockProvider()
    m.fail_next = [SendResult(False, error="boom")]
    m.permanent_numbers = {"+216999"}
    assert not m.send("+216200", "hi").ok
    assert m.send("+216200", "hi").ok
    assert m.send("+216999", "hi").permanent


def test_factory_picks_the_provider():
    assert make_provider(load_settings({})).name == "mock"
    s = load_settings({"SMS_PROVIDER": "twilio", "TWILIO_ACCOUNT_SID": "AC1",
                       "TWILIO_AUTH_TOKEN": "t", "TWILIO_FROM": "+1500"})
    assert make_provider(s).name == "twilio"
