"""The app window: a small local web server + a single-page UI.

Standard library only. The server listens on ``127.0.0.1`` (never the network),
on a random port, and every API call must carry a per-launch secret token, so
other websites open in your browser can't talk to it.

The window itself is Edge/Chrome/Brave/Chromium in "app mode" (no tabs, no
address bar) when one is installed, otherwise a normal browser tab. The server
exits shortly after the window is closed.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .. import __version__, commands, constants, cookies, covers, managers, search
from ..archive_client import ArchiveClient
from ..config import Config
from ..database import Database
from ..indexer import build_index, probe_download
from ..utils import copy_to_clipboard, format_size, read_clipboard

STATIC_DIR = Path(__file__).resolve().parent / "static"

_TITLE_ID_RE = re.compile(r"^CUSA\d{5}$", re.IGNORECASE)
_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
#: Fields the UI never needs.
_HIDDEN_FIELDS = {"title_norm", "sort_key", "updated_at", "md5", "private", "release"}

#: Pages the UI may open in the user's normal browser (anything else is refused).
OPEN_TARGETS = {
    "archive-login": "https://archive.org/account/login",
    "archive-signup": "https://archive.org/account/signup",
    "cookie-editor-chrome": "https://chromewebstore.google.com/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm",
    "cookie-editor-edge": "https://microsoftedge.microsoft.com/addons/detail/cookieeditor/neaplmfkghagebokkhpjpoebhdledlfi",
    "cookie-editor-firefox": "https://addons.mozilla.org/firefox/addon/cookie-editor/",
    "jdownloader": "https://jdownloader.org/jdownloader2",
}

#: Seconds without a heartbeat before the server assumes the window is gone.
#: Generous because browsers throttle timers in minimised/background windows.
IDLE_TIMEOUT = 150.0
#: After the page says goodbye (closed or reloaded), wait this long for it to
#: come back before shutting down.
BYE_GRACE = 6.0


# ---------------------------------------------------------------------------
# State shared by all request threads
# ---------------------------------------------------------------------------

class BuildJob:
    """A catalog build running in the background, with a readable log."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.lines: list[str] = []
        self.summary: str | None = None
        self.error: str | None = None
        self.stop_requested = False

    def snapshot(self, since: int = 0) -> dict:
        with self.lock:
            since = max(0, min(since, len(self.lines)))
            return {
                "running": self.running,
                "lines": self.lines[since:],
                "next": len(self.lines),
                "summary": self.summary,
                "error": self.error,
            }

    def log(self, message: str) -> None:
        with self.lock:
            self.lines.append(str(message))
            if len(self.lines) > 2000:
                del self.lines[:500]


class AppState:
    def __init__(self, config: Config, db_path: Path | None = None) -> None:
        self.config = config
        self.db_path = Path(db_path) if db_path else constants.DB_PATH
        self.db = Database(self.db_path, shared=True)
        self.db_lock = threading.Lock()
        self.token = secrets.token_urlsafe(24)
        self.build = BuildJob()
        self.cover_slots = threading.BoundedSemaphore(6)
        self.last_seen = time.monotonic()
        self.seen_page = False
        self.bye_at: float | None = None
        self.port = 0

    def touch(self) -> None:
        self.last_seen = time.monotonic()
        self.seen_page = True
        self.bye_at = None

    def close(self) -> None:
        with self.db_lock:
            self.db.close()


# ---------------------------------------------------------------------------
# Row helpers
# ---------------------------------------------------------------------------

def _row_json(row) -> dict:
    data = {key: row[key] for key in row.keys() if key not in _HIDDEN_FIELDS}
    data["size_h"] = format_size(data.get("size") or 0) if data.get("size") else "?"
    title_id = str(data.get("title_id") or "")
    data["has_cover"] = bool(_TITLE_ID_RE.match(title_id))
    data["page_url"] = f"https://archive.org/details/{data.get('item', '')}"
    return data


def _cookie_info() -> dict:
    info = cookies.status()
    return {
        "logged_in": bool(info.get("logged_in")),
        "count": int(info.get("count") or 0),
        "missing": list(info.get("missing") or []),
        "error": info.get("error"),
        "path": str(info.get("path") or constants.COOKIE_PATH),
    }


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = f"ps4fpkg/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def state(self) -> AppState:
        return self.server.state  # type: ignore[attr-defined]

    # -- plumbing ------------------------------------------------------------

    def log_message(self, format, *args):  # noqa: A002 - signature from stdlib
        """Silence per-request logging (stderr may not exist in a packaged app)."""

    def _host_ok(self) -> bool:
        # Blocks DNS-rebinding: only answer to the loopback names we serve on.
        host = (self.headers.get("Host") or "").lower()
        allowed = {f"127.0.0.1:{self.state.port}", f"localhost:{self.state.port}"}
        return host in allowed

    def _token_ok(self) -> bool:
        supplied = self.headers.get("X-Token") or ""
        return secrets.compare_digest(supplied, self.state.token)

    def _send(self, status: int, body: bytes, content_type: str,
              extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8",
                   {"Cache-Control": "no-store"})

    def _error(self, status: int, message: str) -> None:
        self._json({"ok": False, "error": message}, status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 2_000_000:
            raise ValueError("request too large")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    # -- dispatch ------------------------------------------------------------

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            self._send(HTTPStatus.FORBIDDEN, b"forbidden", "text/plain")
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        if path.startswith("/api/"):
            if not self._token_ok():
                self._error(HTTPStatus.FORBIDDEN, "missing or wrong token - reopen the app")
                return
            self.state.touch()
            route = {
                "/api/state": self.api_state,
                "/api/search": self.api_search,
                "/api/game": self.api_game,
                "/api/build": self.api_build_status,
                "/api/cookie-header": self.api_cookie_header,
            }.get(path)
            if route is None:
                self._error(HTTPStatus.NOT_FOUND, "no such endpoint")
                return
            self._safely(route, query)
            return
        if path.startswith("/cover/"):
            self.serve_cover(path[len("/cover/"):], query)
            return
        self.serve_static(path)

    def do_POST(self):  # noqa: N802
        if not self._host_ok():
            self._send(HTTPStatus.FORBIDDEN, b"forbidden", "text/plain")
            return
        path = urllib.parse.urlsplit(self.path).path
        if path == "/api/bye":
            # sendBeacon can't set headers, so the token travels in the body.
            try:
                body = self._body()
            except (ValueError, json.JSONDecodeError):
                body = {}
            if secrets.compare_digest(str(body.get("token") or ""), self.state.token):
                self.state.bye_at = time.monotonic()
            self._send(HTTPStatus.NO_CONTENT, b"", "text/plain")
            return
        if not self._token_ok():
            self._error(HTTPStatus.FORBIDDEN, "missing or wrong token - reopen the app")
            return
        self.state.touch()
        try:
            body = self._body()
        except (ValueError, json.JSONDecodeError) as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        route = {
            "/api/ping": self.api_ping,
            "/api/send": self.api_send,
            "/api/copy": self.api_copy,
            "/api/clipboard": self.api_clipboard,
            "/api/open": self.api_open,
            "/api/cookies": self.api_cookies_save,
            "/api/cookies/clear": self.api_cookies_clear,
            "/api/cookies/test": self.api_cookies_test,
            "/api/build": self.api_build_start,
            "/api/build/stop": self.api_build_stop,
            "/api/quit": self.api_quit,
        }.get(path)
        if route is None:
            self._error(HTTPStatus.NOT_FOUND, "no such endpoint")
            return
        self._safely(route, body)

    def _safely(self, route, arg) -> None:
        try:
            route(arg)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001 - report, never crash the server
            try:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"{type(exc).__name__}: {exc}")
            except OSError:
                pass

    # -- static + covers -----------------------------------------------------

    def serve_static(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        target = (STATIC_DIR / path.lstrip("/")).resolve()
        try:
            target.relative_to(STATIC_DIR)
        except ValueError:
            self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            return
        if not target.is_file():
            self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            return
        content_type = _MIME.get(target.suffix.lower(), "application/octet-stream")
        extra = {"Cache-Control": "no-cache"}
        if target.suffix == ".html":
            extra["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                "script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
            )
        self._send(HTTPStatus.OK, target.read_bytes(), content_type, extra)

    def serve_cover(self, title_id: str, query: dict) -> None:
        title_id = title_id.strip().upper()
        if not _TITLE_ID_RE.match(title_id):
            self._send(HTTPStatus.NOT_FOUND, b"", "text/plain")
            return
        thumb = (query.get("size") or ["thumb"])[0] != "full"
        path = covers.local_path(title_id, thumb=thumb)
        if not (path.exists() and path.stat().st_size > 0):
            # Throttle so a screenful of new covers can't hammer archive.org.
            with self.state.cover_slots:
                fetched = covers.fetch(title_id, self.state.config, thumb=thumb)
            if fetched is None and thumb:
                # No thumbnail on the server: fall back to the full cover.
                with self.state.cover_slots:
                    fetched = covers.fetch(title_id, self.state.config)
            if fetched is None:
                self._send(HTTPStatus.NOT_FOUND, b"", "text/plain",
                           {"Cache-Control": "max-age=600"})
                return
            path = fetched
        kind = "image/jpeg" if path.suffix.lower() == ".jpg" else "image/png"
        self._send(HTTPStatus.OK, path.read_bytes(), kind,
                   {"Cache-Control": "max-age=2592000, immutable"})

    # -- API: reading --------------------------------------------------------

    def api_state(self, _query) -> None:
        with self.state.db_lock:
            stats = search.stats(self.state.db)
            regions = [
                row[0] for row in self.state.db.conn.execute(
                    "SELECT region FROM games WHERE region != '' "
                    "GROUP BY region ORDER BY COUNT(*) DESC")
            ]
            with_covers = int(self.state.db.conn.execute(
                "SELECT COUNT(*) FROM games WHERE title_id != ''").fetchone()[0])
        self._json({
            "ok": True,
            "version": __version__,
            "platform": sys.platform,
            "games": stats["games"],
            "with_covers": with_covers,
            "size_h": format_size(stats["size_bytes"]) if stats["size_bytes"] else "0 B",
            "last_built": stats["last_built"],
            "letters": stats["letters"],
            "regions": regions,
            "cookie": _cookie_info(),
            "managers": managers.available(),
            "building": self.state.build.snapshot()["running"],
            "data_dir": str(constants.DATA_DIR),
        })

    def api_search(self, query: dict) -> None:
        def first(name: str, default: str = "") -> str:
            return (query.get(name) or [default])[0]

        try:
            limit = max(1, min(int(first("limit", "60")), 500))
            offset = max(0, int(first("offset", "0")))
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, "limit/offset must be numbers")
            return
        sort = first("sort", "relevance")
        if sort not in ("relevance", "title", "size", "date", "letter"):
            sort = "relevance"
        with self.state.db_lock:
            result = search.search(
                self.state.db,
                first("q"),
                limit=limit,
                offset=offset,
                letter=first("letter") or None,
                region=first("region") or None,
                sort=sort,
            )
            rows = [_row_json(row) for row in result.rows]
        self._json({"ok": True, "total": result.total, "offset": offset,
                    "mode": result.mode, "rows": rows})

    def api_game(self, query: dict) -> None:
        try:
            game_id = int((query.get("id") or ["0"])[0])
        except ValueError:
            game_id = 0
        with self.state.db_lock:
            row = self.state.db.get(game_id)
        if row is None:
            self._error(HTTPStatus.NOT_FOUND, "no such game")
            return
        data = _row_json(row)
        jar = constants.COOKIE_PATH if constants.COOKIE_PATH.exists() else None
        data["commands"] = commands.all_formats({k: row[k] for k in row.keys()}, jar=jar)
        self._json({"ok": True, "game": data})

    def api_cookie_header(self, _query) -> None:
        jar = cookies.load_cookies_optional()
        if not jar:
            self._error(HTTPStatus.NOT_FOUND, "no cookie saved yet")
            return
        header = "; ".join(f"{k}={v}" for k, v in cookies.cookie_dict(jar).items())
        self._json({"ok": True, "header": header})

    def api_build_status(self, query: dict) -> None:
        try:
            since = int((query.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        self._json({"ok": True, **self.state.build.snapshot(since)})

    # -- API: actions --------------------------------------------------------

    def api_ping(self, _body) -> None:
        self._json({"ok": True})

    def _rows_for(self, ids) -> list:
        if not isinstance(ids, list):
            return []
        rows = []
        with self.state.db_lock:
            for raw in ids[:500]:
                try:
                    row = self.state.db.get(int(raw))
                except (TypeError, ValueError):
                    row = None
                if row is not None:
                    rows.append(row)
        return rows

    def api_send(self, body: dict) -> None:
        rows = self._rows_for(body.get("ids"))
        if not rows:
            self._error(HTTPStatus.BAD_REQUEST, "no games selected")
            return
        urls = [row["download_url"] for row in rows]
        target = body.get("target")
        try:
            if target == "jdownloader":
                package = rows[0]["title"] if len(rows) == 1 else f"PS4 FPKG ({len(rows)} games)"
                sent = managers.send_to_jdownloader(urls, package=package)
                message = (f"Sent {sent} link{'s' if sent != 1 else ''} to JDownloader "
                           "- check its LinkGrabber tab")
            elif target == "fdm":
                sent = managers.send_to_fdm(urls)
                message = f"Opened {sent} link{'s' if sent != 1 else ''} in Free Download Manager"
            else:
                self._error(HTTPStatus.BAD_REQUEST, "unknown download manager")
                return
        except managers.ManagerError as exc:
            self._error(HTTPStatus.BAD_GATEWAY, str(exc))
            return
        self._json({"ok": True, "sent": sent, "message": message})

    def api_copy(self, body: dict) -> None:
        text = str(body.get("text") or "")
        if not text:
            self._error(HTTPStatus.BAD_REQUEST, "nothing to copy")
            return
        self._json({"ok": bool(copy_to_clipboard(text, use_tk=False))})

    def api_clipboard(self, _body) -> None:
        text = read_clipboard()
        if text is None:
            self._error(HTTPStatus.NOT_IMPLEMENTED, "couldn't read the clipboard - paste with Ctrl+V instead")
            return
        self._json({"ok": True, "text": text[:200_000]})

    def api_open(self, body: dict) -> None:
        url = str(body.get("url") or "")
        if url in OPEN_TARGETS:
            url = OPEN_TARGETS[url]
        if url == "data-dir":
            from ..utils import open_path

            self._json({"ok": bool(open_path(constants.DATA_DIR))})
        elif url.startswith("https://archive.org/") or url in OPEN_TARGETS.values():
            webbrowser.open(url)
            self._json({"ok": True})
        else:
            self._error(HTTPStatus.BAD_REQUEST, "that page can't be opened from here")

    def api_cookies_save(self, body: dict) -> None:
        text = str(body.get("text") or "")
        if not text.strip():
            self._error(HTTPStatus.BAD_REQUEST, "paste your cookies first")
            return
        try:
            parsed = cookies.parse_any(text)
        except cookies.CookieError as exc:
            self._error(HTTPStatus.BAD_REQUEST, f"couldn't read those cookies ({exc})")
            return
        if not cookies.has_auth(parsed):
            # Don't replace a working login with cookies that can't download.
            self._error(
                HTTPStatus.BAD_REQUEST,
                "those cookies don't include your archive.org login (logged-in-user and "
                "logged-in-sig). Sign in on archive.org, then export again from an "
                "archive.org page",
            )
            return
        cookies.save_cookies(parsed)
        self._json({"ok": True, "cookie": _cookie_info()})

    def api_cookies_clear(self, _body) -> None:
        cookies.clear()
        self._json({"ok": True, "cookie": _cookie_info()})

    def api_cookies_test(self, _body) -> None:
        if not _cookie_info()["logged_in"]:
            self._error(HTTPStatus.BAD_REQUEST, "no logged-in cookie saved yet")
            return
        with self.state.db_lock:
            sample = self.state.db.conn.execute(
                "SELECT item, filename FROM games ORDER BY RANDOM() LIMIT 1").fetchone()
        if sample is None:
            self._error(HTTPStatus.BAD_REQUEST, "build the catalog first")
            return
        status = probe_download(self.state.config, sample["item"], sample["filename"])
        if status == 200:
            self._json({"ok": True, "status": status, "message": "Cookie works - downloads are authorised"})
        elif status in (401, 403):
            self._json({"ok": False, "status": status,
                        "error": "archive.org rejected the cookie - it has probably expired. "
                                 "Export a fresh one and paste it again."})
        else:
            self._json({"ok": False, "status": status,
                        "error": f"archive.org answered HTTP {status} - try again in a minute"})

    def api_build_start(self, body: dict) -> None:
        job = self.state.build
        with job.lock:
            if job.running:
                self._json({"ok": True, "already": True})
                return
            job.running = True
            job.lines = []
            job.summary = None
            job.error = None
            job.stop_requested = False
        force = bool(body.get("force"))
        state = self.state

        def worker() -> None:
            db = None
            try:
                db = Database(state.db_path)
                client = ArchiveClient(
                    user_agent=state.config["user_agent"],
                    rate_limit=state.config.rate_limit(),
                    max_retries=int(state.config["max_retries"] or 3),
                    cookies=cookies.load_cookies_optional(),
                    log=job.log,
                )
                report = build_index(config=state.config, db=db, force=force,
                                     client=client, log=job.log,
                                     should_stop=lambda: job.stop_requested)
                summary = report.summary()
                if report.auth_required:
                    summary += " - some letters need your archive.org cookie"
                with job.lock:
                    job.summary = summary
            except Exception as exc:  # noqa: BLE001
                with job.lock:
                    job.error = f"{type(exc).__name__}: {exc}"
            finally:
                if db is not None:
                    db.close()
                with job.lock:
                    job.running = False

        threading.Thread(target=worker, name="ps4fpkg-build", daemon=True).start()
        self._json({"ok": True})

    def api_build_stop(self, _body) -> None:
        self.state.build.stop_requested = True
        self._json({"ok": True})

    def api_quit(self, _body) -> None:
        self._json({"ok": True})
        threading.Thread(target=self.server.shutdown, daemon=True).start()


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

class UIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, state: AppState, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.state = state
        state.port = self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.state.port}/#t={self.state.token}"


def _watchdog(server: UIServer, *, startup_grace: float = 90.0) -> None:
    """Shut down when the window has gone away."""
    started = time.monotonic()
    state = server.state
    while True:
        time.sleep(1.0)
        now = time.monotonic()
        if state.bye_at is not None and now - state.bye_at > BYE_GRACE:
            break
        if not state.seen_page:
            if now - started > startup_grace:
                break
            continue
        if now - state.last_seen > IDLE_TIMEOUT:
            break
    server.shutdown()


# -- finding an "app mode" browser --------------------------------------------

def _browser_candidates() -> list[str]:
    if os.name == "nt":
        roots = [os.environ.get(name, "") for name in
                 ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData")]
        tails = [
            r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe",
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
            r"Chromium\Application\chrome.exe",
        ]
        return [str(Path(root) / tail) for tail in tails for root in roots if root]
    if sys.platform == "darwin":
        apps = ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium", "Arc")
        found = []
        for name in apps:
            for base in ("/Applications", str(Path.home() / "Applications")):
                found.append(f"{base}/{name}.app/Contents/MacOS/{name}")
        return found
    names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
             "microsoft-edge", "brave-browser")
    return [path for path in (shutil.which(name) for name in names) if path]


def find_app_browser() -> str | None:
    for candidate in _browser_candidates():
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def open_window(url: str) -> subprocess.Popen | None:
    """Open *url* as an app window if possible, else in the default browser."""
    browser = find_app_browser()
    if browser:
        profile = constants.DATA_DIR / "window-profile"
        profile.mkdir(parents=True, exist_ok=True)
        args = [
            browser,
            f"--app={url}",
            f"--user-data-dir={profile}",
            "--window-size=1320,860",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=Translate",
        ]
        try:
            return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    webbrowser.open(url)
    return None


def run(config: Config | None = None, *, port: int = 0, open_browser: bool = True,
        db_path: Path | None = None, log=print) -> int:
    """Start the UI server and block until the window is closed."""
    config = config or Config()
    state = AppState(config, db_path)
    try:
        server = UIServer(state, port)
    except OSError as exc:
        log(f"could not start the local UI server: {exc}")
        return 1
    url = server.url
    threading.Thread(target=_watchdog, args=(server,), daemon=True).start()
    if open_browser:
        open_window(url)
        log(f"ps4fpkg {__version__} is open in its own window.")
    else:
        log("Open this address in your browser (keep it private - it contains the access key):")
        log(f"  {url}")
    log("Close the window (or press Ctrl+C here) to quit.")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        state.close()
    return 0
