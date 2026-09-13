"""CLAUDE.md §3 ingestion-service REST surface. Never exposed via the
gateway — internal Docker network only (see gateway/nginx/conf.d/routes.conf)."""
from fastapi import APIRouter, HTTPException, status

from app.providers.mock_provider import MATCH_ID
from app.runner import runner

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.get("/status")
async def status_() -> dict:
    return {"status": runner.status, "match_id": MATCH_ID}


@router.post("/simulate/start", status_code=status.HTTP_202_ACCEPTED)
async def simulate_start() -> dict:
    started = runner.start()
    if not started:
        raise HTTPException(status.HTTP_409_CONFLICT, "A simulation run is already in progress")
    return {"status": runner.status, "match_id": MATCH_ID}
