"""Local cross-encoder re-ranking — CLAUDE.md §7 step 5: corrects for
pgvector's raw cosine similarity not always matching true relevance.
cross-encoder/ms-marco-MiniLM-L-6-v2 is loaded once as a module-level
singleton, same rationale as app/providers/embedding_minilm.py."""
from __future__ import annotations

import asyncio

from sentence_transformers import CrossEncoder

from app.config import settings
from app.models import KBChunk

_model: CrossEncoder | None = None


def _get_model() -> CrossEncoder:
    global _model
    if _model is None:
        _model = CrossEncoder(settings.rerank_model_name)
    return _model


def warm_up() -> None:
    """Forces the lazy singleton to load now — called from app/main.py's
    lifespan so a container start pays the HuggingFace Hub resolve + model
    load cost once at boot, not on some real user's first question."""
    _get_model()


async def rerank(question: str, candidates: list[KBChunk]) -> list[KBChunk]:
    if not candidates:
        return []

    model = _get_model()
    pairs = [(question, chunk.content) for chunk in candidates]
    scores = await asyncio.to_thread(model.predict, pairs)
    ranked = sorted(zip(candidates, scores), key=lambda pair: pair[1], reverse=True)
    return [chunk for chunk, _score in ranked[: settings.retrieval_final_k]]
