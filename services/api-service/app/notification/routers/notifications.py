"""CLAUDE.md §3 notification-service REST surface.

Read-state is only tracked for user-scoped notifications (`user_id` set) —
broadcast notifications (match events; see app/notify.py) have no per-user
read tracking since there's no per-user row to mark, only the live WS push.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from footrealm_shared.jwt import UserClaims, get_current_user
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.notification.db import get_db
from app.notification.models import Notification, NotificationPreference
from app.notification.redis_client import redis_client
from app.notification.schemas import (
    NotificationResponse,
    PreferencesResponse,
    PreferencesUpdate,
    PresenceEntry,
    UnreadCountResponse,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])

_MAX_PRESENCE_USER_IDS = 100


@router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    limit: int = 50, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[Notification]:
    user_id = uuid.UUID(claims.sub)
    result = await db.execute(
        select(Notification)
        .where(or_(Notification.user_id == user_id, Notification.user_id.is_(None)))
        .order_by(Notification.created_at.desc())
        .limit(min(limit, 200))
    )
    return list(result.scalars().all())


@router.post("/{notification_id}/read", response_model=NotificationResponse)
async def mark_read(
    notification_id: uuid.UUID,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Notification:
    notification = await db.get(Notification, notification_id)
    if notification is None or notification.user_id != uuid.UUID(claims.sub):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")

    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(notification)
    return notification


@router.get("/unread-count", response_model=UnreadCountResponse)
async def unread_count(
    claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> UnreadCountResponse:
    user_id = uuid.UUID(claims.sub)
    result = await db.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
    )
    return UnreadCountResponse(unread_count=result.scalar_one())


@router.get("/presence", response_model=dict[str, PresenceEntry])
async def get_presence(
    user_ids: str, claims: UserClaims = Depends(get_current_user)
) -> dict[str, PresenceEntry]:
    """Batched online/last-seen lookup for the chat room list and thread
    header (app/notification/routers/ws.py writes these keys). Polled by
    the frontend every ~30s rather than pushed — see CLAUDE.md §7-adjacent
    scope note in the chat redesign plan: no new WS message type for this."""
    ids = [uid for uid in user_ids.split(",") if uid][:_MAX_PRESENCE_USER_IDS]
    result: dict[str, PresenceEntry] = {}
    for user_id in ids:
        online = bool(await redis_client.exists(f"presence:online:{user_id}"))
        last_seen_raw = await redis_client.get(f"presence:last_seen:{user_id}")
        result[user_id] = PresenceEntry(online=online, last_seen=last_seen_raw)
    return result


@router.patch("/preferences", response_model=PreferencesResponse)
async def update_preferences(
    payload: PreferencesUpdate,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationPreference:
    user_id = uuid.UUID(claims.sub)
    prefs = await db.get(NotificationPreference, user_id)
    if prefs is None:
        prefs = NotificationPreference(user_id=user_id)
        db.add(prefs)

    if payload.kickoff_alerts is not None:
        prefs.kickoff_alerts = payload.kickoff_alerts
    if payload.goal_alerts is not None:
        prefs.goal_alerts = payload.goal_alerts
    if payload.social_alerts is not None:
        prefs.social_alerts = payload.social_alerts

    await db.commit()
    await db.refresh(prefs)
    return prefs
