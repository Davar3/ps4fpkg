"""Game covers from the companion archive.org "icons" collection.

The icons item stores one ``CUSAxxxxx.png`` per game. ``GAMES.json`` in the
``…-fpkgi`` item is the join table: it maps each pkg's download URL to its
``title_id`` (CUSA id), so covers are resolved exactly rather than guessed from
titles.

Covers are fetched lazily (only when a game is selected) and cached on disk, so
browsing stays instant and the tool still works offline after the first view.
"""

from __future__ import annotations

import os
import threading
import re
from pathlib import Path

from . import constants
from .archive_client import ArchiveClient, ArchiveError

_TITLE_ID_RE = re.compile(r"CUSA\d{5}", re.IGNORECASE)


class CoverError(Exception):
    pass


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def cache_dir() -> Path:
    path = constants.DATA_DIR / "covers"
    path.mkdir(parents=True, exist_ok=True)
    return path


def local_path(title_id: str, *, thumb: bool = False) -> Path:
    """Where the cover (PNG) or thumbnail (JPEG) for *title_id* is cached."""
    if thumb:
        return cache_dir() / f"{title_id.upper()}_thumb.jpg"
    return cache_dir() / f"{title_id.upper()}.png"


def is_cached(title_id: str) -> bool:
    try:
        path = local_path(title_id)
    except (OSError, ValueError):
        return False
    return path.exists() and path.stat().st_size > 0


# ---------------------------------------------------------------------------
# URLs
# ---------------------------------------------------------------------------

def cover_url(title_id: str, config=None) -> str:
    """Canonical archive.org URL for a cover (independent of CDN node)."""
    template = (config or {}).get("cover_url") if config is not None else None
    if not template:
        template = constants.DEFAULT_COVER_URL
    return str(template).format(title_id=title_id.upper())


def thumbnail_url(title_id: str, config=None) -> str:
    """Smaller JPEG thumb: the web UI's grid uses it (the classic Tk window can't decode JPEG)."""
    template = (config or {}).get("cover_thumb_url") if config is not None else None
    if not template:
        template = constants.DEFAULT_COVER_THUMB_URL
    return str(template).format(title_id=title_id.upper())


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def fetch(title_id: str, config=None, *, force: bool = False,
          client: ArchiveClient | None = None, thumb: bool = False) -> Path | None:
    """Download a cover (or its small JPEG thumbnail) into the cache.

    Returns the path, or None on failure. Never raises for ordinary network
    problems: a missing cover must not break a search.
    """
    if not title_id or not _TITLE_ID_RE.fullmatch(title_id.strip()):
        return None
    path = local_path(title_id, thumb=thumb)
    if path.exists() and not force:
        return path if path.stat().st_size > 0 else None

    client = client or ArchiveClient(rate_limit=0.0, max_retries=2,
                                     cookies=[])
    url = thumbnail_url(title_id, config) if thumb else cover_url(title_id, config)
    try:
        data = client.get(url, allow_404=True)
    except ArchiveError:
        return None
    if not data or len(data) < 100:
        return None
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.part")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    return path


def clear_cache() -> int:
    """Delete every cached cover. Returns how many files were removed."""
    removed = 0
    for path in [*cache_dir().glob("*.png"), *cache_dir().glob("*_thumb.jpg")]:
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed
