"""Loads the active trained winprob model from MinIO into memory at
startup — CLAUDE.md §6: "winprob-service loads the active model into
memory at startup ... no per-request disk/network I/O." Falls back to the
closed-form baseline heuristic (app/winprob/baseline_model.py) if no model
has ever been trained (training/winprob/train.py hasn't been run yet) —
so a fresh checkout still boots and serves predictions instead of
crashing, and running `docker compose run --rm winprob-train` is a
strictly additive upgrade, not a required setup step.

Same "load a model into memory once, module-level singleton" convention
chatbot-service's `warm_up()` functions established (Phase 7/8) for its
own ML models.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import xgboost as xgb
from minio import Minio
from sqlalchemy import select

from app.winprob.baseline_model import MODEL_VERSION as BASELINE_MODEL_VERSION
from app.winprob.config import settings
from app.winprob.db import async_session
from app.winprob.models import ModelRegistry

logger = logging.getLogger(__name__)

_booster: xgb.Booster | None = None
_active_version: str | None = None


def is_real_model_loaded() -> bool:
    return _booster is not None


def active_version(fallback_version: str) -> str:
    return _active_version or fallback_version


def _load_booster_sync(artifact_uri: str) -> xgb.Booster:
    bucket, _, object_name = artifact_uri.partition("/")
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_root_user,
        secret_key=settings.minio_root_password,
        secure=False,
    )
    response = client.get_object(bucket, object_name)
    try:
        raw = response.read()
    finally:
        response.close()
        response.release_conn()

    booster = xgb.Booster()
    booster.load_model(bytearray(raw))
    return booster


async def warm_up() -> None:
    global _booster, _active_version

    async with async_session() as session:
        result = await session.execute(select(ModelRegistry).where(ModelRegistry.active.is_(True)))
        row = result.scalar_one_or_none()

        if row is None:
            # Nothing trained yet — record the baseline heuristic as the
            # active "model" so model_registry always reflects what's
            # actually serving (CLAUDE.md §6's documented shape), rather
            # than staying empty until the first real training run.
            row = ModelRegistry(
                version=BASELINE_MODEL_VERSION,
                trained_at=datetime.now(timezone.utc),
                metrics={"note": "closed-form heuristic, not trained — see app/winprob/baseline_model.py"},
                artifact_uri=None,
                active=True,
            )
            session.add(row)
            await session.commit()

    if not row.artifact_uri:
        logger.warning(
            "No trained winprob model artifact in model_registry — serving the baseline heuristic. "
            "Run `docker compose run --rm winprob-train` to train and activate a real model."
        )
        return

    try:
        _booster = await asyncio.to_thread(_load_booster_sync, row.artifact_uri)
        _active_version = row.version
        logger.info("Loaded winprob model %s from MinIO", row.version)
    except Exception:
        logger.exception(
            "Failed to load winprob model %s from MinIO — serving the baseline heuristic instead", row.version
        )
        _booster = None


def predict_proba(features: list[float]) -> tuple[float, float, float] | None:
    """Returns (home_prob, draw_prob, away_prob), or None if no real model
    is loaded — callers fall back to the baseline heuristic in that case."""
    if _booster is None:
        return None
    probs = _booster.predict(xgb.DMatrix([features]))[0]
    return float(probs[0]), float(probs[1]), float(probs[2])
