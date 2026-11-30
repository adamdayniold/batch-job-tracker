from datetime import datetime
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from app.aws import send_failure_alert, upload_run_report
from app.config import settings
from app.db import get_conn
from app.schemas import RunFinish, RunOut

router = APIRouter()


@router.post(
    "/jobs/{job_id}/runs", response_model=RunOut, status_code=status.HTTP_201_CREATED
)
def start_run(job_id: int, conn: psycopg.Connection = Depends(get_conn)):
    try:
        row = conn.execute(
            "INSERT INTO runs (job_id) VALUES (%s) "
            "RETURNING id, job_id, status, started_at, finished_at, error_message",
            (job_id,),
        ).fetchone()
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This job already has a run in progress",
        )
    except ForeignKeyViolation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    conn.commit()
    return row


@router.patch("/runs/{run_id}", response_model=RunOut)
def finish_run(
    run_id: int, body: RunFinish, conn: psycopg.Connection = Depends(get_conn)
):
    row = conn.execute(
        "UPDATE runs SET status = %s, finished_at = now(), error_message = %s "
        "WHERE id = %s AND status = 'running' "
        "RETURNING id, job_id, status, started_at, finished_at, error_message",
        (body.status, body.error_message, run_id),
    ).fetchone()
    if row is None:
        exists = conn.execute("SELECT 1 FROM runs WHERE id = %s", (run_id,)).fetchone()
        if exists is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
        raise HTTPException(status.HTTP_409_CONFLICT, "Run is already finished")
    conn.commit()
    upload_run_report(row)
    send_failure_alert(row)
    return row


@router.get("/jobs/{job_id}/runs", response_model=list[RunOut])
def list_runs(
    job_id: int,
    status_filter: Literal["running", "succeeded", "failed"] | None = Query(
        default=None, alias="status"
    ),
    started_after: datetime | None = None,
    started_before: datetime | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: psycopg.Connection = Depends(get_conn),
):
    if started_after and started_before and started_after >= started_before:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "started_after must be earlier than started_before",
        )
    job = conn.execute("SELECT 1 FROM jobs WHERE id = %s", (job_id,)).fetchone()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return conn.execute(
        "SELECT id, job_id, status, started_at, finished_at, error_message "
        "FROM runs WHERE job_id = %(job_id)s "
        "AND (%(status)s::text IS NULL OR status = %(status)s) "
        "AND (%(after)s::timestamptz IS NULL OR started_at >= %(after)s) "
        "AND (%(before)s::timestamptz IS NULL OR started_at < %(before)s) "
        "ORDER BY started_at DESC, id DESC LIMIT %(limit)s OFFSET %(offset)s",
        {
            "job_id": job_id,
            "status": status_filter,
            "after": started_after,
            "before": started_before,
            "limit": limit,
            "offset": offset,
        },
    ).fetchall()


@router.get("/runs/stale", response_model=list[RunOut])
def list_stale_runs(
    older_than_minutes: int | None = Query(default=None, ge=1),
    conn: psycopg.Connection = Depends(get_conn),
):
    if older_than_minutes is None:
        older_than_minutes = settings.stale_timeout_minutes
    return conn.execute(
        "SELECT id, job_id, status, started_at, finished_at, error_message "
        "FROM runs WHERE status = 'running' "
        "AND started_at < now() - make_interval(mins => %s) "
        "ORDER BY started_at, id",
        (older_than_minutes,),
    ).fetchall()
