"""
Scripted single-match timeline — CLAUDE.md §9: "the mock provider runs a
scripted match timeline (kickoff -> a few goals -> halftime -> fulltime
over a few minutes of wall-clock) so the entire event pipeline is
exercisable with zero external dependencies."

Every event after `match.scheduled` carries the running `minute`,
`home_score`, and `away_score` in its data, so any consumer (match-service,
winprob-service) can derive full match state from a single event alone —
no cross-service state lookup, no ordering dependency between consumers.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from app.ingestion.providers.base import MatchDataProvider, PublishFn

MATCH_ID = "mock-match-1"
HOME_TEAM = "Riverside FC"
AWAY_TEAM = "Union City"
COMPETITION = "Mock Premier League"

# (seconds to wait before this event, event_type, event-specific data)
_TIMELINE: list[tuple[int, str, dict]] = [
    (5, "match.kickoff", {"minute": 0}),
    (10, "match.score_update", {"minute": 10}),
    (15, "match.goal", {"minute": 23, "team": "home", "scorer": "A. Rivera"}),
    (15, "match.card", {"minute": 35, "team": "away", "player": "J. Souza", "card_type": "yellow"}),
    (15, "match.halftime", {"minute": 45}),
    (15, "match.substitution", {"minute": 58, "team": "home", "player_out": "A. Rivera", "player_in": "D. Kim"}),
    (15, "match.goal", {"minute": 74, "team": "away", "scorer": "P. Novak"}),
    (15, "match.fulltime", {"minute": 90}),
]


class MockProvider(MatchDataProvider):
    async def run(self, publish: PublishFn) -> None:
        kickoff_time = datetime.now(timezone.utc) + timedelta(seconds=5)

        await publish(
            "match.scheduled",
            MATCH_ID,
            {
                "home_team": HOME_TEAM,
                "away_team": AWAY_TEAM,
                "competition": COMPETITION,
                "kickoff_time": kickoff_time.isoformat(),
            },
        )

        home_score = 0
        away_score = 0

        for delay, event_type, data in _TIMELINE:
            await asyncio.sleep(delay)

            if event_type == "match.goal":
                if data["team"] == "home":
                    home_score += 1
                else:
                    away_score += 1

            await publish(event_type, MATCH_ID, {**data, "home_score": home_score, "away_score": away_score})
