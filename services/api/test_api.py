"""Needs: docker compose up -d, and JWT_SECRET in .env."""
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from main import app
from security import require_roles

client = TestClient(app)
PASSWORD = "Test1234!"

# A tiny app that only exists to test the role check
probe = FastAPI()


@probe.get("/admin-only")
def admin_only(user: dict = Depends(require_roles("admin"))):
    return user


@probe.get("/staff")
def staff(user: dict = Depends(require_roles("authority", "admin"))):
    return user


probe_client = TestClient(probe)


def auth(email):
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_login_ok_returns_role():
    r = client.post("/auth/login", json={"email": "admin@pluvia.test", "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["role"] == "admin"
    assert r.json()["token_type"] == "bearer"


def test_login_wrong_password():
    r = client.post("/auth/login", json={"email": "admin@pluvia.test", "password": "wrong"})
    assert r.status_code == 401


def test_login_unknown_email():
    r = client.post("/auth/login", json={"email": "nobody@pluvia.test", "password": PASSWORD})
    assert r.status_code == 401


def test_me_requires_token():
    assert client.get("/auth/me").status_code == 401


def test_me_with_bad_token():
    r = client.get("/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


def test_me_returns_user():
    r = client.get("/auth/me", headers=auth("authority@pluvia.test"))
    assert r.status_code == 200
    assert r.json()["role"] == "authority"


def test_sites_are_public_and_match_contract():
    r = client.get("/sites")
    assert r.status_code == 200
    data = r.json()
    assert len(data) >= 1
    assert set(data[0]) == {
        "site_id", "name", "lat", "lon", "h_crit_cm", "water_level_cm", "reading_time",
        "risk_level", "risk_confidence", "rate_of_rise", "probability",
    }


def test_role_check_no_token_is_401():
    assert probe_client.get("/admin-only").status_code == 401


def test_role_check_citizen_is_403_on_admin_route():
    assert probe_client.get("/admin-only", headers=auth("citizen@pluvia.test")).status_code == 403


def test_role_check_admin_is_allowed():
    assert probe_client.get("/admin-only", headers=auth("admin@pluvia.test")).status_code == 200


def test_role_check_staff_route():
    assert probe_client.get("/staff", headers=auth("authority@pluvia.test")).status_code == 200
    assert probe_client.get("/staff", headers=auth("citizen@pluvia.test")).status_code == 403