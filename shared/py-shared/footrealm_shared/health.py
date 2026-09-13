"""Shared `/health` router — CLAUDE.md §2."""
from __future__ import annotations

from fastapi import APIRouter


def build_health_router(service_name: str) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    return router
