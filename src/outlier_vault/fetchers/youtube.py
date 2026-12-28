"""YouTube Data API v3 outlier fetcher + transcript extractor (free tier)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from outlier_vault.markdown_writer import ContentItem
from outlier_vault.outliers import compute_median_baseline, compute_outlier_score

YT_API_BASE = "https://www.googleapis.com/youtube/v3"


@dataclass
class YouTubeFetchResult:
    items: list[ContentItem]
    channels_checked: int = 0
    videos_scanned: int = 0
    errors: list[str] | None = None


def fetch_transcript_text(video_id: str, max_chars: int = 8000) -> str:
    """Fetch YouTube transcript if available; never fails the sweep."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore

        if hasattr(YouTubeTranscriptApi, "get_transcript"):
            entries = YouTubeTranscriptApi.get_transcript(video_id)
            joined = " ".join(e.get("text", "") for e in entries)
        else:
            api = YouTubeTranscriptApi()
            fetched = api.fetch(video_id)
            joined = " ".join(getattr(snippet, "text", "") for snippet in fetched)
        return " ".join(joined.split())[:max_chars]
    except Exception:
        return ""


def _resolve_uploads_playlist(
    client: httpx.Client, api_key: str, channel_ref: str
) -> tuple[str, str] | None:
    """Return (channel_title, uploads_playlist_id) for a handle (@foo) or channel ID (UC...)."""
    params: dict[str, Any] = {"part": "contentDetails,snippet", "key": api_key}
    ref = channel_ref.strip()
    if ref.startswith("@"):
        params["forHandle"] = ref[1:]
    elif ref.startswith("UC"):
        params["id"] = ref
    else:
        params["forHandle"] = ref

    resp = client.get(f"{YT_API_BASE}/channels", params=params)
    resp.raise_for_status()
    items = resp.json().get("items") or []
    if not items:
        return None
    channel = items[0]
    title = channel.get("snippet", {}).get("title", ref)
    uploads_id = (
        channel.get("contentDetails", {})
        .get("relatedPlaylists", {})
        .get("uploads", "")
    )
    return (title, uploads_id) if uploads_id else None


def fetch_youtube_outliers(
    api_key: str,
    channels: list[str],
    outlier_threshold: float = 2.0,
    lookback_videos: int = 25,
    fetch_transcripts: bool = True,
    client: httpx.Client | None = None,
) -> YouTubeFetchResult:
    if not api_key or not channels:
        return YouTubeFetchResult(items=[], errors=[])

    close_after = False
    if client is None:
        client = httpx.Client(timeout=20.0)
        close_after = True

    results: list[ContentItem] = []
    errors: list[str] = []
    channels_checked = 0
    videos_scanned = 0

    try:
        for ch_ref in channels:
            try:
                resolved = _resolve_uploads_playlist(client, api_key, ch_ref)
                if not resolved:
                    errors.append(f"YouTube channel not found: {ch_ref}")
                    continue
                channel_title, uploads_id = resolved
                channels_checked += 1

                pl_resp = client.get(
                    f"{YT_API_BASE}/playlistItems",
                    params={
                        "part": "contentDetails",
                        "playlistId": uploads_id,
                        "maxResults": min(max(lookback_videos, 5), 50),
                        "key": api_key,
                    },
                )
                pl_resp.raise_for_status()
                video_ids = [
                    it["contentDetails"]["videoId"]
                    for it in (pl_resp.json().get("items") or [])
                    if it.get("contentDetails", {}).get("videoId")
                ]
                if not video_ids:
                    continue

                vid_resp = client.get(
                    f"{YT_API_BASE}/videos",
                    params={
                        "part": "snippet,statistics",
                        "id": ",".join(video_ids[:50]),
                        "key": api_key,
                    },
                )
                vid_resp.raise_for_status()
                videos = vid_resp.json().get("items") or []
                videos_scanned += len(videos)

                views_list = [
                    int(v.get("statistics", {}).get("viewCount", 0) or 0)
                    for v in videos
                ]
                baseline = compute_median_baseline(views_list)
                if baseline <= 0:
                    continue

                for v in videos:
                    stats = v.get("statistics") or {}
                    snippet = v.get("snippet") or {}
                    views = int(stats.get("viewCount", 0) or 0)
                    score = compute_outlier_score(views, baseline)
                    if score < outlier_threshold:
                        continue

                    vid_id = v["id"]
                    title = snippet.get("title", "")
                    description = (snippet.get("description") or "")[:1200]
                    transcript = fetch_transcript_text(vid_id) if fetch_transcripts else ""
                    body = transcript or description

                    results.append(
                        ContentItem(
                            item_type="outlier",
                            platform="youtube",
                            author=channel_title,
                            title=title,
                            url=f"https://www.youtube.com/watch?v={vid_id}",
                            published_at=(snippet.get("publishedAt") or "")[:10],
                            text=body,
                            views=views,
                            likes=int(stats.get("likeCount", 0) or 0),
                            comments=int(stats.get("commentCount", 0) or 0),
                            outlier_score=score,
                            baseline_metric=baseline,
                            source_context=f"Channel median views: {int(baseline):,} (across last {len(videos)} videos)",
                        )
                    )
            except httpx.HTTPError as exc:
                errors.append(f"YouTube HTTP error for {ch_ref}: {exc}")
    finally:
        if close_after:
            client.close()

    results.sort(key=lambda x: x.outlier_score or 0.0, reverse=True)
    return YouTubeFetchResult(
        items=results,
        channels_checked=channels_checked,
        videos_scanned=videos_scanned,
        errors=errors,
    )
