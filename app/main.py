from fastapi import FastAPI

from app.jobs import router as jobs_router
from app.runs import router as runs_router

app = FastAPI(title="job-run-tracker")
app.include_router(jobs_router)
app.include_router(runs_router)


@app.get("/health")
def health():
    return {"status": "ok"}
