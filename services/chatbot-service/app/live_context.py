"""Live-match context injection — CLAUDE.md §7: "context-stuffing, not
retrieval". Reads match-service's/winprob-service's own Redis caches
directly (`match:{id}:state`, `winprob:{match_id}:current` — see
match-service/app/consumer.py and winprob-service/app/consumer.py for the
exact keys/writers) rather than subscribing or calling those services —
CLAUDE.md §2's one documented exception to "no synchronous cross-service
calls in the critical path"."""
from __future__ import annotations

import json
from typing import Any

from app.redis_client import redis_client


async def get_match_state(match_id: str) -> dict[str, Any] | None:
    raw = await redis_client.get(f"match:{match_id}:state")
    return json.loads(raw) if raw else None


async def get_winprob_state(match_id: str) -> dict[str, Any] | None:
    raw = await redis_client.get(f"winprob:{match_id}:current")
    return json.loads(raw) if raw else None


async def find_live_match_id(question: str) -> str | None:
    """Keyword/team-name match against a cached live-match index —
    CLAUDE.md §7: "explicit match_id, or a keyword/team-name match against a
    cached live-match index". Cardinality is low (a handful of concurrently
    live matches at most), so a SCAN over `match:*:state` is cheap and
    non-blocking."""
    question_lower = question.lower()
    cursor = 0
    while True:
        cursor, keys = await redis_client.scan(cursor, match="match:*:state", count=50)
        for key in keys:
            raw = await redis_client.get(key)
            if not raw:
                continue
            state = json.loads(raw)
            home = state.get("home_team", "")
            away = state.get("away_team", "")
            if (home and home.lower() in question_lower) or (away and away.lower() in question_lower):
                return str(state.get("id"))
        if cursor == 0:
            break
    return None


def format_context_block(match_state: dict[str, Any], winprob_state: dict[str, Any] | None) -> str:
    lines = [
        f"Live match: {match_state['home_team']} vs {match_state['away_team']}",
        f"Status: {match_state['status']}, minute {match_state.get('current_minute', 0)}",
        f"Score: {match_state['home_team']} {match_state['home_score']} - "
        f"{match_state['away_score']} {match_state['away_team']}",
    ]
    if winprob_state:
        lines.append(
            f"Win probability: {match_state['home_team']} {winprob_state['home_prob']:.0%}, "
            f"draw {winprob_state['draw_prob']:.0%}, "
            f"{match_state['away_team']} {winprob_state['away_prob']:.0%}"
        )
    return "\n".join(lines)


def state_fingerprint(match_state: dict[str, Any]) -> str:
    """Cache-scoping fingerprint — CLAUDE.md §7 step 2: "the cache key also
    incorporates the current match-state fingerprint ... so a cached answer
    is only reused while that state hasn't changed"."""
    return (
        f"{match_state.get('status')}:{match_state.get('current_minute')}:"
        f"{match_state.get('home_score')}:{match_state.get('away_score')}"
    )
