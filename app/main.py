from fastapi import FastAPI

from app.jobs import router as jobs_router

app = FastAPI(title="job-run-tracker")
app.include_router(jobs_router)


@app.get("/health")
def health():
    return {"status": "ok"}
