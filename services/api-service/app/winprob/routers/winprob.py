"""CLAUDE.md §3 winprob-service REST surface."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.winprob.db import get_db
from app.winprob.models import Prediction
from app.winprob.schemas import WinProbResponse

router = APIRouter(prefix="/winprob", tags=["winprob"])


def _to_response(prediction: Prediction) -> WinProbResponse:
    return WinProbResponse(
        match_id=prediction.match_id,
        minute=prediction.minute,
        home_prob=prediction.home_prob,
        draw_prob=prediction.draw_prob,
        away_prob=prediction.away_prob,
        model_version=prediction.model_version,
        created_at=prediction.created_at,
    )


@router.get("/{match_id}/current", response_model=WinProbResponse)
async def current(match_id: str, db: AsyncSession = Depends(get_db)) -> WinProbResponse:
    result = await db.execute(
        select(Prediction)
        .where(Prediction.match_id == match_id)
        .order_by(Prediction.created_at.desc())
        .limit(1)
    )
    prediction = result.scalar_one_or_none()
    if prediction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No prediction yet for this match")
    return _to_response(prediction)


@router.get("/{match_id}/history", response_model=list[WinProbResponse])
async def history(match_id: str, db: AsyncSession = Depends(get_db)) -> list[WinProbResponse]:
    result = await db.execute(
        select(Prediction).where(Prediction.match_id == match_id).order_by(Prediction.created_at)
    )
    return [_to_response(p) for p in result.scalars().all()]
