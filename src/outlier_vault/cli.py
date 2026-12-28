"""Command-line interface for Outlier Vault."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from outlier_vault.analyzer import GeminiAnalyzer
from outlier_vault.config import Settings, load_settings
from outlier_vault.fetchers.apify_social import (
    fetch_linkedin_apify_outliers,
    fetch_x_apify_outliers,
)
from outlier_vault.fetchers.reddit import fetch_reddit_outliers
from outlier_vault.fetchers.substack import fetch_substack_feeds
from outlier_vault.fetchers.youtube import fetch_youtube_outliers
from outlier_vault.markdown_writer import (
    ContentItem,
    split_frontmatter,
    update_markdown_with_analysis,
    write_item_markdown,
)
from outlier_vault.scaffold import init_workspace
from outlier_vault.state import StateStore


def _make_analyzer(settings: Settings, disabled: bool = False) -> GeminiAnalyzer:
    niche = str(settings.watchlists.get("niche") or "AI engineering and developer workflows")
    return GeminiAnalyzer(
        api_key="" if disabled else settings.gemini_api_key,
        model=settings.gemini_model,
        min_delay_seconds=settings.gemini_min_delay_seconds,
        niche=niche,
    )


def _save_items(
    items: list[ContentItem],
    target_dir: Path,
    state: StateStore,
    analyzer: GeminiAnalyzer,
) -> tuple[int, int]:
    saved = 0
    skipped = 0
    for item in items:
        if state.is_seen(item.platform, item.url, fallback_id=item.title):
            skipped += 1
            continue
        if analyzer.enabled and item.analysis is None:
            item.analysis = analyzer.analyze(
                platform=item.platform,
                author=item.author,
                text=item.text,
                title=item.title,
                outlier_score=item.outlier_score,
            )
        path = write_item_markdown(item, target_dir)
        state.mark_seen(item.platform, item.item_type, item.url, path, fallback_id=item.title)
        saved += 1
    return saved, skipped


def cmd_init(settings: Settings) -> int:
    created = init_workspace(settings.wiki_dir)
    print(f"Workspace ready at: {settings.wiki_dir}")
    if created:
        print(f"Created {len(created)} starter files:")
        for p in created:
            print(f"  - {p}")
    else:
        print("All starter files already existed (nothing overwritten).")
    return 0


def cmd_sweep(
    settings: Settings,
    platform: str = "all",
    dry_run: bool = False,
    no_analyze: bool = False,
) -> int:
    init_workspace(settings.wiki_dir)
    state = StateStore(settings.state_db_path)
    analyzer = _make_analyzer(settings, disabled=no_analyze)
    wl = settings.watchlists

    platforms = (
        ["youtube", "reddit", "substack", "linkedin", "x"]
        if platform == "all"
        else [platform]
    )

    for plat in platforms:
        if plat == "youtube":
            cfg = wl.get("youtube") or {}
            channels = cfg.get("channels") or []
            if not channels:
                print("[youtube] No channels in watchlists.yaml — skipping.")
                continue
            res = fetch_youtube_outliers(
                api_key=settings.youtube_api_key,
                channels=channels,
                outlier_threshold=float(cfg.get("outlier_threshold", 2.0)),
                lookback_videos=int(cfg.get("lookback_videos", 25)),
                fetch_transcripts=bool(cfg.get("fetch_transcripts", True)),
            )
            saved, skipped = _save_items(res.items, settings.outliers_dir / "youtube", state, analyzer)
            print(
                f"[youtube] channels={res.channels_checked} scanned={res.videos_scanned} "
                f"outliers={len(res.items)} saved={saved} skipped_dup={skipped}"
            )
            for err in res.errors or []:
                print(f"  ! {err}", file=sys.stderr)

        elif plat == "reddit":
            cfg = wl.get("reddit") or {}
            subs = cfg.get("subreddits") or []
            if not subs:
                print("[reddit] No subreddits in watchlists.yaml — skipping.")
                continue
            res = fetch_reddit_outliers(
                subreddits=subs,
                outlier_threshold=float(cfg.get("outlier_threshold", 2.0)),
                timeframe=str(cfg.get("timeframe", "week")),
                limit=int(cfg.get("limit", 50)),
            )
            saved, skipped = _save_items(res.items, settings.outliers_dir / "reddit", state, analyzer)
            print(
                f"[reddit] subs={res.subreddits_checked} scanned={res.posts_scanned} "
                f"outliers={len(res.items)} saved={saved} skipped_dup={skipped}"
            )
            for err in res.errors or []:
                print(f"  ! {err}", file=sys.stderr)

        elif plat == "substack":
            cfg = wl.get("substack") or {}
            feeds = cfg.get("feeds") or []
            if not feeds:
                print("[substack] No feeds in watchlists.yaml — skipping.")
                continue
            res = fetch_substack_feeds(
                feeds=feeds,
                max_items_per_feed=int(cfg.get("max_items_per_feed", 10)),
            )
            saved, skipped = _save_items(res.items, settings.outliers_dir / "substack", state, analyzer)
            print(
                f"[substack] feeds={res.feeds_checked} scanned={res.entries_scanned} "
                f"saved={saved} skipped_dup={skipped}"
            )
            for err in res.errors or []:
                print(f"  ! {err}", file=sys.stderr)

        elif plat == "linkedin":
            cfg = wl.get("linkedin_apify") or {}
            profiles = cfg.get("profiles") or []
            if not profiles:
                print("[linkedin] No profiles in watchlists.yaml — skipping.")
                continue
            res = fetch_linkedin_apify_outliers(
                token=settings.apify_api_token,
                profiles=profiles,
                actor_id=str(cfg.get("actor_id", "apimaestro/linkedin-profile-posts")),
                max_posts_per_profile=int(cfg.get("max_posts_per_profile", 10)),
                outlier_threshold=float(cfg.get("outlier_threshold", 2.0)),
                dry_run=dry_run,
            )
            if dry_run:
                print(
                    f"[linkedin] DRY RUN: would fetch up to {len(profiles) * int(cfg.get('max_posts_per_profile', 10))} "
                    f"posts across {len(profiles)} profiles via Apify."
                )
                continue
            if res.raw_items_returned > 0:
                state.record_apify_run(
                    "linkedin",
                    str(cfg.get("actor_id", "apimaestro/linkedin-profile-posts")),
                    res.targets_checked,
                    res.raw_items_returned,
                )
            saved, skipped = _save_items(res.items, settings.outliers_dir / "linkedin", state, analyzer)
            print(
                f"[linkedin] profiles={res.targets_checked} raw_posts={res.raw_items_returned} "
                f"outliers={len(res.items)} saved={saved} skipped_dup={skipped}"
            )
            for err in res.errors or []:
                print(f"  ! {err}", file=sys.stderr)

        elif plat == "x":
            cfg = wl.get("x_apify") or {}
            handles = cfg.get("handles") or []
            if not handles:
                print("[x] No handles in watchlists.yaml — skipping.")
                continue
            res = fetch_x_apify_outliers(
                token=settings.apify_api_token,
                handles=handles,
                actor_id=str(cfg.get("actor_id", "apidojo/tweet-scraper")),
                max_posts_per_handle=int(cfg.get("max_posts_per_handle", 20)),
                outlier_threshold=float(cfg.get("outlier_threshold", 2.0)),
                dry_run=dry_run,
            )
            if dry_run:
                print(
                    f"[x] DRY RUN: would fetch up to {len(handles) * int(cfg.get('max_posts_per_handle', 20))} "
                    f"tweets across {len(handles)} handles via Apify."
                )
                continue
            if res.raw_items_returned > 0:
                state.record_apify_run(
                    "x",
                    str(cfg.get("actor_id", "apidojo/tweet-scraper")),
                    res.targets_checked,
                    res.raw_items_returned,
                )
            saved, skipped = _save_items(res.items, settings.outliers_dir / "x", state, analyzer)
            print(
                f"[x] handles={res.targets_checked} raw_tweets={res.raw_items_returned} "
                f"outliers={len(res.items)} saved={saved} skipped_dup={skipped}"
            )
            for err in res.errors or []:
                print(f"  ! {err}", file=sys.stderr)

    return 0


def cmd_analyze(settings: Settings, limit: int = 20) -> int:
    analyzer = _make_analyzer(settings)
    if not analyzer.enabled:
        print("GEMINI_API_KEY is not set in .env — cannot analyze pending files.", file=sys.stderr)
        return 1

    candidates: list[Path] = []
    for base in (settings.clips_dir, settings.outliers_dir):
        if base.exists():
            candidates.extend(sorted(base.rglob("*.md")))

    updated = 0
    for md_path in candidates:
        if updated >= limit:
            break
        fm, body = split_frontmatter(md_path.read_text(encoding="utf-8"))
        if fm.get("analyzed") is True:
            continue
        analysis = analyzer.analyze(
            platform=str(fm.get("platform", "web")),
            author=str(fm.get("author", "Unknown")),
            text=body,
            title=str(fm.get("title", "")),
            outlier_score=fm.get("outlier_score"),
        )
        if analysis:
            update_markdown_with_analysis(md_path, analysis)
            updated += 1
            print(f"Analyzed: {md_path.name}")

    print(f"Done. Updated {updated} pending file(s).")
    return 0


def cmd_serve(settings: Settings) -> int:
    from outlier_vault.server import run_clipper_server

    init_workspace(settings.wiki_dir)
    run_clipper_server(settings)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="outlier-vault", description="Outlier Vault personal content engine")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Scaffold the LinkedIn wiki workspace (default: ~/llm-wiki/linkedin)")
    sub.add_parser("serve", help="Run the local Chrome clipper server on 127.0.0.1:3847")

    sweep_p = sub.add_parser("sweep", help="Fetch viral outliers from configured watchlists")
    sweep_p.add_argument(
        "--platform",
        choices=["all", "youtube", "reddit", "substack", "linkedin", "x"],
        default="all",
    )
    sweep_p.add_argument("--dry-run", action="store_true", help="Preview Apify runs without spending credits")
    sweep_p.add_argument("--no-analyze", action="store_true", help="Skip Gemini Flash analysis during sweep")

    analyze_p = sub.add_parser("analyze", help="Analyze un-analyzed clips/outliers with Gemini Flash")
    analyze_p.add_argument("--pending", action="store_true", default=True)
    analyze_p.add_argument("--limit", type=int, default=20)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings()

    if args.command == "init":
        return cmd_init(settings)
    if args.command == "serve":
        return cmd_serve(settings)
    if args.command == "sweep":
        return cmd_sweep(
            settings,
            platform=args.platform,
            dry_run=args.dry_run,
            no_analyze=args.no_analyze,
        )
    if args.command == "analyze":
        return cmd_analyze(settings, limit=args.limit)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
