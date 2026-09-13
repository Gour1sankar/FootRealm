import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from footrealm_shared.health import build_health_router
from footrealm_shared.logging import configure_logging
from sqlalchemy import select

from app.baseline_model import MODEL_VERSION
from app.config import settings
from app.consumer import run_consumer
from app.db import async_session
from app.models import ModelRegistry
from app.routers.winprob import router as winprob_router

_consumer_task: asyncio.Task | None = None


async def _ensure_model_registry_row() -> None:
    """Records the active model in `model_registry` — CLAUDE.md §6 — even
    though this baseline is a heuristic, not a trained artifact, so the
    table's shape and the "look up the active model" pattern stay the same
    once a real trained model replaces it."""
    async with async_session() as session:
        result = await session.execute(select(ModelRegistry).where(ModelRegistry.version == MODEL_VERSION))
        if result.scalar_one_or_none() is None:
            session.add(
                ModelRegistry(
                    version=MODEL_VERSION,
                    trained_at=datetime.now(timezone.utc),
                    metrics={"note": "closed-form heuristic, not trained — see app/baseline_model.py"},
                    artifact_uri=None,
                    active=True,
                )
            )
            await session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _consumer_task
    configure_logging("winprob-service")
    await _ensure_model_registry_row()
    _consumer_task = asyncio.create_task(run_consumer())
    yield
    if _consumer_task is not None:
        _consumer_task.cancel()


app = FastAPI(title="winprob-service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(build_health_router("winprob-service"))
app.include_router(winprob_router)
