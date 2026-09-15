"""
Background consumer — CLAUDE.md §4: a consumer group on `stream:match-events`.
Auto-creates a `type=match` room on `match.scheduled` (the only event
carrying team names) and posts a system message into it on
kickoff/goal/halftime/fulltime, exactly as CLAUDE.md §3 describes.
"""
from __future__ import annotations

import asyncio
import logging

from footrealm_shared.events import STREAM_MATCH_EVENTS, MatchEventEnvelope

from app.chat.chat_ops import get_match_room, get_or_create_match_room, post_message
from app.chat.config import settings
from app.chat.redis_client import redis_client

logger = logging.getLogger(__name__)


async def _ensure_group() -> None:
    try:
        await redis_client.xgroup_create(STREAM_MATCH_EVENTS, settings.consumer_group, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def _system_message(envelope: MatchEventEnvelope, room: dict) -> str | None:
    data = envelope.data
    home = room.get("home_team") or "Home"
    away = room.get("away_team") or "Away"

    if envelope.event_type == "match.kickoff":
        return f"Kickoff! {home} vs {away} is underway."
    if envelope.event_type == "match.goal":
        team_name = home if data.get("team") == "home" else away
        scorer = f" ({data['scorer']})" if data.get("scorer") else ""
        return f"GOAL! {team_name}{scorer} — {data.get('home_score', 0)}-{data.get('away_score', 0)}"
    if envelope.event_type == "match.halftime":
        return f"Half-time: {home} {data.get('home_score', 0)}-{data.get('away_score', 0)} {away}"
    if envelope.event_type == "match.fulltime":
        return f"Full-time: {home} {data.get('home_score', 0)}-{data.get('away_score', 0)} {away}"
    return None


async def _handle_event(envelope: MatchEventEnvelope) -> None:
    if envelope.event_type == "match.scheduled":
        data = envelope.data
        await get_or_create_match_room(envelope.match_id, data.get("home_team"), data.get("away_team"))
        return

    if envelope.event_type not in {"match.kickoff", "match.goal", "match.halftime", "match.fulltime"}:
        return

    room = await get_match_room(envelope.match_id)
    if room is None:
        room = await get_or_create_match_room(envelope.match_id)

    content = _system_message(envelope, room)
    if content is not None:
        await post_message(str(room["_id"]), user_id=None, content=content, is_system=True)


async def run_consumer() -> None:
    await _ensure_group()
    logger.info("chat-service consumer started")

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

        for _stream_name, msgs in response:
            for message_id, fields in msgs:
                try:
                    envelope = MatchEventEnvelope.model_validate_json(fields["payload"])
                    await _handle_event(envelope)
                except Exception:
                    logger.exception(
                        "Failed to process message %s — acking anyway to avoid a poison-pill loop", message_id
                    )
                finally:
                    await redis_client.xack(STREAM_MATCH_EVENTS, settings.consumer_group, message_id)
