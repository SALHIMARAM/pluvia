import pytest
from fastapi.testclient import TestClient

import db
from main import app

client = TestClient(app)
PASSWORD = "Test1234!"
URL = "/sms/subscription"
PHONE = "+21612345678"


def headers(email):
    response = client.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.fixture
def subscription():
    conn = db.Database()
    row = conn.one(
        """SELECT id, phone, sms_opt_in, sms_opt_in_at, sms_opt_out_at
           FROM users WHERE email = :email""",
        email="citizen@pluvia.test",
    )
    try:
        yield conn, row
    finally:
        conn.execute(
            """UPDATE users
               SET phone = :phone, sms_opt_in = :enabled,
                   sms_opt_in_at = :opted_in_at, sms_opt_out_at = :opted_out_at
               WHERE id = :id""",
            phone=row["phone"],
            enabled=row["sms_opt_in"],
            opted_in_at=row["sms_opt_in_at"],
            opted_out_at=row["sms_opt_out_at"],
            id=row["id"],
        )
        conn.close()


def test_status_requires_authentication():
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("email", ["authority@pluvia.test", "admin@pluvia.test"])
def test_subscription_is_citizen_only(email):
    h = headers(email)
    assert client.get(URL, headers=h).status_code == 403
    assert client.post(URL, json={"phone": PHONE, "consent": True}, headers=h).status_code == 403
    assert client.delete(URL, headers=h).status_code == 403


def test_status_does_not_expose_phone_when_not_subscribed(subscription):
    conn, original = subscription
    conn.execute(
        """UPDATE users SET sms_opt_in = FALSE, sms_opt_in_at = NULL, sms_opt_out_at = NULL
           WHERE id = :id""",
        id=original["id"],
    )

    response = client.get(URL, headers=headers("citizen@pluvia.test"))

    assert response.status_code == 200
    assert response.json() == {
        "enabled": False,
        "phone_masked": None,
        "opted_in_at": None,
        "opted_out_at": None,
    }


def test_opt_in_requires_authentication():
    assert client.post(URL, json={"phone": PHONE, "consent": True}).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"phone": PHONE},
        {"phone": PHONE, "consent": False},
        {"phone": PHONE, "consent": "true"},
    ],
)
def test_opt_in_requires_explicit_boolean_consent(body):
    response = client.post(URL, json=body, headers=headers("citizen@pluvia.test"))
    assert response.status_code == 422


@pytest.mark.parametrize(
    "phone",
    [
        "21612345678",
        "+0123456789",
        "+216 12345678",
        "+2161234",
        "+" + "1" * 16,
    ],
)
def test_opt_in_rejects_invalid_phone(phone):
    response = client.post(
        URL,
        json={"phone": phone, "consent": True},
        headers=headers("citizen@pluvia.test"),
    )
    assert response.status_code == 422
    assert phone not in response.text


def test_opt_in_persists_consent_and_masks_phone(subscription):
    conn, original = subscription
    response = client.post(
        URL,
        json={"phone": PHONE, "consent": True},
        headers=headers("citizen@pluvia.test"),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is True
    assert body["phone_masked"] == "+*******5678"
    assert body["opted_in_at"] is not None
    assert body["opted_out_at"] is None
    assert PHONE not in response.text
    status = client.get(URL, headers=headers("citizen@pluvia.test"))
    assert status.json() == body

    saved = conn.one(
        "SELECT phone, sms_opt_in, sms_opt_in_at FROM users WHERE id = :id",
        id=original["id"],
    )
    assert saved["phone"] == PHONE
    assert saved["sms_opt_in"] is True
    assert saved["sms_opt_in_at"] is not None


def test_opt_out_clears_phone_and_is_idempotent(subscription):
    conn, original = subscription
    conn.execute(
        """UPDATE users SET phone = :phone, sms_opt_in = TRUE,
                  sms_opt_in_at = now(), sms_opt_out_at = NULL
           WHERE id = :id""",
        phone=PHONE,
        id=original["id"],
    )
    h = headers("citizen@pluvia.test")

    first = client.delete(URL, headers=h)
    second = client.delete(URL, headers=h)

    assert first.status_code == 200
    assert first.json()["enabled"] is False
    assert first.json()["phone_masked"] is None
    assert first.json()["opted_out_at"] is not None
    assert second.json()["opted_out_at"] == first.json()["opted_out_at"]
    saved = conn.one(
        "SELECT phone, sms_opt_in FROM users WHERE id = :id",
        id=original["id"],
    )
    assert saved == {"phone": None, "sms_opt_in": False}
