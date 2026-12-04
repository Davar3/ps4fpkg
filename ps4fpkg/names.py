"""Parsing game filenames such as

    ``L.A. Noire - [US] [EN] [1.04].pkg``
    ``LEGO Harry Potter Collection - [EU] [EN] [1.00].pkg``
    ``SOME GAME [PATCH].pkg``

into a display title plus region/language/version metadata. The collection has
no embedded title metadata, so the filename *is* the title source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_BRACKET_RE = re.compile(r"[\[(]([^\[\]()]*)[\])]")

#: Known bracket tags that are metadata, not part of the title.
_REGIONS = {"US", "EU", "JP", "ASIA", "UK", "AU", "RUS", "KOR", "CHN", "WORLD"}
_LANGS = {
    "EN", "ENG", "FR", "FRE", "DE", "GER", "ES", "SPA", "IT", "ITA",
    "PT", "POR", "RU", "RUS", "JA", "JPN", "KO", "KOR", "ZH", "CHI",
    "NL", "PL", "TR", "AR", "MULTI", "MULTI5", "MULTI8",
}
_KINDS = {
    "PATCH", "UPDATE", "DLC", "FPKG", "PKG", "PATCHED", "MERGED",
    "BASE", "BONUS", "EXTRA", "PS4", "PRO", "BACKPORT",
}
_VERSION_RE = re.compile(r"^v?\d+(?:\.\d+){1,3}$", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedName:
    title: str
    region: str
    language: str
    version: str
    tags: tuple[str, ...]


def _classify(tag: str) -> str:
    upper = tag.strip().upper()
    if upper in _REGIONS:
        return "region"
    if upper in _LANGS:
        return "language"
    if upper in _KINDS:
        return "kind"
    if _VERSION_RE.match(upper):
        return "version"
    return "other"


def parse_filename(filename: str) -> ParsedName:
    """Split a pkg filename into a human title and structured tags."""
    name = str(filename or "").strip()
    stem = name[:-4] if name.lower().endswith(".pkg") else name
    if not stem:
        return ParsedName("", "", "", "", ())

    tags: list[str] = []
    kinds: list[str] = []
    unknown: list[str] = []
    region = language = version = ""

    def _strip(match: re.Match) -> str:
        nonlocal region, language, version
        tag = match.group(1).strip()
        if not tag:
            return " "
        kind = _classify(tag)
        if kind == "region" and not region:
            region = tag.upper()
            return " "
        if kind == "language" and not language:
            language = tag.upper()
            return " "
        if kind == "version" and not version:
            version = tag
            return " "
        if kind == "kind":
            kinds.append(tag.upper())
            return " "
        # Unknown brackets are part of the game name ("Deluxe Edition").
        unknown.append(tag)
        tags.append(tag)
        return f"\x00{len(unknown) - 1}\x00"

    cleaned = _BRACKET_RE.sub(_strip, stem)

    # Collapse separators left behind: "Game -  - " -> "Game"
    cleaned = re.sub(r"\s*[-–—:]\s*$", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -–—:·|")

    # Restore unknown bracket content as plain words in the title.
    def _restore(match: re.Match) -> str:
        return unknown[int(match.group(1))]

    cleaned = re.sub(r"\x00(\d+)\x00", _restore, cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

    # If stripping brackets emptied the title, fall back to the raw stem.
    title = cleaned or re.sub(r"\s{2,}", " ", _BRACKET_RE.sub(" ", stem)).strip(" -–—:·|")
    title = title or stem

    return ParsedName(
        title=title,
        region=region,
        language=language,
        version=version,
        tags=tuple(tags + kinds),
    )


def guess_letter(filename: str) -> str:
    """The letter folder a filename most likely belongs to."""
    from .utils import sort_key

    key = sort_key(parse_filename(filename).title or filename)
    return key[:1] if key[:1].isalpha() else "#"
