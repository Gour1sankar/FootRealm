"""
CLAUDE.md §6 / plan.md Phase 2: "a deliberately simple baseline model first
... before investing in the full XGBoost feature pipeline — validates the
event->recompute->publish loop before optimizing prediction quality."

This is a closed-form heuristic, not a trained model — there's no
historical match data yet to train on. It satisfies the exact same
interface (match_id, minute, home_score, away_score) -> three probabilities
that the real XGBoost model (loaded from MinIO, CLAUDE.md §6) will serve
once training data exists, so swapping it in later touches only this
function, not the consumer/serving loop around it.
"""
from __future__ import annotations

import math

MODEL_VERSION = "baseline-heuristic-v1"


def predict(home_score: int, away_score: int, minute: int) -> tuple[float, float, float]:
    minute = max(0, min(minute, 90))
    time_factor = minute / 90
    diff = home_score - away_score

    # Draw becomes less likely as the match progresses and as the score gap widens.
    draw_prob = (0.28 * (1 - time_factor) + 0.05) * math.exp(-0.6 * abs(diff))
    draw_prob = max(0.03, min(draw_prob, 0.35))

    # Remaining probability splits between home/away via a logistic function
    # of goal difference, weighted more heavily as the match wears on.
    logit = diff * (0.8 + 1.6 * time_factor)
    home_share = 1 / (1 + math.exp(-logit))

    remaining = 1 - draw_prob
    home_prob = remaining * home_share
    away_prob = remaining * (1 - home_share)

    return round(home_prob, 4), round(draw_prob, 4), round(away_prob, 4)
