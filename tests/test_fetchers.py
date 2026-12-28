"""Mocked tests for YouTube, Reddit, Substack/RSS, and Apify fetchers."""

from __future__ import annotations

import httpx

from outlier_vault.fetchers.apify_social import (
    fetch_linkedin_apify_outliers,
    fetch_x_apify_outliers,
)
from outlier_vault.fetchers.reddit import fetch_reddit_outliers
from outlier_vault.fetchers.substack import fetch_substack_feeds
from outlier_vault.fetchers.youtube import fetch_youtube_outliers


def test_youtube_fetcher_outliers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/channels"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {"title": "Builder TV"},
                            "contentDetails": {"relatedPlaylists": {"uploads": "UU123"}},
                        }
                    ]
                },
            )
        if path.endswith("/playlistItems"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"contentDetails": {"videoId": "v1"}},
                        {"contentDetails": {"videoId": "v2"}},
                        {"contentDetails": {"videoId": "v3"}},
                    ]
                },
            )
        if path.endswith("/videos"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "v1",
                            "snippet": {"title": "Normal 1", "publishedAt": "2026-12-01T00:00:00Z", "description": "d1"},
                            "statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "5"},
                        },
                        {
                            "id": "v2",
                            "snippet": {"title": "Normal 2", "publishedAt": "2026-12-05T00:00:00Z", "description": "d2"},
                            "statistics": {"viewCount": "1200", "likeCount": "60", "commentCount": "6"},
                        },
                        {
                            "id": "v3",
                            "snippet": {"title": "Breakout Hit", "publishedAt": "2026-12-10T00:00:00Z", "description": "viral desc"},
                            "statistics": {"viewCount": "5000", "likeCount": "400", "commentCount": "90"},
                        },
                    ]
                },
            )
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = fetch_youtube_outliers(
        api_key="fake-key",
        channels=["@BuilderTV"],
        outlier_threshold=2.0,
        fetch_transcripts=False,
        client=client,
    )
    assert res.channels_checked == 1
    assert res.videos_scanned == 3
    assert len(res.items) == 1
    assert res.items[0].title == "Breakout Hit"
    assert res.items[0].outlier_score == round(5000 / 1200, 2)


def test_reddit_fetcher_outliers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "children": [
                        {"data": {"title": "Low", "score": 50, "num_comments": 5, "author": "a", "permalink": "/r/test/1", "selftext": "body1"}},
                        {"data": {"title": "Mid", "score": 100, "num_comments": 10, "author": "b", "permalink": "/r/test/2", "selftext": "body2"}},
                        {"data": {"title": "Viral", "score": 450, "num_comments": 80, "author": "c", "permalink": "/r/test/3", "selftext": "body3"}},
                    ]
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = fetch_reddit_outliers(
        subreddits=["LocalLLaMA"],
        outlier_threshold=2.0,
        delay_seconds=0.0,
        client=client,
    )
    assert res.subreddits_checked == 1
    assert len(res.items) == 1
    assert res.items[0].title == "Viral"
    assert res.items[0].outlier_score == 4.5


def test_substack_rss_fetcher() -> None:
    rss_xml = """<?xml version="1.0" encoding="UTF-8" ?>
    <rss version="2.0"><channel>
      <title>AI Builder Weekly</title>
      <item>
        <title>Why Local Tools Win</title>
        <link>https://example.substack.com/p/why-local-tools-win</link>
        <description>&lt;p&gt;Full breakdown of local-first workflows.&lt;/p&gt;</description>
      </item>
    </channel></rss>"""

    client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text=rss_xml))
    )
    res = fetch_substack_feeds(["https://example.substack.com/feed"], client=client)
    assert res.feeds_checked == 1
    assert len(res.items) == 1
    assert res.items[0].title == "Why Local Tools Win"
    assert "Full breakdown" in res.items[0].text


def test_apify_dry_run_and_outlier_scoring() -> None:
    dry = fetch_linkedin_apify_outliers(
        token="",
        profiles=["creator-one"],
        dry_run=True,
    )
    assert dry.dry_run is True
    assert dry.targets_checked == 1
    assert dry.items == []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"text": "Post 1", "url": "https://x.com/u/1", "likeCount": 10, "replyCount": 1, "retweetCount": 0},
                {"text": "Post 2", "url": "https://x.com/u/2", "likeCount": 20, "replyCount": 2, "retweetCount": 1},
                {"text": "Breakout Tweet", "url": "https://x.com/u/3", "likeCount": 200, "replyCount": 30, "retweetCount": 20},
            ],
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = fetch_x_apify_outliers(
        token="fake-token",
        handles=["@builder"],
        outlier_threshold=2.0,
        client=client,
    )
    assert res.targets_checked == 1
    assert len(res.items) == 1
    assert res.items[0].text == "Breakout Tweet"
    assert (res.items[0].outlier_score or 0) > 5.0
