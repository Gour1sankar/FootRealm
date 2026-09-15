"""Real LLM provider — CLAUDE.md §7 recommends Anthropic Claude. The API key
lives only here, server-side (CLAUDE.md §2 "Secrets and the frontend") —
never in a VITE_* var, never sent to the client."""
from __future__ import annotations

from collections.abc import AsyncIterator

from anthropic import AsyncAnthropic

from app.config import settings
from app.providers.llm_base import LLMProvider


class AnthropicLLMProvider(LLMProvider):
    def __init__(self) -> None:
        self._client = AsyncAnthropic(api_key=settings.anthropic_api_key)

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        response = await self._client.messages.create(
            model=settings.anthropic_model,
            max_tokens=1024,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return "".join(block.text for block in response.content if block.type == "text")

    async def generate_stream(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        # Not the currently-active provider (LLM_PROVIDER=gemini) — wraps the
        # non-streaming call and yields it as one chunk rather than using
        # Anthropic's real streaming API, to keep this pass scoped to the
        # provider actually in use. Upgrade the same way llm_gemini.py did
        # if this provider is turned back on.
        yield await self.generate(system_prompt, user_prompt)
