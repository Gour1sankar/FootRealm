from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from footrealm_shared.health import build_health_router
from footrealm_shared.logging import configure_logging

from app.config import settings
from app.routers.chatbot import router as chatbot_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging("chatbot-service")
    yield


app = FastAPI(title="chatbot-service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(build_health_router("chatbot-service"))
app.include_router(chatbot_router)
