"""Win-probability feature engineering — CLAUDE.md §6. Used by BOTH
`training/winprob/train.py` (offline) and api-service's winprob module
(online — `services/api-service/app/winprob/consumer.py`), so the two can
never drift out of feature parity — the single most common way an ML
serving pipeline silently breaks (train on one feature layout, serve on a
slightly different one, and the model's outputs become meaningless without
any error being raised).

Card counts and Elo/competition-tier data aren't reliably available from
the mock provider's events (CLAUDE.md §9: "degrades gracefully to a
reduced feature set") — this module defines the neutral defaults used
whenever a real value isn't known, both offline and online.
"""
from __future__ import annotations

FEATURE_NAMES = [
    "minute",
    "goal_diff",
    "home_score",
    "away_score",
    "red_cards_home",
    "red_cards_away",
    "elo_diff",
    "competition_tier",
]

DEFAULT_ELO = 1500.0
DEFAULT_COMPETITION_TIER = 2

# A small static lookup, not a real ratings feed — CLAUDE.md §6 calls for
# "a static pre-match Elo-style rating lookup table". Includes the mock
# provider's two teams; anything else falls back to a neutral rating.
_ELO_TABLE: dict[str, float] = {
    "Riverside FC": 1560.0,
    "Union City": 1510.0,
}

_COMPETITION_TIER: dict[str, int] = {
    "Mock Premier League": 1,
}


def team_elo(team_name: str | None) -> float:
    if not team_name:
        return DEFAULT_ELO
    return _ELO_TABLE.get(team_name, DEFAULT_ELO)


def competition_tier(competition_name: str | None) -> int:
    if not competition_name:
        return DEFAULT_COMPETITION_TIER
    return _COMPETITION_TIER.get(competition_name, DEFAULT_COMPETITION_TIER)


def build_feature_vector(
    *,
    minute: int,
    home_score: int,
    away_score: int,
    red_cards_home: int = 0,
    red_cards_away: int = 0,
    home_team: str | None = None,
    away_team: str | None = None,
    elo_diff: float | None = None,
    tier: int | None = None,
) -> list[float]:
    """Returns a feature vector in `FEATURE_NAMES` order.

    Online callers (winprob's consumer) only ever have `minute`/scores from
    the event payload itself — team names and tier aren't threaded through
    every stream event, only `match.scheduled` — so `home_team`/`away_team`/
    `tier` are optional and default to neutral values online, resolved via
    the name-lookup table. Offline training data (synthetic_data.py) already
    samples its own ground-truth Elo values directly, so it passes
    `elo_diff` straight through instead of round-tripping through a name
    lookup.
    """
    resolved_elo_diff = elo_diff if elo_diff is not None else (team_elo(home_team) - team_elo(away_team))
    return [
        float(minute),
        float(home_score - away_score),
        float(home_score),
        float(away_score),
        float(red_cards_home),
        float(red_cards_away),
        float(resolved_elo_diff),
        float(tier if tier is not None else DEFAULT_COMPETITION_TIER),
    ]
