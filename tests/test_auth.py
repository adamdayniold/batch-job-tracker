import pytest
from fastapi.testclient import TestClient

from app.main import app

ENDPOINTS = [
    ("POST", "/jobs"),
    ("GET", "/jobs"),
    ("POST", "/jobs/1/runs"),
    ("GET", "/jobs/1/runs"),
    ("PATCH", "/runs/1"),
    ("GET", "/runs/stale"),
]


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_missing_key_returns_401(method, path):
    assert TestClient(app).request(method, path).status_code == 401


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_wrong_key_returns_401(method, path):
    wrong = {"X-API-Key": "not-the-key"}
    assert TestClient(app).request(method, path, headers=wrong).status_code == 401


def test_correct_key_is_accepted(client):
    assert client.get("/jobs").status_code == 200


def test_health_needs_no_key():
    assert TestClient(app).get("/health").status_code == 200
