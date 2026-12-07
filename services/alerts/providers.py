"""SMS providers. Every provider has one method: send(to, body) -> SendResult.

To add another provider (another company), write one small class like TwilioProvider
and add it to make_provider(). Nothing else in the project changes.
"""
import base64
import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from phone import mask_phone

log = logging.getLogger("sms")


@dataclass
class SendResult:
    ok: bool
    message_id: str | None = None
    error: str | None = None
    permanent: bool = False   # True: retrying is useless (bad number, bad credentials...)


class MockProvider:
    """Sends nothing. Remembers the messages, so you can see what WOULD have been sent."""
    name = "mock"

    def __init__(self):
        self.sent = []                  # (to, body)
        self.fail_next = []             # list of SendResult to return before succeeding (for tests)
        self.permanent_numbers = set()  # numbers that always fail for good

    def send(self, to, body):
        if to in self.permanent_numbers:
            return SendResult(False, error="mock: invalid number", permanent=True)
        if self.fail_next:
            return self.fail_next.pop(0)
        self.sent.append((to, body))
        log.info("[mock] SMS to %s: %s", mask_phone(to), body)
        return SendResult(True, message_id=f"mock-{len(self.sent)}")


class TwilioProvider:
    """Twilio's Messages API, called with the standard library only (no extra package)."""
    name = "twilio"

    def __init__(self, account_sid, auth_token, sender, base_url="https://api.twilio.com", timeout=10):
        self.sid, self.sender, self.timeout = account_sid, sender, timeout
        self.url = f"{base_url.rstrip('/')}/2010-04-01/Accounts/{account_sid}/Messages.json"
        token = base64.b64encode(f"{account_sid}:{auth_token}".encode()).decode()
        self.auth = f"Basic {token}"

    def send(self, to, body):
        fields = {"To": to, "Body": body}
        # a Messaging Service id looks like MGxxxxxxxx; anything else is a number or a sender name
        fields["MessagingServiceSid" if self.sender.startswith("MG") else "From"] = self.sender
        request = urllib.request.Request(
            self.url, data=urllib.parse.urlencode(fields).encode(), method="POST",
            headers={"Authorization": self.auth, "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
            try:
                message_id = json.loads(raw or b"{}").get("sid")
            except ValueError:
                message_id = None     # accepted (2xx) but unreadable: do NOT retry, it could send twice
            return SendResult(True, message_id=message_id)
        except urllib.error.HTTPError as e:
            detail = _error_text(e)
            # 5xx and 429 are the provider's problem and usually pass: retry. Other 4xx will not: stop.
            return SendResult(False, error=f"HTTP {e.code}: {detail}",
                              permanent=not (e.code >= 500 or e.code == 429))
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
            return SendResult(False, error=f"network error: {e}")          # temporary: retry


def _error_text(error):
    try:
        data = json.loads(error.read() or b"{}")
        return f"{data.get('code', '')} {data.get('message', '')}".strip() or error.reason
    except Exception:
        return str(error.reason)


def make_provider(settings):
    if settings.sms_provider == "twilio":
        return TwilioProvider(settings.twilio_account_sid, settings.twilio_auth_token,
                              settings.twilio_from, settings.twilio_api_base)
    return MockProvider()