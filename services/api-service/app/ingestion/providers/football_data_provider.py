"""Real live-data provider — football-data.org (v4 API). CLAUDE.md §9: "A
real provider is opted into via INGESTION_PROVIDER=<name> + API key env
vars." Selected via INGESTION_PROVIDER=football_data +
INGESTION_FOOTBALL_DATA_API_KEY (see app/ingestion/config.py).

Same `MatchDataProvider.run(publish)` contract as MockProvider — internally
polls the API on an interval, diffs each match's state against what was
last seen, and publishes the same event envelope shape every downstream
consumer (match/winprob/chat/notification) already handles. Runs forever
(there's always some match scheduled/live/finished on a given day), unlike
MockProvider's one-shot scripted timeline.

INGESTION_FOOTBALL_DATA_COMPETITION selects the scope: a specific
competition code (e.g. "PL") polls that one competition only
(`/v4/competitions/{code}/matches`); "all" (or left blank) polls the
global `/v4/matches` endpoint instead, which returns every competition
the API key's plan can access in one request — no extra API calls, same
rate-limit footprint, since a free-tier key's access is already capped to
its fixed competition set regardless of which endpoint is used.

Free-tier limitations, handled by degrading gracefully rather than
guessing or fabricating data (CLAUDE.md §6 already establishes this
philosophy for winprob's features under mock data):
  - The free plan only grants access to a fixed set of competitions (PL,
    CL, and a handful of others) regardless of scope setting above.
  - The list endpoint doesn't reliably return a live "minute" field on
    the free plan, so minute is estimated from kickoff time and wall
    clock instead (capped at 90, and at 45 while still in the first
    half) — an approximation, not the authoritative minute.
  - Card/substitution detail (bookings, subs, scorer names) isn't
    available on the free plan — this provider never fabricates a
    scorer name or emits match.card/match.substitution; it only emits
    what it can actually observe: schedule, kickoff, goals (via score
    deltas), half-time, full-time, and periodic score/minute refreshes.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import httpx

from app.ingestion.config import settings
from app.ingestion.providers.base import MatchDataProvider, PublishFn

logger = logging.getLogger(__name__)

_API_BASE = "https://api.football-data.org/v4"

# football-data.org match status values that mean "still to come" / "live
# right now" / "over" respectively.
_SCHEDULED_STATUSES = {"SCHEDULED", "TIMED"}
_LIVE_STATUSES = {"IN_PLAY", "PAUSED"}
_FINISHED_STATUSES = {"FINISHED", "AWARDED"}


@dataclass
class _MatchState:
    scheduled_emitted: bool = False
    kickoff_emitted: bool = False
    halftime_emitted: bool = False
    fulltime_emitted: bool = False
    home_score: int = 0
    away_score: int = 0
    kickoff_time: datetime | None = None


def _estimate_minute(kickoff_time: datetime, status: str) -> int:
    if status not in _LIVE_STATUSES:
        return 90 if status in _FINISHED_STATUSES else 0
    elapsed = (datetime.now(timezone.utc) - kickoff_time).total_seconds() / 60
    return max(0, min(90, round(elapsed)))


class FootballDataProvider(MatchDataProvider):
    def __init__(self) -> None:
        self._state: dict[str, _MatchState] = {}

    async def run(self, publish: PublishFn) -> None:
        if not settings.football_data_api_key:
            raise RuntimeError(
                "INGESTION_FOOTBALL_DATA_API_KEY is not set — required when INGESTION_PROVIDER=football_data"
            )

        headers = {"X-Auth-Token": settings.football_data_api_key}
        competition = (settings.football_data_competition or "all").strip()
        scoped = competition.lower() != "all"
        url = f"{_API_BASE}/competitions/{competition}/matches" if scoped else f"{_API_BASE}/matches"

        logger.info(
            "football-data.org provider started (competition=%s, poll every %ss, window=yesterday..tomorrow)",
            competition if scoped else "all (every competition this API key can access)",
            settings.football_data_poll_interval_seconds,
        )

        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                try:
                    await self._poll_once(client, url, headers, publish)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("football-data.org poll failed — retrying next interval")

                await asyncio.sleep(settings.football_data_poll_interval_seconds)

    async def _poll_once(
        self, client: httpx.AsyncClient, url: str, headers: dict, publish: PublishFn
    ) -> None:
        # Computed fresh every poll (not cached at startup) so a
        # long-running process still tracks the right window after
        # midnight UTC rolls over. +1 day catches matches that kick off
        # late UTC-evening and finish past midnight. -1 day matters just as
        # much: a match still open (live/halftime) in our own DB when the
        # UTC date rolls over would otherwise vanish from every subsequent
        # poll response the instant "today" advances past its kickoff
        # date — it would never receive its match.fulltime event and stay
        # frozen in match-service's DB forever. Including yesterday gives
        # any such match one more day of polling to reach FINISHED.
        today = date.today()
        params = {
            "dateFrom": (today - timedelta(days=1)).isoformat(),
            "dateTo": (today + timedelta(days=1)).isoformat(),
        }

        response = await client.get(url, headers=headers, params=params)
        if response.status_code == 429:
            logger.warning("football-data.org rate-limited this poll — skipping until next interval")
            return
        response.raise_for_status()
        matches = response.json().get("matches", [])

        for match in matches:
            await self._handle_match(match, publish)

    async def _handle_match(self, match: dict, publish: PublishFn) -> None:
        match_id = str(match["id"])
        status = match.get("status", "")
        home_team = match["homeTeam"].get("name") or match["homeTeam"].get("shortName") or "Home"
        away_team = match["awayTeam"].get("name") or match["awayTeam"].get("shortName") or "Away"
        competition = match.get("competition", {}).get("name") or match.get("competition", {}).get("code") or "Unknown competition"
        kickoff_time = datetime.fromisoformat(match["utcDate"].replace("Z", "+00:00"))
        full_time = match.get("score", {}).get("fullTime", {}) or {}
        home_score = full_time.get("home") or 0
        away_score = full_time.get("away") or 0
        minute = _estimate_minute(kickoff_time, status)

        # football-data.org has been observed serving a stale pre-match
        # snapshot (status SCHEDULED/TIMED, null score) for matches whose
        # real kickoff was hours ago and have already finished — flipping
        # unpredictably between that stale snapshot and the correct
        # post-match one across different polls seconds apart (confirmed
        # live: the same match read FINISHED 4-0 on one poll and
        # TIMED/null a few polls later). A match reporting "not started"
        # long after its own kickoff time is self-evidently wrong, so
        # skip this poll's data for it entirely — don't seed, don't
        # update, don't publish — rather than treat stale data as a
        # legitimate reset back to scheduled. A later poll with
        # consistent data will seed/process normally.
        if status in _SCHEDULED_STATUSES and datetime.now(timezone.utc) - kickoff_time > timedelta(hours=3):
            return

        # First sight of this match in this process's lifetime: seed state
        # from the current snapshot instead of _MatchState's zero-defaults,
        # and emit nothing but match.scheduled (if it hasn't kicked off
        # yet). self._state is purely in-process memory with no
        # persistence, so it resets on every restart (routine in dev under
        # uvicorn --reload, but a real risk in prod too) — without this
        # guard, the very next poll after a reset sees every already-live
        # or already-finished match's score jump from 0 to its real
        # current value and "discovers" a burst of fake match.goal events
        # (plus a duplicate match.fulltime) for goals that were already
        # correctly recorded before the restart.
        first_sight = match_id not in self._state
        state = self._state.setdefault(match_id, _MatchState())
        state.kickoff_time = kickoff_time

        if first_sight:
            state.scheduled_emitted = True
            state.kickoff_emitted = status not in _SCHEDULED_STATUSES
            state.halftime_emitted = status == "PAUSED"
            state.fulltime_emitted = status in _FINISHED_STATUSES
            state.home_score = home_score
            state.away_score = away_score
            if status in _SCHEDULED_STATUSES:
                await publish(
                    "match.scheduled",
                    match_id,
                    {
                        "home_team": home_team,
                        "away_team": away_team,
                        "competition": competition,
                        "kickoff_time": kickoff_time.isoformat(),
                    },
                )
            return

        # Once a match has ever been recorded as finished, nothing about
        # it can legitimately change again — permanently stop processing
        # it, rather than trusting a later poll's score/status again.
        # Without this, a single flaky/incomplete API response at the
        # exact moment of first_sight (status correctly read as FINISHED,
        # but that same response's score transiently 0) seeds a bad
        # baseline that the guard below can't catch — the next *good* poll
        # isn't a decrease from a bad 0, so it sails through and replays
        # a full catch-up goal burst (confirmed live: this is exactly what
        # was still happening after the first two fixes).
        if state.fulltime_emitted:
            return

        # Guard against football-data.org's free tier occasionally
        # returning a transiently incomplete score for this match (e.g.
        # `score.fullTime.home` momentarily missing/null, read above as
        # 0) — a real scoreline never decreases, so treat an apparent
        # drop as bad data for this poll and ignore it entirely, rather
        # than regressing `state` and manufacturing a fake "catch-up"
        # goal burst the moment the next poll returns the real value
        # again (confirmed live: this is exactly what was happening).
        if home_score < state.home_score or away_score < state.away_score:
            return

        # match.kickoff — once, on the first observed transition into a
        # live status.
        if status in _LIVE_STATUSES and not state.kickoff_emitted:
            await publish("match.kickoff", match_id, {"minute": minute, "home_score": home_score, "away_score": away_score})
            state.kickoff_emitted = True

        # match.goal — one event per unit of score increase since last
        # poll, inferred from the scoreline delta (free tier has no
        # scorer-level event feed, so `scorer` is omitted rather than
        # invented). Each synthesized event carries the scoreline as it
        # stood after *that* goal, not the final score repeated — so a
        # multi-goal gap between polls still reads as 1-0, 2-0, 3-0, not
        # "4-0" four times over.
        if home_score > state.home_score:
            for new_home_score in range(state.home_score + 1, home_score + 1):
                await publish(
                    "match.goal",
                    match_id,
                    {"team": "home", "minute": minute, "home_score": new_home_score, "away_score": state.away_score},
                )
        if away_score > state.away_score:
            for new_away_score in range(state.away_score + 1, away_score + 1):
                await publish(
                    "match.goal",
                    match_id,
                    {"team": "away", "minute": minute, "home_score": home_score, "away_score": new_away_score},
                )
        state.home_score = home_score
        state.away_score = away_score

        # match.halftime — once, on the first observed PAUSED status.
        if status == "PAUSED" and not state.halftime_emitted:
            await publish("match.halftime", match_id, {"minute": minute, "home_score": home_score, "away_score": away_score})
            state.halftime_emitted = True

        # match.fulltime — once, on the first observed finished status.
        if status in _FINISHED_STATUSES and not state.fulltime_emitted:
            await publish("match.fulltime", match_id, {"minute": 90, "home_score": home_score, "away_score": away_score})
            state.fulltime_emitted = True
            return  # nothing more to track for a finished match

        # match.score_update — every poll while live, so the minute clock
        # and score keep refreshing in the UI even between goals.
        if status in _LIVE_STATUSES:
            await publish("match.score_update", match_id, {"minute": minute, "home_score": home_score, "away_score": away_score})
