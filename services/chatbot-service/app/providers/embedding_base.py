"""Swappable embedding provider — CLAUDE.md §7 "EmbeddingProvider interface",
same ABC/@abstractmethod style as ingestion-service's MatchDataProvider
(services/ingestion-service/app/providers/base.py)."""
from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
