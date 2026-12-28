"""Substack & blog RSS feed fetcher (100% free, zero API keys)."""

from __future__ import annotations

from dataclasses import dataclass
from html import unescape
import re
from time import struct_time

import feedparser
import httpx

from outlier_vault.markdown_writer import ContentItem

HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class SubstackFetchResult:
    items: list[ContentItem]
    feeds_checked: int = 0
    entries_scanned: int = 0
    errors: list[str] | None = None


def strip_html(raw: str) -> str:
    text = HTML_TAG_RE.sub(" ", raw or "")
    text = unescape(text)
    return " ".join(text.split())


def _format_published(entry: dict) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if isinstance(parsed, struct_time):
        return f"{parsed.tm_year:04d}-{parsed.tm_mon:02d}-{parsed.tm_mday:02d}"
    return ""


def fetch_substack_feeds(
    feeds: list[str],
    max_items_per_feed: int = 10,
    client: httpx.Client | None = None,
) -> SubstackFetchResult:
    if not feeds:
        return SubstackFetchResult(items=[], errors=[])

    close_after = False
    if client is None:
        client = httpx.Client(
            timeout=20.0,
            headers={"User-Agent": "outlier-vault/0.1 (RSS reader)"},
            follow_redirects=True,
        )
        close_after = True

    results: list[ContentItem] = []
    errors: list[str] = []
    feeds_checked = 0
    entries_scanned = 0

    try:
        for feed_url in feeds:
            url = feed_url.strip()
            if not url:
                continue
            try:
                resp = client.get(url)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.text)
                feeds_checked += 1

                feed_title = parsed.feed.get("title", url)
                entries = (parsed.entries or [])[:max_items_per_feed]
                entries_scanned += len(entries)

                for entry in entries:
                    link = entry.get("link", "")
                    title = entry.get("title", "").strip()
                    author = entry.get("author") or feed_title
                    content_list = entry.get("content") or []
                    raw_body = (
                        content_list[0].get("value", "")
                        if content_list
                        else entry.get("summary", "")
                    )
                    clean_body = strip_html(raw_body)[:6000]

                    results.append(
                        ContentItem(
                            item_type="outlier",
                            platform="substack",
                            author=str(author),
                            title=title,
                            url=link,
                            published_at=_format_published(entry),
                            text=clean_body,
                            source_context=f"Feed: {feed_title} ({url})",
                        )
                    )
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(f"RSS error for {url}: {exc}")
    finally:
        if close_after:
            client.close()

    return SubstackFetchResult(
        items=results,
        feeds_checked=feeds_checked,
        entries_scanned=entries_scanned,
        errors=errors,
    )
