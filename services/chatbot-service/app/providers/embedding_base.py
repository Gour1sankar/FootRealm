"""Swappable embedding provider — CLAUDE.md §7 "EmbeddingProvider interface",
same ABC/@abstractmethod style as ingestion's MatchDataProvider
(services/api-service/app/ingestion/providers/base.py)."""
from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
