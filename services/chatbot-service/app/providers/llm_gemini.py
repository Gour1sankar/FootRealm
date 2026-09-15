"""Gemini LLM provider — Google's free-tier LLM API. Selected via
LLM_PROVIDER=gemini + GEMINI_API_KEY (CLAUDE.md §2 "Secrets and the
frontend" — the key lives only here, server-side, never touches the
frontend).

Calls Gemini's REST API directly via httpx rather than adding the
`google-generativeai` SDK as a new dependency — a single-turn
generateContent call's REST surface is small enough that a dedicated SDK
(which pulls in grpc/protobuf transitively) isn't worth the extra image
weight, especially alongside sentence-transformers' own dependencies.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator

import httpx

from app.config import settings
from app.guardrails import NO_INFO_RESPONSE
from app.providers.llm_base import LLMProvider

logger = logging.getLogger(__name__)

_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

# Gemini's free tier returns 503 ("model overloaded") often enough to be a
# normal occurrence, not a misconfiguration signal. But a live-traced query
# in this environment showed individual round-trips to Gemini taking 5-26
# seconds just to receive an *error* response — a network-condition problem
# (the same class of severe, variable outbound latency seen elsewhere with
# Hugging Face's CDN), not something more retries fixes. Deliberately
# fail-fast here: 2 attempts at a 12s-per-attempt ceiling bounds the worst
# case to ~25s instead of the ~90s three 30s-ceiling attempts could reach,
# trading a slightly higher chance of surfacing the fallback for a much
# more predictable ceiling.
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_MAX_ATTEMPTS = 2
_BACKOFF_SECONDS = 0.5
_REQUEST_TIMEOUT_SECONDS = 12.0

_client: httpx.AsyncClient | None = None


def startup() -> None:
    """Creates the shared, connection-pooled client once at app boot (called
    from app/main.py's lifespan). Opening a brand-new httpx.AsyncClient (and
    therefore a fresh TLS handshake) on every single query was adding real,
    avoidable latency to every request — this mirrors the one-client-for-
    many-requests pattern already used by
    app/ingestion/providers/football_data_provider.py's polling loop."""
    global _client
    _client = httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_SECONDS)


async def shutdown() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def _get_client() -> httpx.AsyncClient:
    # Lazily created if startup() was never called — e.g.
    # training/chatbot-eval/run_eval.py calls generate() directly without
    # going through app/main.py's lifespan. The live service still gets the
    # pooling benefit since startup() runs at boot, well before any request.
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_SECONDS)
    return _client


def _build_payload(system_prompt: str, user_prompt: str) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
    }


class GeminiLLMProvider(LLMProvider):
    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        url = f"{_API_BASE}/models/{settings.gemini_model}:generateContent"
        payload = _build_payload(system_prompt, user_prompt)
        client = _get_client()

        data = None
        last_error: httpx.HTTPStatusError | None = None
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            response = await client.post(url, params={"key": settings.gemini_api_key}, json=payload)
            if response.status_code in _RETRYABLE_STATUS_CODES and attempt < _MAX_ATTEMPTS:
                logger.warning(
                    "Gemini returned %s on attempt %s/%s, retrying",
                    response.status_code,
                    attempt,
                    _MAX_ATTEMPTS,
                )
                await asyncio.sleep(_BACKOFF_SECONDS * attempt)
                continue
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                last_error = exc
                break
            data = response.json()
            break

        if data is None:
            # Every attempt failed (transient overload persisted, or a
            # non-retryable error) — degrade to the same "no info" fallback
            # used when Gemini's safety filters block a response, instead
            # of a raw 500.
            logger.error("Gemini call failed after %s attempts: %s", _MAX_ATTEMPTS, last_error)
            return NO_INFO_RESPONSE

        candidates = data.get("candidates", [])
        if not candidates:
            # e.g. the prompt was blocked by Gemini's own safety filters —
            # fall back to the same "no info" response instead of raising
            # and failing the whole request.
            return NO_INFO_RESPONSE

        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(part.get("text", "") for part in parts).strip()

    async def generate_stream(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        url = f"{_API_BASE}/models/{settings.gemini_model}:streamGenerateContent"
        payload = _build_payload(system_prompt, user_prompt)
        client = _get_client()

        yielded_any = False
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                async with client.stream(
                    "POST",
                    url,
                    params={"key": settings.gemini_api_key, "alt": "sse"},
                    json=payload,
                ) as response:
                    if response.status_code in _RETRYABLE_STATUS_CODES and attempt < _MAX_ATTEMPTS:
                        logger.warning(
                            "Gemini stream returned %s on attempt %s/%s, retrying",
                            response.status_code,
                            attempt,
                            _MAX_ATTEMPTS,
                        )
                        await asyncio.sleep(_BACKOFF_SECONDS * attempt)
                        continue
                    if response.status_code >= 400:
                        logger.error("Gemini stream call failed with status %s", response.status_code)
                        break
                    async for line in response.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw = line[len("data: ") :].strip()
                        if not raw:
                            continue
                        chunk = json.loads(raw)
                        candidates = chunk.get("candidates", [])
                        if not candidates:
                            continue
                        parts = candidates[0].get("content", {}).get("parts", [])
                        text = "".join(part.get("text", "") for part in parts)
                        if text:
                            yielded_any = True
                            yield text
                    break
            except httpx.HTTPError as exc:
                # A mid-stream drop after real content was already yielded
                # just ends the generator here — retrying would duplicate or
                # garble what the user already saw.
                logger.error("Gemini stream request failed on attempt %s/%s: %s", attempt, _MAX_ATTEMPTS, exc)
                if yielded_any or attempt >= _MAX_ATTEMPTS:
                    break
                await asyncio.sleep(_BACKOFF_SECONDS * attempt)

        if not yielded_any:
            yield NO_INFO_RESPONSE
