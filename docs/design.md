# Design notes: how it works, decisions and limits

Background for [batch-job-tracker](../README.md). The README has the endpoint
table, the quick start and the architecture diagram.

## How it works

The three behaviours worth understanding. The "Decisions" section below covers
the other design choices.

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

### Correctness and data

- **Duplicate runs, finishing a run and stale runs:** explained once, in
  [How it works](#how-it-works) above.
- **Plain SQL via psycopg 3, not SQLAlchemy.** The SQL stays visible and
  explainable, and the duplicate-run protection is plain SQL.
- **Schema as a single `sql/schema.sql` script, not migrations.** Simple for a
  small project. Postgres only runs it on an empty volume, so a schema change
  means `docker compose down -v` and recreating the dev database.
- **Duplicate job names are rejected by the database's `UNIQUE` constraint**
  and turned into a 409, instead of checking first and then inserting. This is
  safe when two requests arrive at the same moment.

### Security

- **Database port is bound to `127.0.0.1` only**, so it is not reachable from
  other machines.
- **One shared API key, compared with `secrets.compare_digest`** (constant
  time), applied once per router so new endpoints are protected by default.
  Missing or wrong key is 401. The key has no default, so the app will not
  start without `API_KEY` set.
- **The container runs as a non-root user, and secrets only come in as
  environment variables.** `.env` is excluded from the image by
  `.dockerignore`.

### AWS integration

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

### CI and operations

- **CI loads `sql/schema.sql` with `psql`.** A PostgreSQL service container
  starts empty and, unlike the Compose setup, does not run the schema script on
  its own.
- **CI uses throwaway values** (`test`, `test-key`) for its database and API
  key, so no real secrets are in the repo or the workflow.
- **The Floci image is pinned to 2.6.0 (not `latest`)** so an upstream release
  cannot break CI unexpectedly. Bump it deliberately.

## Limits

### Data and API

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

### AWS

- No retries and no outbox: if S3 or SQS is down at the moment a run finishes,
  that report or alert is lost (it is only logged).
- The AWS calls are synchronous, so they add latency to `PATCH /runs/{id}`.
- Alerts are only sent when a run is finished as `failed` through the API. A
  crashed worker's stale run sends nothing.
- The app does not create the S3 bucket or SQS queue.
- The AWS code has only been run against the Floci emulator, not real AWS. The
  Floci image is pinned to 2.6.0, so upgrading it is a manual step.

### Operations

- The Docker image has no healthcheck, and dependencies are reinstalled on any
  code change (no layer caching).
- CI builds the image but does not publish it anywhere, and there is no
  deployment step.
