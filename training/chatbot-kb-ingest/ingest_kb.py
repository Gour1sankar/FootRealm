"""Offline KB ingestion — CLAUDE.md §7: chunk kb-content/*.md (~500
tokens/50 overlap) and embed once via sentence-transformers/all-MiniLM-L6-v2
into kb_chunks. Run via `docker compose run --rm chatbot-kb-ingest` (Compose
`profiles: ["tools"]`), never as part of a live request — CLAUDE.md §9, same
pattern as `winprob-train`.

Runs inside the chatbot-service image (see services/chatbot-service/
Dockerfile), so `app.*` imports resolve via PYTHONPATH=/app exactly as they
do for the service itself.
"""
from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from sqlalchemy import delete

from app.db import async_session
from app.models import KBChunk, KBDocument
from app.providers.embedding_minilm import embedding_provider

KB_CONTENT_DIR = Path("/app/kb-content")

CHUNK_SIZE_WORDS = 500
CHUNK_OVERLAP_WORDS = 50


def _chunk_text(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []

    chunks = []
    start = 0
    while start < len(words):
        end = start + CHUNK_SIZE_WORDS
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start = end - CHUNK_OVERLAP_WORDS
    return chunks


async def _ingest_document(session, path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    title = path.stem.replace("-", " ").title()

    document = KBDocument(id=uuid.uuid4(), title=title, source_path=path.name)
    session.add(document)
    await session.flush()

    chunks = _chunk_text(text)
    if not chunks:
        return

    embeddings = await embedding_provider.embed(chunks)
    for index, (chunk_text, embedding) in enumerate(zip(chunks, embeddings)):
        session.add(
            KBChunk(
                id=uuid.uuid4(),
                document_id=document.id,
                chunk_index=index,
                content=chunk_text,
                embedding=embedding,
            )
        )
    print(f"Ingested {path.name}: {len(chunks)} chunk(s)")


async def main() -> None:
    md_files = sorted(KB_CONTENT_DIR.glob("*.md"))
    if not md_files:
        print(f"No markdown files found under {KB_CONTENT_DIR}")
        return

    async with async_session() as session:
        # Idempotent re-run: wipe and re-ingest, rather than accumulating
        # duplicates on every manual run.
        await session.execute(delete(KBChunk))
        await session.execute(delete(KBDocument))
        await session.commit()

        for path in md_files:
            await _ingest_document(session, path)
        await session.commit()

    print(f"Done — ingested {len(md_files)} document(s) from {KB_CONTENT_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
