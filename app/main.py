from fastapi import FastAPI

app = FastAPI(title="job-run-tracker")


@app.get("/health")
def health():
    return {"status": "ok"}
