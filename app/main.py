from fastapi import Depends, FastAPI

from app.auth import require_api_key
from app.jobs import router as jobs_router
from app.runs import router as runs_router

app = FastAPI(title="batch-job-tracker")
app.include_router(jobs_router, dependencies=[Depends(require_api_key)])
app.include_router(runs_router, dependencies=[Depends(require_api_key)])


@app.get("/health")
def health():
    return {"status": "ok"}
