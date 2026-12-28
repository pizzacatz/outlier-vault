"""SQLite state store for deduplication, metrics history, and Apify budget tracking."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "trk",
    "rcm",
    "lipi",
    "licu",
    "si",
    "s",
    "t",
    "ref",
    "ref_src",
    "ref_url",
}


def normalize_url(url: str) -> str:
    """Normalize a URL by stripping fragments and common tracking query parameters."""
    if not url:
        return ""
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parsed.path.rstrip("/") or "/"
    query_items = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    query = urlencode(sorted(query_items))
    return urlunparse((scheme, netloc, path, "", query, ""))


class StateStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS seen_items (
                    key TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    item_type TEXT NOT NULL,
                    url TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    captured_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS apify_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    targets_count INTEGER NOT NULL,
                    items_returned INTEGER NOT NULL,
                    ran_at TEXT NOT NULL
                );
                """
            )

    def make_key(self, platform: str, url: str, fallback_id: str = "") -> str:
        norm = normalize_url(url)
        if norm:
            return f"{platform.lower()}:{norm}"
        return f"{platform.lower()}:id:{fallback_id}"

    def is_seen(self, platform: str, url: str, fallback_id: str = "") -> bool:
        key = self.make_key(platform, url, fallback_id)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM seen_items WHERE key = ?", (key,)
            ).fetchone()
            return row is not None

    def get_file_path(self, platform: str, url: str, fallback_id: str = "") -> str | None:
        key = self.make_key(platform, url, fallback_id)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT file_path FROM seen_items WHERE key = ?", (key,)
            ).fetchone()
            return str(row["file_path"]) if row else None

    def mark_seen(
        self,
        platform: str,
        item_type: str,
        url: str,
        file_path: Path | str,
        fallback_id: str = "",
    ) -> None:
        key = self.make_key(platform, url, fallback_id)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO seen_items
                    (key, platform, item_type, url, file_path, captured_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, platform.lower(), item_type, url, str(file_path), now),
            )

    def record_apify_run(
        self, platform: str, actor_id: str, targets_count: int, items_returned: int
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO apify_runs (platform, actor_id, targets_count, items_returned, ran_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (platform.lower(), actor_id, targets_count, items_returned, now),
            )

    def count_seen(self, platform: str | None = None) -> int:
        with self._connect() as conn:
            if platform:
                row = conn.execute(
                    "SELECT COUNT(*) AS c FROM seen_items WHERE platform = ?",
                    (platform.lower(),),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS c FROM seen_items").fetchone()
            return int(row["c"]) if row else 0
