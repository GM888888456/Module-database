from contextlib import asynccontextmanager

from fastapi import FastAPI

from amo_data.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Database pool and workers are wired in the database/API implementation phase.
    yield


app = FastAPI(
    title="Amo Cognitive Data API",
    version="0.1.0",
    description="Shared data plane for all five Amo plugins; not a plugin itself.",
    lifespan=lifespan,
)


@app.get("/health/live", tags=["operations"])
async def live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready", tags=["operations"])
async def ready() -> dict[str, str]:
    # Readiness must include a real database check before production deployment.
    return {"status": "not_ready", "reason": "database_pool_not_configured"}


@app.get("/", tags=["operations"])
async def root() -> dict[str, str]:
    settings = get_settings()
    return {"service": "amo-cognitive-data", "environment": settings.env}
