"""Configuration loader for Outlier Vault (.env + watchlists.yaml)."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WIKI_DIR = Path("~/llm-wiki/linkedin").expanduser()


@dataclass
class Settings:
    wiki_dir: Path
    data_dir: Path
    clipper_host: str = "127.0.0.1"
    clipper_port: int = 3847
    clipper_token: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_min_delay_seconds: float = 4.0
    youtube_api_key: str = ""
    apify_api_token: str = ""
    watchlists: dict[str, Any] = field(default_factory=dict)

    @property
    def state_db_path(self) -> Path:
        return self.data_dir / "state.sqlite"

    @property
    def watchlists_path(self) -> Path:
        return self.wiki_dir / "watchlists.yaml"

    @property
    def clips_dir(self) -> Path:
        return self.wiki_dir / "clips"

    @property
    def outliers_dir(self) -> Path:
        return self.wiki_dir / "outliers"

    @property
    def voice_dir(self) -> Path:
        return self.wiki_dir / "voice"

    @property
    def hooks_dir(self) -> Path:
        return self.wiki_dir / "hooks"

    @property
    def drafts_dir(self) -> Path:
        return self.wiki_dir / "drafts"


def load_watchlists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def load_settings(
    env_path: Path | None = None,
    wiki_dir_override: Path | None = None,
    data_dir_override: Path | None = None,
) -> Settings:
    dotenv_file = env_path or (PROJECT_ROOT / ".env")
    if dotenv_file.exists():
        load_dotenv(dotenv_file, override=False)

    wiki_dir = wiki_dir_override or Path(
        os.getenv("WIKI_LINKEDIN_DIR", str(DEFAULT_WIKI_DIR))
    ).expanduser()
    data_dir = data_dir_override or (PROJECT_ROOT / "data")

    settings = Settings(
        wiki_dir=wiki_dir,
        data_dir=data_dir,
        clipper_host=os.getenv("CLIPPER_HOST", "127.0.0.1"),
        clipper_port=int(os.getenv("CLIPPER_PORT", "3847")),
        clipper_token=os.getenv("CLIPPER_TOKEN", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        gemini_min_delay_seconds=float(os.getenv("GEMINI_MIN_DELAY_SECONDS", "4.0")),
        youtube_api_key=os.getenv("YOUTUBE_API_KEY", "").strip(),
        apify_api_token=os.getenv("APIFY_API_TOKEN", "").strip(),
    )
    settings.watchlists = load_watchlists(settings.watchlists_path)
    return settings
