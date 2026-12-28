"""Gemini API (free tier) analyzer for viral hooks, structure, and LinkedIn angles."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

SYSTEM_PROMPT = """You are a viral content strategist helping a creator build high-performing LinkedIn posts.
Analyze the provided post/video/article and return ONLY valid JSON with these exact keys:
- "hook": string (the opening 1-2 lines or headline hook)
- "hook_type": string (one of: "contrarian", "story", "listicle", "data-proof", "question", "framework", "curiosity-gap", "how-to", "observation")
- "format": string (one of: "short-punchy", "story-arc", "step-by-step", "teardown", "list", "deep-dive", "video-script")
- "topics": array of 3 to 5 concise kebab-case topic tags
- "why_it_worked": array of 2 to 3 crisp bullets explaining the psychological or structural reason it performs well
- "linkedin_angle": string (1 concrete, original LinkedIn post angle adapting this concept for the creator's niche)
"""


class GeminiAnalyzer:
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        min_delay_seconds: float = 4.0,
        niche: str = "AI engineering, indie building, and developer workflows",
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.min_delay_seconds = max(0.0, float(min_delay_seconds))
        self.niche = niche
        self._client = client
        self._last_call_ts = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def _pace(self) -> None:
        if self.min_delay_seconds <= 0 or self._last_call_ts == 0.0:
            return
        elapsed = time.monotonic() - self._last_call_ts
        if elapsed < self.min_delay_seconds:
            time.sleep(self.min_delay_seconds - elapsed)

    def analyze(
        self,
        platform: str,
        author: str,
        text: str,
        title: str = "",
        outlier_score: float | None = None,
    ) -> dict[str, Any] | None:
        """Return structured analysis dict, or None on missing key / quota / network failure."""
        if not self.enabled or not (text or title):
            return None

        self._pace()
        snippet = (text or "")[:6000]
        user_prompt = (
            f"Creator's LinkedIn niche: {self.niche}\n"
            f"Source platform: {platform}\n"
            f"Author: {author}\n"
            f"Title: {title}\n"
            f"Outlier score: {outlier_score if outlier_score is not None else 'N/A'}\n\n"
            f"Content:\n{snippet}"
        )

        url = f"{GEMINI_API_BASE}/{self.model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
            },
        }

        close_after = False
        client = self._client
        if client is None:
            client = httpx.Client(timeout=30.0)
            close_after = True

        try:
            self._last_call_ts = time.monotonic()
            resp = client.post(url, params={"key": self.api_key}, json=payload)
            if resp.status_code != 200:
                return None
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None
            parts = candidates[0].get("content", {}).get("parts") or []
            raw_text = "".join(p.get("text", "") for p in parts).strip()
            if not raw_text:
                return None
            # Strip accidental markdown code fences if present
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`")
                if raw_text.startswith("json"):
                    raw_text = raw_text[4:].strip()
            parsed = json.loads(raw_text)
            return parsed if isinstance(parsed, dict) else None
        except (httpx.HTTPError, ValueError, KeyError):
            return None
        finally:
            if close_after:
                client.close()
