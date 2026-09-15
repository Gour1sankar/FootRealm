"""
Background consumer — CLAUDE.md §4: a consumer group on `stream:match-events`.
Applies each event to the DB, then publishes+caches `match:{id}:state`
(CLAUDE.md §3) so both this service's own WS clients and winprob-service
(which derives its own state straight from stream events, not from this
cache — see winprob-service/app/consumer.py) stay in sync without polling.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from footrealm_shared.events import STREAM_MATCH_EVENTS, MatchEventEnvelope
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.match.config import settings
from app.match.db import async_session
from app.match.models import Competition, Match, MatchEvent, Team
from app.match.redis_client import redis_client

logger = logging.getLogger(__name__)

_STATUS_BY_EVENT = {
    "match.kickoff": "live",
    "match.halftime": "halftime",
    "match.fulltime": "finished",
}


async def _ensure_group() -> None:
    try:
        await redis_client.xgroup_create(STREAM_MATCH_EVENTS, settings.consumer_group, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _get_or_create_team(session, name: str) -> Team:
    result = await session.execute(select(Team).where(Team.name == name))
    team = result.scalar_one_or_none()
    if team is None:
        team = Team(name=name)
        session.add(team)
        await session.flush()
    return team


async def _get_or_create_competition(session, name: str) -> Competition:
    result = await session.execute(select(Competition).where(Competition.name == name))
    competition = result.scalar_one_or_none()
    if competition is None:
        competition = Competition(name=name)
        session.add(competition)
        await session.flush()
    return competition


async def _publish_state(match: Match) -> None:
    snapshot = {
        "id": match.id,
        "home_team": match.home_team.name,
        "away_team": match.away_team.name,
        "competition": match.competition.name,
        "status": match.status,
        "home_score": match.home_score,
        "away_score": match.away_score,
        "current_minute": match.current_minute,
    }
    payload = json.dumps(snapshot)
    key = f"match:{match.id}:state"
    await redis_client.set(key, payload, ex=settings.match_state_cache_ttl_seconds)
    await redis_client.publish(key, payload)


async def _handle_event(envelope: MatchEventEnvelope) -> None:
    async with async_session() as session:
        match_id = envelope.match_id
        data = envelope.data

        if envelope.event_type == "match.scheduled":
            if await session.get(Match, match_id) is not None:
                return
            home_team = await _get_or_create_team(session, data["home_team"])
            away_team = await _get_or_create_team(session, data["away_team"])
            competition = await _get_or_create_competition(session, data["competition"])
            session.add(
                Match(
                    id=match_id,
                    home_team_id=home_team.id,
                    away_team_id=away_team.id,
                    competition_id=competition.id,
                    kickoff_time=datetime.fromisoformat(data["kickoff_time"]),
                    status="scheduled",
                )
            )
            await session.commit()
            return

        match = await session.get(Match, match_id)
        if match is None:
            logger.warning("Received %s for unknown match %s — skipping", envelope.event_type, match_id)
            return

        if envelope.event_type in _STATUS_BY_EVENT:
            match.status = _STATUS_BY_EVENT[envelope.event_type]
        if "minute" in data:
            match.current_minute = data["minute"]
        if "home_score" in data:
            match.home_score = data["home_score"]
        if "away_score" in data:
            match.away_score = data["away_score"]

        session.add(
            MatchEvent(
                match_id=match_id,
                event_type=envelope.event_type,
                minute=data.get("minute", match.current_minute),
                payload=data,
            )
        )
        await session.commit()

        result = await session.execute(
            select(Match)
            .options(
                selectinload(Match.home_team), selectinload(Match.away_team), selectinload(Match.competition)
            )
            .where(Match.id == match_id)
        )
        await _publish_state(result.scalar_one())


async def run_consumer() -> None:
    await _ensure_group()
    logger.info("match-service consumer started")

    while True:
        try:
            response = await redis_client.xreadgroup(
                groupname=settings.consumer_group,
                consumername=settings.consumer_name,
                streams={STREAM_MATCH_EVENTS: ">"},
                count=10,
                block=5000,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error reading from stream — retrying in 3s")
            await asyncio.sleep(3)
            continue

        if not response:
            continue

        for _stream_name, messages in response:
            for message_id, fields in messages:
                try:
                    envelope = MatchEventEnvelope.model_validate_json(fields["payload"])
                    await _handle_event(envelope)
                except Exception:
                    logger.exception(
                        "Failed to process message %s — acking anyway to avoid a poison-pill loop", message_id
                    )
                finally:
                    await redis_client.xack(STREAM_MATCH_EVENTS, settings.consumer_group, message_id)
