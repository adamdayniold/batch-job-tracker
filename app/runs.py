import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from app.db import get_conn
from app.schemas import RunOut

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