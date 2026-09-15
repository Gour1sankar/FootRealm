"""Historical match context — extends CLAUDE.md §7's context-stuffing
pattern (see app/live_context.py) from *live* match state to *recently
finished* results. Match results are precise, structured, relational data
— a team-name lookup against match-service's own store is a better fit
than semantic search over embeddings for "how did Team X do last week"
questions, the same reasoning CLAUDE.md §7 already gives for why live match
data isn't embedded either.

Calls match-service's own public REST endpoint (GET /matches/history,
already used by the frontend, no auth required) directly on the internal
Docker network rather than the external gateway — CLAUDE.md §2's
documented exception for chatbot-service reading another service's own
data at query time, extended here from Redis to a REST call, since
finished-match results live in match-service's Postgres, not Redis.
match-service being briefly unavailable degrades gracefully: no historical
context is injected, not a failed chatbot query."""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Internal Docker-network address — api-service hosts match-service's
# module (CLAUDE.md §9 consolidation). Not the external gateway URL, and
# not user-configurable the way GEMINI_MODEL etc. are, so a module
# constant rather than a settings field — same precedent as
# app/ingestion/providers/football_data_provider.py's _API_BASE.
_MATCH_SERVICE_BASE = "http://api-service:8000"
_HISTORY_LOOKBACK_DAYS = 7
_MAX_MATCHES_IN_CONTEXT = 5


async def fetch_recent_matches() -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            response = await client.get(
                f"{_MATCH_SERVICE_BASE}/matches/history", params={"days": _HISTORY_LOOKBACK_DAYS}
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError:
            logger.warning("match-service history lookup failed — continuing without historical context")
            return []


def find_matches_for_question(question: str, matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Same team-name substring approach as live_context.find_live_match_id,
    applied across every recently-finished match instead of just live
    ones."""
    lowered = question.lower()
    matched = []
    for m in matches:
        home = m.get("home_team", "")
        away = m.get("away_team", "")
        if (home and home.lower() in lowered) or (away and away.lower() in lowered):
            matched.append(m)
    return matched


def format_historical_block(matches: list[dict[str, Any]]) -> str:
    if not matches:
        return ""
    # Capped so a team that played many matches in the lookback window
    # doesn't balloon the prompt — most recent first (history endpoint
    # already orders that way).
    shown = matches[:_MAX_MATCHES_IN_CONTEXT]
    lines = ["Recent results:"]
    for m in shown:
        lines.append(
            f"- {m['home_team']} {m['home_score']}-{m['away_score']} {m['away_team']} "
            f"({m.get('competition', 'unknown competition')}) "
            f"— {str(m.get('kickoff_time', ''))[:10]}"
        )
    return "\n".join(lines)


def historical_fingerprint(matches: list[dict[str, Any]]) -> str:
    """Cache-scoping fingerprint — same principle as
    live_context.multi_state_fingerprint: once a new match finishes for a
    mentioned team, the fingerprint changes and a stale cached answer
    about "recent results" stops being served."""
    parts = sorted(f"{m.get('id')}:{m.get('home_score')}:{m.get('away_score')}" for m in matches)
    return "|".join(parts)
