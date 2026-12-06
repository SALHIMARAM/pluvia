"""Authority alert inbox and acknowledgement endpoints."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from db import Database, get_db
from security import require_roles

router = APIRouter(prefix="/alerts", tags=["alerts"])
authority = require_roles("authority")
AlertStatus = Literal["pending", "acknowledged", "sent", "dismissed"]
COLUMNS = (
    "id, site_id, level, message, recommended_action, status, created_at, "
    "acknowledged_by, acknowledged_at, sms_sent_at"
)


@router.get("")
def list_alerts(
    status: AlertStatus = Query("pending"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _user: dict = Depends(authority),
    db: Database = Depends(get_db),
):
    return db.query(
        f"""SELECT {COLUMNS} FROM alerts
            WHERE status = :status
            ORDER BY created_at DESC, id DESC
            LIMIT :limit OFFSET :offset""",
        status=status,
        limit=limit,
        offset=offset,
    )


@router.post("/{alert_id}/ack")
def acknowledge_alert(
    alert_id: int = Path(ge=1),
    user: dict = Depends(authority),
    db: Database = Depends(get_db),
):
    row = db.one(
        f"""UPDATE alerts
            SET status = 'acknowledged',
                acknowledged_by = :user_id,
                acknowledged_at = now()
            WHERE id = :id AND status = 'pending'
            RETURNING {COLUMNS}""",
        user_id=user["id"],
        id=alert_id,
    )
    if row is not None:
        return row

    existing = db.one("SELECT status FROM alerts WHERE id = :id", id=alert_id)
    if existing is None:
        raise HTTPException(404, "Alert not found")
    raise HTTPException(409, f"Alert cannot be acknowledged from status '{existing['status']}'")
