"""
Background consumer — CLAUDE.md §4: a consumer group on `stream:match-events`.
`match.scheduled` schedules the T-15 kickoff reminder (app/scheduler.py);
kickoff/goal/halftime/fulltime each produce a broadcast notification — see
app/notify.py's docstring for why these are broadcast rather than
per-user: there is no "follow this match" feature anywhere in the
architecture yet to derive a targeted audience from.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from footrealm_shared.events import STREAM_MATCH_EVENTS, MatchEventEnvelope

from app.notification.config import settings
from app.notification.notify import create_notification
from app.notification.redis_client import redis_client
from app.notification.scheduler import schedule_kickoff_reminder

logger = logging.getLogger(__name__)

_NOTIFY_EVENTS = {"match.kickoff", "match.goal", "match.halftime", "match.fulltime"}


async def _ensure_group() -> None:
    try:
        await redis_client.xgroup_create(
            STREAM_MATCH_EVENTS, settings.match_consumer_group, id="0", mkstream=True
        )
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _handle_event(envelope: MatchEventEnvelope) -> None:
    data = envelope.data

    if envelope.event_type == "match.scheduled":
        schedule_kickoff_reminder(
            envelope.match_id,
            data.get("home_team", "Home"),
            data.get("away_team", "Away"),
            datetime.fromisoformat(data["kickoff_time"]),
        )
        return

    if envelope.event_type in _NOTIFY_EVENTS:
        await create_notification(
            user_id=None,
            notif_type=envelope.event_type,
            payload={"match_id": envelope.match_id, **data},
        )


async def run_consumer() -> None:
    await _ensure_group()
    logger.info("notification-service match-event consumer started")

    while True:
        try:
            response = await redis_client.xreadgroup(
                groupname=settings.match_consumer_group,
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
                    await redis_client.xack(STREAM_MATCH_EVENTS, settings.match_consumer_group, message_id)
