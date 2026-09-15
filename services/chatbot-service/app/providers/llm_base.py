"""Swappable LLM provider — CLAUDE.md §7 "LLMProvider interface"."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator


class LLMProvider(ABC):
    @abstractmethod
    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Single-shot, non-streaming call — kept for training/chatbot-eval/run_eval.py,
        which grades a complete answer and has no need for incremental tokens."""
        ...

    @abstractmethod
    def generate_stream(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        """Yields the answer incrementally — used by the live /chatbot/query
        endpoint so the frontend can render tokens as they arrive instead of
        waiting for the full answer."""
        ...
