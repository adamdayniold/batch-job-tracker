import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import ForeignKeyViolation, UniqueViolation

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
    return row
