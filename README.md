# batch-job-tracker

![CI](https://github.com/adamdayniold/batch-job-tracker/actions/workflows/ci.yaml/badge.svg)

A small REST API for tracking scheduled batch job runs: which jobs exist, when
each run started and finished, and whether it succeeded. It refuses to start a
second run of a job while one is already in progress. A personal portfolio
project to practise backend skills (API design, SQL, testing, CI/CD and cloud
basics). All job names and data are made up.

**Stack:** Python 3.12, FastAPI, PostgreSQL (plain SQL via psycopg 3), pytest,
ruff, Docker, GitHub Actions. S3 and SQS through boto3, run against the Floci
local AWS emulator.

## What it does

Every endpoint except `GET /health` needs an `X-API-Key` header (missing or
wrong key returns 401).

| Endpoint | What it does | Success | Errors |
|---|---|---|---|
| `GET /health` | Health check, no API key needed | 200 | |
| `POST /jobs` | Register a job (name 1-100 chars, optional description) | 201 | 409 name exists, 422 invalid input |
| `GET /jobs` | List all jobs, oldest first | 200 | |
| `POST /jobs/{id}/runs` | Start a run | 201 | 404 no such job, 409 a run is already in progress |
| `PATCH /runs/{id}` | Finish a run as `succeeded` or `failed`, with optional `error_message` | 200 | 404 no such run, 409 already finished, 422 invalid status |
| `GET /jobs/{id}/runs` | Run history, newest first. Filters: `status`, `started_after` (inclusive), `started_before` (exclusive). Pagination: `limit` (default 20, max 100), `offset` | 200 | |
| `GET /runs/stale` | Runs still `running` after a timeout. Default is `STALE_TIMEOUT_MINUTES` (60); override with `?older_than_minutes=` | 200 | |

Also built:
- PostgreSQL via Docker Compose, with `jobs` and `runs` tables created from
  `sql/schema.sql`.
- A `Dockerfile` for the API.
- GitHub Actions CI on every push and pull request: lint, tests against a
  PostgreSQL service and Floci, and a Docker image build.
- When a run is finished, an optional JSON report is saved to S3, and a failed
  run also sends an SQS alert. Both are off unless `REPORTS_BUCKET` /
  `ALERTS_QUEUE_NAME` are set (details below).

**Not built yet:** the optional k3d / Helm / Flux deployment. The AWS code has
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

Try the main flow (replace `dev-key-123` with your `API_KEY`; the ids assume a
fresh database):

```bash
H='X-API-Key: dev-key-123'
curl -s -H "$H" -H 'Content-Type: application/json' \
  -d '{"name": "nightly-backup"}' localhost:8000/jobs                              # register a job
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "$H" localhost:8000/jobs/1/runs  # 201: run started
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "$H" localhost:8000/jobs/1/runs  # 409: already running
curl -s -X PATCH -H "$H" -H 'Content-Type: application/json' \
  -d '{"status": "failed", "error_message": "disk full"}' localhost:8000/runs/1      # finish it
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H "$H" localhost:8000/jobs/1/runs  # 201: allowed again
curl -s -H "$H" localhost:8000/jobs/1/runs                                           # history, newest first
```

Run ids are not consecutive: the rejected 409 insert still uses up an id, so
the second run above is `3`, not `2`. This is normal for Postgres.

To see a stale run, leave the last run unfinished for over a minute, then
list runs older than one minute:

```bash
curl -s -H "$H" 'localhost:8000/runs/stale?older_than_minutes=1'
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

## How it works

### Architecture

```mermaid
flowchart LR
    client["Client<br/>(curl or /docs)"]

    subgraph api["FastAPI app (Docker)"]
        key["API key check<br/>X-API-Key"]
        routes["Routes<br/>jobs, runs, stale"]
        key --> routes
    end

    db[("PostgreSQL<br/>jobs, runs")]

    subgraph floci["Floci (local AWS emulator)"]
        s3["S3 bucket<br/>reports/job_id/run_id.json"]
        sqs["SQS queue<br/>failure alerts"]
    end

    client -->|HTTP| key
    routes -->|"SQL (psycopg)"| db
    routes -.->|"after commit: report"| s3
    routes -.->|"after commit: failed runs only"| sqs
```

Solid arrows always happen. Dashed arrows are optional (off unless
`REPORTS_BUCKET` / `ALERTS_QUEUE_NAME` are set) and best-effort: they run
after the database commit, and a failure is logged, not returned to the
caller.

### The three behaviours worth understanding

The "Decisions" section below has the full reasoning.

**Why a second start returns 409.** The `runs` table has a partial unique
index: `UNIQUE (job_id) WHERE status = 'running'`. Only in-progress runs are
in the index, so each job can have at most one `running` row, but any number
of finished ones. `POST /jobs/{id}/runs` just inserts, and if Postgres
rejects the insert the API turns that into a 409. There is no "check, then
insert" step in the code, so two requests arriving at the same moment cannot
both succeed. The database decides, not the application.

**Finishing a run.** `PATCH /runs/{id}` is one statement:
`UPDATE ... WHERE id = ... AND status = 'running'`. If it changes a row, the
run is finished. If it changes nothing, a second query tells "no such run"
(404) from "already finished" (409). Two simultaneous finishes cannot both
win, because only one `UPDATE` can match the `running` row. A table `CHECK`
also guarantees that `finished_at` is set exactly when the status is not
`running`.

**What happens if a worker crashes.** The run stays `running` forever, and
because of the unique index that blocks the job's next run. The API does not
fix this by itself. `GET /runs/stale` lists runs that have been `running`
longer than a timeout (default 60 minutes, set by `STALE_TIMEOUT_MINUTES`),
using the database clock (`now()`), the same clock that wrote `started_at`.
Someone, or a monitoring script, then closes the run with
`PATCH /runs/{id}` as `failed`. Automatic cleanup is not built.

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

## Next steps

Not built; listed in the order I would do them:

- Run the S3 and SQS code once against real AWS (free tier, with a billing
  alert), instead of only the Floci emulator.
- Optional: deploy the container with Helm and Flux to a local k3d cluster.
- Close stale runs automatically, and send an alert for them. Today only a
  run failed through the API sends one.
- Replace best-effort S3/SQS calls with a transactional outbox, so a report or
  alert is not lost if AWS is down.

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
- The AWS code has only been run against the Floci emulator, not real AWS. The
  Floci image is pinned to 2.6.0, so upgrading it is a manual step.
