"""Starts/tracks the provider timeline as a background asyncio task —
triggered explicitly via `POST /ingestion/simulate/start` (CLAUDE.md §3),
not auto-started, so a `--reload` restart doesn't silently replay it."""
from __future__ import annotations

import asyncio
import logging

from app.providers.mock_provider import MockProvider
from app.publisher import EventPublisher

logger = logging.getLogger(__name__)


class SimulationRunner:
    def __init__(self, publisher: EventPublisher) -> None:
        self._publisher = publisher
        self._task: asyncio.Task | None = None
        self._status = "idle"

    @property
    def status(self) -> str:
        return self._status

    def start(self) -> bool:
        """Returns False if a run is already in progress."""
        if self._task is not None and not self._task.done():
            return False

        self._status = "running"
        self._task = asyncio.create_task(self._run())
        return True

    async def _run(self) -> None:
        try:
            await MockProvider().run(self._publisher.publish)
            self._status = "finished"
        except Exception:
            logger.exception("Simulation run failed")
            self._status = "error"


runner = SimulationRunner(EventPublisher())
