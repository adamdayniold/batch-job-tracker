def test_create_job(client):
    response = client.post(
        "/jobs",
        json={"name": "nightly-backup", "description": "Dummy backup job"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["name"] == "nightly-backup"
    assert body["description"] == "Dummy backup job"
    assert "created_at" in body


def test_create_job_duplicate_name_returns_409(client):
    payload = {"name": "nightly-backup"}
    assert client.post("/jobs", json=payload).status_code == 201
    assert client.post("/jobs", json=payload).status_code == 409


def test_create_job_blank_name_returns_422(client):
    response = client.post("/jobs", json={"name": "   "})
    assert response.status_code == 422
