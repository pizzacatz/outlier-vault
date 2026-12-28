"""End-to-end tests for the local Chrome clipper HTTP server (single + LinkedIn Saved Posts batch)."""

from __future__ import annotations

from pathlib import Path
import threading

import httpx

from outlier_vault.config import Settings
from outlier_vault.scaffold import init_workspace
from outlier_vault.server import ClipperServer


def test_clipper_server_single_batch_and_auth(tmp_path: Path) -> None:
    wiki_dir = tmp_path / "linkedin"
    init_workspace(wiki_dir)
    settings = Settings(
        wiki_dir=wiki_dir,
        data_dir=tmp_path / "data",
        clipper_host="127.0.0.1",
        clipper_port=0,
        clipper_token="secret-123",
        gemini_api_key="",
    )

    server = ClipperServer(("127.0.0.1", 0), settings)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    try:
        # Health check
        h = httpx.get(f"{base}/health")
        assert h.status_code == 200
        assert h.json()["ok"] is True

        # Reject missing token
        bad = httpx.post(f"{base}/clip", json={"platform": "linkedin", "text": "hello"})
        assert bad.status_code == 401

        headers = {"X-Vault-Token": "secret-123"}

        # Single clip
        r1 = httpx.post(
            f"{base}/clip",
            headers=headers,
            json={
                "platform": "linkedin",
                "author": "Alex Builder",
                "url": "https://www.linkedin.com/feed/update/urn:li:activity:111/",
                "text": "Here is how I automated my workflow in 30 minutes.",
                "metrics": {"likes": "1.2K", "comments": "85", "reposts": "40"},
                "notes": "Great hook structure",
                "analyze": False,
            },
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["ok"] is True
        assert d1["duplicate"] is False
        assert Path(d1["file"]).exists()

        # Duplicate clip rejected gracefully
        r2 = httpx.post(
            f"{base}/clip",
            headers=headers,
            json={
                "platform": "linkedin",
                "author": "Alex Builder",
                "url": "https://linkedin.com/feed/update/urn:li:activity:111/?utm_source=x",
                "text": "Here is how I automated my workflow in 30 minutes.",
                "analyze": False,
            },
        )
        assert r2.status_code == 200
        assert r2.json()["duplicate"] is True

        # Batch import (LinkedIn Saved Posts)
        batch = httpx.post(
            f"{base}/clips/batch",
            headers=headers,
            json={
                "analyze": False,
                "items": [
                    {
                        "platform": "linkedin",
                        "author": "Alex Builder",
                        "url": "https://www.linkedin.com/feed/update/urn:li:activity:111/",
                        "text": "Already imported post",
                    },
                    {
                        "platform": "linkedin",
                        "author": "Sam Creator",
                        "url": "https://www.linkedin.com/feed/update/urn:li:activity:222/",
                        "text": "New saved post #1 from Saved Posts page",
                    },
                    {
                        "platform": "linkedin",
                        "author": "Maya Founder",
                        "url": "https://www.linkedin.com/feed/update/urn:li:activity:333/",
                        "text": "New saved post #2 from Saved Posts page",
                    },
                ],
            },
        )
        assert batch.status_code == 200
        b = batch.json()
        assert b["ok"] is True
        assert b["saved"] == 2
        assert b["skipped_duplicates"] == 1
        assert b["errors"] == 0
        assert len(list((wiki_dir / "clips").glob("*.md"))) == 3
    finally:
        server.shutdown()
        server.server_close()
