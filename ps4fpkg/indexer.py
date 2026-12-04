"""Index build orchestration: letters -> metadata -> DB, politely.

Usage from the CLI::

    ps4fpkg build-index                  # incremental
    ps4fpkg build-index --force          # re-scrape everything
    ps4fpkg build-index --letters lmno   # rebuild a subset
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import urllib.parse
from typing import Callable

from . import archive_client, constants, cookies
from .archive_client import ArchiveClient, ArchiveError, AuthRequired, NotFound
from .config import Config
from .database import Database
from .models import (
    BuildReport,
    ScrapeResult,
    pkg_entries_from_html,
    pkg_entries_from_json,
    pkg_entries_from_xml,
)
from .names import parse_filename

ProgressFn = Callable[[str], None]


def scrape_letter(client: ArchiveClient, config: Config, letter: str,
                  log: ProgressFn | None = None) -> ScrapeResult:
    """Fetch one letter's file list, trying metadata -> files.xml -> HTML."""
    item = config.identifier_for(letter)
    result = ScrapeResult(letter=letter, item=item)

    # 1. Primary source: the JSON metadata endpoint.
    first_error: str | None = None
    try:
        data = client.get_metadata(item)
        entries = pkg_entries_from_json(data)
        if entries:
            result.entries = entries
            result.source = "metadata"
            return result
    except AuthRequired as exc:
        result.auth_required = True
        result.error = str(exc)
        raise
    except NotFound as exc:
        first_error = str(exc)
    except ArchiveError as exc:
        first_error = str(exc)

    # 2. Fallback: the per-letter _files.xml (absent for these collections).
    try:
        url = config.files_xml_url_for(item, letter)
        text = client.get(url, allow_404=True).decode("utf-8", "replace")
        entries = pkg_entries_from_xml(text)
        if entries:
            result.entries = entries
            result.source = "filesxml"
            result.error = None
            return result
    except AuthRequired:
        raise
    except ArchiveError:
        pass

    # 3. Last resort: scrape the HTML directory listing.
    try:
        url = config.dir_listing_url_for(item)
        text = client.get(url, allow_404=True).decode("utf-8", "replace")
        entries = pkg_entries_from_html(text, item)
        if entries:
            result.entries = entries
            result.source = "html"
            result.error = None
            return result
    except AuthRequired:
        raise
    except ArchiveError as exc:
        first_error = first_error or str(exc)

    result.error = first_error or f"no packages found in {item}"
    return result


def _clean_official_name(name: str) -> str:
    """Drop trademark glyphs from archive.org's official game names."""
    text = str(name or "")
    for glyph in ("\u2122", "\u00ae", "\u00a9"):
        text = text.replace(glyph, "")
    return re.sub(r"\s{2,}", " ", text).strip()


def enrich_catalog(config: Config, db: Database, client: ArchiveClient,
                   log: ProgressFn | None = None,
                   should_stop: Callable[[], bool] | None = None) -> int:
    """Attach official titles, CUSA ids and cover URLs via the FPKGi GAMES.json.

    That file maps each package's download URL to its metadata, so this is an
    exact join - no fuzzy title matching. Returns the number of rows enriched.
    """
    log = log or (lambda _m: None)
    url = str(config["fpkgi_url"])
    log("covers: fetching official metadata (GAMES.json) ...")
    try:
        raw = client.get(url, accept="application/json")
    except AuthRequired as exc:
        log(f"covers: skipped - {exc}")
        return 0
    except ArchiveError as exc:
        log(f"covers: skipped - {exc}")
        return 0
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
        table = payload.get("DATA") if isinstance(payload, dict) else payload
        if not isinstance(table, dict):
            raise ValueError("unexpected GAMES.json shape")
    except (json.JSONDecodeError, ValueError) as exc:
        log(f"covers: skipped - {exc}")
        return 0

    # Their URLs leave brackets unencoded; ours are %5B. Compare decoded forms.
    by_url = {}
    for key, entry in table.items():
        if isinstance(entry, dict):
            by_url[urllib.parse.unquote(str(key))] = entry

    matched = 0
    for row in db.conn.execute("SELECT id, download_url FROM games"):
        if should_stop and should_stop():
            break
        entry = by_url.get(urllib.parse.unquote(str(row["download_url"])))
        if not entry:
            continue
        title_id = str(entry.get("title_id") or "").strip().upper()
        db.enrich_game(
            row["id"],
            title_id=title_id,
            cover_url=cover_url_function(title_id, config) if title_id else "",
            release=str(entry.get("release") or ""),
            min_fw=str(entry.get("min_fw") or ""),
            title=_clean_official_name(entry.get("name") or "") or None,
        )
        matched += 1
    db.commit()
    log(f"covers: matched {matched} of {db.count()} games (title id + cover)")
    return matched


def cover_url_function(title_id: str, config: Config) -> str:
    from . import covers

    return covers.cover_url(title_id, config)


def build_index(
    *,
    config: Config | None = None,
    db: Database | None = None,
    letters: str | None = None,
    force: bool = False,
    prune: bool = False,
    client: ArchiveClient | None = None,
    log: ProgressFn | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> BuildReport:
    """Build/refresh the catalog. Returns a :class:`BuildReport`."""
    config = config or Config()
    own_db = db is None
    db = db or Database()
    log = log or (lambda _msg: None)

    report = BuildReport(started_at=_dt.datetime.now().isoformat(timespec="seconds"))

    selected = sorted({ch for ch in str(letters or config.letters()).lower() if ch.isalpha()})
    report.letters_total = len(selected)

    jar = cookies.load_cookies_optional()
    if jar and cookies.has_auth(jar):
        log(f"using saved cookie for {len(jar)} cookie(s) (logged in)")
    else:
        log("no logged-in cookie yet - the file list is public, downloads need one later")

    client = client or ArchiveClient(
        user_agent=config["user_agent"],
        rate_limit=config.rate_limit(),
        max_retries=int(config["max_retries"] or 3),
        cookies=jar,
        log=log,
    )
    log(
        f"index: {len(selected)} letter(s), {config.rate_limit():.1f}s between requests "
        f"(~{len(selected) * config.rate_limit():.0f}s minimum)"
    )

    already: set[str] = set()
    if not force:
        already = {
            row["letter"]
            for row in db.conn.execute(
                "SELECT letter FROM letter_status WHERE error IS NULL"
            )
        }

    for index, letter in enumerate(selected, start=1):
        if should_stop and should_stop():
            log("build stopped on request")
            break
        if letter in already and not force:
            log(f"[{index}/{len(selected)}] {letter}: already indexed, skipping (use --force)")
            continue

        prefix = f"[{index}/{len(selected)}] {letter}"
        log(f"{prefix}: fetching {config.identifier_for(letter)} ...")
        try:
            result = scrape_letter(client, config, letter, log=log)
        except AuthRequired as exc:
            report.auth_required = True
            report.letters_failed += 1
            report.errors.append(f"{letter}: {exc}")
            log(f"{prefix}: AUTH REQUIRED - {exc}")
            db.record_letter(letter, config.identifier_for(letter), 0, "none", str(exc))
            db.commit()
            continue
        except ArchiveError as exc:
            report.letters_failed += 1
            report.errors.append(f"{letter}: {exc}")
            log(f"{prefix}: failed - {exc}")
            db.record_letter(letter, config.identifier_for(letter), 0, "none", str(exc))
            db.commit()
            continue

        if result.error and not result.entries:
            report.letters_failed += 1
            report.errors.append(f"{letter}: {result.error}")
            log(f"{prefix}: no files - {result.error}")
            db.record_letter(letter, result.item, 0, result.source, result.error)
            db.commit()
            continue

        if prune:
            removed = db.delete_letter(letter)
            if removed:
                log(f"{prefix}: pruned {removed} stale rows")

        inserted = updated = 0
        for entry in result.entries:
            parsed = parse_filename(entry["name"])
            row = {
                "letter": letter,
                "item": result.item,
                "filename": entry["name"],
                "title": parsed.title or entry["name"],
                "region": parsed.region,
                "language": parsed.language,
                "version": parsed.version,
                "size": entry.get("size") or 0,
                "mtime": entry.get("mtime") or 0,
                "md5": entry.get("md5") or "",
                "private": entry.get("private") or False,
                "download_url": config.download_url_for(result.item, entry["name"]),
            }
            if db.upsert_game(row):
                inserted += 1
            else:
                updated += 1

        db.record_letter(letter, result.item, len(result.entries), result.source)
        db.commit()
        report.letters_ok += 1
        report.files_seen += len(result.entries)
        report.games_inserted += inserted
        report.games_updated += updated
        log(
            f"{prefix}: {len(result.entries)} packages via {result.source} "
            f"({inserted} new, {updated} updated)"
        )

    report.finished_at = _dt.datetime.now().isoformat(timespec="seconds")

    # Attach official titles, CUSA ids and covers (one extra request).
    try:
        report.enriched = enrich_catalog(config, db, client, log=log, should_stop=should_stop)
    except Exception as exc:  # noqa: BLE001 - covers are a bonus, never fatal
        log(f"covers: skipped - {exc}")

    try:
        db.conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('last_full_build', ?)",
            (report.finished_at,),
        )
        db.conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('total_games', ?)",
            (str(db.count()),),
        )
        db.commit()
    except Exception:  # noqa: BLE001
        pass

    log(f"done: {report.summary()}")
    if own_db:
        db.close()
    return report


def probe_download(config: Config, item: str, filename: str) -> int:
    """HEAD a download URL using the saved cookie; return the final HTTP status."""
    jar = cookies.load_cookies_optional()
    client = ArchiveClient(
        user_agent=config["user_agent"],
        rate_limit=0.0,
        max_retries=1,
        cookies=jar,
    )
    return client.head(config.download_url_for(item, filename))
