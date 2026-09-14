import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from footrealm_shared.health import build_health_router
from footrealm_shared.logging import configure_logging

from app.config import settings
from app.consumer import run_consumer
from app.routers.notifications import router as notifications_router
from app.routers.ws import router as ws_router
from app.scheduler import scheduler
from app.social_club_listener import run_listener

_match_consumer_task: asyncio.Task | None = None
_social_club_task: asyncio.Task | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _match_consumer_task, _social_club_task
    configure_logging("notification-service")
    scheduler.start()
    _match_consumer_task = asyncio.create_task(run_consumer())
    _social_club_task = asyncio.create_task(run_listener())
    yield
    if _match_consumer_task is not None:
        _match_consumer_task.cancel()
    if _social_club_task is not None:
        _social_club_task.cancel()
    scheduler.shutdown(wait=False)


app = FastAPI(title="notification-service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(build_health_router("notification-service"))
app.include_router(notifications_router)
app.include_router(ws_router)
