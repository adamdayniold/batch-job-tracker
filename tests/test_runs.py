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


def start_run(client, job_id):
    return client.post(f"/jobs/{job_id}/runs").json()["id"]


def test_finish_run_succeeded(client):
    run_id = start_run(client, make_job(client))
    response = client.patch(f"/runs/{run_id}", json={"status": "succeeded"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["finished_at"] is not None
    assert body["error_message"] is None


def test_finish_run_failed_with_error_message(client):
    run_id = start_run(client, make_job(client))
    response = client.patch(
        f"/runs/{run_id}", json={"status": "failed", "error_message": "disk full"}
    )
    assert response.status_code == 200
    assert response.json()["error_message"] == "disk full"


def test_finish_run_twice_returns_409(client):
    run_id = start_run(client, make_job(client))
    assert (
        client.patch(f"/runs/{run_id}", json={"status": "succeeded"}).status_code == 200
    )
    assert client.patch(f"/runs/{run_id}", json={"status": "failed"}).status_code == 409


def test_finish_run_unknown_run_returns_404(client):
    assert client.patch("/runs/999", json={"status": "succeeded"}).status_code == 404


def test_finish_run_invalid_status_returns_422(client):
    run_id = start_run(client, make_job(client))
    assert (
        client.patch(f"/runs/{run_id}", json={"status": "running"}).status_code == 422
    )


def test_can_start_new_run_after_finishing(client):
    job_id = make_job(client)
    run_id = start_run(client, job_id)
    client.patch(f"/runs/{run_id}", json={"status": "succeeded"})
    assert client.post(f"/jobs/{job_id}/runs").status_code == 201
