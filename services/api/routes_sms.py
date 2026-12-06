"""Citizen SMS alert subscription preferences."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from db import Database, get_db
from security import require_roles

router = APIRouter(prefix="/sms/subscription", tags=["sms subscription"])
citizen = require_roles("citizen")
COLUMNS = "phone, sms_opt_in, sms_opt_in_at, sms_opt_out_at"
E164_PHONE = re.compile(r"\+[1-9][0-9]{7,14}")


class SmsOptIn(BaseModel):
    phone: str
    consent: StrictBool


def _mask_phone(phone: str | None) -> str | None:
    if phone is None:
        return None
    return f"+{'*' * (len(phone) - 5)}{phone[-4:]}"


def _public_subscription(row: dict) -> dict:
    enabled = bool(row["sms_opt_in"])
    return {
        "enabled": enabled,
        "phone_masked": _mask_phone(row["phone"]) if enabled else None,
        "opted_in_at": row["sms_opt_in_at"],
        "opted_out_at": row["sms_opt_out_at"],
    }


@router.get("")
def get_sms_subscription(
    user: dict = Depends(citizen),
    db: Database = Depends(get_db),
):
    row = db.one(f"SELECT {COLUMNS} FROM users WHERE id = :id", id=user["id"])
    if row is None:
        raise HTTPException(404, "User not found")
    return _public_subscription(row)


@router.post("")
def opt_in_sms(
    body: SmsOptIn,
    user: dict = Depends(citizen),
    db: Database = Depends(get_db),
):
    if E164_PHONE.fullmatch(body.phone) is None:
        raise HTTPException(422, "phone must be a valid E.164 number")
    if not body.consent:
        raise HTTPException(422, "Explicit SMS consent is required")
    row = db.one(
        f"""UPDATE users
            SET phone = :phone, sms_opt_in = TRUE, sms_opt_in_at = now(), sms_opt_out_at = NULL
            WHERE id = :id
            RETURNING {COLUMNS}""",
        phone=body.phone,
        id=user["id"],
    )
    if row is None:
        raise HTTPException(404, "User not found")
    return _public_subscription(row)


@router.delete("")
def opt_out_sms(
    user: dict = Depends(citizen),
    db: Database = Depends(get_db),
):
    row = db.one(
        f"""UPDATE users
            SET phone = CASE WHEN sms_opt_in THEN NULL ELSE phone END,
                sms_opt_out_at = CASE WHEN sms_opt_in THEN now() ELSE sms_opt_out_at END,
                sms_opt_in = FALSE
            WHERE id = :id
            RETURNING {COLUMNS}""",
        id=user["id"],
    )
    if row is None:
        raise HTTPException(404, "User not found")
    return _public_subscription(row)
