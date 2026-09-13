"""
Background consumer — CLAUDE.md §4/§6: a consumer group on
`stream:match-events`. Derives match state directly from each event's own
data (minute/home_score/away_score — MockProvider includes these on every
event, see ingestion-service/app/providers/mock_provider.py) rather than
reading match-service's Redis cache. Two independent consumer groups
process the same stream entry with no ordering guarantee between them, so
depending on match-service having already updated its cache for this exact
event would be a race; deriving straight from the event's own payload has
none.
"""
from __future__ import annotations

import asyncio
import json
import logging

from footrealm_shared.events import STREAM_MATCH_EVENTS, MatchEventEnvelope

from app.baseline_model import MODEL_VERSION, predict
from app.config import settings
from app.db import async_session
from app.models import Prediction
from app.redis_client import redis_client

logger = logging.getLogger(__name__)

_SCORABLE_EVENTS = {
    "match.kickoff",
    "match.score_update",
    "match.goal",
    "match.card",
    "match.substitution",
    "match.halftime",
    "match.fulltime",
}


async def _ensure_group() -> None:
    try:
        await redis_client.xgroup_create(STREAM_MATCH_EVENTS, settings.consumer_group, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _publish_prediction(
    match_id: str, minute: int, home_prob: float, draw_prob: float, away_prob: float
) -> None:
    snapshot = {
        "match_id": match_id,
        "minute": minute,
        "home_prob": home_prob,
        "draw_prob": draw_prob,
        "away_prob": away_prob,
        "model_version": MODEL_VERSION,
    }
    payload = json.dumps(snapshot)
    key = f"winprob:{match_id}:current"
    await redis_client.set(key, payload, ex=settings.winprob_cache_ttl_seconds)
    await redis_client.publish(f"winprob:{match_id}", payload)


async def _handle_event(envelope: MatchEventEnvelope) -> None:
    if envelope.event_type not in _SCORABLE_EVENTS:
        return

    data = envelope.data
    minute = data.get("minute", 0)
    home_score = data.get("home_score", 0)
    away_score = data.get("away_score", 0)

    home_prob, draw_prob, away_prob = predict(home_score, away_score, minute)

    async with async_session() as session:
        session.add(
            Prediction(
                match_id=envelope.match_id,
                minute=minute,
                home_prob=home_prob,
                draw_prob=draw_prob,
                away_prob=away_prob,
                model_version=MODEL_VERSION,
            )
        )
        await session.commit()

    await _publish_prediction(envelope.match_id, minute, home_prob, draw_prob, away_prob)


async def run_consumer() -> None:
    await _ensure_group()
    logger.info("winprob-service consumer started")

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
