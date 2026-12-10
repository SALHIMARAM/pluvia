"""Readings history and sensor health (roles: authority, admin)."""
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from db import Database, get_db
from forecasting import load_forecast_model
from security import require_roles

router = APIRouter(prefix="/sites", tags=["sites"])

ONLINE_MINUTES = int(os.getenv("ONLINE_MINUTES", "15"))
staff = require_roles("authority", "admin")

READING_COLUMNS = (
    "time, device_id, water_distance_cm, water_level_cm, temp_c, battery_v, "
    "rain_digital, rain_analog, status_flags, confidence"
)


def _utc(dt):
    """A date without timezone is read as UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _site_or_404(db, site_id):
    if db.one("SELECT id FROM sites WHERE id = :id", id=site_id) is None:
        raise HTTPException(404, "Site not found")


@router.get("/{site_id}/readings", dependencies=[Depends(staff)])
def site_readings(
    site_id: int,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
):
    from_, to = _utc(from_), _utc(to)
    if from_ and to and from_ > to:
        raise HTTPException(422, "'from' must be before 'to'")
    _site_or_404(db, site_id)

    where = ["site_id = :site_id"]
    params = {"site_id": site_id, "limit": limit, "offset": offset}
    if from_:
        where.append("time >= :t_from")
        params["t_from"] = from_
    if to:
        where.append("time <= :t_to")
        params["t_to"] = to
    sql = (f"SELECT {READING_COLUMNS} FROM readings WHERE {' AND '.join(where)} "
           "ORDER BY time DESC LIMIT :limit OFFSET :offset")
    return db.query(sql, **params)


@router.get("/{site_id}/health", dependencies=[Depends(staff)])
def site_health(site_id: int, db: Database = Depends(get_db)):
    _site_or_404(db, site_id)
    row = db.one(
        """SELECT d.device_id, d.last_seen,
                  (SELECT r.battery_v FROM readings r WHERE r.device_id = d.device_id
                   ORDER BY r.time DESC LIMIT 1) AS battery_v
           FROM devices d WHERE d.site_id = :site_id
           ORDER BY d.device_id LIMIT 1""",
        site_id=site_id,
    )
    if row is None:
        raise HTTPException(404, "No device for this site")
    last_seen = _utc(row["last_seen"])
    row["last_seen"] = last_seen
    row["online"] = (
        last_seen is not None
        and datetime.now(timezone.utc) - last_seen <= timedelta(minutes=ONLINE_MINUTES)
    )
    return row


@router.get("/{site_id}/forecast", dependencies=[Depends(staff)])
def site_forecast(site_id: int, db: Database = Depends(get_db)):
    site = db.one(
        "SELECT id, h_crit_cm, vulnerability FROM sites WHERE id = :site_id",
        site_id=site_id,
    )
    if site is None:
        raise HTTPException(404, "Site not found")
    if site["vulnerability"] is None:
        raise HTTPException(500, "Site is missing its vulnerability setting")

    readings = db.query(
        """SELECT time, water_level_cm, rain_analog, rain_digital
           FROM readings
           WHERE site_id = :site_id
           ORDER BY time DESC
           LIMIT 2000""",
        site_id=site_id,
    )
    model = load_forecast_model()
    if model is None:
        raise HTTPException(503, "Forecast model or its dependencies are unavailable")

    prediction = model.predict(
        readings,
        h_crit=site["h_crit_cm"],
        vulnerability=site["vulnerability"],
    )
    generated_at = datetime.now(timezone.utc).isoformat()
    if prediction is None:
        return {
            "site_id": site_id,
            "probability": None,
            "predicted_label": "insufficient_data",
            "generated_at": generated_at,
            "horizon_min": model.horizon_min,
        }

    return {
        "site_id": site_id,
        "probability": prediction["probability"],
        "predicted_label": (
            "flood_likely" if prediction["alert"] else "no_flood_expected"
        ),
        "generated_at": generated_at,
        "horizon_min": prediction["horizon_min"],
    }