"""Redis-backed response cache — CLAUDE.md §7 steps 2 (short-circuit) and 8
(write-back). Exact match via a normalized-text hash; near-duplicate match
via cosine similarity against a small bounded list of recently-cached
question embeddings per scope. Live-match questions are scoped by the
match's current state fingerprint (app/live_context.py) so a cached answer
is never served once the match has moved on; general knowledge questions
use a single long-lived "general" scope."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from app.config import settings
from app.redis_client import redis_client

_INDEX_MAXLEN = 50


def _normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question.strip().lower())


def _hash(question: str) -> str:
    return hashlib.sha256(_normalize(question).encode()).hexdigest()


def _index_key(scope: str) -> str:
    return f"chatbot:cache:index:{scope}"


def _exact_key(scope: str, question_hash: str) -> str:
    return f"chatbot:cache:exact:{scope}:{question_hash}"


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


@dataclass
class CacheEntry:
    answer: str
    retrieved_chunk_ids: list[str]


async def lookup(scope: str, question: str, embedding: list[float]) -> CacheEntry | None:
    question_hash = _hash(question)

    exact_raw = await redis_client.get(_exact_key(scope, question_hash))
    if exact_raw:
        data = json.loads(exact_raw)
        return CacheEntry(answer=data["answer"], retrieved_chunk_ids=data["retrieved_chunk_ids"])

    entries = await redis_client.lrange(_index_key(scope), 0, -1)
    for raw in entries:
        data = json.loads(raw)
        similarity = _cosine_similarity(embedding, data["embedding"])
        if similarity >= settings.chatbot_cache_sim_threshold:
            return CacheEntry(answer=data["answer"], retrieved_chunk_ids=data["retrieved_chunk_ids"])

    return None


async def write_back(
    scope: str,
    question: str,
    embedding: list[float],
    answer: str,
    retrieved_chunk_ids: list[str],
    ttl_seconds: int,
) -> None:
    question_hash = _hash(question)
    payload = json.dumps(
        {
            "question": question,
            "embedding": embedding,
            "answer": answer,
            "retrieved_chunk_ids": retrieved_chunk_ids,
        }
    )

    await redis_client.set(_exact_key(scope, question_hash), payload, ex=ttl_seconds)

    index_key = _index_key(scope)
    await redis_client.lpush(index_key, payload)
    await redis_client.ltrim(index_key, 0, _INDEX_MAXLEN - 1)
    await redis_client.expire(index_key, ttl_seconds)
