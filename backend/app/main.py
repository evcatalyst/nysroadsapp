from fastapi import FastAPI

from app.api.v1 import router as v1_router

app = FastAPI(title="NYS Roads Legal Notifications API")

app.include_router(v1_router, prefix="/v1")


@app.get("/health")
def health() -> dict:
    return {"ok": True}
