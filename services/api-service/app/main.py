"""api-service — the consolidated backend (CLAUDE.md §9): auth, ingestion,
match, winprob, social, club, chat, and notification, merged into one
FastAPI app / one container. Each module keeps its own database connection,
router (mounted at its original prefix, so nginx's routing rules didn't
need to change — see gateway/nginx/conf.d/routes.conf) and background
tasks; this file just wires them all into one process.

chatbot-service stays a separate container (heavy ML deps — see
docs/adr/ for the reasoning) and is unaffected by this file.
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from footrealm_shared.health import build_health_router
from footrealm_shared.logging import configure_logging

from app.shared_config import shared_settings

from app.auth import security as auth_security
from app.auth.routers.auth import router as auth_router

from app.ingestion.config import settings as ingestion_settings
from app.ingestion.routers.ingestion import router as ingestion_router
from app.ingestion.runner import runner as ingestion_runner

from app.match.consumer import run_consumer as run_match_consumer
from app.match.routers.matches import router as matches_router
from app.match.routers.ws import router as match_ws_router

from app.winprob.consumer import run_consumer as run_winprob_consumer
from app.winprob.model_loader import warm_up as warm_up_winprob_model
from app.winprob.routers.winprob import router as winprob_router

from app.social.routers.social import router as social_router

from app.club.routers.clubs import router as clubs_router

from app.chat.consumer import run_consumer as run_chat_consumer
from app.chat.db import ensure_indexes as ensure_chat_indexes
from app.chat.routers.chat import router as chat_router
from app.chat.routers.ws import router as chat_ws_router

from app.notification.consumer import run_consumer as run_notification_consumer
from app.notification.routers.notifications import router as notifications_router
from app.notification.routers.ws import router as notification_ws_router
from app.notification.scheduler import scheduler as notification_scheduler
from app.notification.social_club_listener import run_listener as run_social_club_listener

_background_tasks: list[asyncio.Task] = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging("api-service")

    auth_security.init_keys()
    await ensure_chat_indexes()
    await warm_up_winprob_model()

    notification_scheduler.start()

    # A real live-data feed should just always be running — unlike the
    # mock provider's scripted timeline (deliberately never auto-started,
    # CLAUDE.md §3, so a --reload restart doesn't silently replay it),
    # there's no "replay" concern for a provider that's continuously
    # polling real, currently-live matches.
    if ingestion_settings.provider != "mock":
        ingestion_runner.start()

    # Each of these keeps the exact consumer-group name it had as a
    # separate service (CLAUDE.md §4) — four independent consumer groups
    # on stream:match-events, now as asyncio tasks in one process instead
    # of four processes, with the same at-least-once fan-out semantics.
    _background_tasks.extend(
        [
            asyncio.create_task(run_match_consumer()),
            asyncio.create_task(run_winprob_consumer()),
            asyncio.create_task(run_chat_consumer()),
            asyncio.create_task(run_notification_consumer()),
            asyncio.create_task(run_social_club_listener()),
        ]
    )

    yield

    for task in _background_tasks:
        task.cancel()
    notification_scheduler.shutdown(wait=False)


app = FastAPI(title="api-service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[shared_settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(build_health_router("api-service"))
app.include_router(auth_router)
app.include_router(ingestion_router)
app.include_router(matches_router)
app.include_router(match_ws_router)
app.include_router(winprob_router)
app.include_router(social_router)
app.include_router(clubs_router)
app.include_router(chat_router)
app.include_router(chat_ws_router)
app.include_router(notifications_router)
app.include_router(notification_ws_router)
