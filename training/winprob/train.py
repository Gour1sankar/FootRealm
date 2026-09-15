"""Offline winprob model training — CLAUDE.md §6. Trains an XGBoost
multi-class classifier (home_win/draw/away_win) on synthetic match data
(see synthetic_data.py — no real historical dataset is available in this
environment), evaluates it on a held-out split, saves the model as
XGBoost native `.json`, uploads it to MinIO, and records it in
`model_registry` as the active version (deactivating any previous one).

Run via `docker compose run --rm winprob-train` (Compose
`profiles: ["tools"]`) — the same pattern as `chatbot-kb-ingest`/
`chatbot-eval`: manual/periodic, never part of a live request. Runs inside
the api-service image, so `app.*` imports resolve via PYTHONPATH=/app the
same way they do for the service itself.
"""
from __future__ import annotations

import asyncio
import io
import random
from datetime import datetime, timezone

import numpy as np
import xgboost as xgb
from minio import Minio
from sqlalchemy import select

from app.winprob.config import settings
from app.winprob.db import async_session
from app.winprob.models import ModelRegistry
from synthetic_data import TrainingRow, generate_dataset

MODEL_VERSION_PREFIX = "xgboost-v"


def _train_test_split(
    rows: list[TrainingRow], test_fraction: float, seed: int
) -> tuple[list[TrainingRow], list[TrainingRow]]:
    rng = random.Random(seed)
    indices = list(range(len(rows)))
    rng.shuffle(indices)
    split = int(len(indices) * (1 - test_fraction))
    train_idx, test_idx = indices[:split], indices[split:]
    return [rows[i] for i in train_idx], [rows[i] for i in test_idx]


def _to_arrays(rows: list[TrainingRow]) -> tuple[np.ndarray, np.ndarray]:
    X = np.array([r.features for r in rows], dtype=np.float32)
    y = np.array([r.label for r in rows], dtype=np.int32)
    return X, y


def _log_loss(y_true: np.ndarray, probs: np.ndarray) -> float:
    eps = 1e-12
    clipped = np.clip(probs[np.arange(len(y_true)), y_true], eps, 1 - eps)
    return float(-np.mean(np.log(clipped)))


def _accuracy(y_true: np.ndarray, probs: np.ndarray) -> float:
    return float(np.mean(probs.argmax(axis=1) == y_true))


def train_model() -> tuple[xgb.Booster, dict]:
    rows = generate_dataset()
    train_rows, test_rows = _train_test_split(rows, test_fraction=0.2, seed=7)

    X_train, y_train = _to_arrays(train_rows)
    X_test, y_test = _to_arrays(test_rows)

    dtrain = xgb.DMatrix(X_train, label=y_train)
    dtest = xgb.DMatrix(X_test, label=y_test)

    params = {
        "objective": "multi:softprob",
        "num_class": 3,
        "max_depth": 4,
        "eta": 0.1,
        "eval_metric": "mlogloss",
    }
    booster = xgb.train(params, dtrain, num_boost_round=200, evals=[(dtest, "test")], verbose_eval=False)

    test_probs = booster.predict(dtest)
    metrics = {
        "log_loss": round(_log_loss(y_test, test_probs), 4),
        "accuracy": round(_accuracy(y_test, test_probs), 4),
        "train_rows": len(train_rows),
        "test_rows": len(test_rows),
        "note": "trained on synthetic simulated-match data — see training/winprob/synthetic_data.py",
    }
    return booster, metrics


def upload_to_minio(booster: xgb.Booster, version: str) -> str:
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_root_user,
        secret_key=settings.minio_root_password,
        secure=False,
    )
    if not client.bucket_exists(settings.minio_bucket_models):
        client.make_bucket(settings.minio_bucket_models)

    raw = booster.save_raw(raw_format="json")
    object_name = f"winprob/{version}.json"
    client.put_object(settings.minio_bucket_models, object_name, io.BytesIO(raw), length=len(raw))
    return f"{settings.minio_bucket_models}/{object_name}"


async def register_model(version: str, metrics: dict, artifact_uri: str) -> None:
    async with async_session() as session:
        # Only one model is ever active at a time — deactivate whatever
        # was active before this new one takes over.
        result = await session.execute(select(ModelRegistry).where(ModelRegistry.active.is_(True)))
        for row in result.scalars().all():
            row.active = False

        session.add(
            ModelRegistry(
                version=version,
                trained_at=datetime.now(timezone.utc),
                metrics=metrics,
                artifact_uri=artifact_uri,
                active=True,
            )
        )
        await session.commit()


async def main() -> None:
    version = f"{MODEL_VERSION_PREFIX}{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    print("Training winprob model on synthetic data...")
    booster, metrics = train_model()
    print(f"Metrics: {metrics}")

    artifact_uri = upload_to_minio(booster, version)
    print(f"Uploaded model artifact to MinIO: {artifact_uri}")

    await register_model(version, metrics, artifact_uri)
    print(f"Registered model_registry row for version {version} (active=True)")
    print("Restart api-service (or wait for its next startup) to load this model.")


if __name__ == "__main__":
    asyncio.run(main())
