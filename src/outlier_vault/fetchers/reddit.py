"""Reddit public JSON outlier fetcher (zero API keys needed)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import time

import httpx

from outlier_vault.markdown_writer import ContentItem
from outlier_vault.outliers import compute_median_baseline, compute_outlier_score

DEFAULT_USER_AGENT = "outlier-vault/0.1 (personal content research; linux)"


@dataclass
class RedditFetchResult:
    items: list[ContentItem]
    subreddits_checked: int = 0
    posts_scanned: int = 0
    errors: list[str] | None = None


def fetch_reddit_outliers(
    subreddits: list[str],
    outlier_threshold: float = 2.0,
    timeframe: str = "week",
    limit: int = 50,
    delay_seconds: float = 1.0,
    client: httpx.Client | None = None,
) -> RedditFetchResult:
    if not subreddits:
        return RedditFetchResult(items=[], errors=[])

    close_after = False
    if client is None:
        client = httpx.Client(
            timeout=20.0,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            follow_redirects=True,
        )
        close_after = True

    results: list[ContentItem] = []
    errors: list[str] = []
    subreddits_checked = 0
    posts_scanned = 0

    try:
        for idx, raw_sub in enumerate(subreddits):
            sub = raw_sub.strip().removeprefix("r/").strip("/")
            if not sub:
                continue
            if idx > 0 and delay_seconds > 0:
                time.sleep(delay_seconds)

            try:
                url = f"https://www.reddit.com/r/{sub}/top.json"
                resp = client.get(url, params={"t": timeframe, "limit": min(limit, 100)})
                resp.raise_for_status()
                children = resp.json().get("data", {}).get("children") or []
                subreddits_checked += 1

                posts = [
                    c["data"]
                    for c in children
                    if isinstance(c.get("data"), dict) and not c["data"].get("stickied")
                ]
                posts_scanned += len(posts)
                baseline = compute_median_baseline(p.get("score", 0) for p in posts)
                if baseline <= 0:
                    continue

                for post in posts:
                    upvotes = int(post.get("score", 0) or 0)
                    outlier = compute_outlier_score(upvotes, baseline)
                    if outlier < outlier_threshold:
                        continue

                    permalink = post.get("permalink", "")
                    full_url = f"https://www.reddit.com{permalink}" if permalink else post.get("url", "")
                    created_utc = post.get("created_utc")
                    published_at = (
                        datetime.fromtimestamp(float(created_utc), tz=timezone.utc).date().isoformat()
                        if created_utc
                        else ""
                    )
                    selftext = (post.get("selftext") or "").strip()
                    link_url = post.get("url", "")
                    body = selftext or (f"Linked URL: {link_url}" if link_url else "")

                    results.append(
                        ContentItem(
                            item_type="outlier",
                            platform="reddit",
                            author=f"u/{post.get('author', 'unknown')}",
                            title=post.get("title", ""),
                            url=full_url,
                            published_at=published_at,
                            text=body[:6000],
                            likes=upvotes,
                            comments=int(post.get("num_comments", 0) or 0),
                            outlier_score=outlier,
                            baseline_metric=baseline,
                            source_context=f"Subreddit: r/{sub} | Median score ({timeframe}): {int(baseline):,}",
                            extra_frontmatter={"subreddit": sub},
                        )
                    )
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(f"Reddit error for r/{sub}: {exc}")
    finally:
        if close_after:
            client.close()

    results.sort(key=lambda x: x.outlier_score or 0.0, reverse=True)
    return RedditFetchResult(
        items=results,
        subreddits_checked=subreddits_checked,
        posts_scanned=posts_scanned,
        errors=errors,
    )
