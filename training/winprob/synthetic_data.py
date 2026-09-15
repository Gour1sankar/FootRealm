"""Synthetic training data for the winprob XGBoost model — CLAUDE.md §6.

There's no real historical match dataset available in this environment (no
internet access to fetch one, and the mock provider only ever plays one
scripted match). This generates simulated match trajectories instead: each
simulated match's score evolves minute-by-minute via a stochastic process
weighted by each side's Elo rating, and every in-game snapshot along the
way is labeled with that SAME simulated match's actual final outcome —
exactly the labeling principle a real historical dataset would use (what
actually happened at full time), just applied to a simulated match instead
of a real one. Swapping in real data later only means replacing this
module's output with real match snapshots + real final outcomes; the
feature engineering (footrealm_shared.winprob_features) and everything
downstream in train.py stay the same.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from footrealm_shared.winprob_features import build_feature_vector

CHECKPOINT_MINUTES = list(range(0, 91, 5))  # a snapshot/training row every 5 simulated minutes

HOME_WIN, DRAW, AWAY_WIN = 0, 1, 2


@dataclass
class TrainingRow:
    features: list[float]
    label: int  # HOME_WIN | DRAW | AWAY_WIN


def _simulate_one_match(rng: random.Random) -> list[TrainingRow]:
    home_elo = rng.gauss(1500, 150)
    away_elo = rng.gauss(1500, 150)
    tier = rng.choice([1, 2, 3])
    elo_diff = home_elo - away_elo

    # Baseline goals-per-minute plus a symmetric Elo-driven tilt — a team
    # ~200 Elo points stronger scores noticeably more often, not
    # deterministically more (real football is high-variance).
    home_goal_rate = max(0.004, 0.018 + 0.00004 * elo_diff)
    away_goal_rate = max(0.004, 0.018 - 0.00004 * elo_diff)
    red_card_rate = 0.0015

    home_score = away_score = 0
    red_home = red_away = 0
    snapshots: list[tuple[int, int, int, int, int]] = []

    for minute in range(91):
        if rng.random() < home_goal_rate:
            home_score += 1
        if rng.random() < away_goal_rate:
            away_score += 1
        if rng.random() < red_card_rate:
            if rng.random() < 0.5:
                red_home += 1
            else:
                red_away += 1
        if minute in CHECKPOINT_MINUTES:
            snapshots.append((minute, home_score, away_score, red_home, red_away))

    if home_score > away_score:
        label = HOME_WIN
    elif home_score == away_score:
        label = DRAW
    else:
        label = AWAY_WIN

    rows = []
    for minute, h, a, rh, ra in snapshots:
        features = build_feature_vector(
            minute=minute,
            home_score=h,
            away_score=a,
            red_cards_home=rh,
            red_cards_away=ra,
            elo_diff=elo_diff,
            tier=tier,
        )
        rows.append(TrainingRow(features=features, label=label))
    return rows


def generate_dataset(num_matches: int = 4000, seed: int = 42) -> list[TrainingRow]:
    rng = random.Random(seed)
    rows: list[TrainingRow] = []
    for _ in range(num_matches):
        rows.extend(_simulate_one_match(rng))
    return rows
