def make_job(client, name="nightly-backup"):
    return client.post("/jobs", json={"name": name}).json()["id"]


def test_start_run(client):
    job_id = make_job(client)
    response = client.post(f"/jobs/{job_id}/runs")
    assert response.status_code == 201
    body = response.json()
    assert body["job_id"] == job_id
    assert body["status"] == "running"
    assert body["finished_at"] is None


def test_start_run_twice_returns_409(client):
    job_id = make_job(client)
    assert client.post(f"/jobs/{job_id}/runs").status_code == 201
    assert client.post(f"/jobs/{job_id}/runs").status_code == 409


def test_start_run_different_jobs_both_allowed(client):
    a = make_job(client, "job-a")
    b = make_job(client, "job-b")
    assert client.post(f"/jobs/{a}/runs").status_code == 201
    assert client.post(f"/jobs/{b}/runs").status_code == 201


def test_start_run_unknown_job_returns_404(client):
    assert client.post("/jobs/999/runs").status_code == 404