"""Needs: docker compose up -d, and JWT_SECRET in .env."""
import pytest
from fastapi.testclient import TestClient

import db
import routes_reports
from main import app

client = TestClient(app)
PASSWORD = "Test1234!"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
JPG = b"\xff\xd8\xff\xe0" + b"0" * 64
GIF = b"GIF89a" + b"0" * 64
FIELDS = {"lat": "36.8", "lon": "10.18", "description": "TEST-flooded street"}
REPORT_KEYS = {"id", "user_id", "lat", "lon", "description", "status", "created_at",
               "moderated_by", "has_photo"}


def headers(email):
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def post(email, data=None, files=None):
    return client.post("/reports", data=FIELDS if data is None else data, files=files,
                       headers=headers(email))


@pytest.fixture(autouse=True)
def conn(tmp_path, monkeypatch):
    """Photos go to a temporary folder. Test reports start with 'TEST-' and are always deleted."""
    monkeypatch.setattr(routes_reports, "UPLOAD_DIR", tmp_path)
    c = db.Database()
    c.execute("DELETE FROM reports WHERE description LIKE 'TEST-%'")
    yield c
    c.execute("DELETE FROM reports WHERE description LIKE 'TEST-%'")
    c.close()


def user_id(conn, email):
    return conn.one("SELECT id FROM users WHERE email = :e", e=email)["id"]


# ---------- submit ----------
def test_create_requires_token():
    assert client.post("/reports", data=FIELDS).status_code == 401


def test_create_forbidden_for_staff():
    assert post("authority@pluvia.test").status_code == 403
    assert post("admin@pluvia.test").status_code == 403


def test_create_without_photo(conn):
    r = post("citizen@pluvia.test")
    assert r.status_code == 201
    body = r.json()
    assert set(body) == REPORT_KEYS
    assert body["status"] == "pending"
    assert body["has_photo"] is False
    assert body["moderated_by"] is None
    assert body["lat"] == 36.8
    assert body["user_id"] == user_id(conn, "citizen@pluvia.test")


def test_create_with_png_and_download(tmp_path):
    r = post("citizen@pluvia.test", files={"photo": ("street.png", PNG, "image/png")})
    assert r.status_code == 201
    assert r.json()["has_photo"] is True
    saved = list(tmp_path.iterdir())
    assert len(saved) == 1 and saved[0].suffix == ".png"
    url = f"/reports/{r.json()['id']}/photo"
    owner = client.get(url, headers=headers("citizen@pluvia.test"))
    assert owner.status_code == 200
    assert owner.content == PNG
    assert owner.headers["content-type"] == "image/png"
    assert client.get(url, headers=headers("authority@pluvia.test")).status_code == 200


def test_create_with_jpeg(tmp_path):
    r = post("citizen@pluvia.test", files={"photo": ("street.jpg", JPG, "image/jpeg")})
    assert r.status_code == 201
    assert [p.suffix for p in tmp_path.iterdir()] == [".jpg"]


def test_wrong_photo_type_is_rejected(conn, tmp_path):
    # Declared as a PNG, but the content is a GIF: the content wins
    r = post("citizen@pluvia.test", files={"photo": ("fake.png", GIF, "image/png")})
    assert r.status_code == 415
    assert list(tmp_path.iterdir()) == []
    assert conn.one("SELECT count(*) AS n FROM reports WHERE description LIKE 'TEST-%'")["n"] == 0


def test_photo_too_large(monkeypatch, tmp_path):
    monkeypatch.setattr(routes_reports, "MAX_PHOTO_BYTES", 100)
    r = post("citizen@pluvia.test", files={"photo": ("big.png", PNG + b"0" * 200, "image/png")})
    assert r.status_code == 413
    assert list(tmp_path.iterdir()) == []


BAD = [
    {**FIELDS, "lat": "91"},
    {**FIELDS, "lon": "181"},
    {**FIELDS, "lat": "abc"},
    {**FIELDS, "description": ""},
    {**FIELDS, "description": "   "},
    {k: v for k, v in FIELDS.items() if k != "description"},
]


@pytest.mark.parametrize("data", BAD)
def test_create_validation(data):
    assert post("citizen@pluvia.test", data=data).status_code == 422


def test_rate_limit(conn):
    uid = user_id(conn, "citizen@pluvia.test")
    for _ in range(routes_reports.REPORTS_PER_HOUR):
        conn.execute(
            "INSERT INTO reports (user_id, lat, lon, description) VALUES (:u, 36.8, 10.18, 'TEST-bulk')",
            u=uid,
        )
    r = post("citizen@pluvia.test")
    assert r.status_code == 429
    assert r.headers["retry-after"] == "3600"


# ---------- list ----------
def test_list_citizen_sees_only_own(conn):
    other = user_id(conn, "admin@pluvia.test")
    conn.execute("INSERT INTO reports (user_id, lat, lon, description) VALUES (:u, 36.8, 10.18, 'TEST-other')", u=other)
    assert post("citizen@pluvia.test").status_code == 201
    me = user_id(conn, "citizen@pluvia.test")
    data = client.get("/reports", params={"limit": 200}, headers=headers("citizen@pluvia.test")).json()
    assert data and all(r["user_id"] == me for r in data)
    assert "TEST-other" not in [r["description"] for r in data]


def test_list_staff_sees_all_and_can_filter(conn):
    other = user_id(conn, "admin@pluvia.test")
    conn.execute("INSERT INTO reports (user_id, lat, lon, description) VALUES (:u, 36.8, 10.18, 'TEST-other')", u=other)
    created = post("citizen@pluvia.test").json()
    h = headers("authority@pluvia.test")
    pending = client.get("/reports", params={"status": "pending", "limit": 200}, headers=h).json()
    assert {"TEST-other", "TEST-flooded street"} <= {r["description"] for r in pending}
    client.patch(f"/reports/{created['id']}", json={"status": "approved"}, headers=h)
    approved = client.get("/reports", params={"status": "approved", "limit": 200}, headers=h).json()
    assert created["id"] in [r["id"] for r in approved]
    assert "TEST-other" not in [r["description"] for r in approved]


def test_list_validation():
    h = headers("authority@pluvia.test")
    assert client.get("/reports", params={"status": "foo"}, headers=h).status_code == 422
    assert client.get("/reports", params={"limit": 0}, headers=h).status_code == 422
    assert client.get("/reports").status_code == 401


# ---------- moderate ----------
def test_moderate(conn):
    created = post("citizen@pluvia.test").json()
    url = f"/reports/{created['id']}"
    assert client.patch(url, json={"status": "approved"}).status_code == 401
    assert client.patch(url, json={"status": "approved"}, headers=headers("citizen@pluvia.test")).status_code == 403
    assert client.patch(url, json={"status": "approved"}, headers=headers("admin@pluvia.test")).status_code == 403
    r = client.patch(url, json={"status": "approved"}, headers=headers("authority@pluvia.test"))
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["moderated_by"] == user_id(conn, "authority@pluvia.test")
    again = client.patch(url, json={"status": "rejected"}, headers=headers("authority@pluvia.test"))
    assert again.status_code == 409


def test_moderate_validation():
    created = post("citizen@pluvia.test").json()
    h = headers("authority@pluvia.test")
    url = f"/reports/{created['id']}"
    assert client.patch(url, json={"status": "pending"}, headers=h).status_code == 422
    assert client.patch(url, json={"status": "foo"}, headers=h).status_code == 422
    assert client.patch("/reports/999999999", json={"status": "approved"}, headers=h).status_code == 404


# ---------- photo access ----------
def test_photo_access_rules(conn):
    other = user_id(conn, "admin@pluvia.test")
    row = conn.one(
        "INSERT INTO reports (user_id, lat, lon, description, photo_path) "
        "VALUES (:u, 36.8, 10.18, 'TEST-photo', 'missing.png') RETURNING id", u=other)
    url = f"/reports/{row['id']}/photo"
    assert client.get(url, headers=headers("citizen@pluvia.test")).status_code == 403
    assert client.get(url, headers=headers("authority@pluvia.test")).status_code == 404  # file is not on disk
    no_photo = post("citizen@pluvia.test").json()
    assert client.get(f"/reports/{no_photo['id']}/photo", headers=headers("citizen@pluvia.test")).status_code == 404