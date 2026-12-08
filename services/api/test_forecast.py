from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import routes_sites
from db import get_db
from main import app
from security import create_token

SITE_ID = 42


class FakeDatabase:
    def __init__(self, site=None, readings=None):
        self.site = site or {
            "id": SITE_ID,
            "h_crit_cm": 120.0,
            "vulnerability": 0.75,
        }
        self.readings = readings or []
        self.last_query = None
        self.last_params = None

    def one(self, sql, **params):
        if params.get("site_id") == SITE_ID:
            return self.site
        return None

    def query(self, sql, **params):
        self.last_query = sql
        self.last_params = params
        return self.readings


class FakeForecastModel:
    horizon_min = 30

    def __init__(self, prediction):
        self.prediction = prediction
        self.received = None

    def predict(self, readings, h_crit, vulnerability):
        self.received = (readings, h_crit, vulnerability)
        return self.prediction


def headers(role="authority"):
    token = create_token({"id": 5, "email": f"{role}@pluvia.test", "role": role})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api_client():
    database = FakeDatabase()

    def override_get_db():
        yield database

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, database
    app.dependency_overrides.pop(get_db, None)


def readings():
    end = datetime(2026, 12, 8, 7, 0, tzinfo=timezone.utc)
    return [
        {
            "time": end - timedelta(minutes=5 * offset),
            "water_level_cm": 25.0 + offset,
            "rain_analog": 100,
            "rain_digital": False,
        }
        for offset in range(13)
    ]


def test_forecast_requires_readings_permission(api_client):
    client, _ = api_client

    assert client.get(f"/sites/{SITE_ID}/forecast").status_code == 401
    assert client.get(
        f"/sites/{SITE_ID}/forecast",
        headers=headers("citizen"),
    ).status_code == 403


def test_forecast_uses_recent_site_readings_and_returns_prediction(api_client, monkeypatch):
    client, database = api_client
    database.readings = readings()
    model = FakeForecastModel({
        "probability": 0.73,
        "alert": True,
        "horizon_min": 30,
    })
    monkeypatch.setattr(routes_sites, "load_forecast_model", lambda: model)

    response = client.get(
        f"/sites/{SITE_ID}/forecast",
        headers=headers(),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["site_id"] == SITE_ID
    assert result["probability"] == pytest.approx(0.73)
    assert result["predicted_label"] == "flood_likely"
    assert result["horizon_min"] == 30
    assert datetime.fromisoformat(result["generated_at"]).utcoffset() == timedelta(0)
    received_readings, critical_level, vulnerability = model.received
    assert len(received_readings) == 13
    assert critical_level == 120.0
    assert vulnerability == 0.75
    assert database.last_params == {"site_id": SITE_ID}
    assert "ORDER BY time DESC" in database.last_query
    assert "LIMIT 100" in database.last_query


def test_forecast_endpoint_runs_the_bundled_model(api_client):
    client, database = api_client
    database.readings = readings()

    response = client.get(
        f"/sites/{SITE_ID}/forecast",
        headers=headers(),
    )

    assert response.status_code == 200
    result = response.json()
    assert 0.0 <= result["probability"] <= 1.0
    assert result["predicted_label"] in {"flood_likely", "no_flood_expected"}


def test_forecast_reports_insufficient_history(api_client, monkeypatch):
    client, _ = api_client
    model = FakeForecastModel(None)
    monkeypatch.setattr(routes_sites, "load_forecast_model", lambda: model)

    response = client.get(
        f"/sites/{SITE_ID}/forecast",
        headers=headers(),
    )

    assert response.status_code == 200
    assert response.json()["probability"] is None
    assert response.json()["predicted_label"] == "insufficient_data"


def test_forecast_returns_service_unavailable_without_model(api_client, monkeypatch):
    client, _ = api_client
    monkeypatch.setattr(routes_sites, "load_forecast_model", lambda: None)

    response = client.get(
        f"/sites/{SITE_ID}/forecast",
        headers=headers(),
    )

    assert response.status_code == 503
    assert "Forecast model" in response.json()["detail"]


def test_forecast_returns_not_found_for_unknown_site(api_client, monkeypatch):
    client, database = api_client
    database.site = None
    model_loaded = False

    def load_model():
        nonlocal model_loaded
        model_loaded = True
        return FakeForecastModel(None)

    monkeypatch.setattr(routes_sites, "load_forecast_model", load_model)

    response = client.get(
        "/sites/999/forecast",
        headers=headers(),
    )

    assert response.status_code == 404
    assert not model_loaded
