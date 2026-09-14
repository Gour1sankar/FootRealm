"""pgvector retrieval — CLAUDE.md §7 step 4: widen the initial fetch (top
~20) rather than fetching only the final k, so app/reranker.py has enough
candidates to meaningfully reorder."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import KBChunk


async def retrieve_candidates(db: AsyncSession, embedding: list[float]) -> list[KBChunk]:
    result = await db.execute(
        select(KBChunk)
        .order_by(KBChunk.embedding.cosine_distance(embedding))
        .limit(settings.retrieval_top_k_candidates)
    )
    return list(result.scalars().all())
