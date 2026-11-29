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


def test_list_jobs_empty(client):
    response = client.get("/jobs")
    assert response.status_code == 200
    assert response.json() == []


def test_list_jobs_returns_created_jobs_in_order(client):
    client.post("/jobs", json={"name": "nightly-backup"})
    client.post("/jobs", json={"name": "weekly-report"})

    response = client.get("/jobs")

    assert response.status_code == 200
    names = [job["name"] for job in response.json()]
    assert names == ["nightly-backup", "weekly-report"]


def test_jobs_rejects_delete(client):
    response = client.delete("/jobs")
    assert response.status_code == 405
