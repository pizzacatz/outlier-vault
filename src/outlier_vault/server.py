"""Local HTTP server (127.0.0.1:3847) receiving clips from the Chrome extension."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from typing import Any

from outlier_vault.analyzer import GeminiAnalyzer
from outlier_vault.config import Settings
from outlier_vault.markdown_writer import ContentItem, write_item_markdown
from outlier_vault.state import StateStore


def _parse_int(val: Any) -> int:
    if isinstance(val, bool):
        return 0
    if isinstance(val, (int, float)):
        return int(val)
    if isinstance(val, str):
        cleaned = val.strip().lower().replace(",", "")
        mult = 1
        if cleaned.endswith("k"):
            mult = 1000
            cleaned = cleaned[:-1]
        elif cleaned.endswith("m"):
            mult = 1_000_000
            cleaned = cleaned[:-1]
        try:
            return int(float(cleaned) * mult)
        except ValueError:
            return 0
    return 0


class ClipperServer(ThreadingHTTPServer):
    def __init__(
        self,
        server_address: tuple[str, int],
        settings: Settings,
        analyzer: GeminiAnalyzer | None = None,
    ) -> None:
        self.settings = settings
        self.state = StateStore(settings.state_db_path)
        niche = str(settings.watchlists.get("niche") or "AI engineering and developer workflows")
        self.analyzer = analyzer or GeminiAnalyzer(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            min_delay_seconds=settings.gemini_min_delay_seconds,
            niche=niche,
        )
        super().__init__(server_address, ClipperRequestHandler)


class ClipperRequestHandler(BaseHTTPRequestHandler):
    server: ClipperServer

    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise stdout logging
        print(f"[clipper] {self.address_string()} - {format % args}")

    def _send_cors_headers(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin.startswith("chrome-extension://") or origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost"):
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Vault-Token")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_auth(self) -> bool:
        expected = self.server.settings.clipper_token
        if not expected:
            return True
        provided = (self.headers.get("X-Vault-Token") or "").strip()
        if provided != expected:
            self._send_json(401, {"ok": False, "error": "Invalid X-Vault-Token"})
            return False
        return True

    def _read_json_body(self) -> dict[str, Any] | None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 5_000_000:
            self._send_json(400, {"ok": False, "error": "Empty or oversized body"})
            return None
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return None
        if not isinstance(parsed, dict):
            self._send_json(400, {"ok": False, "error": "JSON payload must be an object"})
            return None
        return parsed

    def _ingest_one(self, payload: dict[str, Any], run_analysis: bool) -> dict[str, Any]:
        platform = str(payload.get("platform") or "web").lower()
        url = str(payload.get("url") or "").strip()
        author = str(payload.get("author") or "Unknown").strip()
        title = str(payload.get("title") or "").strip()
        text = str(payload.get("text") or "").strip()
        notes = str(payload.get("notes") or "").strip()
        author_url = str(payload.get("author_url") or "").strip()
        source_context = str(payload.get("source_context") or "").strip()
        metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}

        if not text and not title:
            return {"ok": False, "error": "Clip must include text or title"}

        fallback_id = f"{author}:{text[:80]}"
        if self.server.state.is_seen(platform, url, fallback_id=fallback_id):
            existing = self.server.state.get_file_path(platform, url, fallback_id=fallback_id)
            return {"ok": True, "duplicate": True, "file": existing}

        analysis = None
        if run_analysis and self.server.analyzer.enabled:
            analysis = self.server.analyzer.analyze(
                platform=platform,
                author=author,
                text=text,
                title=title,
            )

        item = ContentItem(
            item_type="clip",
            platform=platform,
            author=author,
            author_url=author_url,
            title=title,
            url=url,
            text=text,
            notes=notes,
            source_context=source_context,
            likes=_parse_int(metrics.get("likes", 0)),
            comments=_parse_int(metrics.get("comments", 0)),
            reposts=_parse_int(metrics.get("reposts", 0)),
            views=_parse_int(metrics.get("views", 0)),
            analysis=analysis,
        )
        out_path = write_item_markdown(item, self.server.settings.clips_dir)
        self.server.state.mark_seen(platform, "clip", url, out_path, fallback_id=fallback_id)
        return {
            "ok": True,
            "duplicate": False,
            "file": str(out_path),
            "filename": out_path.name,
            "analyzed": analysis is not None,
        }

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self) -> None:
        if self.path.rstrip("/") == "/health":
            self._send_json(
                200,
                {
                    "ok": True,
                    "wiki_dir": str(self.server.settings.wiki_dir),
                    "gemini_enabled": self.server.analyzer.enabled,
                    "seen_count": self.server.state.count_seen(),
                },
            )
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def do_POST(self) -> None:
        if not self._check_auth():
            return
        payload = self._read_json_body()
        if payload is None:
            return

        path = self.path.rstrip("/")
        if path == "/clip":
            run_analysis = bool(payload.get("analyze", True))
            res = self._ingest_one(payload, run_analysis=run_analysis)
            status = 200 if res.get("ok") else 400
            self._send_json(status, res)
            return

        if path == "/clips/batch":
            items = payload.get("items")
            if not isinstance(items, list) or not items:
                self._send_json(400, {"ok": False, "error": "'items' must be a non-empty list"})
                return
            # Default analyze=False for fast batch imports (run `outlier-vault analyze --pending` after)
            run_analysis = bool(payload.get("analyze", False))
            saved_files: list[str] = []
            duplicates = 0
            errors = 0
            for raw in items:
                if not isinstance(raw, dict):
                    errors += 1
                    continue
                res = self._ingest_one(raw, run_analysis=run_analysis)
                if not res.get("ok"):
                    errors += 1
                elif res.get("duplicate"):
                    duplicates += 1
                else:
                    saved_files.append(str(res.get("filename") or res.get("file")))

            self._send_json(
                200,
                {
                    "ok": True,
                    "total": len(items),
                    "saved": len(saved_files),
                    "skipped_duplicates": duplicates,
                    "errors": errors,
                    "files": saved_files,
                },
            )
            return

        self._send_json(404, {"ok": False, "error": "Not found"})


def run_clipper_server(settings: Settings) -> None:
    server = ClipperServer((settings.clipper_host, settings.clipper_port), settings)
    print(
        f"Outlier Vault clipper listening on http://{settings.clipper_host}:{settings.clipper_port} "
        f"-> {settings.clips_dir}"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down clipper server.")
    finally:
        server.server_close()
