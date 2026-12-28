"""Idempotent workspace scaffolder for the local LinkedIn wiki workspace."""

from __future__ import annotations

from pathlib import Path

README_TEMPLATE = """# LinkedIn Content Hub (Outlier Vault)

> [!info] Local viral research, clips, voice, and LinkedIn drafts — plain Markdown for Obsidian & Antigravity.
> Dataview tables below render live in Obsidian (without the Dataview plugin, browse the `clips/`, `outliers/`, and `drafts/` folders directly).

## Quick links

- [Watchlists](watchlists.yaml) — YouTube channels, subreddits, Substack RSS, LinkedIn & X creators
- [Style guide](voice/style-guide.md) — tone, rules, and audience ICP
- [Winning posts](voice/winning-posts.md) — your past high-performing posts
- [Hook library](hooks/hook-library.md) — synthesized hooks from clips & outliers

## Top viral outliers

```dataview
TABLE platform AS "Platform", author AS "Author", outlier_score AS "Outlier", hook_type AS "Hook Type", linkedin_angle AS "LinkedIn Angle", captured_at AS "Date"
FROM "linkedin/outliers"
SORT outlier_score DESC, captured_at DESC
LIMIT 25
```

## Recent clips (Chrome extension & Saved Posts)

```dataview
TABLE platform AS "Platform", author AS "Author", hook_type AS "Hook Type", linkedin_angle AS "LinkedIn Angle", captured_at AS "Captured"
FROM "linkedin/clips"
SORT captured_at DESC
LIMIT 25
```

## Draft pipeline

Status legend (`STYLE.md`): 🟡 Idea · 🔵 Drafting · 🟢 Ready

```dataview
TABLE status AS "Status", topic AS "Topic", updated AS "Updated"
FROM "linkedin/drafts"
SORT updated DESC
```
"""

WATCHLISTS_TEMPLATE = """# Outlier Vault Watchlists
# Edit this file to add channels, subreddits, RSS feeds, and creators to track.

niche: "AI engineering, indie building, and developer workflows"

youtube:
  outlier_threshold: 2.0        # views >= 2.0x channel median
  lookback_videos: 25
  fetch_transcripts: true
  channels: []                  # e.g. ["@Fireship", "@MattWolfe"]

reddit:
  outlier_threshold: 2.0        # score >= 2.0x subreddit median
  timeframe: "week"             # day | week | month
  limit: 50
  subreddits: []                # e.g. ["LocalLLaMA", "SideProject"]

substack:
  max_items_per_feed: 10
  feeds: []                     # e.g. ["https://www.lennysnewsletter.com/feed"]

linkedin_apify:
  actor_id: "apimaestro/linkedin-profile-posts"
  max_posts_per_profile: 10     # keeps usage inside Apify's $5/mo free tier
  outlier_threshold: 2.0
  profiles: []                  # e.g. ["username-slug"]

x_apify:
  actor_id: "apidojo/tweet-scraper"
  max_posts_per_handle: 20      # keeps usage inside Apify's $5/mo free tier
  outlier_threshold: 2.0
  handles: []                   # e.g. ["karpathy"]
"""

STYLE_GUIDE_TEMPLATE = """# LinkedIn Voice & Style Guide

Fill this in with your real preferences so Antigravity and Gemini match your voice.

## Target audience (ICP)
- Who you write for:
- What problems they care about:

## Tone & writing rules
- Voice: direct, practical, builder-focused (no corporate fluff or cringe engagement bait)
- Formatting: short paragraphs, clear white space, concrete numbers/examples
- Avoid:

## Core content pillars
1.
2.
3.
"""

WINNING_POSTS_TEMPLATE = """# Past Winning Posts

Paste your own best-performing LinkedIn posts here so Antigravity can match your natural cadence and phrasing.
"""

HOOK_LIBRARY_TEMPLATE = """# Hook Library

Synthesized high-performing hook patterns extracted from `clips/` and `outliers/`.
Ask Antigravity: *"Update my hook library from new clips and outliers."*

## Contrarian

## Story / personal lesson

## Data / proof

## Framework / how-to
"""


def init_workspace(wiki_dir: Path) -> list[Path]:
    """Create the LinkedIn workspace folders and starter files without overwriting existing files."""
    created: list[Path] = []
    subdirs = [
        wiki_dir / "clips",
        wiki_dir / "outliers" / "youtube",
        wiki_dir / "outliers" / "reddit",
        wiki_dir / "outliers" / "substack",
        wiki_dir / "outliers" / "linkedin",
        wiki_dir / "outliers" / "x",
        wiki_dir / "voice",
        wiki_dir / "hooks",
        wiki_dir / "drafts",
    ]
    for d in subdirs:
        d.mkdir(parents=True, exist_ok=True)

    starter_files = {
        wiki_dir / "README.md": README_TEMPLATE,
        wiki_dir / "watchlists.yaml": WATCHLISTS_TEMPLATE,
        wiki_dir / "voice" / "style-guide.md": STYLE_GUIDE_TEMPLATE,
        wiki_dir / "voice" / "winning-posts.md": WINNING_POSTS_TEMPLATE,
        wiki_dir / "hooks" / "hook-library.md": HOOK_LIBRARY_TEMPLATE,
    }
    for path, content in starter_files.items():
        if not path.exists():
            path.write_text(content, encoding="utf-8")
            created.append(path)
    return created
