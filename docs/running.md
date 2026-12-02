# Running, testing and CI details

The longer setup instructions for [batch-job-tracker](../README.md). The quick
start (local run and the main curl flow) is in the README.

## Seeing a stale run

This continues the quick start in the README, where the `H` header variable is
set.

To see a stale run, leave the last run unfinished for over a minute, then
list runs older than one minute:

```bash
curl -s -H "$H" 'localhost:8000/runs/stale?older_than_minutes=1'
```

## Run it with Docker

Build the image and run it on the Compose network, so it can reach the
database by its service name `db`. The command reads your `.env` and builds
the in-container `DATABASE_URL` from it (the `localhost` one in `.env` would
not work inside a container):

```bash
docker build -t batch-job-tracker .
docker compose up -d
(
  set -a; source .env; set +a
  docker run --rm -p 8000:8000 --network batch-job-tracker_default \
    -e DATABASE_URL="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}" \
    -e API_KEY="${API_KEY}" \
    batch-job-tracker
)
```

The network name is the project folder name plus `_default`; check it with
`docker network ls` if you cloned the repo under a different name. If the
password contains special characters, percent-encode them (see the README quick start).

## S3 reports and SQS alerts (Floci)

When `PATCH /runs/{id}` finishes a run:

- If `REPORTS_BUCKET` is set, the run is saved as JSON at
  `reports/{job_id}/{run_id}.json` in that S3 bucket.
- If `ALERTS_QUEUE_NAME` is set and the run finished as `failed`, the run JSON
  (including `error_message`) is sent to that SQS queue.

Both are off unless set. They run against [Floci](https://github.com/floci-io/floci),
a local AWS emulator that `docker compose up -d` starts on `localhost:4566`.
In `.env`:

```
AWS_ENDPOINT_URL=http://localhost:4566
AWS_ACCESS_KEY_ID=test
AWS_SECRET_ACCESS_KEY=test
REPORTS_BUCKET=job-run-reports
ALERTS_QUEUE_NAME=job-run-alerts
```

The app does not create the bucket or queue, so create them once:

```bash
python -c "
from app.aws import aws_client
aws_client('s3').create_bucket(Bucket='job-run-reports')
aws_client('sqs').create_queue(QueueName='job-run-alerts')
"
```

The `test` keys are placeholders for the emulator, not real credentials.

## CI

`.github/workflows/ci.yaml` runs on every push and pull request, as three jobs:

- **lint**: `ruff check` and `ruff format --check`.
- **test**: starts PostgreSQL 16 and Floci service containers, loads
  `sql/schema.sql` with `psql`, waits for Floci to accept connections, then
  runs `pytest` (including the S3 and SQS tests).
- **build**: builds the Docker image. It only starts once `lint` and `test`
  have passed.

I checked that it fails when it should: a deliberately failing test on a
throwaway branch turned the `test` run red, and reverting it turned the run
green again.

