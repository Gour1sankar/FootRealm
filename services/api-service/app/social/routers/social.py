"""
CLAUDE.md §3 social-service REST surface.

Per-service business authorization (CLAUDE.md §2 "Beyond 'are you logged
in'"): every mutation acts on behalf of the authenticated caller
(`claims.sub`) only — a user can never follow/unfollow/block on someone
else's behalf, and only the addressee of a friend request may accept it.
auth-service never sees or adjudicates any of this.
"""
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from footrealm_shared.jwt import UserClaims, get_current_user
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.social.db import get_db
from app.social.models import Block, Follow, FriendRequest, Friendship
from app.social.redis_client import redis_client
from app.social.schemas import (
    BlockResponse,
    FollowResponse,
    FriendRequestCreate,
    FriendRequestResponse,
    FriendshipResponse,
)

router = APIRouter(prefix="/social", tags=["social"])


async def _publish(event_type: str, data: dict) -> None:
    await redis_client.publish(event_type, json.dumps(data))


@router.post("/follow/{user_id}", status_code=status.HTTP_201_CREATED)
async def follow(
    user_id: uuid.UUID, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    follower_id = uuid.UUID(claims.sub)
    if follower_id == user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot follow yourself")

    existing = await db.execute(
        select(Follow).where(Follow.follower_id == follower_id, Follow.followee_id == user_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already following this user")

    db.add(Follow(follower_id=follower_id, followee_id=user_id))
    await db.commit()

    await _publish("social.follow_created", {"follower_id": str(follower_id), "followee_id": str(user_id)})
    return {"status": "followed"}


@router.delete("/follow/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unfollow(
    user_id: uuid.UUID, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    follower_id = uuid.UUID(claims.sub)
    result = await db.execute(
        select(Follow).where(Follow.follower_id == follower_id, Follow.followee_id == user_id)
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        await db.delete(existing)
        await db.commit()


@router.get("/followers/{user_id}", response_model=list[FollowResponse])
async def followers(user_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[FollowResponse]:
    result = await db.execute(select(Follow).where(Follow.followee_id == user_id))
    return [FollowResponse(user_id=f.follower_id, created_at=f.created_at) for f in result.scalars().all()]


@router.get("/following/{user_id}", response_model=list[FollowResponse])
async def following(user_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[FollowResponse]:
    result = await db.execute(select(Follow).where(Follow.follower_id == user_id))
    return [FollowResponse(user_id=f.followee_id, created_at=f.created_at) for f in result.scalars().all()]


@router.get("/friend-requests", response_model=list[FriendRequestResponse])
async def list_friend_requests(
    direction: str = "incoming",
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[FriendRequest]:
    """Needed by the frontend to show pending incoming requests with an
    Accept button (CLAUDE.md §10) — without this, a request's id is
    unknowable to the addressee and POST /friend-requests/{id}/accept has
    nothing to target."""
    user_id = uuid.UUID(claims.sub)
    column = FriendRequest.addressee_id if direction == "incoming" else FriendRequest.requester_id
    result = await db.execute(
        select(FriendRequest).where(column == user_id, FriendRequest.status == "pending")
    )
    return list(result.scalars().all())


@router.post("/friend-requests", response_model=FriendRequestResponse, status_code=status.HTTP_201_CREATED)
async def create_friend_request(
    payload: FriendRequestCreate,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendRequest:
    requester_id = uuid.UUID(claims.sub)
    if requester_id == payload.addressee_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot send a friend request to yourself")

    existing = await db.execute(
        select(FriendRequest).where(
            FriendRequest.requester_id == requester_id,
            FriendRequest.addressee_id == payload.addressee_id,
            FriendRequest.status == "pending",
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A pending friend request already exists")

    friend_request = FriendRequest(requester_id=requester_id, addressee_id=payload.addressee_id)
    db.add(friend_request)
    await db.commit()
    await db.refresh(friend_request)
    return friend_request


@router.post("/friend-requests/{request_id}/accept", response_model=FriendshipResponse)
async def accept_friend_request(
    request_id: uuid.UUID,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendshipResponse:
    friend_request = await db.get(FriendRequest, request_id)
    if friend_request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Friend request not found")

    current_user_id = uuid.UUID(claims.sub)
    if friend_request.addressee_id != current_user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the addressee can accept this request")
    if friend_request.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "Friend request is not pending")

    friend_request.status = "accepted"
    friend_request.responded_at = datetime.now(timezone.utc)

    user_id_a, user_id_b = sorted([friend_request.requester_id, friend_request.addressee_id], key=str)
    friendship = Friendship(user_id_a=user_id_a, user_id_b=user_id_b)
    db.add(friendship)
    await db.commit()
    await db.refresh(friendship)

    await _publish(
        "social.friend_request_accepted",
        {"requester_id": str(friend_request.requester_id), "addressee_id": str(friend_request.addressee_id)},
    )

    friend_id = friend_request.requester_id if current_user_id == friend_request.addressee_id else friend_request.addressee_id
    return FriendshipResponse(id=friendship.id, friend_id=friend_id, created_at=friendship.created_at)


@router.post("/block/{user_id}", status_code=status.HTTP_201_CREATED)
async def block_user(
    user_id: uuid.UUID, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    blocker_id = uuid.UUID(claims.sub)
    if blocker_id == user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot block yourself")

    existing = await db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == user_id))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already blocked")

    db.add(Block(blocker_id=blocker_id, blocked_id=user_id))
    await db.commit()
    return {"status": "blocked"}


@router.delete("/block/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unblock_user(
    user_id: uuid.UUID, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> None:
    blocker_id = uuid.UUID(claims.sub)
    result = await db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == user_id))
    existing = result.scalar_one_or_none()
    if existing is not None:
        await db.delete(existing)
        await db.commit()


@router.get("/blocked", response_model=list[BlockResponse])
async def blocked_users(
    claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[BlockResponse]:
    blocker_id = uuid.UUID(claims.sub)
    result = await db.execute(select(Block).where(Block.blocker_id == blocker_id))
    return [BlockResponse(user_id=b.blocked_id, created_at=b.created_at) for b in result.scalars().all()]
