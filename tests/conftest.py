import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://metrics:metrics@127.0.0.1:55432/metrics_test"
)
# Die Tests leeren die Tabelle. Deshalb laufen sie nie gegen eine normale Datenbank.
if not (make_url(TEST_URL).database or "").endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL muss auf eine Datenbank mit der Endung _test zeigen")
TOKEN = "test-token-nur-fuer-tests"
os.environ.update(DATABASE_URL=TEST_URL, INGEST_TOKEN=TOKEN)

from fastapi.testclient import TestClient  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def alembic_config():
    return Config("alembic.ini")


@pytest.fixture(scope="session")
def engine(alembic_config):
    url = make_url(TEST_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    command.upgrade(alembic_config, "head")
    yield get_engine()
    get_engine().dispose()


@pytest.fixture
def db(engine):
    with Session(engine) as session:
        session.execute(text("TRUNCATE samples"))
        session.commit()
        yield session


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {TOKEN}"}
