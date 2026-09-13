import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from footrealm_shared.health import build_health_router
from footrealm_shared.logging import configure_logging

from app.config import settings
from app.consumer import run_consumer
from app.routers.matches import router as matches_router
from app.routers.ws import router as ws_router

_consumer_task: asyncio.Task | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _consumer_task
    configure_logging("match-service")
    _consumer_task = asyncio.create_task(run_consumer())
    yield
    if _consumer_task is not None:
        _consumer_task.cancel()


app = FastAPI(title="match-service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(build_health_router("match-service"))
app.include_router(matches_router)
app.include_router(ws_router)
