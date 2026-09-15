"""Mock LLM provider — mirrors ingestion-service's INGESTION_PROVIDER=mock
philosophy (CLAUDE.md §9): lets the full pipeline (retrieval, re-ranking,
guardrails, caching) run and be verified end-to-end with zero external API
calls/cost. Selected via LLM_PROVIDER=mock (the default); switch to
LLM_PROVIDER=anthropic + ANTHROPIC_API_KEY for a real demo."""
from __future__ import annotations

from collections.abc import AsyncIterator

from app.guardrails import NO_INFO_RESPONSE
from app.providers.llm_base import LLMProvider


def _extract_block(text: str, tag: str) -> str:
    start_marker, end_marker = f"<{tag}>", f"</{tag}>"
    start = text.find(start_marker)
    end = text.find(end_marker)
    if start == -1 or end == -1:
        return ""
    return " ".join(text[start + len(start_marker) : end].split())


class MockLLMProvider(LLMProvider):
    def __init__(self) -> None:
        self.call_count = 0

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.call_count += 1

        # Deterministic, templated: quotes back the injected context so the
        # answer stays traceable to something concrete without a real model
        # call. Live-match state takes priority over recent-results and the
        # KB context block — a real LLM would likewise favor the
        # directly-relevant injected fact over general background knowledge.
        live_excerpt = _extract_block(user_prompt, "live_match")[:400]
        if live_excerpt:
            return f"Based on the current match data: {live_excerpt}"

        recent_excerpt = _extract_block(user_prompt, "recent_matches")[:400]
        if recent_excerpt:
            return f"Based on recent results: {recent_excerpt}"

        # Long enough to cover a full ~500-word KB chunk rather than just
        # its opening sentence, so keyword-overlap eval scoring (see
        # training/chatbot-eval/run_eval.py) reflects the whole chunk.
        context_excerpt = _extract_block(user_prompt, "context")[:2500]
        if not context_excerpt:
            return NO_INFO_RESPONSE
        return f"Based on the available information: {context_excerpt}"

    async def generate_stream(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        # Yields word-by-word so the mock path exercises the same streaming
        # code (StreamingResponse, frontend token-by-token rendering) as the
        # real Gemini provider, at zero cost — same "mock mirrors the real
        # path" philosophy CLAUDE.md §9 already documents for ingestion.
        answer = await self.generate(system_prompt, user_prompt)
        words = answer.split(" ")
        for i, word in enumerate(words):
            yield word if i == 0 else f" {word}"


mock_llm_provider = MockLLMProvider()
