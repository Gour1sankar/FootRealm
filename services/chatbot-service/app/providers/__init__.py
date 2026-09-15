"""Provider selection — CLAUDE.md §7 swappable EmbeddingProvider/LLMProvider.
LLM_PROVIDER=mock|anthropic|gemini, chosen at import time from settings,
mirroring ingestion-service's INGESTION_PROVIDER pattern (CLAUDE.md §9)."""
from __future__ import annotations

from app.config import settings
from app.providers.embedding_base import EmbeddingProvider
from app.providers.embedding_minilm import embedding_provider
from app.providers.llm_anthropic import AnthropicLLMProvider
from app.providers.llm_base import LLMProvider
from app.providers.llm_gemini import GeminiLLMProvider
from app.providers.llm_mock import mock_llm_provider

llm_provider: LLMProvider
if settings.llm_provider == "anthropic":
    llm_provider = AnthropicLLMProvider()
elif settings.llm_provider == "gemini":
    llm_provider = GeminiLLMProvider()
else:
    llm_provider = mock_llm_provider

__all__ = ["embedding_provider", "llm_provider", "EmbeddingProvider", "LLMProvider"]
