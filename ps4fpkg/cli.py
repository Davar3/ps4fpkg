"""Command line interface.

Fastest path to the clipboard::

    ps4fpkg limbo --copy            # search, copy the top hit's link
    ps4fpkg search limbo            # list matches
    ps4fpkg search limbo --copy --pick 2
    ps4fpkg link limbo              # alias of the first form
    ps4fpkg gui                     # desktop window

Running ``ps4fpkg <words>`` with no subcommand is shorthand for
``ps4fpkg search <words>`` so the laziest possible invocation works.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from . import __version__, commands, cookies, search
from . import constants
from .archive_client import ArchiveClient, ArchiveError
from .config import Config
from .database import Database
from .indexer import build_index, probe_download
from .utils import copy_to_clipboard, format_size, format_ts

KNOWN_COMMANDS = ("build-index", "search", "link", "cookies", "gui", "config", "shortcut",
                  "doctor", "enrich", "covers")


# ---------------------------------------------------------------------------
# Small printing helpers
# ---------------------------------------------------------------------------

def _out(text: str = "") -> None:
    print(text, flush=True)


def _err(text: str) -> None:
    print(text, file=sys.stderr)


def _row_to_dict(row) -> dict:
    return {key: row[key] for key in row.keys()}


def _print_results(rows, *, limit: int = 25) -> None:
    if not rows:
        _err("no matches")
        return
    _out(f"{'#':>3}  {'SIZE':>9}  {'FOLDER':<6}  TITLE")
    _out("-" * 100)
    for index, row in enumerate(rows[:limit], start=1):
        size = format_size(row["size"]) if row["size"] else "?"
        title = row["title"][:72]
        _out(f"{index:>3}  {size:>9}  {row['letter'].upper():<6}  {title}")
    if len(rows) > limit:
        _out(f"    ... and {len(rows) - limit} more (use --limit)")


def _choose(rows, pick: int | None):
    if not rows:
        return None
    if pick is not None:
        if 1 <= pick <= len(rows):
            return rows[pick - 1]
        _err(f"--pick {pick} is out of range (1..{len(rows)})")
        return None
    return rows[0]


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_build(args, config: Config) -> int:
    db = Database(Path(args.db) if args.db else None)
    letters = args.letters
    if not args.force and args.letters:
        pending = db.pending_letters("".join(ch for ch in letters.lower() if ch.isalpha()))
        if pending:
            letters = "".join(pending)
    started = time.time()
    report = build_index(
        config=config,
        db=db,
        letters=letters,
        force=args.force,
        prune=args.prune,
        log=lambda message: _out(message) if not args.quiet else None,
    )
    elapsed = time.time() - started
    _out("")
    _out(f"{report.summary()} in {elapsed:.0f}s")
    if report.auth_required:
        _err(
            "some letters require a login; import a cookie with:\n"
            "    ps4fpkg cookies paste     (then paste the Cookie header / cookies.txt)"
        )
    if report.errors:
        for line in report.errors[:10]:
            _err(f"  ! {line}")
    return 0 if report.errors == [] or report.letters_ok else 1


def cmd_search(args, config: Config) -> int:
    db = Database(Path(args.db) if args.db else None)
    query = " ".join(args.query).strip()
    result = search.search(
        db,
        query,
        limit=args.limit,
        letter=args.letter,
        sort=args.sort,
        region=args.region,
    )
    rows = result.rows
    if not rows:
        _err(f"no games matching {query!r}")
        return 1

    if args.copy:
        row = _choose(rows, args.pick)
        if row is None:
            return 1
        if not _copy_link(row, config, quiet=args.quiet):
            return 1
        return 0

    if args.json:
        _out(json.dumps([_row_to_dict(row) for row in rows], indent=2))
        return 0

    if args.urls:
        _out(commands.batch_urls(rows))
        return 0

    _print_results(rows, limit=args.limit)
    _out("")
    if args.show:
        row = _choose(rows, args.pick)
        if row is not None:
            _print_details(row, config)
    else:
        _out("Copy the top link:        ps4fpkg search %s --copy" % (query or "…"))
        _out("Copy a specific result:   ps4fpkg search %s --copy --pick 2" % (query or "…"))
    return 0


def cmd_link(args, config: Config) -> int:
    """``link <words>`` = search + copy top hit (what most people want)."""
    db = Database(Path(args.db) if args.db else None)
    query = " ".join(args.query).strip()
    result = search.search(db, query, limit=max(args.limit, args.pick or 1),
                           letter=args.letter)
    rows = result.rows
    if not rows:
        _err(f"no games matching {query!r}")
        return 1
    row = _choose(rows, args.pick)
    if row is None:
        return 1
    if args.print_only:
        _print_details(row, config)
        return 0
    return 0 if _copy_link(row, config, quiet=args.quiet) else 1


def _print_details(row, config: Config) -> None:
    jar = constants.COOKIE_PATH if constants.COOKIE_PATH.exists() else None
    _out("")
    _out(f"{row['title']}  ({format_size(row['size'])})")
    _out(f"  file    {row['filename']}")
    _out(f"  folder  {row['letter'].upper()}  |  region {row['region'] or '-'}"
         f"  |  lang {row['language'] or '-'}  |  version {row['version'] or '-'}")
    _out(f"  link    {row['download_url']}")
    _out("")
    for fmt in ("curl", "aria2c", "powershell"):
        _out(f"  {fmt:<10} {commands.command_for(_row_to_dict(row), fmt=fmt, jar=jar)}")
        _out("")


def _copy_link(row, config: Config, *, quiet: bool = False) -> bool:
    url = row["download_url"]
    if copy_to_clipboard(url):
        if not quiet:
            _out(f"copied: {row['title']}")
            _out(f"        {url}")
        return True
    if not quiet:
        _err("could not access the clipboard; here is the link instead:")
        _out(url)
    return False


def cmd_cookies(args, config: Config) -> int:
    action = args.action
    if action in ("status", None):
        info = cookies.status()
        _out(f"file      {info['path']}")
        _out(f"exists    {info['exists']}")
        _out(f"cookies   {info['count']}")
        _out(f"logged in {'yes' if info['logged_in'] else 'no'}")
        if info["missing"]:
            _out(f"missing   {', '.join(info['missing'])}")
        if info["error"]:
            _out(f"error     {info['error']}")
        return 0 if info["logged_in"] else 1

    if action == "paste":
        _out("Paste your archive.org cookies, then press Ctrl+Z and Enter (Windows) "
             "or Ctrl+D (macOS/Linux):")
        _out("Accepted: a 'Cookie: name=value; ...' header, a Netscape cookies.txt, "
             "or a JSON export.")
        data = sys.stdin.read()
        if not data.strip():
            _err("nothing pasted")
            return 1
        try:
            path = cookies.save_raw(data)
        except cookies.CookieError as exc:
            _err(f"could not parse cookies: {exc}")
            return 1
        info = cookies.status(path)
        _out(f"saved {info['count']} cookies to {path}")
        _out("logged in: yes" if info["logged_in"] else
             "warning: archive.org login cookies not found in that input")
        return 0

    if action == "import":
        if not args.path:
            _err("usage: ps4fpkg cookies import PATH")
            return 1
        source = Path(args.path).expanduser()
        if not source.exists():
            _err(f"no such file: {source}")
            return 1
        try:
            path = cookies.save_raw(source.read_text(encoding="utf-8", errors="replace"))
        except cookies.CookieError as exc:
            _err(f"could not parse {source}: {exc}")
            return 1
        info = cookies.status(path)
        _out(f"saved {info['count']} cookies to {path} (logged in: "
             f"{'yes' if info['logged_in'] else 'no'})")
        return 0

    if action == "header":
        jar = cookies.load_cookies_optional()
        if not jar:
            _err("no cookies saved")
            return 1
        _out("; ".join(f"{name}={value}" for name, value in cookies.cookie_dict(jar).items()))
        return 0

    if action == "test":
        jar = cookies.load_cookies_optional()
        info = cookies.status()
        if not info["logged_in"]:
            _err("no logged-in cookie saved; run: ps4fpkg cookies paste")
            return 1
        db = Database(Path(args.db) if args.db else None)
        sample = db.conn.execute("SELECT * FROM games ORDER BY RANDOM() LIMIT 1").fetchone()
        if sample is None:
            _err("index is empty; run: ps4fpkg build-index")
            return 1
        status = probe_download(config, sample["item"], sample["filename"])
        _out(f"HEAD {sample['filename'][:60]} -> HTTP {status}")
        if status == 200:
            _out("cookie works: the generated links download for you")
            return 0
        if status in (401, 403):
            _err("cookie rejected for this file (401/403) - the session may have expired; "
                 "re-import fresh cookies")
            return 1
        _err(f"unexpected status {status}")
        return 1

    if action == "clear":
        removed = cookies.clear()
        _out("cookie file deleted" if removed else "no cookie file to delete")
        return 0

    _err(f"unknown cookies action {action!r}")
    return 1


def cmd_enrich(args, config: Config) -> int:
    """Attach official titles, CUSA ids and cover URLs without re-scraping."""
    from . import cookies as cookie_store
    from .indexer import enrich_catalog

    db = Database(Path(args.db) if args.db else None)
    client = ArchiveClient(
        user_agent=config["user_agent"],
        rate_limit=config.rate_limit(),
        max_retries=int(config["max_retries"] or 3),
        cookies=cookie_store.load_cookies_optional(),
        log=lambda message: _out(message) if not args.quiet else None,
    )
    matched = enrich_catalog(config, db, client,
                             log=lambda message: _out(message) if not args.quiet else None)
    _out(f"{matched} of {db.count()} games now have covers and official titles")
    return 0 if matched else 1


def cmd_covers(args, config: Config) -> int:
    """Inspect or clear the local cover cache."""
    from . import covers

    if args.clear:
        _out(f"removed {covers.clear_cache()} cached covers from {covers.cache_dir()}")
        return 0
    db = Database(Path(args.db) if args.db else None)
    missing = db.rows_without_covers()
    _out(f"cover cache: {covers.cache_dir()}")
    _out(f"games without a cover link: {len(missing)}")
    if missing:
        _err("run `ps4fpkg enrich` to link covers for these")
        return 1
    _out("every game has a cover link; images download on first view")
    return 0


def cmd_config(args, config: Config) -> int:
    if args.reset:
        config.reset()
        _out(f"reset {config.path}")
        return 0
    if args.set:
        if "=" not in args.set:
            _err("use --set key=value")
            return 1
        key, _, value = args.set.partition("=")
        key = key.strip()
        if key not in config.as_dict():
            _err(f"unknown key {key!r}; valid keys: {', '.join(sorted(config.as_dict()))}")
            return 1
        try:
            if isinstance(config[key], bool):
                parsed = value.strip().lower() in ("1", "true", "yes", "on")
            elif isinstance(config[key], float):
                parsed = float(value)
            elif isinstance(config[key], int):
                parsed = int(value)
            else:
                parsed = value
        except ValueError as exc:
            _err(f"bad value for {key}: {exc}")
            return 1
        config[key] = parsed
        config.save()
        _out(f"{key} = {parsed!r}")
        return 0
    _out(json.dumps(config.as_dict(), indent=2))
    _out(f"\nconfig file: {config.path}")
    return 0


_SHORTCUT_PS = r"""
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  $link = $shell.CreateShortcut((Join-Path $dir 'FPKG Catalog.lnk'))
  $link.TargetPath = $env:FPKG_TARGET
  $link.Arguments = $env:FPKG_ARGS
  $link.WorkingDirectory = $env:FPKG_DIR
  $link.IconLocation = $env:FPKG_ICON
  $link.Description = 'FPKG Catalog'
  $link.Save()
  Join-Path $dir 'FPKG Catalog.lnk'
}
"""


def cmd_shortcut(args, config: Config) -> int:
    """Add "FPKG Catalog" to the Windows Desktop and Start menu."""
    import os
    import subprocess

    if os.name != "nt":
        _err("shortcuts are made on Windows only. On macOS double-click 'FPKG Catalog.command'.")
        return 1
    if getattr(sys, "frozen", False):  # the packaged .exe
        target, arguments, folder = Path(sys.executable), "", Path(sys.executable).parent
        icon = f"{sys.executable},0"
    else:
        folder = Path(__file__).resolve().parents[1]
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        target = pythonw if pythonw.exists() else Path(sys.executable)
        arguments = f'"{folder / "ps4fpkg.py"}" gui'
        icon = str(folder / "assets" / "icon.ico")
    env = {**os.environ, "FPKG_TARGET": str(target), "FPKG_ARGS": arguments,
           "FPKG_DIR": str(folder), "FPKG_ICON": icon}
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SHORTCUT_PS],
                            env=env, capture_output=True, text=True, timeout=60, check=False)
    if result.returncode != 0:
        _err(f"could not create the shortcuts: {result.stderr.strip()}")
        return 1
    _out("Added FPKG Catalog to your Desktop and Start menu.")
    return 0


def cmd_doctor(args, config: Config) -> int:
    problems = 0

    def check(label: str, ok: bool, detail: str = "") -> None:
        nonlocal problems
        mark = "ok  " if ok else "FAIL"
        _out(f"  [{mark}] {label}" + (f" - {detail}" if detail else ""))
        if not ok:
            problems += 1

    _out(f"ps4fpkg {__version__}  (python {sys.version.split()[0]})")
    _out(f"data dir   {constants.DATA_DIR}")
    _out(f"database   {constants.DB_PATH}")
    _out(f"cookies    {constants.COOKIE_PATH}")
    _out(f"config     {constants.CONFIG_PATH}")
    _out("")
    try:
        db = Database(Path(args.db) if args.db else None)
        count = db.count()
        check("index exists", count > 0, f"{count} games, built {format_ts(db.last_built()) or 'never'}")
        _out(f"  [info] FTS5 search: {'enabled' if db.fts_enabled else 'unavailable (LIKE fallback)'}")
        _out(f"  [info] letters indexed: {''.join(db.letters()) or '-'}")
    except Exception as exc:  # noqa: BLE001
        check("index readable", False, str(exc))

    info = cookies.status()
    check("cookie file present", info["exists"], info["path"])
    check("logged-in cookies found", info["logged_in"],
          "" if info["logged_in"] else f"missing {', '.join(info['missing'])}")

    from . import managers
    from .webui import server as web

    browser = web.find_app_browser()
    _out(f"  [info] app window: {browser or 'no Chrome/Edge/Brave found - opens in your default browser'}")
    _out(f"  [info] JDownloader: {'running' if managers.jdownloader_running() else 'not running'}"
         f"  |  Free Download Manager: {'found' if managers.find_fdm() else 'not found'}")

    # Connectivity: retry a couple of times, DNS blips are common.
    reachable = False
    detail = ""
    for attempt in range(3):
        try:
            url = f"{constants.ARCHIVE_BASE}/metadata/{config.identifier_for('a')}"
            request = urllib.request.Request(url, headers={"User-Agent": config["user_agent"]})
            with urllib.request.urlopen(request, timeout=20) as response:
                reachable = response.status == 200
                detail = f"HTTP {response.status}"
            if reachable:
                break
        except Exception as exc:  # noqa: BLE001
            detail = str(exc)
            if attempt < 2:
                time.sleep(2)
    check("archive.org reachable", reachable, detail)

    _out("")
    if problems == 0:
        _out("all good. try:  ps4fpkg search limbo --copy")
    else:
        _out(f"{problems} problem(s). Suggested fixes:")
        _out("  no index    -> ps4fpkg build-index")
        _out("  no cookie   -> ps4fpkg cookies paste")
    return 0 if problems == 0 else 1


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ps4fpkg",
        description="Offline-searchable PS4 FPKG catalog with clipboard links.",
        epilog="Shortcut: 'ps4fpkg limbo' searches, 'ps4fpkg limbo --copy' copies the link.",
    )
    parser.add_argument("--version", action="version", version=f"ps4fpkg {__version__}")
    parser.add_argument("--db", help="use an alternate index file", default=None)
    parser.add_argument("--config", help="use an alternate config file", default=None)
    sub = parser.add_subparsers(dest="command")

    p_build = sub.add_parser("build-index", help="scrape archive.org into the local index")
    p_build.add_argument("--force", action="store_true", help="re-scrape letters already indexed")
    p_build.add_argument("--letters", default=None, help="only these letters, e.g. lmno")
    p_build.add_argument("--prune", action="store_true", help="drop rows no longer in the collection")
    p_build.add_argument("--quiet", action="store_true")
    p_build.set_defaults(func=cmd_build)

    p_search = sub.add_parser("search", help="search the local index")
    p_search.add_argument("query", nargs="*", help="game name (empty lists everything)")
    p_search.add_argument("--copy", action="store_true", help="copy the link instead of listing")
    p_search.add_argument("--pick", type=int, default=None, help="result number to use (1-based)")
    p_search.add_argument("--limit", type=int, default=25)
    p_search.add_argument("--letter", default=None, help="restrict to one letter folder")
    p_search.add_argument("--region", default=None, help="restrict to a region, e.g. US")
    p_search.add_argument("--sort", default="relevance",
                          choices=("relevance", "title", "size", "date", "letter"))
    p_search.add_argument("--show", action="store_true", help="print details for the top hit")
    p_search.add_argument("--urls", action="store_true", help="print only the URLs")
    p_search.add_argument("--json", action="store_true", help="machine-readable output")
    p_search.add_argument("--quiet", action="store_true")
    p_search.set_defaults(func=cmd_search)

    p_link = sub.add_parser("link", help="search and copy the best match's link")
    p_link.add_argument("query", nargs="*")
    p_link.add_argument("--pick", type=int, default=None)
    p_link.add_argument("--limit", type=int, default=10)
    p_link.add_argument("--letter", default=None)
    p_link.add_argument("--print-only", action="store_true", help="show instead of copying")
    p_link.add_argument("--quiet", action="store_true")
    p_link.set_defaults(func=cmd_link)

    p_cookies = sub.add_parser("cookies", help="manage the archive.org session cookie")
    p_cookies.add_argument("action", nargs="?", default="status",
                           choices=("status", "paste", "import", "clear", "test", "header"))
    p_cookies.add_argument("path", nargs="?", default=None, help="file to import")
    p_cookies.set_defaults(func=cmd_cookies)

    p_config = sub.add_parser("config", help="show or edit settings")
    p_config.add_argument("--set", default=None, help="key=value")
    p_config.add_argument("--reset", action="store_true")
    p_config.set_defaults(func=cmd_config)

    p_gui = sub.add_parser("gui", help="open the app window")
    p_gui.add_argument("--no-browser", action="store_true",
                       help="don't open a window; print the address instead")
    p_gui.add_argument("--port", type=int, default=0,
                       help="fixed port for the local UI server (default: random)")
    p_gui.set_defaults(func=lambda args, config: _run_gui(config, args))

    p_shortcut = sub.add_parser("shortcut", help="add FPKG Catalog to the Desktop and Start menu (Windows)")
    p_shortcut.set_defaults(func=cmd_shortcut)

    p_doctor = sub.add_parser("doctor", help="check the installation")
    p_doctor.set_defaults(func=cmd_doctor)

    p_enrich = sub.add_parser("enrich", help="add official titles + cover links")
    p_enrich.add_argument("--quiet", action="store_true")
    p_enrich.set_defaults(func=cmd_enrich)

    p_covers = sub.add_parser("covers", help="cover cache info")
    p_covers.add_argument("--clear", action="store_true", help="delete cached images")
    p_covers.set_defaults(func=cmd_covers)

    return parser


def _run_gui(config: Config, args=None) -> int:
    from .webui import server

    return server.run(
        config,
        port=getattr(args, "port", 0) or 0,
        open_browser=not getattr(args, "no_browser", False),
        db_path=Path(args.db) if args is not None and getattr(args, "db", None) else None,
        log=_out,
    )


def _normalise_argv(argv: list[str]) -> list[str]:
    """Treat ``ps4fpkg limbo --copy`` as ``ps4fpkg search limbo --copy``."""
    # macOS used to pass a "-psn_..." process id when an app is opened from Finder.
    argv = [arg for arg in argv if not arg.startswith("-psn_")]
    if not argv:
        return ["gui"]
    if argv[0] in KNOWN_COMMANDS or argv[0].startswith("-"):
        return argv
    return ["search", *argv]


def _maybe_ask_for_cookie(args) -> None:
    """On interactive first use, offer to import the cookie instead of failing later.

    Only runs for commands that produce links, only on a TTY, and only once.
    """
    if getattr(args, "_asked_cookie", False):
        return
    command = getattr(args, "command", None)
    if command not in ("search", "link"):
        return
    wants_link = bool(getattr(args, "copy", False) or command == "link")
    if not wants_link:
        return
    if not sys.stdin.isatty():
        return
    info = cookies.status()
    if info["logged_in"]:
        return
    args._asked_cookie = True
    _err("\nNo working archive.org cookie saved yet.")
    _err("Downloads return HTTP 401 without one (the file list itself is public).")
    _err("Get your cookies: browser extension 'Cookie-Editor' -> Export -> JSON,")
    _err("or copy a 'Cookie:' header from DevTools. Then run:")
    _err("    ps4fpkg cookies import PATH_TO_FILE\n")
    try:
        answer = input("Import the cookie now? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return
    if answer not in ("y", "yes"):
        _err("skipping - the link will copy but downloads may 401 until a cookie is added.")
        return
    try:
        path_text = input("Path to the cookie file (leave blank to paste): ").strip().strip('"')
    except (EOFError, KeyboardInterrupt):
        return
    try:
        if path_text:
            source = Path(path_text).expanduser()
            saved = cookies.save_raw(source.read_text(encoding="utf-8", errors="replace"))
        else:
            _err("Paste the cookie (Ctrl+Z then Enter on Windows, Ctrl+D elsewhere):")
            saved = cookies.save_raw(sys.stdin.read())
    except (OSError, cookies.CookieError) as exc:
        _err(f"could not import: {exc}")
        return
    info = cookies.status(saved)
    if info["logged_in"]:
        _err("cookie saved and looks valid.\n")
    else:
        _err("cookie saved, but the archive.org login markers were not found in it.\n")


def _ensure_streams() -> None:
    """A windowed (no console) build has no stdout/stderr; give it a sink."""
    import os

    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    _ensure_streams()
    argv = _normalise_argv(list(sys.argv[1:] if argv is None else argv))
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2

    config = Config(Path(args.config) if getattr(args, "config", None) else None)
    try:
        _maybe_ask_for_cookie(args)
        return int(args.func(args, config) or 0)
    except KeyboardInterrupt:
        _err("\ninterrupted")
        return 130
    except ArchiveError as exc:
        _err(f"archive.org error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
