"""CLAUDE.md §3 match-service REST surface."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.match.db import get_db
from app.match.models import Match, MatchEvent
from app.match.schemas import MatchEventResponse, MatchResponse

router = APIRouter(prefix="/matches", tags=["matches"])


def _to_response(match: Match) -> MatchResponse:
    return MatchResponse(
        id=match.id,
        home_team=match.home_team.name,
        away_team=match.away_team.name,
        competition=match.competition.name,
        kickoff_time=match.kickoff_time,
        status=match.status,
        home_score=match.home_score,
        away_score=match.away_score,
        current_minute=match.current_minute,
    )


def _base_query():
    return select(Match).options(
        selectinload(Match.home_team), selectinload(Match.away_team), selectinload(Match.competition)
    )


@router.get("/live", response_model=list[MatchResponse])
async def live_matches(db: AsyncSession = Depends(get_db)) -> list[MatchResponse]:
    result = await db.execute(_base_query().where(Match.status.in_(["live", "halftime"])))
    return [_to_response(m) for m in result.scalars().all()]


@router.get("/history", response_model=list[MatchResponse])
async def match_history(days: int = 7, db: AsyncSession = Depends(get_db)) -> list[MatchResponse]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        _base_query()
        .where(Match.status == "finished", Match.kickoff_time >= since)
        .order_by(Match.kickoff_time.desc())
    )
    return [_to_response(m) for m in result.scalars().all()]


@router.get("/{match_id}", response_model=MatchResponse)
async def get_match(match_id: str, db: AsyncSession = Depends(get_db)) -> MatchResponse:
    result = await db.execute(_base_query().where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if match is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Match not found")
    return _to_response(match)


@router.get("/{match_id}/events", response_model=list[MatchEventResponse])
async def get_match_events(match_id: str, db: AsyncSession = Depends(get_db)) -> list[MatchEventResponse]:
    result = await db.execute(
        select(MatchEvent).where(MatchEvent.match_id == match_id).order_by(MatchEvent.created_at)
    )
    return [
        MatchEventResponse(
            id=str(e.id),
            match_id=e.match_id,
            event_type=e.event_type,
            minute=e.minute,
            payload=e.payload,
            created_at=e.created_at,
        )
        for e in result.scalars().all()
    ]
