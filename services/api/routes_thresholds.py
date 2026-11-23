"""Alert thresholds per site (role: admin only)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from db import Database, get_db
from security import require_roles

router = APIRouter(prefix="/thresholds", tags=["thresholds"])
admin = require_roles("admin")

COLUMNS = "site_id, watch_cm, warning_cm, critical_cm, rise_rate_watch, hysteresis_cm, updated_at"


class ThresholdsIn(BaseModel):
    watch_cm: float = Field(..., gt=0, le=10000, allow_inf_nan=False)
    warning_cm: float = Field(..., gt=0, le=10000, allow_inf_nan=False)
    critical_cm: float = Field(..., gt=0, le=10000, allow_inf_nan=False)
    # Optional: when missing (or null) the current value is kept
    rise_rate_watch: float | None = Field(None, gt=0, le=1000, allow_inf_nan=False)
    hysteresis_cm: float | None = Field(None, ge=0, le=1000, allow_inf_nan=False)


@router.get("/{site_id}", dependencies=[Depends(admin)])
def get_thresholds(site_id: int, db: Database = Depends(get_db)):
    row = db.one(f"SELECT {COLUMNS} FROM thresholds WHERE site_id = :id", id=site_id)
    if row is None:
        raise HTTPException(404, "No thresholds for this site")
    return row


@router.put("/{site_id}", dependencies=[Depends(admin)])
def put_thresholds(site_id: int, body: ThresholdsIn, db: Database = Depends(get_db)):
    site = db.one("SELECT id, mounting_height_cm FROM sites WHERE id = :id", id=site_id)
    if site is None:
        raise HTTPException(404, "Site not found")

    if not (body.watch_cm < body.warning_cm < body.critical_cm):
        raise HTTPException(422, "Thresholds must satisfy watch_cm < warning_cm < critical_cm")
    # A level above the sensor height can never be measured: the alert would never fire
    if body.critical_cm > site["mounting_height_cm"]:
        raise HTTPException(
            422,
            f"critical_cm cannot exceed the sensor mounting height "
            f"({site['mounting_height_cm']:g} cm): the sensor could never measure it",
        )

    current = db.one(
        "SELECT rise_rate_watch, hysteresis_cm FROM thresholds WHERE site_id = :id", id=site_id
    )
    rise = body.rise_rate_watch if body.rise_rate_watch is not None else (
        current["rise_rate_watch"] if current else 2.0)
    hyst = body.hysteresis_cm if body.hysteresis_cm is not None else (
        current["hysteresis_cm"] if current else 3.0)

    return db.one(
        f"""INSERT INTO thresholds
              (site_id, watch_cm, warning_cm, critical_cm, rise_rate_watch, hysteresis_cm, updated_at)
            VALUES (:id, :w, :wa, :c, :r, :h, now())
            ON CONFLICT (site_id) DO UPDATE SET
              watch_cm = EXCLUDED.watch_cm,
              warning_cm = EXCLUDED.warning_cm,
              critical_cm = EXCLUDED.critical_cm,
              rise_rate_watch = EXCLUDED.rise_rate_watch,
              hysteresis_cm = EXCLUDED.hysteresis_cm,
              updated_at = now()
            RETURNING {COLUMNS}""",
        id=site_id, w=body.watch_cm, wa=body.warning_cm, c=body.critical_cm, r=rise, h=hyst,
    )