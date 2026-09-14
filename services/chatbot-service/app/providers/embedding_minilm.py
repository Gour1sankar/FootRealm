"""Local sentence-transformers embedding provider — CLAUDE.md §7: MiniLM,
runs locally, zero API cost. The model is loaded once as a module-level
singleton (loading it is expensive; this process only ever needs one)."""
from __future__ import annotations

import asyncio

from sentence_transformers import SentenceTransformer

from app.config import settings
from app.providers.embedding_base import EmbeddingProvider

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(settings.embedding_model_name)
    return _model


class MiniLMEmbeddingProvider(EmbeddingProvider):
    async def embed(self, texts: list[str]) -> list[list[float]]:
        model = _get_model()
        # sentence-transformers is sync/CPU-bound — offload so it doesn't
        # block the event loop.
        vectors = await asyncio.to_thread(model.encode, texts, normalize_embeddings=True)
        return [vector.tolist() for vector in vectors]


embedding_provider = MiniLMEmbeddingProvider()
