"""Data structures and the per-source parsers for archive.org file lists."""

from __future__ import annotations

import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

#: Files that are never installable packages.
_NON_GAME_RE = re.compile(
    r"(_meta\.xml|_meta\.sqlite|_reviews\.xml|_files\.xml|\.torrent|\.xml|\.sqlite)$",
    re.IGNORECASE,
)


@dataclass
class ScrapeResult:
    """Raw files discovered for one letter."""

    letter: str
    item: str
    entries: list[dict] = field(default_factory=list)
    source: str = "metadata"
    error: str | None = None
    auth_required: bool = False


@dataclass
class BuildReport:
    letters_total: int = 0
    letters_ok: int = 0
    letters_failed: int = 0
    files_seen: int = 0
    games_inserted: int = 0
    games_updated: int = 0
    enriched: int = 0
    errors: list[str] = field(default_factory=list)
    auth_required: bool = False
    started_at: str = ""
    finished_at: str = ""

    def summary(self) -> str:
        bits = [
            f"{self.letters_ok}/{self.letters_total} letters",
            f"{self.games_inserted} new",
            f"{self.games_updated} updated",
        ]
        if self.enriched:
            bits.append(f"{self.enriched} with covers")
        if self.letters_failed:
            bits.append(f"{self.letters_failed} failed")
        return "; ".join(bits)


def _is_pkg(name: str) -> bool:
    return bool(name) and name.lower().endswith(".pkg") and not _NON_GAME_RE.search(name)


def pkg_entries_from_json(data: dict) -> list[dict]:
    """Filter an archive.org metadata document down to pkg file records."""
    entries = []
    for record in data.get("files") or []:
        if not isinstance(record, dict):
            continue
        name = str(record.get("name") or "").strip()
        if not _is_pkg(name):
            continue
        try:
            size = int(record.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        try:
            mtime = int(float(record.get("mtime") or 0))
        except (TypeError, ValueError):
            mtime = 0
        entries.append(
            {
                "name": name,
                "size": size,
                "mtime": mtime,
                "md5": str(record.get("md5") or ""),
                "private": str(record.get("private") or "").lower() == "true",
            }
        )
    return entries


def pkg_entries_from_xml(text: str) -> list[dict]:
    """Parse an archive.org ``_files.xml`` document."""
    entries: list[dict] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return entries
    for node in root.iter("file"):
        name = (node.get("name") or "").strip()
        if not _is_pkg(name):
            continue
        try:
            size = int(node.get("size") or 0)
        except ValueError:
            size = 0
        try:
            mtime = int(float(node.get("mtime") or 0))
        except ValueError:
            mtime = 0
        entries.append({"name": name, "size": size, "mtime": mtime, "md5": "", "private": False})
    return entries


_HREF_RE = re.compile(r'href="([^"]+)"', re.IGNORECASE)


def pkg_entries_from_html(text: str, item: str) -> list[dict]:
    """Last-resort fallback: scrape the /download/ directory listing."""
    entries: list[dict] = []
    seen = set()
    for raw_href in _HREF_RE.findall(text):
        href = html.unescape(raw_href)
        path = urllib.parse.unquote(urllib.parse.urlparse(href).path)
        name = path.rsplit("/", 1)[-1]
        if not _is_pkg(name) or name in seen:
            continue
        seen.add(name)
        entries.append({"name": name, "size": 0, "mtime": 0, "md5": "", "private": False})
    return entries
