"""CLAUDE.md §3 ingestion-service REST surface. Never exposed via the
gateway — internal Docker network only (see gateway/nginx/conf.d/routes.conf)."""
from fastapi import APIRouter, HTTPException, status

from app.ingestion.config import settings
from app.ingestion.runner import runner

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.get("/status")
async def status_() -> dict:
    return {"status": runner.status, "provider": settings.provider}


@router.post("/simulate/start", status_code=status.HTTP_202_ACCEPTED)
async def simulate_start() -> dict:
    """Named "simulate" from the mock-provider era (CLAUDE.md §3) — for a
    real provider (INGESTION_PROVIDER=football_data) this just (re)starts
    the live poll loop, which normally auto-starts at app boot (see
    app/main.py) and wouldn't otherwise need manual triggering."""
    started = runner.start()
    if not started:
        raise HTTPException(status.HTTP_409_CONFLICT, "A simulation run is already in progress")
    return {"status": runner.status, "provider": settings.provider}
