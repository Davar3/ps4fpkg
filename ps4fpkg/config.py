"""JSON-backed configuration: URL patterns, rate limit, default output format.

Everything the developer guide says must *not* be hardcoded lives here, so a
collection rename is a one-field config edit plus an index rebuild.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from . import constants
from .utils import atomic_write

#: Keys of the user-editable configuration and their defaults.
DEFAULTS: dict = {
    # --- collection shape (change these if archive.org renames things) ---
    "identifier_pattern": constants.DEFAULT_IDENTIFIER_PATTERN,
    "metadata_url": constants.DEFAULT_METADATA_URL,
    "files_xml_url": constants.DEFAULT_FILES_XML_URL,
    "dir_listing_url": constants.DEFAULT_DIR_LISTING_URL,
    "download_url": constants.DEFAULT_DOWNLOAD_URL,
    "letters": constants.LETTERS,
    # --- covers / official metadata ---
    "fpkgi_url": constants.DEFAULT_FPKGI_URL,
    "cover_url": constants.DEFAULT_COVER_URL,
    "cover_thumb_url": constants.DEFAULT_COVER_THUMB_URL,
    # --- politeness ---
    "rate_limit": constants.DEFAULT_RATE_LIMIT,
    "user_agent": constants.DEFAULT_USER_AGENT,
    "max_retries": 3,
    # --- output ---
    "link_format": "curl",  # url | curl | wget | aria2c | powershell
    "sort_by": "relevance",  # relevance | title | size | date
    "theme": "dark",
}


class Config:
    """Loads/saves ``config.json``, falling back to :data:`DEFAULTS`."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else constants.CONFIG_PATH
        self._data: dict = copy.deepcopy(DEFAULTS)
        self.load()

    # -- persistence ----------------------------------------------------

    def load(self) -> "Config":
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = {}
            if isinstance(raw, dict):
                for key, value in raw.items():
                    if key in DEFAULTS:
                        self._data[key] = value
        return self

    def save(self) -> None:
        atomic_write(self.path, json.dumps(self._data, indent=2) + "\n")

    # -- dict-like access ----------------------------------------------

    def __getitem__(self, key):
        return self._data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self._data[key] = value

    def get(self, key, default=None):
        return self._data.get(key, DEFAULTS.get(key, default))

    def as_dict(self) -> dict:
        return copy.deepcopy(self._data)

    def reset(self) -> "Config":
        self._data = copy.deepcopy(DEFAULTS)
        self.save()
        return self

    # -- derived helpers -------------------------------------------------

    def letters(self) -> str:
        raw = str(self["letters"] or constants.LETTERS).lower()
        return "".join(ch for ch in raw if ch.isalpha()) or constants.LETTERS

    def rate_limit(self) -> float:
        try:
            value = float(self["rate_limit"])
        except (TypeError, ValueError):
            value = constants.DEFAULT_RATE_LIMIT
        return max(constants.MIN_RATE_LIMIT, value)

    def identifier_for(self, letter: str) -> str:
        return str(self["identifier_pattern"]).format(letter=letter)

    def metadata_url_for(self, item: str) -> str:
        return str(self["metadata_url"]).format(item=item)

    def files_xml_url_for(self, item: str, letter: str) -> str:
        return str(self["files_xml_url"]).format(item=item, letter=letter)

    def dir_listing_url_for(self, item: str) -> str:
        return str(self["dir_listing_url"]).format(item=item)

    def download_url_for(self, item: str, filename: str) -> str:
        from urllib.parse import quote

        # Fully percent-encode the filename. Brackets/parentheses are *legal*
        # in URLs but curl treats "[ ]" as glob patterns and some download
        # managers mis-parse them, so encoding is the portable choice.
        path = quote(filename, safe="-._~")
        return str(self["download_url"]).format(item=item, path=path)


def default_config_path() -> Path:
    return constants.CONFIG_PATH


def load_config(path: Path | None = None) -> Config:
    return Config(path)


def env_config_path() -> Path:
    override = os.environ.get("PS4FPKG_CONFIG")
    return Path(override).expanduser() if override else constants.CONFIG_PATH
