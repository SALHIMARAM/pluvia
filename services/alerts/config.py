"""Settings of the alert service, read from the .env file at the repo root."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

ALERT_LEVELS = ("watch", "warning", "critical")


@dataclass(frozen=True)
class Settings:
    # database (same variables as the other services)
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "pluvia"
    db_user: str = "pluvia"
    db_password: str = "change_me"
    # alert rules
    min_confidence: float = 0.6          # below this a risk state needs checking on site before any public SMS
    countdown_seconds: int = 300         # time an authority has to acknowledge before an auto-send
    auto_send_levels: frozenset = frozenset({"critical"})   # levels sent even if nobody acknowledges
    expire_minutes: int = 60             # an unanswered alert that is not auto-sent is dismissed after this
    cooldown_minutes: int = 60           # no new alert of the same or lower level for the same site in this time
    state_max_age_minutes: int = 30      # risk states older than this are ignored
    # sms delivery
    sms_provider: str = "mock"           # "mock" (safe default, sends nothing) or "twilio"
    max_attempts: int = 3
    retry_base_seconds: int = 30         # waits 30 s, then 60 s, then 120 s...
    lease_seconds: int = 120             # a row being sent is locked for this long
    default_country_code: str = "+216"   # 8-digit numbers are treated as Tunisian local numbers
    poll_seconds: int = 5
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from: str = ""                # a phone number, an alphanumeric sender, or a Messaging Service id (MG...)
    twilio_api_base: str = "https://api.twilio.com"


def _levels(text):
    levels = frozenset(x.strip().lower() for x in text.split(",") if x.strip())
    unknown = levels - set(ALERT_LEVELS)
    if unknown:
        raise ValueError(f"AUTO_SEND_LEVELS contains unknown levels: {sorted(unknown)}")
    return levels


def load_settings(env=None) -> Settings:
    e = os.environ if env is None else env
    s = Settings(
        db_host=e.get("DB_HOST", "localhost"),
        db_port=int(e.get("DB_PORT", "5432")),
        db_name=e.get("POSTGRES_DB", "pluvia"),
        db_user=e.get("POSTGRES_USER", "pluvia"),
        db_password=e.get("POSTGRES_PASSWORD", "change_me"),
        min_confidence=float(e.get("ALERT_MIN_CONFIDENCE", "0.6")),
        countdown_seconds=int(e.get("ALERT_COUNTDOWN_SECONDS", "300")),
        auto_send_levels=_levels(e.get("ALERT_AUTO_SEND_LEVELS", "critical")),
        expire_minutes=int(e.get("ALERT_EXPIRE_MINUTES", "60")),
        cooldown_minutes=int(e.get("ALERT_COOLDOWN_MINUTES", "60")),
        state_max_age_minutes=int(e.get("ALERT_STATE_MAX_AGE_MINUTES", "30")),
        sms_provider=e.get("SMS_PROVIDER", "mock").strip().lower(),
        max_attempts=int(e.get("SMS_MAX_ATTEMPTS", "3")),
        retry_base_seconds=int(e.get("SMS_RETRY_BASE_SECONDS", "30")),
        default_country_code=e.get("SMS_DEFAULT_COUNTRY_CODE", "+216").strip(),
        poll_seconds=int(e.get("ALERT_POLL_SECONDS", "5")),
        twilio_account_sid=e.get("TWILIO_ACCOUNT_SID", "").strip(),
        twilio_auth_token=e.get("TWILIO_AUTH_TOKEN", "").strip(),
        twilio_from=e.get("TWILIO_FROM", "").strip(),
        twilio_api_base=e.get("TWILIO_API_BASE", "https://api.twilio.com").strip().rstrip("/"),
    )
    if not 0.0 <= s.min_confidence <= 1.0:
        raise ValueError("ALERT_MIN_CONFIDENCE must be between 0 and 1")
    if s.sms_provider not in ("mock", "twilio"):
        raise ValueError("SMS_PROVIDER must be 'mock' or 'twilio'")
    if s.sms_provider == "twilio" and not (s.twilio_account_sid and s.twilio_auth_token and s.twilio_from):
        raise ValueError("SMS_PROVIDER=twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM in .env")
    return s