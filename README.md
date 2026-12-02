# job-run-tracker

![CI](https://github.com/adamdayniold/batch-job-tracker/actions/workflows/ci.yaml/badge.svg)

A small REST API for tracking scheduled batch job runs. A personal portfolio
project to practise backend skills: API design, SQL, testing and (later) CI/CD
and cloud basics. All job names and data are made up.

## Status

Work in progress. This README describes only what exists today.

**Working now**
- `GET /health`
- `POST /jobs` — register a job (name 1-100 chars, optional description).
  Returns 201, 409 if the name already exists, 422 on invalid input.
- `GET /jobs` — list all jobs, oldest first.
- `POST /jobs/{id}/runs` — start a run. Returns 201, 409 if that job already
  has a run in progress, 404 if the job does not exist.
- `PATCH /runs/{id}` — finish a run as `succeeded` or `failed`, with an
  optional `error_message`. Returns 409 if the run is already finished, 404 if
  it does not exist, 422 on an invalid status.
- `GET /jobs/{id}/runs` — run history, newest first. Filters: `status`,
  `started_after` (inclusive), `started_before` (exclusive). Pagination:
  `limit` (default 20, max 100) and `offset`.
- `GET /runs/stale` — runs still `running` after a timeout. Default timeout is
  `STALE_TIMEOUT_MINUTES` (60); override per request with `?older_than_minutes=`.
- API key required in the `X-API-Key` header on everything except
  `GET /health`. Missing or wrong key returns 401.
- PostgreSQL via Docker Compose, with `jobs` and `runs` tables created from
  `sql/schema.sql`.
- A `Dockerfile` for the API.
- GitHub Actions CI on every push and pull request: lint, tests against a
  PostgreSQL service, and a Docker image build.

- When a run is finished, an optional JSON report is saved to S3, and a
  failed run also sends an SQS alert. These use boto3 against the Floci local
  AWS emulator, and are off unless `REPORTS_BUCKET` / `ALERTS_QUEUE_NAME` are
  set. Integration tests for them run in CI against Floci.

**Not built yet**: the optional k3d / Helm / Flux deployment. The AWS code has
only been run against the Floci emulator, not real AWS.

## Run it locally

Requires Python 3.12+ and Docker.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env        # then set your own password and API key in .env
docker compose up -d        # starts PostgreSQL and creates the tables
uvicorn app.main:app --reload
```

Then open http://localhost:8000/docs for the interactive API docs. Use the
"Authorize" button there to enter your `API_KEY`.

Try the duplicate-run protection (replace `dev-key-123` with your `API_KEY`):

```bash
H='X-API-Key: dev-key-123'
curl -s -H "$H" -H 'Content-Type: application/json' \
  -d '{"name": "nightly-backup"}' localhost:8000/jobs
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "$H" localhost:8000/jobs/1/runs  # 201
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "$H" localhost:8000/jobs/1/runs  # 409
```

In `.env`, `POSTGRES_PASSWORD` and the password inside `DATABASE_URL` must
match. If the password contains special characters, percent-encode them in
`DATABASE_URL` (for example `@` becomes `%40`).

## Run it with Docker

Build the image and run it on the Compose network, so it can reach the
database by its service name `db`. The command reads your `.env` and builds
the in-container `DATABASE_URL` from it (the `localhost` one in `.env` would
not work inside a container):

```bash
docker build -t job-run-tracker .
docker compose up -d
(
  set -a; source .env; set +a
  docker run --rm -p 8000:8000 --network batch-job-tracker_default \
    -e DATABASE_URL="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}" \
    -e API_KEY="${API_KEY}" \
    job-run-tracker
)
```

The network name is the project folder name plus `_default`; check it with
`docker network ls` if you cloned the repo under a different name. If the
password contains special characters, percent-encode them (see above).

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

## Tests and checks

```bash
docker compose up -d        # the tests need the database and Floci running
pytest
ruff check .
ruff format --check .
```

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

## Decisions

- **Plain SQL via psycopg 3, not SQLAlchemy.** The SQL stays visible and
  explainable, and the duplicate-run protection is plain SQL.
- **Schema as a single `sql/schema.sql` script, not migrations.** Simple for a
  small project. Postgres only runs it on an empty volume, so a schema change
  means `docker compose down -v` and recreating the dev database.
- **Duplicate job names are rejected by the database's `UNIQUE` constraint**
  and turned into a 409, instead of checking first and then inserting. This is
  safe when two requests arrive at the same moment.
- **Database port is bound to `127.0.0.1` only**, so it is not reachable from
  other machines.
- **Duplicate runs are blocked by a partial unique index** on `runs (job_id)
  WHERE status = 'running'`, and the violation becomes a 409. Postgres decides,
  so two simultaneous starts cannot both succeed. Finished runs are not in the
  index, so a job can have any number of past runs.
- **Finishing a run is one atomic `UPDATE ... WHERE status = 'running'`.** If it
  matches no row, a second query tells 404 (no such run) from 409 (already
  finished). Two simultaneous finishes cannot both win.
- **Stale runs are detected, not cleaned up.** If a worker crashes, its run
  stays `running` and blocks that job's next run. `GET /runs/stale` finds such
  runs; there is no automatic fix yet. Staleness uses the database clock
  (`now()`), the same clock that wrote `started_at`.
- **One shared API key, compared with `secrets.compare_digest`** (constant
  time), applied once per router so new endpoints are protected by default.
  Missing or wrong key is 401. The key has no default, so the app will not
  start without `API_KEY` set.
- **CI loads `sql/schema.sql` with `psql`.** A PostgreSQL service container
  starts empty and, unlike the Compose setup, does not run the schema script on
  its own.
- **CI uses throwaway values** (`test`, `test-key`) for its database and API
  key, so no real secrets are in the repo or the workflow.
- **The container runs as a non-root user, and secrets only come in as
  environment variables.** `.env` is excluded from the image by
  `.dockerignore`.
- **S3 and SQS calls are best-effort and happen after the database commit.**
  The run is already finished in Postgres, so an AWS failure is logged and the
  request still returns 200. The cost is that Postgres and S3 can disagree. A
  transactional outbox (save the "to send" message in the same transaction and
  send it later) would fix that; it is not built.
- **AWS calls use short timeouts (2 s connect, 5 s read) and one attempt**, so
  an unreachable endpoint cannot hold up `PATCH /runs/{id}` for long.
- **S3 and SQS are optional and off by default.** With the settings unset the
  app, and the tests that do not target AWS, need no AWS at all.
- **The alert queue is configured by name, not URL.** A queue URL contains a
  host name that differs between a laptop and a container, so the URL is looked
  up with `get_queue_url` on each alert.
- **AWS credentials are passed to boto3 from the settings object.** `.env` is
  read into settings, not into the process environment, so boto3 would not see
  keys that only live in `.env`.
- **AWS integration tests run against Floci**, locally and in CI as a service
  container. Each test creates its own uniquely named bucket or queue, so
  tests cannot see each other's data.
- **The Floci image is pinned to 2.6.0 (not `latest`)** so an upstream release
  cannot break CI unexpectedly. Bump it deliberately.

## Limits

- One database connection per request, no connection pool.
- No migration history (see Decisions).
- The test fixture empties the `jobs` and `runs` tables in the database named
  in `DATABASE_URL`, so do not point it at data you care about.
- `GET /jobs` returns every job with no pagination. `GET /runs/stale` is also
  unpaginated.
- Run history uses `limit`/`offset`, which gets slower on deep pages and can
  shift if new runs arrive; keyset pagination would fix that.
- A single shared API key: no per-user keys, no rotation without a restart, no
  rate limiting.
- Stale runs are only reported; a crashed worker's run must be finished by hand
  with `PATCH /runs/{id}`.
- The Docker image has no healthcheck, and dependencies are reinstalled on any
  code change (no layer caching).
- CI builds the image but does not publish it anywhere, and there is no
  deployment step.
- No retries and no outbox: if S3 or SQS is down at the moment a run finishes,
  that report or alert is lost (it is only logged).
- The AWS calls are synchronous, so they add latency to `PATCH /runs/{id}`.
- Alerts are only sent when a run is finished as `failed` through the API. A
  crashed worker's stale run sends nothing.
- The app does not create the S3 bucket or SQS queue.
- The AWS code has only been run against the Floci emulator. The Floci image
  tag is `latest`, not pinned, so a new Floci release could change CI results.
