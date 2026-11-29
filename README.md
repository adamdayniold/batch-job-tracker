# job-run-tracker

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
- PostgreSQL via Docker Compose, with `jobs` and `runs` tables created from
  `sql/schema.sql`.

**Not built yet**: starting and finishing runs, duplicate-run protection (409),
run history, stale-run detection, API key check, CI, cloud (S3/SQS) parts.

## Run it locally

Requires Python 3.12+ and Docker.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env        # then set your own password in .env
docker compose up -d        # starts PostgreSQL and creates the tables
uvicorn app.main:app --reload
```

Then open http://localhost:8000/docs for the interactive API docs.

In `.env`, `POSTGRES_PASSWORD` and the password inside `DATABASE_URL` must
match. If the password contains special characters, percent-encode them in
`DATABASE_URL` (for example `@` becomes `%40`).

## Tests and checks

```bash
docker compose up -d        # the tests need the database running
pytest
ruff check .
ruff format --check .
```

## Decisions

- **Plain SQL via psycopg 3, not SQLAlchemy.** The SQL stays visible and
  explainable, and the duplicate-run protection (planned) is plain SQL.
- **Schema as a single `sql/schema.sql` script, not migrations.** Simple for a
  small project. Postgres only runs it on an empty volume, so a schema change
  means `docker compose down -v` and recreating the dev database.
- **Duplicate job names are rejected by the database's `UNIQUE` constraint**
  and turned into a 409, instead of checking first and then inserting. This is
  safe when two requests arrive at the same moment.
- **Database port is bound to `127.0.0.1` only**, so it is not reachable from
  other machines.

## Limits

- One database connection per request, no connection pool.
- No migration history (see Decisions).
- The test fixture empties the `jobs` and `runs` tables in the database named
  in `DATABASE_URL`, so do not point it at data you care about.
- `GET /jobs` returns every job with no pagination.
