"""Apify free-tier ($5/mo credits) watchlist fetcher for LinkedIn & X outliers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from outlier_vault.markdown_writer import ContentItem
from outlier_vault.outliers import (
    compute_median_baseline,
    compute_outlier_score,
    compute_weighted_engagement,
)

APIFY_API_BASE = "https://api.apify.com/v2"


@dataclass
class ApifyFetchResult:
    items: list[ContentItem]
    targets_checked: int = 0
    raw_items_returned: int = 0
    dry_run: bool = False
    errors: list[str] | None = None


def _run_actor_sync(
    client: httpx.Client,
    token: str,
    actor_id: str,
    actor_input: dict[str, Any],
) -> list[dict[str, Any]]:
    # Apify API expects '~' instead of '/' in actor IDs in URL paths
    safe_actor = actor_id.replace("/", "~")
    url = f"{APIFY_API_BASE}/acts/{safe_actor}/run-sync-get-dataset-items"
    resp = client.post(
        url,
        params={"token": token, "clean": "true"},
        json=actor_input,
        timeout=120.0,
    )
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def _extract_int(obj: dict[str, Any], *keys: str) -> int:
    for key in keys:
        val = obj.get(key)
        if isinstance(val, (int, float)):
            return int(val)
        if isinstance(val, str) and val.isdigit():
            return int(val)
    return 0


def _score_and_filter_group(
    platform: str,
    author: str,
    raw_posts: list[dict[str, Any]],
    outlier_threshold: float,
) -> list[ContentItem]:
    parsed_records: list[tuple[dict[str, Any], float, int, int, int, int]] = []
    for post in raw_posts:
        likes = _extract_int(post, "likes", "numLikes", "likeCount", "favorite_count", "totalReactionCount")
        comments = _extract_int(post, "comments", "numComments", "replyCount", "reply_count", "commentsCount")
        reposts = _extract_int(post, "reposts", "numShares", "retweetCount", "retweet_count", "repostsCount")
        views = _extract_int(post, "views", "viewCount", "impressions")
        eng = compute_weighted_engagement(likes=likes, comments=comments, reposts=reposts, views=views)
        parsed_records.append((post, eng, likes, comments, reposts, views))

    baseline = compute_median_baseline(rec[1] for rec in parsed_records)
    if baseline <= 0:
        return []

    outliers: list[ContentItem] = []
    for post, eng, likes, comments, reposts, views in parsed_records:
        score = compute_outlier_score(eng, baseline)
        if score < outlier_threshold:
            continue

        text = str(
            post.get("text")
            or post.get("full_text")
            or post.get("commentary")
            or post.get("content")
            or ""
        ).strip()
        url = str(
            post.get("url")
            or post.get("postUrl")
            or post.get("twitterUrl")
            or post.get("permalink")
            or ""
        ).strip()
        published = str(
            post.get("postedAtISO")
            or post.get("createdAt")
            or post.get("posted_at")
            or ""
        )[:10]

        outliers.append(
            ContentItem(
                item_type="outlier",
                platform=platform,
                author=author,
                url=url,
                published_at=published,
                text=text[:6000],
                likes=likes,
                comments=comments,
                reposts=reposts,
                views=views,
                outlier_score=score,
                baseline_metric=baseline,
                source_context=f"Creator median weighted engagement: {baseline:.1f} (across {len(raw_posts)} posts)",
            )
        )
    return outliers


def fetch_linkedin_apify_outliers(
    token: str,
    profiles: list[str],
    actor_id: str = "apimaestro/linkedin-profile-posts",
    max_posts_per_profile: int = 10,
    outlier_threshold: float = 2.0,
    dry_run: bool = False,
    client: httpx.Client | None = None,
) -> ApifyFetchResult:
    if not profiles:
        return ApifyFetchResult(items=[], dry_run=dry_run, errors=[])
    if dry_run:
        return ApifyFetchResult(
            items=[],
            targets_checked=len(profiles),
            raw_items_returned=0,
            dry_run=True,
            errors=[],
        )
    if not token:
        return ApifyFetchResult(
            items=[],
            errors=["APIFY_API_TOKEN is not set; skipping LinkedIn Apify sweep."],
        )

    close_after = False
    if client is None:
        client = httpx.Client(timeout=120.0)
        close_after = True

    results: list[ContentItem] = []
    errors: list[str] = []
    total_raw = 0

    try:
        for profile in profiles:
            try:
                raw_posts = _run_actor_sync(
                    client,
                    token,
                    actor_id,
                    {"username": profile, "limit": max_posts_per_profile},
                )
                total_raw += len(raw_posts)
                author = str(
                    (raw_posts[0].get("author") or {}).get("name")
                    if raw_posts and isinstance(raw_posts[0].get("author"), dict)
                    else (raw_posts[0].get("authorName") if raw_posts else profile)
                ) or profile
                results.extend(
                    _score_and_filter_group("linkedin", author, raw_posts, outlier_threshold)
                )
            except httpx.HTTPError as exc:
                errors.append(f"Apify LinkedIn error for {profile}: {exc}")
    finally:
        if close_after:
            client.close()

    results.sort(key=lambda x: x.outlier_score or 0.0, reverse=True)
    return ApifyFetchResult(
        items=results,
        targets_checked=len(profiles),
        raw_items_returned=total_raw,
        errors=errors,
    )


def fetch_x_apify_outliers(
    token: str,
    handles: list[str],
    actor_id: str = "apidojo/tweet-scraper",
    max_posts_per_handle: int = 20,
    outlier_threshold: float = 2.0,
    dry_run: bool = False,
    client: httpx.Client | None = None,
) -> ApifyFetchResult:
    if not handles:
        return ApifyFetchResult(items=[], dry_run=dry_run, errors=[])
    if dry_run:
        return ApifyFetchResult(
            items=[],
            targets_checked=len(handles),
            raw_items_returned=0,
            dry_run=True,
            errors=[],
        )
    if not token:
        return ApifyFetchResult(
            items=[],
            errors=["APIFY_API_TOKEN is not set; skipping X Apify sweep."],
        )

    close_after = False
    if client is None:
        client = httpx.Client(timeout=120.0)
        close_after = True

    results: list[ContentItem] = []
    errors: list[str] = []
    total_raw = 0

    try:
        for raw_handle in handles:
            handle = raw_handle.strip().lstrip("@")
            try:
                raw_posts = _run_actor_sync(
                    client,
                    token,
                    actor_id,
                    {
                        "twitterHandles": [handle],
                        "maxItems": max_posts_per_handle,
                    },
                )
                total_raw += len(raw_posts)
                results.extend(
                    _score_and_filter_group("x", f"@{handle}", raw_posts, outlier_threshold)
                )
            except httpx.HTTPError as exc:
                errors.append(f"Apify X error for @{handle}: {exc}")
    finally:
        if close_after:
            client.close()

    results.sort(key=lambda x: x.outlier_score or 0.0, reverse=True)
    return ApifyFetchResult(
        items=results,
        targets_checked=len(handles),
        raw_items_returned=total_raw,
        errors=errors,
    )
