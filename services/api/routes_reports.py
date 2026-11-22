"""Citizen reports: submit (citizen), list, moderate (authority), photo."""
import os
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from db import Database, get_db
from security import get_current_user, require_roles

router = APIRouter(prefix="/reports", tags=["reports"])

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", Path(__file__).resolve().parent / "uploads"))
MAX_PHOTO_BYTES = int(os.getenv("MAX_PHOTO_MB", "5")) * 1024 * 1024
REPORTS_PER_HOUR = int(os.getenv("REPORTS_PER_HOUR", "10"))
STAFF = ("authority", "admin")

# The file type is detected from the first bytes, never from the name or the declared type
PHOTO_TYPES = (
    (b"\xff\xd8\xff", ".jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", ".png", "image/png"),
)
MIME_BY_EXT = {ext: mime for _, ext, mime in PHOTO_TYPES}

COLUMNS = "id, user_id, lat, lon, description, photo_path, status, created_at, moderated_by"


def _detect_photo(data: bytes):
    for magic, ext, _mime in PHOTO_TYPES:
        if data.startswith(magic):
            return ext
    return None


def _public(row):
    """Never expose the server file name: only say whether there is a photo."""
    out = {k: v for k, v in row.items() if k != "photo_path"}
    out["has_photo"] = bool(row["photo_path"])
    return out


@router.post("", status_code=201)
def create_report(
    lat: float = Form(..., ge=-90, le=90),
    lon: float = Form(..., ge=-180, le=180),
    description: str = Form(..., min_length=1, max_length=1000),
    photo: UploadFile | None = File(None),
    user: dict = Depends(require_roles("citizen")),
    db: Database = Depends(get_db),
):
    description = description.strip()
    if not description:
        raise HTTPException(422, "description must not be empty")

    recent = db.one(
        "SELECT count(*) AS n FROM reports WHERE user_id = :u AND created_at > now() - interval '1 hour'",
        u=user["id"],
    )["n"]
    if recent >= REPORTS_PER_HOUR:
        raise HTTPException(429, "Too many reports, try again later", headers={"Retry-After": "3600"})

    saved = None
    if photo is not None and photo.filename:
        data = photo.file.read(MAX_PHOTO_BYTES + 1)
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(413, f"Photo too large (max {MAX_PHOTO_BYTES // (1024 * 1024)} MB)")
        ext = _detect_photo(data)
        if ext is None:
            raise HTTPException(415, "Photo must be a JPEG or PNG image")
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        saved = uuid.uuid4().hex + ext  # our own name: nothing from the client is used in the path
        (UPLOAD_DIR / saved).write_bytes(data)

    try:
        row = db.one(
            f"""INSERT INTO reports (user_id, lat, lon, description, photo_path)
                VALUES (:u, :lat, :lon, :d, :p) RETURNING {COLUMNS}""",
            u=user["id"], lat=lat, lon=lon, d=description, p=saved,
        )
    except Exception:
        if saved:
            (UPLOAD_DIR / saved).unlink(missing_ok=True)
        raise
    return _public(row)


@router.get("")
def list_reports(
    status: Literal["pending", "approved", "rejected"] | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    """Citizens see their own reports. Authority and admin see all of them."""
    where, params = [], {"limit": limit, "offset": offset}
    if user["role"] not in STAFF:
        where.append("user_id = :uid")
        params["uid"] = user["id"]
    if status:
        where.append("status = :status")
        params["status"] = status
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = db.query(
        f"SELECT {COLUMNS} FROM reports {clause} ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset",
        **params,
    )
    return [_public(r) for r in rows]


class Moderation(BaseModel):
    status: Literal["approved", "rejected"]


@router.patch("/{report_id}")
def moderate_report(
    report_id: int,
    body: Moderation,
    user: dict = Depends(require_roles("authority")),
    db: Database = Depends(get_db),
):
    if db.one("SELECT id FROM reports WHERE id = :id", id=report_id) is None:
        raise HTTPException(404, "Report not found")
    # "AND status = 'pending'" also protects against two moderators acting at the same time
    row = db.one(
        f"""UPDATE reports SET status = :s, moderated_by = :u
            WHERE id = :id AND status = 'pending' RETURNING {COLUMNS}""",
        s=body.status, u=user["id"], id=report_id,
    )
    if row is None:
        raise HTTPException(409, "Report already moderated")
    return _public(row)


@router.get("/{report_id}/photo")
def report_photo(
    report_id: int,
    user: dict = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    row = db.one("SELECT user_id, photo_path FROM reports WHERE id = :id", id=report_id)
    if row is None:
        raise HTTPException(404, "Report not found")
    if user["role"] not in STAFF and row["user_id"] != user["id"]:
        raise HTTPException(403, "Forbidden")
    if not row["photo_path"]:
        raise HTTPException(404, "This report has no photo")
    path = UPLOAD_DIR / Path(row["photo_path"]).name  # .name blocks any path trick
    if not path.is_file():
        raise HTTPException(404, "Photo file not found")
    return FileResponse(path, media_type=MIME_BY_EXT.get(path.suffix, "application/octet-stream"))