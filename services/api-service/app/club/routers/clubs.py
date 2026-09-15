"""
CLAUDE.md §3 club-service REST surface.

Per-service business authorization (CLAUDE.md §2 "Beyond 'are you logged
in'"): posting in a club requires actual membership (owner or member) —
checked here, not in auth-service, which only ever answers "who is this."
"""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from footrealm_shared.jwt import UserClaims, get_current_user
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.club.db import get_db
from app.club.models import Club, ClubMember, ClubPost
from app.club.redis_client import redis_client
from app.club.schemas import ClubCreate, ClubPostCreate, ClubPostResponse, ClubResponse

router = APIRouter(prefix="/clubs", tags=["clubs"])


async def _publish(event_type: str, data: dict) -> None:
    await redis_client.publish(event_type, json.dumps(data))


async def _member_count(db: AsyncSession, club_id: uuid.UUID) -> int:
    result = await db.execute(select(func.count()).select_from(ClubMember).where(ClubMember.club_id == club_id))
    return result.scalar_one()


async def _to_response(db: AsyncSession, club: Club) -> ClubResponse:
    return ClubResponse(
        id=club.id,
        name=club.name,
        description=club.description,
        team_affiliation=club.team_affiliation,
        owner_id=club.owner_id,
        member_count=await _member_count(db, club.id),
        created_at=club.created_at,
    )


async def _is_member(db: AsyncSession, club_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    result = await db.execute(
        select(ClubMember).where(ClubMember.club_id == club_id, ClubMember.user_id == user_id)
    )
    return result.scalar_one_or_none() is not None


@router.post("", response_model=ClubResponse, status_code=status.HTTP_201_CREATED)
async def create_club(
    payload: ClubCreate, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> ClubResponse:
    owner_id = uuid.UUID(claims.sub)
    club = Club(
        name=payload.name,
        description=payload.description,
        team_affiliation=payload.team_affiliation,
        owner_id=owner_id,
    )
    db.add(club)
    await db.flush()

    db.add(ClubMember(club_id=club.id, user_id=owner_id, role="owner"))
    await db.commit()
    await db.refresh(club)

    return await _to_response(db, club)


@router.get("", response_model=list[ClubResponse])
async def list_clubs(db: AsyncSession = Depends(get_db)) -> list[ClubResponse]:
    result = await db.execute(select(Club).order_by(Club.created_at.desc()))
    clubs = result.scalars().all()
    return [await _to_response(db, club) for club in clubs]


@router.get("/{club_id}", response_model=ClubResponse)
async def get_club(club_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> ClubResponse:
    club = await db.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    return await _to_response(db, club)


@router.post("/{club_id}/join", status_code=status.HTTP_201_CREATED)
async def join_club(
    club_id: uuid.UUID, claims: UserClaims = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict:
    club = await db.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")

    user_id = uuid.UUID(claims.sub)
    if await _is_member(db, club_id, user_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already a member of this club")

    db.add(ClubMember(club_id=club_id, user_id=user_id, role="member"))
    await db.commit()

    await _publish("club.member_joined", {"club_id": str(club_id), "user_id": str(user_id), "role": "member"})
    return {"status": "joined"}


@router.post("/{club_id}/posts", response_model=ClubPostResponse, status_code=status.HTTP_201_CREATED)
async def create_post(
    club_id: uuid.UUID,
    payload: ClubPostCreate,
    claims: UserClaims = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ClubPost:
    club = await db.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")

    user_id = uuid.UUID(claims.sub)
    if not await _is_member(db, club_id, user_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Must be a club member to post")

    post = ClubPost(club_id=club_id, user_id=user_id, content=payload.content)
    db.add(post)
    await db.commit()
    await db.refresh(post)
    return post


@router.get("/{club_id}/posts", response_model=list[ClubPostResponse])
async def list_posts(club_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> list[ClubPost]:
    club = await db.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")

    result = await db.execute(select(ClubPost).where(ClubPost.club_id == club_id).order_by(ClubPost.created_at))
    return list(result.scalars().all())
