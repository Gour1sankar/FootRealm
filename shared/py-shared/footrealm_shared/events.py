"""
Redis Streams event envelope — CLAUDE.md §4 "Redis event backbone".

Every event published to `stream:match-events` uses this shape. Producers
and consumers across services share this one model so the envelope can't
drift between them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

STREAM_MATCH_EVENTS = "stream:match-events"

MatchEventType = Literal[
    "match.scheduled",
    "match.kickoff",
    "match.score_update",
    "match.goal",
    "match.card",
    "match.substitution",
    "match.halftime",
    "match.fulltime",
]


class MatchEventEnvelope(BaseModel):
    event_id: str
    event_type: MatchEventType
    match_id: str
    occurred_at: datetime
    data: dict[str, Any] = Field(default_factory=dict)
