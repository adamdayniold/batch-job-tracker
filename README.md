# batch-job-tracker

![CI](https://github.com/adamdayniold/batch-job-tracker/actions/workflows/ci.yaml/badge.svg)

A small REST API for tracking scheduled batch job runs: which jobs exist, when
each run started and finished, and whether it succeeded. It refuses to start a
second run of a job while one is already in progress. A personal portfolio
project to practise backend skills (API design, SQL, testing, CI/CD and cloud
basics). All job names and data are made up.

**Stack:** Python 3.12, FastAPI, PostgreSQL (plain SQL via psycopg 3), pytest,
ruff, Docker, GitHub Actions. S3 and SQS through boto3, tested against the Floci
local AWS emulator.

## Highlights

- **Duplicate runs are blocked by the database, not by application code.** A
  partial unique index on `runs (job_id) WHERE status = 'running'` makes a
  second start return 409, even when two requests arrive at the same moment.
- **Finishing a run is one atomic `UPDATE`**, so finishing twice returns 409.
- **Crashed workers can be found.** `GET /runs/stale` lists runs still
  `running` after a timeout (default 60 minutes). Stale runs are detected, not
  cleaned up automatically.
- **CI on every push and pull request:** lint, tests against PostgreSQL and
  Floci service containers, and a Docker image build.
- **Optional S3 run reports and SQS failure alerts** via boto3, off unless
  `REPORTS_BUCKET` / `ALERTS_QUEUE_NAME` are set.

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

## Architecture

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

In `.env`, `POSTGRES_PASSWORD` and the password inside `DATABASE_URL` must
match. If the password contains special characters, percent-encode them in
`DATABASE_URL` (for example `@` becomes `%40`).

More setup (stale-run demo, running the API in Docker, S3/SQS with Floci) is in
[docs/running.md](docs/running.md).

## Tests and checks

```bash
docker compose up -d        # the tests need the database and Floci running
pytest
ruff check .
ruff format --check .
```

## CI

`.github/workflows/ci.yaml` runs on every push and pull request as three jobs:
lint, test (PostgreSQL 16 and Floci service containers) and build (only after
lint and test pass). I checked that it fails when it should: a deliberately
failing test on a throwaway branch turned the `test` run red, and reverting it
turned the run green again. Details in [docs/running.md](docs/running.md).

## Next steps

Not built; listed in the order I would do them:

- Run the S3 and SQS code once against real AWS (free tier, with a billing
  alert), instead of only the Floci emulator.
- Optional: deploy the container with Helm and Flux to a local k3d cluster.
- Close stale runs automatically, and send an alert for them. Today only a
  run failed through the API sends one.
- Replace best-effort S3/SQS calls with a transactional outbox, so a report or
  alert is not lost if AWS is down.

## More documentation

- [docs/design.md](docs/design.md): how the three key behaviours work, the
  design decisions and why, and the known limits.
- [docs/running.md](docs/running.md): the stale-run demo, running in Docker,
  S3/SQS with Floci, and CI details.

Licensed under the [MIT License](LICENSE).
