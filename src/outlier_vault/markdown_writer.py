"""Plain-Markdown + YAML frontmatter writer for the local LinkedIn wiki workspace."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import hashlib
from pathlib import Path
import re
from typing import Any

import yaml


@dataclass
class ContentItem:
    item_type: str  # "clip" | "outlier"
    platform: str  # "linkedin" | "youtube" | "x" | "reddit" | "substack" | "web"
    author: str
    url: str
    text: str
    title: str = ""
    author_url: str = ""
    captured_at: str = ""
    published_at: str = ""
    likes: int = 0
    comments: int = 0
    reposts: int = 0
    views: int = 0
    outlier_score: float | None = None
    baseline_metric: float | None = None
    notes: str = ""
    source_context: str = ""
    analysis: dict[str, Any] | None = None
    extra_frontmatter: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.captured_at:
            self.captured_at = date.today().isoformat()


def slugify(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").lower()).strip("-")
    if not cleaned:
        return "untitled"
    return cleaned[:max_len].rstrip("-") or "untitled"


def build_filename(item: ContentItem) -> str:
    date_part = (item.captured_at or date.today().isoformat())[:10]
    platform_part = slugify(item.platform, max_len=16)
    author_part = slugify(item.author, max_len=24)
    title_source = item.title or item.text[:80]
    title_part = slugify(title_source, max_len=40)
    short_hash = hashlib.sha1((item.url or item.text[:120]).encode("utf-8")).hexdigest()[:6]
    return f"{date_part}-{platform_part}-{author_part}-{title_part}-{short_hash}.md"


def build_frontmatter(item: ContentItem) -> dict[str, Any]:
    fm: dict[str, Any] = {
        "type": item.item_type,
        "platform": item.platform.lower(),
        "author": item.author or "Unknown",
        "url": item.url,
        "captured_at": item.captured_at,
    }
    if item.published_at:
        fm["published_at"] = item.published_at
    if item.title:
        fm["title"] = item.title
    if item.author_url:
        fm["author_url"] = item.author_url
    if item.outlier_score is not None:
        fm["outlier_score"] = round(float(item.outlier_score), 2)
    if item.baseline_metric is not None:
        fm["baseline_metric"] = round(float(item.baseline_metric), 2)

    fm["likes"] = int(item.likes or 0)
    fm["comments"] = int(item.comments or 0)
    fm["reposts"] = int(item.reposts or 0)
    if item.views:
        fm["views"] = int(item.views)

    if item.analysis:
        fm["analyzed"] = True
        fm["hook"] = str(item.analysis.get("hook", "")).strip()
        fm["hook_type"] = str(item.analysis.get("hook_type", "")).strip()
        fm["format"] = str(item.analysis.get("format", "")).strip()
        topics = item.analysis.get("topics") or []
        fm["topics"] = [slugify(str(t), max_len=32) for t in topics if str(t).strip()]
        fm["linkedin_angle"] = str(item.analysis.get("linkedin_angle", "")).strip()
    else:
        fm["analyzed"] = False
        fm["hook"] = ""
        fm["hook_type"] = ""
        fm["format"] = ""
        fm["topics"] = []
        fm["linkedin_angle"] = ""

    fm["status"] = "inbox"
    if item.extra_frontmatter:
        fm.update(item.extra_frontmatter)
    return fm


def render_markdown(item: ContentItem) -> str:
    fm = build_frontmatter(item)
    yaml_block = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()

    heading = item.title or f"{item.author or 'Post'} ({item.platform})"
    lines: list[str] = [
        "---",
        yaml_block,
        "---",
        "",
        f"# {heading}",
        "",
    ]

    meta_parts = [f"**Platform:** {item.platform}", f"**Author:** {item.author or 'Unknown'}"]
    if item.url:
        meta_parts.append(f"**Source:** [Original link]({item.url})")
    if item.outlier_score is not None:
        meta_parts.append(f"**Outlier score:** {item.outlier_score:.2f}x")
    lines.append(" | ".join(meta_parts))
    lines.append("")

    metrics_bits = []
    if item.views:
        metrics_bits.append(f"Views: {item.views:,}")
    if item.likes:
        metrics_bits.append(f"Likes: {item.likes:,}")
    if item.comments:
        metrics_bits.append(f"Comments: {item.comments:,}")
    if item.reposts:
        metrics_bits.append(f"Reposts: {item.reposts:,}")
    if metrics_bits:
        lines.append(f"> [!info] Metrics — {' · '.join(metrics_bits)}")
        lines.append("")

    if item.notes:
        lines.extend(["## My note", "", item.notes.strip(), ""])

    if item.analysis:
        lines.extend(["## AI breakdown", ""])
        if item.analysis.get("hook"):
            lines.append(f"- **Hook:** {item.analysis['hook']}")
        if item.analysis.get("hook_type"):
            lines.append(f"- **Hook type:** `{item.analysis['hook_type']}`")
        if item.analysis.get("format"):
            lines.append(f"- **Format:** `{item.analysis['format']}`")
        why = item.analysis.get("why_it_worked") or []
        if isinstance(why, str):
            why = [why]
        if why:
            lines.append("- **Why it worked:**")
            for bullet in why:
                lines.append(f"  - {bullet}")
        if item.analysis.get("linkedin_angle"):
            lines.append(f"- **LinkedIn angle:** {item.analysis['linkedin_angle']}")
        lines.append("")

    lines.extend(["## Original content", "", (item.text or "_No text captured._").strip(), ""])

    if item.source_context:
        lines.extend(["## Source context", "", item.source_context.strip(), ""])

    return "\n".join(lines).rstrip() + "\n"


def write_item_markdown(item: ContentItem, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / build_filename(item)
    path.write_text(render_markdown(item), encoding="utf-8")
    return path


def split_frontmatter(markdown_text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and body from an existing Markdown file."""
    if not markdown_text.startswith("---\n"):
        return {}, markdown_text
    end_idx = markdown_text.find("\n---\n", 4)
    if end_idx == -1:
        return {}, markdown_text
    raw_yaml = markdown_text[4:end_idx]
    body = markdown_text[end_idx + 5 :]
    data = yaml.safe_load(raw_yaml) or {}
    return (data if isinstance(data, dict) else {}), body


def update_markdown_with_analysis(path: Path, analysis: dict[str, Any]) -> None:
    """Update an existing un-analyzed Markdown file in place with Gemini analysis."""
    text = path.read_text(encoding="utf-8")
    fm, body = split_frontmatter(text)
    fm["analyzed"] = True
    fm["hook"] = str(analysis.get("hook", "")).strip()
    fm["hook_type"] = str(analysis.get("hook_type", "")).strip()
    fm["format"] = str(analysis.get("format", "")).strip()
    topics = analysis.get("topics") or []
    fm["topics"] = [slugify(str(t), max_len=32) for t in topics if str(t).strip()]
    fm["linkedin_angle"] = str(analysis.get("linkedin_angle", "")).strip()

    breakdown_lines = ["## AI breakdown", ""]
    if fm["hook"]:
        breakdown_lines.append(f"- **Hook:** {fm['hook']}")
    if fm["hook_type"]:
        breakdown_lines.append(f"- **Hook type:** `{fm['hook_type']}`")
    if fm["format"]:
        breakdown_lines.append(f"- **Format:** `{fm['format']}`")
    why = analysis.get("why_it_worked") or []
    if isinstance(why, str):
        why = [why]
    if why:
        breakdown_lines.append("- **Why it worked:**")
        for bullet in why:
            breakdown_lines.append(f"  - {bullet}")
    if fm["linkedin_angle"]:
        breakdown_lines.append(f"- **LinkedIn angle:** {fm['linkedin_angle']}")
    breakdown_block = "\n".join(breakdown_lines) + "\n\n"

    if "## AI breakdown" not in body:
        marker = "## Original content"
        if marker in body:
            body = body.replace(marker, breakdown_block + marker, 1)
        else:
            body = body.rstrip() + "\n\n" + breakdown_block

    yaml_block = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()
    updated = f"---\n{yaml_block}\n---\n{body.lstrip()}"
    path.write_text(updated, encoding="utf-8")
