from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from amo_data.config import get_settings
from amo_data.db import database
from amo_data.routes import router
from amo_data.write_routes import router as write_router
from amo_data.schedule_routes import router as schedule_router
from amo_data.job_routes import router as job_router
from amo_data.verification_routes import router as verification_router
from amo_data.life_history_routes import router as life_history_router
from amo_data.life_history_evidence_routes import router as life_history_evidence_router
from amo_data.world_routes import router as world_router
from amo_data.local_knowledge_routes import router as local_knowledge_router
from amo_data.local_semantic_routes import router as local_semantic_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await database.connect()
    try:
        yield
    finally:
        await database.close()


app = FastAPI(
    title="Amo Cognitive Data API",
    version="0.1.0",
    description="Shared data plane for all five Amo plugins; not a plugin itself.",
    lifespan=lifespan,
)
app.include_router(router)
app.include_router(write_router)
app.include_router(schedule_router)
app.include_router(job_router)
app.include_router(verification_router)
app.include_router(life_history_router)
app.include_router(life_history_evidence_router)
app.include_router(world_router)
app.include_router(local_knowledge_router)
app.include_router(local_semantic_router)


@app.get("/health/live", tags=["operations"])
async def live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready", tags=["operations"])
async def ready() -> dict[str, str]:
    if not await database.ping():
        raise HTTPException(status_code=503, detail="database_unavailable")
    return {"status": "ready"}


@app.get("/", tags=["operations"])
async def root() -> dict[str, str]:
    settings = get_settings()
    return {"service": "amo-cognitive-data", "environment": settings.env}
