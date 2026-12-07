from datetime import datetime, timezone

import pytest

from config import load_settings
from messages import MAX_SMS_CHARS, render_template, verification_note
from phone import mask_phone, normalize_phone


# ---------- phone numbers ----------
@pytest.mark.parametrize("raw, expected", [
    ("+21620123456", "+21620123456"),
    ("+216 20 123 456", "+21620123456"),
    ("(+216) 20-123-456", "+21620123456"),
    ("0021620123456", "+21620123456"),
    ("20123456", "+21620123456"),          # 8 digits: Tunisian local number
    (" 20 123 456 ", "+21620123456"),
    (20123456, "+21620123456"),
])
def test_phone_is_normalized(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "123", "abcdefgh", "12ab", "2012345", "201234567",
                                 "+0123456789", "+1234", "+" + "1" * 20])
def test_bad_phone_is_refused(raw):
    assert normalize_phone(raw) is None


def test_other_default_country_code():
    assert normalize_phone("20123456", "+33") == "+3320123456"


def test_mask_phone_hides_the_middle():
    assert mask_phone("+21620123456") == "+216****456"
    assert mask_phone("") == "****"
    assert mask_phone(None) == "****"


# ---------- message text ----------
WHEN = datetime(2026, 11, 29, 10, 30, tzinfo=timezone.utc)


def test_template_fills_known_placeholders():
    text = render_template("{level} at {site} ({time})", "Bardo", "critical", WHEN)
    assert text == "CRITICAL at Bardo (11:30)"          # Tunisia is UTC+1


def test_template_leaves_unknown_and_stray_braces_alone():
    assert render_template("Hi {name} {site} { } {", "Lac", "watch", WHEN) == "Hi {name} Lac { } {"


def test_template_is_cut_to_the_sms_limit():
    assert len(render_template("x" * 1000, "Lac", "watch", WHEN)) == MAX_SMS_CHARS


def test_verification_note_shows_the_confidence():
    assert "0.35" in verification_note(0.35)
    assert "unknown" in verification_note(None)


# ---------- settings ----------
def test_defaults_are_safe():
    s = load_settings({})
    assert s.sms_provider == "mock"
    assert s.auto_send_levels == frozenset({"critical"})
    assert s.min_confidence == 0.6


def test_settings_are_read_from_the_environment():
    s = load_settings({"ALERT_COUNTDOWN_SECONDS": "60", "ALERT_AUTO_SEND_LEVELS": "warning, critical",
                       "DB_PORT": "5433"})
    assert s.countdown_seconds == 60
    assert s.auto_send_levels == frozenset({"warning", "critical"})
    assert s.db_port == 5433


@pytest.mark.parametrize("env", [
    {"SMS_PROVIDER": "twilio"},                                           # no credentials
    {"SMS_PROVIDER": "twilio", "TWILIO_ACCOUNT_SID": "AC1", "TWILIO_AUTH_TOKEN": "t"},   # no sender
    {"SMS_PROVIDER": "carrier-pigeon"},
    {"ALERT_AUTO_SEND_LEVELS": "critical,normal"},
    {"ALERT_MIN_CONFIDENCE": "1.5"},
])
def test_bad_settings_stop_the_service_at_startup(env):
    with pytest.raises(ValueError):
        load_settings(env)


def test_twilio_with_all_credentials_is_accepted():
    s = load_settings({"SMS_PROVIDER": "twilio", "TWILIO_ACCOUNT_SID": "AC1",
                       "TWILIO_AUTH_TOKEN": "t", "TWILIO_FROM": "+15005550006"})
    assert s.sms_provider == "twilio"
