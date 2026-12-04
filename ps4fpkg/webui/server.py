"""The app window: a local HTTP server for the single-page UI in ``static/``.

* Binds ``127.0.0.1`` only, on a random port.
* Every ``/api`` call needs the per-launch token (``X-Token`` header) and a
  loopback ``Host`` header, so websites can't reach it.
* The whole API is the ``ROUTES`` table at the bottom: each handler takes
  ``(app, data)`` and returns a JSON-able dict, or raises :class:`ApiError`.
* Opens as a Chrome/Edge/Brave "app mode" window when one is installed,
  otherwise a normal browser tab, and exits once the window is gone.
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .. import __version__, constants, cookies, covers, managers, search
from ..archive_client import ArchiveClient
from ..config import Config
from ..database import Database
from ..indexer import build_index, probe_download
from ..utils import read_clipboard

STATIC = Path(__file__).resolve().parent / "static"
TITLE_ID = re.compile(r"^CUSA\d{5}$", re.IGNORECASE)
PAGE_SIZE = 60

#: Pages the UI may open in the user's normal browser. Nothing else can be opened.
LINKS = {
    "archive-login": "https://archive.org/account/login",
    "archive-signup": "https://archive.org/account/signup",
    "jdownloader": "https://jdownloader.org/jdownloader2",
    "cookie-editor-chrome": "https://chromewebstore.google.com/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm",
    "cookie-editor-edge": "https://microsoftedge.microsoft.com/addons/detail/cookieeditor/neaplmfkghagebokkhpjpoebhdledlfi",
    "cookie-editor-firefox": "https://addons.mozilla.org/firefox/addon/cookie-editor/",
}

#: Quit this long after the last heartbeat (browsers throttle hidden windows).
IDLE_TIMEOUT = 150.0
#: Quit this long after the page unloads, unless it comes back (a reload).
BYE_GRACE = 6.0

_MIME = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
_CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; frame-ancestors 'none'")


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class App:
    """State shared by all request threads."""

    def __init__(self, config: Config, db_path: Path | None = None):
        self.config = config
        self.db_path = Path(db_path) if db_path else constants.DB_PATH
        self.db = Database(self.db_path, shared=True)
        self.lock = threading.Lock()
        self.token = secrets.token_urlsafe(24)
        self.port = 0
        self.cover_slots = threading.BoundedSemaphore(6)
        self.build = {"running": False, "error": None, "summary": None, "lines": [], "stop": False}
        self.last_seen = time.monotonic()
        self.seen = False
        self.bye_at: float | None = None

    def query(self, fn):
        with self.lock:
            return fn(self.db)

    def close(self) -> None:
        with self.lock:
            self.db.close()


def _game(row) -> dict:
    title_id = str(row["title_id"] or "")
    return {
        "id": row["id"],
        "title": row["title"],
        "region": row["region"],
        "version": row["version"],
        "size": row["size"],
        "cover": title_id.upper() if TITLE_ID.match(title_id) else "",
        "url": row["download_url"],
    }


# ---------------------------------------------------------------------------
# API handlers: (app, data) -> dict
# ---------------------------------------------------------------------------

def get_state(app: App, _data) -> dict:
    def read(db: Database) -> dict:
        regions = [r[0] for r in db.conn.execute(
            "SELECT region FROM games WHERE region != '' GROUP BY region ORDER BY COUNT(*) DESC")]
        covers_n = db.conn.execute("SELECT COUNT(*) FROM games WHERE title_id != ''").fetchone()[0]
        return {"games": db.count(), "size": db.total_size(), "with_covers": covers_n,
                "updated": db.last_built(), "regions": regions}

    jar = cookies.status()
    return {
        **app.query(read),
        "version": __version__,
        "platform": sys.platform,
        "data_dir": str(constants.DATA_DIR),
        "cookie": {"logged_in": jar["logged_in"], "count": jar["count"], "missing": jar["missing"]},
        "managers": managers.available(),
        "building": app.build["running"],
    }


def get_search(app: App, data: dict) -> dict:
    try:
        offset = max(0, int(data.get("offset") or 0))
    except ValueError:
        offset = 0
    result = app.query(lambda db: search.search(
        db, data.get("q", ""), region=data.get("region") or None,
        limit=PAGE_SIZE, offset=offset))
    return {"total": result.total, "games": [_game(row) for row in result.rows]}


def post_download(app: App, data: dict) -> dict:
    ids = [i for i in (data.get("ids") or [])[:500] if isinstance(i, int)]
    rows = app.query(lambda db: [r for r in map(db.get, ids) if r is not None])
    if not rows:
        raise ApiError("Nothing selected")
    urls = [row["download_url"] for row in rows]
    try:
        if data.get("via") == "fdm":
            sent = managers.send_to_fdm(urls)
        else:
            name = rows[0]["title"] if len(rows) == 1 else f"PS4 ({len(rows)} games)"
            sent = managers.send_to_jdownloader(urls, package=name)
    except managers.ManagerError as exc:
        raise ApiError(str(exc), 502) from exc
    return {"sent": sent}


def post_cookies(app: App, data: dict) -> dict:
    """Save a pasted cookie export, then check it against archive.org."""
    try:
        jar = cookies.parse_any(str(data.get("text") or ""))
    except cookies.CookieError as exc:
        raise ApiError("That isn't a cookie export. In Cookie-Editor choose Export → JSON.") from exc
    if not cookies.has_auth(jar):
        # Never replace a working login with cookies that can't download.
        raise ApiError("No archive.org login in that export. Sign in first, then export again.")
    cookies.save_cookies(jar)
    return {"verified": _verify_cookie(app)}


def _verify_cookie(app: App) -> bool:
    """HEAD one real download with the saved cookie. False if there's nothing to test yet."""
    sample = app.query(lambda db: db.conn.execute(
        "SELECT item, filename FROM games ORDER BY RANDOM() LIMIT 1").fetchone())
    if sample is None:
        return False
    status = probe_download(app.config, sample["item"], sample["filename"])
    if status in (401, 403):
        raise ApiError("archive.org rejected the cookie. It has probably expired. "
                       "Sign in again and export a fresh one.")
    if status != 200:
        raise ApiError(f"archive.org answered HTTP {status}. Try again in a minute.", 502)
    return True


def post_cookies_test(app: App, _data) -> dict:
    if not cookies.status()["logged_in"]:
        raise ApiError("No archive.org login saved yet.")
    if not _verify_cookie(app):
        raise ApiError("Build the catalog first.")
    return {}


def post_cookies_clear(_app: App, _data) -> dict:
    cookies.clear()
    return {}


def get_cookie_header(_app: App, _data) -> dict:
    jar = cookies.load_cookies_optional()
    if not jar:
        raise ApiError("No cookie saved yet.", 404)
    return {"header": "; ".join(f"{k}={v}" for k, v in cookies.cookie_dict(jar).items())}


def get_clipboard(_app: App, _data) -> dict:
    text = read_clipboard()
    if text is None:
        raise ApiError("Couldn't read the clipboard. Press Ctrl+V instead.", 501)
    return {"text": text[:200_000]}


def post_open(_app: App, data: dict) -> dict:
    link = str(data.get("link"))
    if link == "data-dir":
        from ..utils import open_path

        open_path(constants.DATA_DIR)
        return {}
    url = LINKS.get(link)
    if not url:
        raise ApiError("Unknown link")
    webbrowser.open(url)
    return {}


def post_build(app: App, data: dict) -> dict:
    """Start updating the catalog (``force`` re-reads every letter)."""
    job = app.build
    if job["running"]:
        return {}
    job.update(running=True, error=None, summary=None, lines=[], stop=False)

    def work() -> None:
        db = Database(app.db_path)
        try:
            client = ArchiveClient(
                user_agent=app.config["user_agent"],
                rate_limit=app.config.rate_limit(),
                max_retries=int(app.config["max_retries"] or 3),
                cookies=cookies.load_cookies_optional(),
                log=job["lines"].append,
            )
            report = build_index(config=app.config, db=db, client=client, force=bool(data.get("force")),
                                 log=job["lines"].append, should_stop=lambda: job["stop"])
            job["summary"] = report.summary()
        except Exception as exc:  # noqa: BLE001 - shown to the user
            job["error"] = str(exc)
        finally:
            db.close()
            job["running"] = False

    threading.Thread(target=work, name="ps4fpkg-build", daemon=True).start()
    return {}


def get_build(app: App, data: dict) -> dict:
    """Build status plus the log lines after ``since``."""
    job = app.build
    try:
        since = max(0, int(data.get("since") or 0))
    except ValueError:
        since = 0
    lines = job["lines"][since:]
    return {"running": job["running"], "error": job["error"], "summary": job["summary"],
            "lines": lines, "next": since + len(lines)}


def post_build_stop(app: App, _data) -> dict:
    app.build["stop"] = True
    return {}


def post_ping(_app: App, _data) -> dict:
    return {}


ROUTES = {
    ("GET", "/api/state"): get_state,
    ("GET", "/api/search"): get_search,
    ("GET", "/api/build"): get_build,
    ("GET", "/api/clipboard"): get_clipboard,
    ("GET", "/api/cookie-header"): get_cookie_header,
    ("POST", "/api/build"): post_build,
    ("POST", "/api/build/stop"): post_build_stop,
    ("POST", "/api/download"): post_download,
    ("POST", "/api/cookies"): post_cookies,
    ("POST", "/api/cookies/test"): post_cookies_test,
    ("POST", "/api/cookies/clear"): post_cookies_clear,
    ("POST", "/api/open"): post_open,
    ("POST", "/api/ping"): post_ping,
}


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = f"ps4fpkg/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, *_args) -> None:
        """Quiet: a packaged app may have no stderr at all."""

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def _dispatch(self, method: str) -> None:
        if self.headers.get("Host", "").lower() not in (
                f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}"):
            return self._send(403, b"forbidden", "text/plain")
        url = urllib.parse.urlsplit(self.path)
        try:
            data = self._read_json() if method == "POST" else {
                k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        except ValueError:
            return self._json({"error": "Bad request"}, 400)

        if url.path == "/api/bye":  # sendBeacon can't send headers: token is in the body
            if secrets.compare_digest(str(data.get("token", "")), self.app.token):
                self.app.bye_at = time.monotonic()
            return self._send(204, b"", "text/plain")
        if url.path.startswith("/api/"):
            handler = ROUTES.get((method, url.path))
            if not secrets.compare_digest(self.headers.get("X-Token", ""), self.app.token):
                return self._json({"error": "Reopen the app"}, 403)
            if handler is None:
                return self._json({"error": "Not found"}, 404)
            self.app.last_seen, self.app.seen, self.app.bye_at = time.monotonic(), True, None
            try:
                return self._json(handler(self.app, data))
            except ApiError as exc:
                return self._json({"error": str(exc)}, exc.status)
            except Exception as exc:  # noqa: BLE001 - never kill the server
                return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
        if method == "GET" and url.path.startswith("/cover/"):
            return self._cover(url.path[len("/cover/"):], full="full" in url.query)
        if method == "GET":
            return self._static(url.path)
        return self._send(405, b"", "text/plain")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            raise ValueError("too large")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("expected an object")
        return data

    def _send(self, status: int, body: bytes, kind: str, headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, status: int = 200) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json",
                   {"Cache-Control": "no-store"})

    def _static(self, path: str) -> None:
        target = (STATIC / (path.lstrip("/") or "index.html")).resolve()
        if STATIC not in target.parents or not target.is_file():
            return self._send(404, b"not found", "text/plain")
        kind = _MIME.get(target.suffix, "application/octet-stream")
        headers = {"Cache-Control": "no-cache"}
        if target.suffix == ".html":
            headers["Content-Security-Policy"] = _CSP
        self._send(200, target.read_bytes(), f"{kind}; charset=utf-8", headers)

    def _cover(self, title_id: str, full: bool) -> None:
        title_id = title_id.upper()
        if not TITLE_ID.match(title_id):
            return self._send(404, b"", "text/plain")
        path = covers.local_path(title_id, thumb=not full)
        if not (path.exists() and path.stat().st_size):
            with self.app.cover_slots:  # at most 6 downloads at once
                thumb = None if full else covers.fetch(title_id, self.app.config, thumb=True)
                path = thumb or covers.fetch(title_id, self.app.config)
        if path is None:
            return self._send(404, b"", "text/plain", {"Cache-Control": "max-age=600"})
        kind = "image/jpeg" if path.suffix == ".jpg" else "image/png"
        self._send(200, path.read_bytes(), kind, {"Cache-Control": "max-age=2592000, immutable"})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app: App, port: int = 0):
        super().__init__(("127.0.0.1", port), Handler)
        self.app = app
        app.port = self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.app.port}/#t={self.app.token}"


# ---------------------------------------------------------------------------
# Window + lifecycle
# ---------------------------------------------------------------------------

def find_app_browser() -> str | None:
    """A Chromium-based browser that can open an app-mode window."""
    if os.name == "nt":
        roots = [os.environ.get(v, "") for v in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData")]
        tails = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                 r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Chromium\Application\chrome.exe"]
        candidates = [str(Path(root) / tail) for tail in tails for root in roots if root]
    elif sys.platform == "darwin":
        names = ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium")
        candidates = [f"{base}/{n}.app/Contents/MacOS/{n}"
                      for n in names for base in ("/Applications", str(Path.home() / "Applications"))]
    else:
        names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "brave-browser")
        candidates = [shutil.which(n) or "" for n in names]
    return next((c for c in candidates if c and Path(c).is_file()), None)


def open_window(url: str) -> None:
    browser = find_app_browser()
    if browser:
        profile = constants.DATA_DIR / "window-profile"
        profile.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(
                [browser, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1280,820",
                 "--no-first-run", "--no-default-browser-check"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    webbrowser.open(url)


def _watchdog(server: Server, startup_grace: float = 90.0) -> None:
    app, started = server.app, time.monotonic()
    while True:
        time.sleep(1.0)
        now = time.monotonic()
        if app.bye_at is not None and now - app.bye_at > BYE_GRACE:
            break
        if app.seen and now - app.last_seen > IDLE_TIMEOUT:
            break
        if not app.seen and now - started > startup_grace:
            break
    server.shutdown()


def run(config: Config | None = None, *, port: int = 0, open_browser: bool = True,
        db_path: Path | None = None, log=print) -> int:
    """Serve the app window until it's closed."""
    app = App(config or Config(), db_path)
    try:
        server = Server(app, port)
    except OSError as exc:
        log(f"could not start: {exc}")
        return 1
    threading.Thread(target=_watchdog, args=(server,), daemon=True).start()
    if open_browser:
        open_window(server.url)
    else:
        log(f"Open {server.url}")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.close()
    return 0
