"""Outlier scoring and engagement math."""

from __future__ import annotations

from statistics import median
from typing import Iterable


def compute_weighted_engagement(
    likes: int = 0,
    comments: int = 0,
    reposts: int = 0,
    views: int = 0,
) -> float:
    """Weighted engagement score favoring high-intent signals (comments & reposts)."""
    score = float(max(likes, 0)) + float(max(comments, 0)) * 3.0 + float(max(reposts, 0)) * 2.0
    if score == 0.0 and views > 0:
        return float(views)
    return score


def compute_median_baseline(values: Iterable[float]) -> float:
    """Compute positive median baseline; returns 0.0 if no positive values exist."""
    positives = [float(v) for v in values if v is not None and float(v) > 0]
    if not positives:
        return 0.0
    return float(median(positives))


def compute_outlier_score(value: float, baseline: float) -> float:
    """Return value / baseline rounded to 2 decimals; 0.0 when baseline <= 0."""
    if baseline <= 0 or value <= 0:
        return 0.0
    return round(float(value) / float(baseline), 2)
