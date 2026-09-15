"""
Pluggable live-data provider — CLAUDE.md §9 "Local dev without a live feed".

A provider drives match events over time and calls `publish(event_type,
match_id, data)` for each one as it occurs. `MockProvider` plays a scripted
timeline; a future real provider (INGESTION_PROVIDER=<name>) implements the
same `run(publish)` contract, internally looping poll -> diff -> publish
against an external API instead.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Awaitable, Callable

from footrealm_shared.events import MatchEventType

PublishFn = Callable[[MatchEventType, str, dict], Awaitable[None]]


class MatchDataProvider(ABC):
    @abstractmethod
    async def run(self, publish: PublishFn) -> None: ...
