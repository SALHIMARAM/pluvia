"""Levels, texts and the public SMS message."""
import re
from datetime import datetime, timedelta, timezone

LEVEL_RANK = {"normal": 0, "watch": 1, "warning": 2, "critical": 3}

RECOMMENDED_ACTION = {
    "watch": "Monitor the site and keep the dashboard open.",
    "warning": "Avoid the area and prepare to close the road.",
    "critical": "Close the road, keep people away and call the emergency services.",
}
VERIFY_NOTE = ("VERIFY ON SITE FIRST: the sensor data is not reliable enough (confidence {conf}). "
               "Acknowledging this alert confirms the danger and sends the public SMS.")

# Used only when the message_templates table has no text for a level
DEFAULT_TEMPLATES = {
    "watch": "Pluvia Sense: water is rising at {site}. Stay alert.",
    "warning": "Pluvia Sense WARNING: flooding likely at {site}. Avoid the area.",
    "critical": "Pluvia Sense CRITICAL: flooding at {site}. Do not enter. Move to higher ground.",
}

TUNIS = timezone(timedelta(hours=1))   # Tunisia is UTC+1 all year (no daylight saving time)
MAX_SMS_CHARS = 320
PLACEHOLDER = re.compile(r"\{(site|level|time)\}")


def render_template(body, site, level, when):
    """Fill {site}, {level} and {time}. Anything else (even stray braces) is left untouched,
    so an admin typo in a template can never crash the alert service."""
    values = {"site": site, "level": level.upper(), "time": when.astimezone(TUNIS).strftime("%H:%M")}
    text = PLACEHOLDER.sub(lambda m: values[m.group(1)], body)
    return text[:MAX_SMS_CHARS]


def verification_note(confidence):
    shown = "unknown" if confidence is None else f"{confidence:.2f}"
    return VERIFY_NOTE.format(conf=shown)


def utcnow():
    return datetime.now(timezone.utc)