"""Phone numbers: SMS providers need the international format (E.164), for example +21620123456."""
import re

E164 = re.compile(r"^\+[1-9]\d{7,14}$")
LOCAL_LENGTH = 8   # Tunisian numbers have 8 digits after +216


def normalize_phone(raw, default_country_code="+216"):
    """Return the number in E.164 format, or None when it cannot be trusted."""
    if raw is None:
        return None
    s = re.sub(r"[\s().\-]", "", str(raw))
    if s.startswith("00"):
        s = "+" + s[2:]
    elif not s.startswith("+"):
        if s.isdigit() and len(s) == LOCAL_LENGTH:
            s = default_country_code + s
        else:
            return None            # ambiguous: better to refuse than to text a wrong person
    return s if E164.match(s) else None


def mask_phone(phone):
    """For logs: +216****456 (never write full numbers in logs)."""
    p = str(phone or "")
    return p[:4] + "****" + p[-3:] if len(p) > 8 else "****"