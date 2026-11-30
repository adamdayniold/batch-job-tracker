import psycopg

from app.config import settings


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


def finish_new_run(client, job_id, status):
    run_id = start_run(client, job_id)
    client.patch(f"/runs/{run_id}", json={"status": status})
    return run_id


def test_list_runs_newest_first(client):
    job_id = make_job(client)
    first = finish_new_run(client, job_id, "succeeded")
    second = finish_new_run(client, job_id, "failed")
    response = client.get(f"/jobs/{job_id}/runs")
    assert response.status_code == 200
    assert [r["id"] for r in response.json()] == [second, first]


def test_list_runs_filter_by_status(client):
    job_id = make_job(client)
    finish_new_run(client, job_id, "succeeded")
    failed = finish_new_run(client, job_id, "failed")
    response = client.get(f"/jobs/{job_id}/runs", params={"status": "failed"})
    assert [r["id"] for r in response.json()] == [failed]


def test_list_runs_filter_by_date_range(client):
    job_id = make_job(client)
    finish_new_run(client, job_id, "succeeded")
    after_past = client.get(
        f"/jobs/{job_id}/runs", params={"started_after": "2000-01-01T00:00:00Z"}
    )
    before_past = client.get(
        f"/jobs/{job_id}/runs", params={"started_before": "2000-01-01T00:00:00Z"}
    )
    assert len(after_past.json()) == 1
    assert before_past.json() == []


def test_list_runs_pagination(client):
    job_id = make_job(client)
    ids = [finish_new_run(client, job_id, "succeeded") for _ in range(3)]
    page1 = client.get(f"/jobs/{job_id}/runs", params={"limit": 2}).json()
    page2 = client.get(f"/jobs/{job_id}/runs", params={"limit": 2, "offset": 2}).json()
    assert [r["id"] for r in page1] == [ids[2], ids[1]]
    assert [r["id"] for r in page2] == [ids[0]]


def test_list_runs_unknown_job_returns_404(client):
    assert client.get("/jobs/999/runs").status_code == 404


def test_list_runs_bad_input_returns_422(client):
    job_id = make_job(client)
    url = f"/jobs/{job_id}/runs"
    assert client.get(url, params={"limit": 0}).status_code == 422
    assert client.get(url, params={"status": "sucess"}).status_code == 422
    bad_range = {
        "started_after": "2026-02-01T00:00:00Z",
        "started_before": "2026-01-01T00:00:00Z",
    }
    assert client.get(url, params=bad_range).status_code == 422


def backdate_run(run_id, minutes):
    with psycopg.connect(settings.database_url) as conn:
        conn.execute(
            "UPDATE runs SET started_at = now() - make_interval(mins => %s) "
            "WHERE id = %s",
            (minutes, run_id),
        )


def test_stale_lists_old_running_run(client):
    run_id = start_run(client, make_job(client))
    backdate_run(run_id, settings.stale_timeout_minutes + 5)
    response = client.get("/runs/stale")
    assert response.status_code == 200
    assert [r["id"] for r in response.json()] == [run_id]


def test_stale_ignores_fresh_run(client):
    start_run(client, make_job(client))
    assert client.get("/runs/stale").json() == []


def test_stale_ignores_finished_run(client):
    run_id = start_run(client, make_job(client))
    backdate_run(run_id, settings.stale_timeout_minutes + 5)
    client.patch(f"/runs/{run_id}", json={"status": "succeeded"})
    assert client.get("/runs/stale").json() == []


def test_stale_timeout_can_be_overridden(client):
    run_id = start_run(client, make_job(client))
    backdate_run(run_id, 30)
    short = client.get("/runs/stale", params={"older_than_minutes": 10})
    long = client.get("/runs/stale", params={"older_than_minutes": 1000})
    assert [r["id"] for r in short.json()] == [run_id]
    assert long.json() == []


def test_stale_bad_input_returns_422(client):
    assert (
        client.get("/runs/stale", params={"older_than_minutes": 0}).status_code == 422
    )
