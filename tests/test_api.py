from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from sqlalchemy.exc import OperationalError

from app.db import get_session
from app.main import app
from tests.helpers import sample


def test_ingest_and_latest(client, auth):
    now = datetime.now(UTC)
    old, new = sample(now - timedelta(minutes=1)), sample(now, cpu_percent=42.5)

    response = client.post("/api/samples", json=[new, old], headers=auth)

    assert response.status_code == 201
    assert response.json() == {"stored": 2}
    latest = client.get("/api/latest").json()
    assert latest["cpu_percent"] == 42.5
    assert latest["age_seconds"] < 10


def test_resending_is_harmless(client, auth):
    body = [sample()]
    assert client.post("/api/samples", json=body, headers=auth).json() == {"stored": 1}
    assert client.post("/api/samples", json=body, headers=auth).json() == {"stored": 0}


@pytest.mark.parametrize("header", [{}, {"Authorization": "Bearer falsch"}])
def test_ingest_needs_token(client, header):
    assert client.post("/api/samples", json=[sample()], headers=header).status_code == 401
    assert client.get("/api/latest").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        [],
        [sample(cpu_percent=101)],
        [sample(mem_used=17 * 2**30)],
        [sample(ts=datetime(2026, 1, 1))],  # ohne Zeitzone
        [sample()] * 501,
    ],
)
def test_ingest_rejects_bad_values(client, auth, body):
    assert client.post("/api/samples", json=body, headers=auth).status_code == 422


def test_missing_temperature_is_allowed(client, auth):
    assert client.post("/api/samples", json=[sample(temp_c=None)], headers=auth).is_success
    assert client.get("/api/latest").json()["temp_c"] is None


@pytest.mark.parametrize(("range_", "count"), [("24h", 288), ("7d", 336), ("30d", 360)])
def test_history_covers_whole_range(client, auth, range_, count):
    client.post("/api/samples", json=[sample()], headers=auth)
    body = client.get("/api/history", params={"range": range_}).json()
    assert len(body["points"]) == count
    assert body["points"][-1]["cpu"] == 20.0


def test_history_rejects_unknown_range(client):
    assert client.get("/api/history", params={"range": "1y"}).status_code == 422


def test_healthz(client):
    assert client.get("/healthz").json() == {"status": "ok", "version": "dev"}


def test_healthz_reports_database_failure(client):
    class Broken:
        def execute(self, *_):
            raise OperationalError("SELECT 1", {}, Exception("weg"))

    app.dependency_overrides[get_session] = Broken
    try:
        assert client.get("/healthz").status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_page_is_served(client):
    assert "Homeserver" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200


def test_models_match_migrations(engine, alembic_config):
    command.check(alembic_config)
