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

Scores with the real trained model when one's loaded (app/winprob/
model_loader.py), falling back to the closed-form baseline heuristic
otherwise — see that module's docstring for why a fresh checkout still
works with no model trained yet.
"""
from __future__ import annotations

import asyncio
import json
import logging

from footrealm_shared.events import STREAM_MATCH_EVENTS, MatchEventEnvelope
from footrealm_shared.winprob_features import build_feature_vector

from app.winprob import model_loader
from app.winprob.baseline_model import MODEL_VERSION as BASELINE_MODEL_VERSION
from app.winprob.baseline_model import predict as baseline_predict
from app.winprob.config import settings
from app.winprob.db import async_session
from app.winprob.models import Prediction
from app.winprob.redis_client import redis_client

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

# In-memory, per-match running state this consumer needs beyond what a
# single event's own payload carries — team names (for the Elo lookup,
# only present on match.scheduled) and cumulative red card counts (each
# match.card event only reports that one card, not a running total).
# Deliberately not read from another module's tables (CLAUDE.md §2 "no
# service reads another's tables directly" — kept meaningful even within
# one merged process, for the boundary to still mean something if these
# modules are ever re-split into separate services).
_match_teams: dict[str, tuple[str, str]] = {}
_red_cards: dict[str, tuple[int, int]] = {}


async def _ensure_group() -> None:
    try:
        await redis_client.xgroup_create(STREAM_MATCH_EVENTS, settings.consumer_group, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _publish_prediction(
    match_id: str, minute: int, home_prob: float, draw_prob: float, away_prob: float, model_version: str
) -> None:
    snapshot = {
        "match_id": match_id,
        "minute": minute,
        "home_prob": home_prob,
        "draw_prob": draw_prob,
        "away_prob": away_prob,
        "model_version": model_version,
    }
    payload = json.dumps(snapshot)
    key = f"winprob:{match_id}:current"
    await redis_client.set(key, payload, ex=settings.winprob_cache_ttl_seconds)
    await redis_client.publish(f"winprob:{match_id}", payload)


def _predict(match_id: str, minute: int, home_score: int, away_score: int) -> tuple[float, float, float, str]:
    home_team, away_team = _match_teams.get(match_id, (None, None))
    red_home, red_away = _red_cards.get(match_id, (0, 0))

    features = build_feature_vector(
        minute=minute,
        home_score=home_score,
        away_score=away_score,
        red_cards_home=red_home,
        red_cards_away=red_away,
        home_team=home_team,
        away_team=away_team,
    )

    real_result = model_loader.predict_proba(features)
    if real_result is not None:
        home_prob, draw_prob, away_prob = real_result
        version = model_loader.active_version(BASELINE_MODEL_VERSION)
    else:
        home_prob, draw_prob, away_prob = baseline_predict(home_score, away_score, minute)
        version = BASELINE_MODEL_VERSION

    return home_prob, draw_prob, away_prob, version


async def _handle_event(envelope: MatchEventEnvelope) -> None:
    data = envelope.data

    if envelope.event_type == "match.scheduled":
        _match_teams[envelope.match_id] = (data.get("home_team"), data.get("away_team"))
        _red_cards.setdefault(envelope.match_id, (0, 0))
        return

    if envelope.event_type not in _SCORABLE_EVENTS:
        return

    if envelope.event_type == "match.card" and data.get("card_type") == "red":
        red_home, red_away = _red_cards.get(envelope.match_id, (0, 0))
        if data.get("team") == "home":
            red_home += 1
        else:
            red_away += 1
        _red_cards[envelope.match_id] = (red_home, red_away)

    minute = data.get("minute", 0)
    home_score = data.get("home_score", 0)
    away_score = data.get("away_score", 0)

    home_prob, draw_prob, away_prob, model_version = _predict(envelope.match_id, minute, home_score, away_score)

    async with async_session() as session:
        session.add(
            Prediction(
                match_id=envelope.match_id,
                minute=minute,
                home_prob=home_prob,
                draw_prob=draw_prob,
                away_prob=away_prob,
                model_version=model_version,
            )
        )
        await session.commit()

    await _publish_prediction(envelope.match_id, minute, home_prob, draw_prob, away_prob, model_version)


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
