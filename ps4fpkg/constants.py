"""Project-wide constants: paths, identifiers and URL patterns."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "ps4fpkg"
APP_AUTHOR = "ps4fpkg"
APP_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Where user data lives
# ---------------------------------------------------------------------------

def data_dir() -> Path:
    """Return the per-user data directory (honours PS4FPKG_DATA_DIR)."""
    override = os.environ.get("PS4FPKG_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":  # Windows
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    elif os.sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME


DATA_DIR = data_dir()

#: SQLite catalog produced by the indexer.
DB_PATH = DATA_DIR / "games.db"

#: Netscape-format cookie jar used for authenticated downloads.
COOKIE_PATH = DATA_DIR / "cookies.txt"

#: Human-editable JSON settings.
CONFIG_PATH = DATA_DIR / "config.json"

# ---------------------------------------------------------------------------
# archive.org specifics
# ---------------------------------------------------------------------------

ARCHIVE_BASE = "https://archive.org"

#: One collection identifier per initial letter ("ps4-fpkg-collection-english-a").
#: ``{letter}`` is substituted with a single lower-case letter.
DEFAULT_IDENTIFIER_PATTERN = "ps4-fpkg-collection-english-{letter}"

#: Primary, paginated metadata source. JSON, authoritative, works anonymously.
DEFAULT_METADATA_URL = "https://archive.org/metadata/{item}"

#: Legacy/alternate metadata file that archive.org sometimes exposes per item.
#: NOT present for these collections (verified 404), kept as a documented fallback.
DEFAULT_FILES_XML_URL = "https://archive.org/download/{item}/{letter}_files.xml"

#: Fallback: parse the HTML directory listing when metadata JSON is unavailable.
DEFAULT_DIR_LISTING_URL = "https://archive.org/download/{item}/"

#: Direct download link. The CDN behind this requires a logged-in session for
#: items in the ``loggedin`` collection, which is why links need the cookie.
DEFAULT_DOWNLOAD_URL = "https://archive.org/download/{item}/{path}"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

#: Companion item whose GAMES.json maps each pkg URL to its CUSA title id.
DEFAULT_FPKGI_URL = (
    "https://archive.org/download/ps4-fpkg-collection-english-fpkgi/GAMES.json"
)

#: Covers live in the "icons" item, one CUSAxxxxx.png per game.
DEFAULT_COVER_URL = (
    "https://archive.org/download/ps4-fpkg-collection-english-icons/{title_id}.png"
)
DEFAULT_COVER_THUMB_URL = (
    "https://archive.org/download/ps4-fpkg-collection-english-icons/{title_id}_thumb.jpg"
)

#: Default seconds between consecutive archive.org requests (policy: 2-5 s).
DEFAULT_RATE_LIMIT = 2.0
MIN_RATE_LIMIT = 0.5

LETTERS = "abcdefghijklmnopqrstuvwxyz"

#: Files that are never game packages.
NON_GAME_SUFFIXES = ("_meta.xml", "_meta.sqlite", "_reviews.xml", "_files.xml")
