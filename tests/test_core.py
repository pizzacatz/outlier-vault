"""Tests for outlier math, SQLite state/dedup, Markdown writer, and Gemini analyzer."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from outlier_vault.analyzer import GeminiAnalyzer
from outlier_vault.markdown_writer import (
    ContentItem,
    split_frontmatter,
    update_markdown_with_analysis,
    write_item_markdown,
)
from outlier_vault.outliers import (
    compute_median_baseline,
    compute_outlier_score,
    compute_weighted_engagement,
)
from outlier_vault.state import StateStore, normalize_url


def test_outlier_math() -> None:
    baseline = compute_median_baseline([100, 200, 150, 0, -5])
    assert baseline == 150.0
    assert compute_outlier_score(450, baseline) == 3.0
    assert compute_outlier_score(100, 0) == 0.0
    assert compute_weighted_engagement(likes=10, comments=5, reposts=2) == 29.0
    assert compute_weighted_engagement(views=500) == 500.0


def test_url_normalization_and_state_dedup(tmp_path: Path) -> None:
    u1 = "https://www.linkedin.com/feed/update/urn:li:activity:123/?utm_source=share&trk=foo"
    u2 = "https://linkedin.com/feed/update/urn:li:activity:123#top"
    assert normalize_url(u1) == normalize_url(u2)

    store = StateStore(tmp_path / "state.sqlite")
    assert not store.is_seen("linkedin", u1)
    store.mark_seen("linkedin", "clip", u1, tmp_path / "clip.md")
    assert store.is_seen("linkedin", u2)
    assert store.count_seen("linkedin") == 1


def test_markdown_writer_and_backfill_analysis(tmp_path: Path) -> None:
    item = ContentItem(
        item_type="clip",
        platform="linkedin",
        author="Jane Doe",
        url="https://linkedin.com/feed/update/urn:li:activity:999",
        text="Most people build SaaS when a local script does the job.",
        likes=500,
        comments=40,
        reposts=25,
    )
    path = write_item_markdown(item, tmp_path / "clips")
    assert path.exists()
    fm, body = split_frontmatter(path.read_text(encoding="utf-8"))
    assert fm["analyzed"] is False
    assert fm["platform"] == "linkedin"
    assert fm["likes"] == 500
    assert "Most people build SaaS" in body

    update_markdown_with_analysis(
        path,
        {
            "hook": "Most people build SaaS when a local script does the job.",
            "hook_type": "contrarian",
            "format": "short-punchy",
            "topics": ["Local First", "AI Workflows"],
            "why_it_worked": ["Contrarian opener", "Concrete tradeoff"],
            "linkedin_angle": "Share how our $0 local wiki replaced a $50/mo tool",
        },
    )
    fm2, body2 = split_frontmatter(path.read_text(encoding="utf-8"))
    assert fm2["analyzed"] is True
    assert fm2["hook_type"] == "contrarian"
    assert fm2["topics"] == ["local-first", "ai-workflows"]
    assert "## AI breakdown" in body2


def test_gemini_analyzer_success_and_fallback() -> None:
    sample_json = {
        "hook": "Stop paying for tools you can script.",
        "hook_type": "contrarian",
        "format": "short-punchy",
        "topics": ["indie-hacking"],
        "why_it_worked": ["Direct value prop"],
        "linkedin_angle": "Write a teardown of Outlier Vault",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if "quota-exceeded" in str(request.url):
            return httpx.Response(429, json={"error": "rate limited"})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(sample_json)}]}}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    analyzer = GeminiAnalyzer(
        api_key="test-key",
        model="gemini-2.5-flash",
        min_delay_seconds=0.0,
        client=client,
    )
    res = analyzer.analyze("linkedin", "Jane", "Stop paying for tools you can script.")
    assert res is not None
    assert res["hook_type"] == "contrarian"

    # Missing key gracefully returns None
    disabled = GeminiAnalyzer(api_key="", min_delay_seconds=0.0, client=client)
    assert disabled.analyze("linkedin", "Jane", "hello") is None

    # HTTP 429 gracefully returns None
    rate_limited = GeminiAnalyzer(
        api_key="test-key",
        model="quota-exceeded",
        min_delay_seconds=0.0,
        client=client,
    )
    assert rate_limited.analyze("linkedin", "Jane", "hello") is None
