import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from footrealm_shared.health import build_health_router
from footrealm_shared.logging import configure_logging

from app.config import settings
from app.providers.embedding_minilm import warm_up as warm_up_embedding_model
from app.providers.llm_gemini import shutdown as shutdown_gemini_client
from app.providers.llm_gemini import startup as start_gemini_client
from app.reranker import warm_up as warm_up_rerank_model
from app.routers.chatbot import router as chatbot_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging("chatbot-service")
    # Load both ML models (MiniLM embeddings, cross-encoder re-ranker) at
    # startup rather than lazily on the first real query — CLAUDE.md §6
    # established this "load into memory at startup" pattern for
    # winprob-service's model already. Without it, a cold container's
    # first real user question stalls for the full HuggingFace Hub
    # resolve + model load (~20-30s observed), not just the compute.
    await asyncio.to_thread(warm_up_embedding_model)
    await asyncio.to_thread(warm_up_rerank_model)
    # One shared, connection-pooled HTTP client for Gemini for the life of
    # the process — see app/providers/llm_gemini.py's startup() docstring.
    # Only needed when Gemini is actually the selected provider (mirrors
    # ingestion's "only start real infra the active provider needs" pattern).
    if settings.llm_provider == "gemini":
        start_gemini_client()
    yield
    await shutdown_gemini_client()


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
