import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


@pytest.fixture
def client():
    with psycopg.connect(settings.database_url) as conn:
        conn.execute("TRUNCATE runs, jobs RESTART IDENTITY")
    return TestClient(app, headers={"X-API-Key": settings.api_key})
