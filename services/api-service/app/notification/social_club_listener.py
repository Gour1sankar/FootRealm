"""
Background listener — CLAUDE.md §3: "subscriber on `social.*`/`club.*`".
Plain Redis pub/sub (CLAUDE.md §4: low-stakes, at-most-once is fine here —
unlike the match-event Stream, a missed follow/join notification isn't
critical and each event is independently idempotent-ish).

Every one of these three events carries the exact user_id to notify in
its own payload, so — unlike match events — these are properly targeted,
not broadcast:
  - social.follow_created        -> the followee ("X started following you")
  - social.friend_request_accepted -> the requester ("your request was accepted")
  - club.member_joined           -> the joiner themself, as a join confirmation
    (notifying the club *owner* instead would need club-service to expose
    an owner lookup, which doesn't exist — not worth the coupling for this).
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid

from app.notification.notify import create_notification
from app.notification.redis_client import redis_client

logger = logging.getLogger(__name__)

_CHANNELS = ("social.follow_created", "social.friend_request_accepted", "club.member_joined")


async def _handle(channel: str, data: dict) -> None:
    if channel == "social.follow_created":
        await create_notification(
            user_id=uuid.UUID(data["followee_id"]),
            notif_type="social.follow_created",
            payload=data,
        )
    elif channel == "social.friend_request_accepted":
        await create_notification(
            user_id=uuid.UUID(data["requester_id"]),
            notif_type="social.friend_request_accepted",
            payload=data,
        )
    elif channel == "club.member_joined":
        await create_notification(
            user_id=uuid.UUID(data["user_id"]),
            notif_type="club.member_joined",
            payload=data,
        )


async def run_listener() -> None:
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(*_CHANNELS)
    logger.info("notification-service social/club listener started")

    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                data = json.loads(message["data"])
                await _handle(message["channel"], data)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Failed to process %s message", message["channel"])
    finally:
        await pubsub.unsubscribe(*_CHANNELS)
        await pubsub.close()
