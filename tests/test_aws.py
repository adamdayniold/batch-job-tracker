import json
import uuid

import pytest

from app.aws import aws_client
from app.config import settings


@pytest.fixture
def s3_bucket(monkeypatch):
    bucket = f"test-reports-{uuid.uuid4().hex[:8]}"
    aws_client("s3").create_bucket(Bucket=bucket)
    monkeypatch.setattr(settings, "reports_bucket", bucket)
    return bucket


def start_run(client):
    job_id = client.post("/jobs", json={"name": "nightly-backup"}).json()["id"]
    return job_id, client.post(f"/jobs/{job_id}/runs").json()["id"]


def test_finishing_a_run_uploads_a_report(client, s3_bucket):
    job_id, run_id = start_run(client)
    client.patch(f"/runs/{run_id}", json={"status": "succeeded"})

    obj = aws_client("s3").get_object(
        Bucket=s3_bucket, Key=f"reports/{job_id}/{run_id}.json"
    )
    report = json.loads(obj["Body"].read())
    assert report["id"] == run_id
    assert report["job_id"] == job_id
    assert report["status"] == "succeeded"


def test_finish_still_succeeds_when_s3_is_unreachable(client, monkeypatch):
    monkeypatch.setattr(settings, "reports_bucket", "any-bucket")
    monkeypatch.setattr(settings, "aws_endpoint_url", "http://localhost:1")
    job_id, run_id = start_run(client)

    response = client.patch(f"/runs/{run_id}", json={"status": "succeeded"})

    assert response.status_code == 200
    history = client.get(f"/jobs/{job_id}/runs").json()
    assert history[0]["status"] == "succeeded"


@pytest.fixture
def alerts_queue(monkeypatch):
    name = f"test-alerts-{uuid.uuid4().hex[:8]}"
    queue_url = aws_client("sqs").create_queue(QueueName=name)["QueueUrl"]
    monkeypatch.setattr(settings, "alerts_queue_name", name)
    return queue_url


def receive_messages(queue_url):
    response = aws_client("sqs").receive_message(
        QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=1
    )
    return response.get("Messages", [])


def test_failed_run_sends_an_alert(client, alerts_queue):
    job_id, run_id = start_run(client)
    client.patch(
        f"/runs/{run_id}", json={"status": "failed", "error_message": "disk full"}
    )

    messages = receive_messages(alerts_queue)

    assert len(messages) == 1
    alert = json.loads(messages[0]["Body"])
    assert alert["id"] == run_id
    assert alert["status"] == "failed"
    assert alert["error_message"] == "disk full"


def test_succeeded_run_sends_no_alert(client, alerts_queue):
    _, run_id = start_run(client)
    client.patch(f"/runs/{run_id}", json={"status": "succeeded"})

    assert receive_messages(alerts_queue) == []


def test_finish_still_succeeds_when_sqs_is_unreachable(client, monkeypatch):
    monkeypatch.setattr(settings, "alerts_queue_name", "any-queue")
    monkeypatch.setattr(settings, "aws_endpoint_url", "http://localhost:1")
    _, run_id = start_run(client)

    response = client.patch(f"/runs/{run_id}", json={"status": "failed"})

    assert response.status_code == 200
