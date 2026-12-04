"""SQLite storage for the catalog (``games.db``).

Schema notes
------------
* ``games`` holds one row per package; the natural key is ``(item, filename)``
  because the same game can legitimately exist in more than one letter folder.
* ``games_fts`` is a contentless FTS5 index maintained by hand so search is
  instant without triggers rewriting half the table on every upsert.
* ``letter_status`` powers incremental builds ("refresh only what is missing").
"""

from __future__ import annotations

import datetime as _dt
import sqlite3
from pathlib import Path

from . import constants
from .utils import normalise, sort_key

SCHEMA_VERSION = 3

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS games (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    letter        TEXT NOT NULL,
    item          TEXT NOT NULL,
    filename      TEXT NOT NULL,
    title         TEXT NOT NULL,
    title_norm    TEXT NOT NULL,
    sort_key      TEXT NOT NULL,
    region        TEXT NOT NULL DEFAULT '',
    language      TEXT NOT NULL DEFAULT '',
    version       TEXT NOT NULL DEFAULT '',
    size          INTEGER NOT NULL DEFAULT 0,
    mtime         INTEGER NOT NULL DEFAULT 0,
    md5           TEXT NOT NULL DEFAULT '',
    private       INTEGER NOT NULL DEFAULT 0,
    download_url  TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE(item, filename)
);

CREATE INDEX IF NOT EXISTS idx_games_letter ON games(letter);
CREATE INDEX IF NOT EXISTS idx_games_title  ON games(title_norm);
CREATE INDEX IF NOT EXISTS idx_games_size   ON games(size);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS letter_status (
    letter      TEXT PRIMARY KEY,
    item        TEXT NOT NULL,
    file_count  INTEGER NOT NULL DEFAULT 0,
    source      TEXT NOT NULL DEFAULT '',
    last_build  TEXT NOT NULL,
    error       TEXT
);
"""

# A normal (not contentless) FTS5 table: contentless tables reject DELETE,
# and REPLACE-based upserts are the simplest way to keep the index in sync.
FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS games_fts USING fts5(
    title_norm,
    filename_norm
);
"""


class Database:
    """Thin wrapper around the SQLite catalog."""

    def __init__(self, path: Path | None = None, *, shared: bool = False):
        """Open (and create/migrate) the catalog.

        ``shared=True`` lets several threads use the connection; the caller must
        serialise access (the web UI wraps every query in a lock).
        """
        self.path = Path(path) if path is not None else constants.DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), timeout=30,
                                    check_same_thread=not shared)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.fts_enabled = self._ensure_schema()

    # -- schema ------------------------------------------------------------

    def _ensure_schema(self) -> bool:
        self.conn.executescript(SCHEMA_SQL)
        self._migrate()
        try:
            self.conn.executescript(FTS_SQL)
            fts = True
        except sqlite3.OperationalError:
            fts = False
        self.conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self.conn.commit()
        return fts

    def _migrate(self) -> None:
        """Add columns introduced after the first release (safe to re-run)."""
        existing = {row["name"] for row in self.conn.execute("PRAGMA table_info(games)")}
        for name, decl in (
            ("title_id", "TEXT NOT NULL DEFAULT ''"),
            ("cover_url", "TEXT NOT NULL DEFAULT ''"),
            ("release", "TEXT NOT NULL DEFAULT ''"),
            ("min_fw", "TEXT NOT NULL DEFAULT ''"),
        ):
            if name not in existing:
                self.conn.execute(f"ALTER TABLE games ADD COLUMN {name} {decl}")

    def close(self) -> None:
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- writing -----------------------------------------------------------

    def upsert_game(self, row: dict) -> bool:
        """Insert or update one game. Returns True when a new row was added."""
        title = str(row.get("title") or "")
        filename = str(row.get("filename") or "")
        values = {
            "letter": str(row.get("letter") or ""),
            "item": str(row.get("item") or ""),
            "filename": filename,
            "title": title,
            "title_norm": normalise(title),
            "sort_key": sort_key(title),
            "region": str(row.get("region") or ""),
            "language": str(row.get("language") or ""),
            "version": str(row.get("version") or ""),
            "size": int(row.get("size") or 0),
            "mtime": int(row.get("mtime") or 0),
            "md5": str(row.get("md5") or ""),
            "private": 1 if row.get("private") else 0,
            "download_url": str(row.get("download_url") or ""),
            "updated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        }
        existing = self.conn.execute(
            "SELECT id FROM games WHERE item = ? AND filename = ?",
            (values["item"], values["filename"]),
        ).fetchone()
        if existing:
            self.conn.execute(
                """
                UPDATE games SET letter=:letter, title=:title, title_norm=:title_norm,
                    sort_key=:sort_key, region=:region, language=:language,
                    version=:version, size=:size, mtime=:mtime, md5=:md5,
                    private=:private, download_url=:download_url, updated_at=:updated_at
                WHERE id=:id
                """,
                {**values, "id": existing["id"]},
            )
            if self.fts_enabled:
                self._fts_write(existing["id"], values["title_norm"], normalise(filename))
            return False
        cursor = self.conn.execute(
            """
            INSERT INTO games(letter, item, filename, title, title_norm, sort_key,
                region, language, version, size, mtime, md5, private,
                download_url, updated_at)
            VALUES(:letter, :item, :filename, :title, :title_norm, :sort_key,
                :region, :language, :version, :size, :mtime, :md5, :private,
                :download_url, :updated_at)
            """,
            values,
        )
        if self.fts_enabled:
            self._fts_write(cursor.lastrowid, values["title_norm"], normalise(filename))
        return True

    def _fts_write(self, rowid: int, title_norm: str, filename_norm: str) -> None:
        # FTS5 handles REPLACE as delete+insert, so this is safe on updates.
        self.conn.execute(
            "INSERT OR REPLACE INTO games_fts(rowid, title_norm, filename_norm) VALUES (?, ?, ?)",
            (rowid, title_norm, filename_norm),
        )

    def delete_letter(self, letter: str) -> int:
        ids = [
            row["id"]
            for row in self.conn.execute("SELECT id FROM games WHERE letter = ?", (letter,))
        ]
        if ids and self.fts_enabled:
            self.conn.executemany("DELETE FROM games_fts WHERE rowid = ?", [(i,) for i in ids])
        cursor = self.conn.execute("DELETE FROM games WHERE letter = ?", (letter,))
        return cursor.rowcount

    def commit(self) -> None:
        self.conn.commit()

    def record_letter(self, letter: str, item: str, count: int, source: str,
                      error: str | None = None) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO letter_status(letter, item, file_count, source, last_build, error)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (letter, item, count, source, _dt.datetime.now().isoformat(timespec="seconds"), error),
        )

    def enrich_game(self, game_id: int, *, title_id: str = "", cover_url: str = "",
                    release: str = "", min_fw: str = "", title: str | None = None) -> bool:
        """Attach official metadata (CUSA id, cover) to one row.

        When an official ``title`` is supplied it replaces the filename-derived
        one, keeping the sort key and full-text index in sync.
        """
        row = self.get(game_id)
        if row is None:
            return False
        if title:
            cleaned = str(title).strip()
            if cleaned and normalise(cleaned) != row["title_norm"]:
                self.conn.execute(
                    "UPDATE games SET title = ?, title_norm = ?, sort_key = ? WHERE id = ?",
                    (cleaned, normalise(cleaned), sort_key(cleaned), game_id),
                )
                if self.fts_enabled:
                    self._fts_write(game_id, normalise(cleaned), normalise(row["filename"]))
        self.conn.execute(
            "UPDATE games SET title_id = ?, cover_url = ?, release = ?, min_fw = ? WHERE id = ?",
            (title_id, cover_url, release, min_fw, game_id),
        )
        return True

    def rows_without_covers(self) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT id, title, title_id, download_url FROM games "
                "WHERE cover_url = '' OR cover_url IS NULL"
            )
        )

    # -- reading -----------------------------------------------------------

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM games").fetchone()[0])

    def total_size(self) -> int:
        return int(self.conn.execute("SELECT COALESCE(SUM(size), 0) FROM games").fetchone()[0])

    def get(self, game_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()

    def letters(self) -> list[str]:
        return [
            row["letter"]
            for row in self.conn.execute("SELECT DISTINCT letter FROM games ORDER BY letter")
        ]

    def last_built(self) -> str | None:
        row = self.conn.execute(
            "SELECT MAX(last_build) FROM letter_status WHERE error IS NULL"
        ).fetchone()
        return row[0] if row and row[0] else None

    def pending_letters(self, letters: str) -> list[str]:
        """Letters that have never been successfully indexed."""
        done = {
            row["letter"]
            for row in self.conn.execute("SELECT letter FROM letter_status WHERE error IS NULL")
        }
        return [ch for ch in letters if ch not in done]
