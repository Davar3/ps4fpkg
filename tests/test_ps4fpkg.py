"""Self-contained test suite (standard library only - no pip install needed).

Run with either::

    python -m unittest discover -s tests -v
    python tests/test_ps4fpkg.py
"""

from __future__ import annotations

import sys
import tempfile
import traceback
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ps4fpkg import commands, cookies, names, search  # noqa: E402
from ps4fpkg.database import Database  # noqa: E402
from ps4fpkg.models import pkg_entries_from_html, pkg_entries_from_json  # noqa: E402
from ps4fpkg.utils import compact, format_size, normalise, sort_key  # noqa: E402

CHECKS: list[tuple[str, callable]] = []


def check(func):
    CHECKS.append((func.__name__, func))
    return func


# ---------------------------------------------------------------------------
# utils
# ---------------------------------------------------------------------------

@check
def size_formatting():
    assert format_size(0) == "0 B"
    assert format_size(512) == "512 B"
    assert format_size(1536) == "1.50 KB"
    assert format_size(143 * 1024 * 1024) == "143.0 MB"
    assert format_size(8_099_004_416) == "7.54 GB"
    assert format_size(None) == "?"


@check
def text_normalisation():
    assert normalise("L.A. Noire") == "l a noire"
    assert normalise("MARVEL's Spider-Man") == "marvel s spider man"
    assert compact("L.A. Noire") == "lanoire"
    assert sort_key("The Last of Us") == "last of us"
    assert sort_key("A Way Out") == "way out"


# ---------------------------------------------------------------------------
# filename parsing
# ---------------------------------------------------------------------------

@check
def filename_parsing():
    cases = [
        ("L.A. Noire - [US] [EN] [1.04].pkg", "L.A. Noire", "US", "EN", "1.04"),
        ("LEGO Harry Potter Collection - [EU] [EN] [1.00].pkg",
         "LEGO Harry Potter Collection", "EU", "EN", "1.00"),
        ("GOD OF WAR [US] [EN] [1.00].pkg", "GOD OF WAR", "US", "EN", "1.00"),
        ("Bloodborne - [PATCH] [EU] [EN] [1.09].pkg", "Bloodborne", "EU", "EN", "1.09"),
        ("LIMBO.pkg", "LIMBO", "", "", ""),
        ("Some Game (US) (EN).pkg", "Some Game", "US", "EN", ""),
    ]
    for filename, title, region, language, version in cases:
        parsed = names.parse_filename(filename)
        assert parsed.title == title, f"{filename}: title {parsed.title!r} != {title!r}"
        assert parsed.region == region, f"{filename}: region {parsed.region!r}"
        assert parsed.language == language, f"{filename}: language {parsed.language!r}"
        assert parsed.version == version, f"{filename}: version {parsed.version!r}"


@check
def unknown_brackets_stay_in_title():
    parsed = names.parse_filename("Game - [Deluxe Edition] [US].pkg")
    assert "Deluxe Edition" in parsed.title
    assert parsed.region == "US"


# ---------------------------------------------------------------------------
# cookies
# ---------------------------------------------------------------------------

@check
def cookie_header_parsing():
    parsed = cookies.parse_any("logged-in-user=me%40example.com; logged-in-sig=abc123")
    assert cookies.has_auth(parsed)
    assert cookies.cookie_dict(parsed)["logged-in-sig"] == "abc123"


@check
def cookie_netscape_roundtrip():
    text = (
        "# Netscape HTTP Cookie File\n"
        ".archive.org\tTRUE\t/\tTRUE\t0\tlogged-in-user\tme%40example.com\n"
        ".archive.org\tTRUE\t/\tTRUE\t0\tlogged-in-sig\tabc123\n"
    )
    parsed = cookies.parse_netscape(text)
    assert cookies.has_auth(parsed)
    rendered = cookies.render_netscape(parsed)
    assert "logged-in-sig\tabc123" in rendered
    assert cookies.has_auth(cookies.parse_netscape(rendered))


@check
def cookie_json_parsing():
    text = (
        '[{"domain": ".archive.org", "name": "logged-in-user", '
        '"value": "me%40example.com", "path": "/", "secure": true},'
        ' {"domain": ".archive.org", "name": "logged-in-sig", "value": "abc123"}]'
    )
    parsed = cookies.parse_json(text)
    assert cookies.has_auth(parsed)


@check
def cookie_rejects_garbage():
    try:
        cookies.parse_any("   ")
    except cookies.CookieError:
        return
    raise AssertionError("empty input should raise CookieError")


@check
def cookie_partial_is_not_auth():
    parsed = cookies.parse_any("logged-in-user=me%40example.com")
    assert not cookies.has_auth(parsed)


# ---------------------------------------------------------------------------
# models
# ---------------------------------------------------------------------------

SAMPLE_METADATA = {
    "files": [
        {"name": "LIMBO.pkg", "size": "150000000", "mtime": "1744915941",
         "md5": "aa", "private": "true"},
        {"name": "LIMBO_meta.xml", "size": "1234"},
        {"name": "LIMBO_files.xml"},
        {"name": "cover.jpg", "size": "999"},
        {"name": "L.A. Noire - [US] [EN] [1.04].pkg", "size": "8000000000"},
    ]
}


@check
def metadata_filtering():
    entries = pkg_entries_from_json(SAMPLE_METADATA)
    found = [entry["name"] for entry in entries]
    assert found == ["LIMBO.pkg", "L.A. Noire - [US] [EN] [1.04].pkg"], found
    assert entries[0]["size"] == 150000000
    assert entries[0]["private"] is True
    assert entries[1]["private"] is False


@check
def html_fallback_parsing():
    html = (
        '<a href="/download/item/LIMBO.pkg">LIMBO.pkg</a>'
        '<a href="https://archive.org/download/item/Other%20Game.pkg">x</a>'
        '<a href="?sort=name">sort</a>'
    )
    entries = pkg_entries_from_html(html, "item")
    assert [entry["name"] for entry in entries] == ["LIMBO.pkg", "Other Game.pkg"]


# ---------------------------------------------------------------------------
# database + search
# ---------------------------------------------------------------------------

def make_db(tmp: Path) -> Database:
    database = Database(tmp / "games.db")
    rows = [
        ("l", "L.A. Noire - [US] [EN] [1.04].pkg", "L.A. Noire", "US", "1.04", 8_000_000_000),
        ("l", "LIMBO - [US] [EN] [1.00].pkg", "LIMBO", "US", "1.00", 150_000_000),
        ("l", "LEGO Batman 3 Beyond Gotham - [EU] [EN] [1.03].pkg",
         "LEGO Batman 3 Beyond Gotham", "EU", "1.03", 9_000_000_000),
        ("s", "Spider-Man - [US] [EN] [1.19].pkg", "Spider-Man", "US", "1.19", 40_000_000_000),
        ("t", "The Last of Us Remastered - [EU] [EN] [1.00].pkg",
         "The Last of Us Remastered", "EU", "1.00", 45_000_000_000),
    ]
    for letter, filename, title, region, version, size in rows:
        database.upsert_game(
            {
                "letter": letter,
                "item": f"ps4-fpkg-collection-english-{letter}",
                "filename": filename,
                "title": title,
                "region": region,
                "language": "EN",
                "version": version,
                "size": size,
                "download_url": (
                    f"https://archive.org/download/ps4-fpkg-collection-english-{letter}/"
                    + filename.replace(" ", "%20")
                ),
            }
        )
    database.commit()
    return database


@check
def db_search_ranking():
    with tempfile.TemporaryDirectory() as tmp:
        db = make_db(Path(tmp))
        try:
            result = search.search(db, "limbo")
            assert result.rows, "no rows for limbo"
            assert result.rows[0]["title"] == "LIMBO"
            assert search.search(db, "batman gotham").total == 1
            assert search.search(db, "la noire").rows[0]["title"] == "L.A. Noire"
            assert search.search(db, "last of us").total == 1
            assert search.search(db, "", letter="s").total == 1
            assert search.search(db, "").total == 5
        finally:
            db.close()


@check
def db_upsert_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        db = make_db(Path(tmp))
        try:
            before = db.count()
            db.upsert_game(
                {
                    "letter": "l",
                    "item": "ps4-fpkg-collection-english-l",
                    "filename": "LIMBO - [US] [EN] [1.00].pkg",
                    "title": "LIMBO",
                    "size": 1,
                }
            )
            db.commit()
            assert db.count() == before
        finally:
            db.close()


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

ROW = {
    "title": "L.A. Noire",
    "filename": "L.A. Noire - [US] [EN] [1.04].pkg",
    "download_url": "https://archive.org/download/ps4-fpkg-collection-english-l/"
    "L.A.%20Noire%20-%20%5BUS%5D%20%5BEN%5D%20%5B1.04%5D.pkg",
}


@check
def command_generation():
    assert commands.command_for(ROW, fmt="url") == ROW["download_url"]
    text = commands.command_for(ROW, fmt="curl", jar="cookies.txt")
    assert text.startswith("curl")
    assert "-b 'cookies.txt'" in text
    assert ROW["download_url"] in text
    assert commands.download_filename({"filename": "a/b\\c.pkg"}) == "a_b_c.pkg"
    assert commands.download_filename({"filename": "x"}) == "x.pkg"
    assert commands.batch_urls([ROW, ROW]).count("https://") == 2
    formats = commands.all_formats(ROW, jar="cookies.txt")
    assert set(formats) == {"url", "curl", "wget", "aria2c", "powershell"}


@check
def download_url_is_fully_encoded():
    """Brackets must be %5B/%5D: curl globs them and FDM/jDownloader mis-parse."""
    from ps4fpkg.config import Config

    config = Config()
    url = config.download_url_for(
        "ps4-fpkg-collection-english-l", "L.A. Noire - [US] [EN] [1.04].pkg"
    )
    assert " " not in url
    assert "[" not in url and "]" not in url
    assert "%5BUS%5D" in url and "%20Noire" in url
    assert url.startswith("https://archive.org/download/ps4-fpkg-collection-english-l/")


@check
def cookie_dedup_keeps_all_distinct():
    text = (
        '[{"domain": "archive.org", "name": "abtest-identifier", "value": "a"},'
        ' {"domain": ".archive.org", "name": "abtest-identifier", "value": "b"},'
        ' {"domain": ".archive.org", "name": "logged-in-user", "value": "me"},'
        ' {"domain": ".archive.org", "name": "logged-in-sig", "value": "sig"}]'
    )
    parsed = cookies.parse_json(text)
    rendered = cookies.render_netscape(parsed)
    lines = [ln for ln in rendered.splitlines() if ln and not ln.startswith("#")]
    assert len(lines) == 4, lines
    assert cookies.has_auth(cookies.parse_netscape(rendered))


# ---------------------------------------------------------------------------
# app window (local web server) and download-manager hand-off
# ---------------------------------------------------------------------------

class _TempData:
    """Point the app's data/cookie paths at a temp folder for one test."""

    def __init__(self, tmp: Path):
        from ps4fpkg import constants

        self.constants = constants
        self.tmp = tmp
        self.saved = (constants.DATA_DIR, constants.COOKIE_PATH)

    def __enter__(self):
        self.constants.DATA_DIR = self.tmp
        self.constants.COOKIE_PATH = self.tmp / "cookies.txt"
        return self

    def __exit__(self, *exc):
        self.constants.DATA_DIR, self.constants.COOKIE_PATH = self.saved


def _http(port: int, path: str, *, token: str | None = None, body: dict | None = None,
          host: str | None = None):
    import http.client
    import json as _json

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if token:
        headers["X-Token"] = token
    payload = None
    if body is not None:
        payload = _json.dumps(body)
        headers["Content-Type"] = "application/json"
    conn.request("POST" if body is not None else "GET", path, body=payload, headers=headers)
    response = conn.getresponse()
    raw = response.read()
    conn.close()
    try:
        data = _json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        data = {"_raw": raw}
    return response.status, data


@check
def web_ui_server_api_and_security():
    import threading

    from ps4fpkg.config import Config
    from ps4fpkg.webui import server as web

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        make_db(tmp).close()
        with _TempData(tmp):
            state = web.AppState(Config(tmp / "config.json"), tmp / "games.db")
            srv = web.UIServer(state, 0)
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            port, token = state.port, state.token
            try:
                # the page itself loads without the token
                status, data = _http(port, "/")
                assert status == 200 and b"FPKG Catalog" in data["_raw"]
                # API refuses calls without the per-launch token ...
                assert _http(port, "/api/state")[0] == 403
                assert _http(port, "/api/state", token="wrong")[0] == 403
                # ... and requests for other host names (DNS rebinding)
                assert _http(port, "/api/state", token=token, host="evil.example:80")[0] == 403
                # ... and paths outside the static folder
                assert _http(port, "/../server.py")[0] == 404

                status, data = _http(port, "/api/state", token=token)
                assert status == 200 and data["games"] == 5, data
                assert data["cookie"]["logged_in"] is False

                status, data = _http(port, "/api/search?q=limbo", token=token)
                assert status == 200 and data["rows"][0]["title"] == "LIMBO", data
                game_id = data["rows"][0]["id"]
                status, data = _http(port, f"/api/game?id={game_id}", token=token)
                assert status == 200 and "curl" in data["game"]["commands"]

                status, data = _http(port, "/api/search?region=EU&sort=size", token=token)
                assert [r["title"] for r in data["rows"]] == [
                    "The Last of Us Remastered", "LEGO Batman 3 Beyond Gotham"]

                # cookies without the archive.org login are refused, not saved
                status, data = _http(port, "/api/cookies", token=token,
                                     body={"text": "foo=bar; theme=dark"})
                assert status == 400 and "login" in data["error"]
                assert not (tmp / "cookies.txt").exists()
                status, data = _http(port, "/api/cookies", token=token, body={
                    "text": "logged-in-user=me%40example.com; logged-in-sig=abc123"})
                assert status == 200 and data["cookie"]["logged_in"] is True, data

                # only known pages can be opened from the UI
                status, _ = _http(port, "/api/open", token=token,
                                  body={"url": "https://evil.example/"})
                assert status == 400
            finally:
                srv.shutdown()
                srv.server_close()
                state.close()


@check
def jdownloader_click_n_load_request():
    import threading
    import urllib.parse
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from ps4fpkg import managers

    received = {}

    class FakeJD(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = b"jdownloader=true;\nvar version='1';" if self.path == "/jdcheck.js" else b""
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            received["path"] = self.path
            received["form"] = urllib.parse.parse_qs(self.rfile.read(length).decode())
            self.send_response(200)
            self.send_header("Content-Length", "7")
            self.end_headers()
            self.wfile.write(b"success")

    fake = HTTPServer(("127.0.0.1", 0), FakeJD)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    port = fake.server_address[1]
    try:
        assert managers.jdownloader_running(port)
        urls = ["https://archive.org/download/x-l/A%20%5BUS%5D.pkg",
                "https://archive.org/download/x-l/B.pkg"]
        assert managers.send_to_jdownloader(urls, package="Two games", port=port) == 2
        assert received["path"] == "/flash/add"
        assert received["form"]["urls"][0].split("\r\n") == urls
        assert received["form"]["package"] == ["Two games"]
    finally:
        fake.shutdown()
        fake.server_close()
    # nothing listening -> a clear error, not a crash
    try:
        managers.send_to_jdownloader(urls, port=port)
    except managers.ManagerError:
        pass
    else:
        raise AssertionError("expected ManagerError when JDownloader is closed")


# ---------------------------------------------------------------------------
# unittest bridge: every @check also runs under ``python -m unittest``
# ---------------------------------------------------------------------------

class Checks(unittest.TestCase):
    """One test method per ``@check`` function."""


def _as_test(func):
    def test(self):
        func()

    test.__doc__ = func.__doc__
    return test


for _name, _func in CHECKS:
    setattr(Checks, f"test_{_name}", _as_test(_func))


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------

def main() -> int:
    failures = 0
    for name, func in CHECKS:
        try:
            func()
        except Exception:  # noqa: BLE001
            failures += 1
            print(f"FAIL {name}")
            traceback.print_exc(limit=2)
        else:
            print(f"ok   {name}")
    print()
    print(f"{len(CHECKS) - failures}/{len(CHECKS)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
