"""Needs: docker compose up -d, and JWT_SECRET in .env."""
import pytest
from fastapi.testclient import TestClient

import db
from main import app

client = TestClient(app)
PASSWORD = "Test1234!"
ALERT_PREFIX = "TEST-task5-alert-"
ALERT_KEYS = {
    "id", "site_id", "level", "message", "recommended_action", "status",
    "created_at", "acknowledged_by", "acknowledged_at", "sms_sent_at",
}


@pytest.fixture
def conn():
    connection = db.Database()
    connection.execute("DELETE FROM alerts WHERE message LIKE :prefix", prefix=f"{ALERT_PREFIX}%")
    try:
        yield connection
    finally:
        connection.execute("DELETE FROM alerts WHERE message LIKE :prefix", prefix=f"{ALERT_PREFIX}%")
        connection.close()


def headers(email):
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def insert_alert(conn, suffix, status="pending", age_minutes=0):
    site_id = conn.one("SELECT id FROM sites ORDER BY id LIMIT 1")["id"]
    return conn.one(
        """INSERT INTO alerts (site_id, level, message, status, created_at)
           VALUES (:site_id, 'warning', :message, :status,
                   now() - (:age * interval '1 minute'))
           RETURNING id""",
        site_id=site_id,
        message=f"{ALERT_PREFIX}{suffix}",
        status=status,
        age=age_minutes,
    )["id"]


def test_list_requires_authentication():
    assert client.get("/alerts").status_code == 401


@pytest.mark.parametrize("email", ["citizen@pluvia.test", "admin@pluvia.test"])
def test_list_is_authority_only(email):
    assert client.get("/alerts", headers=headers(email)).status_code == 403


def test_list_defaults_to_pending_and_orders_newest_first(conn):
    older = insert_alert(conn, "older", age_minutes=2)
    newer = insert_alert(conn, "newer", age_minutes=1)
    acknowledged = insert_alert(conn, "acknowledged", status="acknowledged")

    response = client.get("/alerts", headers=headers("authority@pluvia.test"))

    assert response.status_code == 200
    rows = response.json()
    assert rows
    assert all(row["status"] == "pending" for row in rows)
    ids = [row["id"] for row in rows]
    assert ids.index(newer) < ids.index(older)
    assert acknowledged not in ids
    assert set(rows[0]) == ALERT_KEYS


def test_list_filters_status_and_paginates(conn):
    pending = insert_alert(conn, "pending")
    older_acknowledged = insert_alert(conn, "acknowledged-older", status="acknowledged", age_minutes=1)
    newer_acknowledged = insert_alert(conn, "acknowledged-newer", status="acknowledged")
    auth = headers("authority@pluvia.test")

    response = client.get(
        "/alerts",
        params={"status": "acknowledged", "limit": 1},
        headers=auth,
    )
    next_page = client.get(
        "/alerts",
        params={"status": "acknowledged", "limit": 1, "offset": 1},
        headers=auth,
    )

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [newer_acknowledged]
    assert [row["id"] for row in next_page.json()] == [older_acknowledged]
    assert pending not in [row["id"] for row in response.json()]


@pytest.mark.parametrize("params", [{"status": "unknown"}, {"limit": 0}, {"limit": 201}, {"offset": -1}])
def test_list_rejects_invalid_filters_and_pagination(params):
    assert client.get("/alerts", params=params, headers=headers("authority@pluvia.test")).status_code == 422


def test_ack_requires_authentication(conn):
    alert_id = insert_alert(conn, "unauthenticated")
    assert client.post(f"/alerts/{alert_id}/ack").status_code == 401


def test_alert_endpoints_reject_invalid_tokens(conn):
    alert_id = insert_alert(conn, "invalid-token")
    headers_with_bad_token = {"Authorization": "Bearer not-a-valid-token"}
    assert client.get("/alerts", headers=headers_with_bad_token).status_code == 401
    assert client.post(
        f"/alerts/{alert_id}/ack",
        headers=headers_with_bad_token,
    ).status_code == 401


@pytest.mark.parametrize("email", ["citizen@pluvia.test", "admin@pluvia.test"])
def test_ack_is_authority_only(conn, email):
    alert_id = insert_alert(conn, f"forbidden-{email}")
    assert client.post(
        f"/alerts/{alert_id}/ack",
        headers=headers(email),
    ).status_code == 403


def test_acknowledgement_records_authority_and_timestamp(conn):
    alert_id = insert_alert(conn, "to-acknowledge")
    conn.one(
        """UPDATE alerts SET sms_sent_at = now() - interval '5 minutes'
           WHERE id = :id RETURNING sms_sent_at""",
        id=alert_id,
    )
    authority_id = conn.one(
        "SELECT id FROM users WHERE email = 'authority@pluvia.test'"
    )["id"]

    response = client.post(
        f"/alerts/{alert_id}/ack",
        headers=headers("authority@pluvia.test"),
    )

    assert response.status_code == 200
    row = response.json()
    assert row["id"] == alert_id
    assert row["status"] == "acknowledged"
    assert row["acknowledged_by"] == authority_id
    assert row["acknowledged_at"] is not None
    assert row["sms_sent_at"] is not None


def test_ack_missing_and_invalid_ids(conn):
    auth = headers("authority@pluvia.test")
    assert client.post("/alerts/999999999/ack", headers=auth).status_code == 404
    assert client.post("/alerts/0/ack", headers=auth).status_code == 422
    assert client.post("/alerts/not-an-id/ack", headers=auth).status_code == 422


@pytest.mark.parametrize("status", ["acknowledged", "sent", "dismissed"])
def test_ack_rejects_non_pending_alert(conn, status):
    alert_id = insert_alert(conn, f"already-{status}", status=status)
    response = client.post(
        f"/alerts/{alert_id}/ack",
        headers=headers("authority@pluvia.test"),
    )
    assert response.status_code == 409


def test_acknowledgement_is_not_repeatable(conn):
    alert_id = insert_alert(conn, "repeat")
    auth = headers("authority@pluvia.test")
    assert client.post(f"/alerts/{alert_id}/ack", headers=auth).status_code == 200
    assert client.post(f"/alerts/{alert_id}/ack", headers=auth).status_code == 409
