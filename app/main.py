from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import documents, patients, xray
from app.config import settings
from app.database.db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)

app.include_router(documents.router)
app.include_router(patients.router)
app.include_router(xray.router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
