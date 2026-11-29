import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import UniqueViolation

from app.db import get_conn
from app.schemas import JobCreate, JobOut

router = APIRouter()


@router.post("/jobs", response_model=JobOut, status_code=status.HTTP_201_CREATED)
def create_job(job: JobCreate, conn: psycopg.Connection = Depends(get_conn)):
    try:
        row = conn.execute(
            "INSERT INTO jobs (name, description) VALUES (%s, %s) "
            "RETURNING id, name, description, created_at",
            (job.name, job.description),
        ).fetchone()
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A job with this name already exists",
        )
    conn.commit()
    return row


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(conn: psycopg.Connection = Depends(get_conn)):
    return conn.execute(
        "SELECT id, name, description, created_at FROM jobs ORDER BY id"
    ).fetchall()
