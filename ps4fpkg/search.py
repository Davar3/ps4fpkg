"""Offline search over ``games.db`` - fuzzy, fast, no network.

Ranking (highest first):

1. exact normalised title match
2. title starts with the query
3. every query token appears as a token prefix in the title
4. query (spaces removed) appears inside the title (catches "la noire")
5. every query token is a substring of the title

Stop words and single-letter noise are dropped before the FTS step so
"the last of us" behaves like "last us" instead of matching everything with a
"us" in its folder tags.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from .database import Database
from .utils import compact, normalise

#: Dropped from FTS queries: FTS5 removes these as stop words, and leaving one
#: in an AND expression would make the whole match return nothing.
STOP_WORDS = frozenset(
    "the of a an and or in on at to for with by from is are was were it its as".split()
)

SORT_SQL = {
    "size": "size DESC",
    "date": "mtime DESC",
    "title": "sort_key ASC",
    "letter": "letter ASC, sort_key ASC",
}


@dataclass
class SearchResult:
    rows: list[sqlite3.Row] = field(default_factory=list)
    total: int = 0
    query: str = ""
    mode: str = "fts"

    def __len__(self) -> int:
        return len(self.rows)


def _fts_tokens(tokens: list[str]) -> list[str]:
    """Drop stop words / one-character noise; fall back to the raw list."""
    keep = [token for token in tokens if token not in STOP_WORDS and len(token) > 1]
    return keep or tokens


def _fts_and(tokens: list[str]) -> str:
    parts = []
    for token in tokens:
        clean = token.replace('"', '""')
        if clean:
            parts.append(f'"{clean}"')
    return " AND ".join(parts)


def _fts_or(tokens: list[str]) -> str:
    parts = []
    for token in tokens:
        clean = token.replace('"', '""')
        if clean:
            parts.append(f'"{clean}"')
    return " OR ".join(parts)


def _like_all(tokens: list[str]) -> str:
    return "%" + "%".join(tokens) + "%"


def score_row(row: sqlite3.Row, tokens: list[str], query_norm: str) -> int:
    """Relevance score for one row (higher is better)."""
    if not tokens:
        return 0
    title = str(row["title_norm"] or "")
    title_compact = compact(title)
    query_compact = compact(query_norm)

    if title == query_norm or title_compact == query_compact:
        return 1000
    if title.startswith(query_norm) or title_compact.startswith(query_compact):
        return 800
    if all(token in title for token in tokens):
        return 600
    if query_compact and query_compact in title_compact:
        return 700
    return 100


def _query_ids(db: Database, sql: str, params: list) -> list[sqlite3.Row]:
    return list(db.conn.execute(sql, params))


def search(
    db: Database,
    query: str,
    *,
    limit: int = 100,
    offset: int = 0,
    letter: str | None = None,
    sort: str = "relevance",
    region: str | None = None,
) -> SearchResult:
    """Search the catalog. Empty *query* lists everything (browse mode)."""
    query = (query or "").strip()
    query_norm = normalise(query)
    tokens = query_norm.split()
    fts_tokens = _fts_tokens(tokens)

    clauses: list[str] = []
    params: list = []
    if letter:
        clauses.append("g.letter = ?")
        params.append(letter.strip().lower())
    if region:
        clauses.append("g.region = ?")
        params.append(region.strip().upper())

    candidates: list[sqlite3.Row] = []
    mode = "browse"

    if tokens:
        # 1. FTS: require all meaningful tokens in the title (tight, fast).
        if db.fts_enabled:
            for expr, label in ((_fts_and(fts_tokens), "fts"), (_fts_or(fts_tokens), "fts_or")):
                sql = (
                    "SELECT g.* FROM games_fts f JOIN games g ON g.id = f.rowid "
                    "WHERE games_fts MATCH ?"
                )
                extra: list = [expr]
                if clauses:
                    sql += " AND " + " AND ".join(clauses)
                    extra.extend(params)
                try:
                    candidates = _query_ids(db, sql, extra)
                except sqlite3.OperationalError:
                    candidates = []
                mode = label
                if candidates:
                    break

        # 2. Substring scan: catches punctuation-split titles ("la noire").
        if not candidates:
            sql = "SELECT g.* FROM games g WHERE g.title_norm LIKE ?"
            extra = [_like_all(tokens)]
            if clauses:
                sql += " AND " + " AND ".join(clauses)
                extra.extend(params)
            candidates = _query_ids(db, sql, extra)
            mode = "like"

        # 3. Compact match: "lanoire" / "spiderman" style queries.
        if not candidates and len(tokens) > 1:
            sql = "SELECT g.* FROM games g WHERE g.title_norm LIKE ?"
            extra = [f"%{compact(query_norm)}%"]
            if clauses:
                sql += " AND " + " AND ".join(clauses)
                extra.extend(params)
            candidates = _query_ids(db, sql, extra)
            mode = "compact"

        # 4. Loosest: every token somewhere in title OR filename.
        if not candidates and len(tokens) > 1:
            per_token: list[dict[int, sqlite3.Row]] = []
            for token in tokens:
                sql = "SELECT g.* FROM games g WHERE g.title_norm LIKE ? OR g.filename LIKE ?"
                extra = [f"%{token}%", f"%{token}%"]
                if clauses:
                    sql += " AND " + " AND ".join(clauses)
                    extra.extend(params)
                per_token.append({row["id"]: row for row in db.conn.execute(sql, extra)})
            common = set(per_token[0]) if per_token else set()
            for mapping in per_token[1:]:
                common &= set(mapping)
            candidates = [per_token[0][gid] for gid in common]
            mode = "loose"
    else:
        sql = "SELECT g.* FROM games g"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        candidates = _query_ids(db, sql, params)

    total = len(candidates)
    scored = [(score_row(row, tokens, query_norm), row) for row in candidates]
    scored.sort(
        key=lambda pair: (
            -pair[0],
            pair[1]["sort_key"] or "",
            -int(pair[1]["size"] or 0),
        )
    )

    if sort == "size":
        scored.sort(key=lambda pair: int(pair[1]["size"] or 0), reverse=True)
    elif sort == "date":
        scored.sort(key=lambda pair: int(pair[1]["mtime"] or 0), reverse=True)
    elif sort == "title":
        scored.sort(key=lambda pair: pair[1]["sort_key"] or "")
    elif sort == "letter":
        scored.sort(key=lambda pair: (pair[1]["letter"], pair[1]["sort_key"] or ""))

    rows = [row for _, row in scored[offset : offset + limit]]
    return SearchResult(rows=rows, total=total, query=query, mode=mode)


def by_letter(db: Database, letter: str, limit: int = 500) -> SearchResult:
    return search(db, "", letter=letter, limit=limit)


def stats(db: Database) -> dict:
    """Headline numbers for the UI."""
    return {
        "games": db.count(),
        "letters": db.letters(),
        "size_bytes": db.total_size(),
        "last_built": db.last_built(),
    }
