"""Output generators: the "Get Link" half of Component C.

Given a catalog row this module produces everything the UI can hand the user:
the raw URL, a ready-to-run ``curl``/``wget``/``aria2c``/PowerShell command with
the cookie jar attached, and a multi-select batch script.
"""

from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path
from typing import Iterable, Mapping

#: Whitespace characters that a cell never tolerates literal. Browsers fold
#: spaces in ``<a href>`` sensibly; terminals need quoting instead.
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


# ---------------------------------------------------------------------------
# Quoting helpers
# ---------------------------------------------------------------------------

def sh_single_quote(value: str) -> str:
    """POSIX single-quote a value (works in bash/zsh/sh)."""
    return "'" + str(value).replace("'", "'\"'\"'") + "'"


def ps_single_quote(value: str) -> str:
    """PowerShell single-quote a value."""
    return "'" + str(value).replace("'", "''") + "'"


def cmd_quote(value: str) -> str:
    """CMD.EXE double-quote a value."""
    return '"' + str(value).replace('"', '""') + '"'


def is_windows() -> bool:
    import os

    return os.name == "nt"


# ---------------------------------------------------------------------------
# Per-format command builders
# ---------------------------------------------------------------------------

def make_curl(url: str, *, out: str | None = None, jar: str | None = None,
              resume: bool = False) -> str:
    parts = ["curl", "-L", "--fail", "--retry", "3", "--progress-bar"]
    if resume:
        parts.append("-C -")
    if jar:
        parts += ["-b", sh_single_quote(jar)]
    if out:
        parts += ["-o", sh_single_quote(out)]
    parts.append(sh_single_quote(url))
    return " ".join(parts)


def make_wget(url: str, *, out: str | None = None, jar: str | None = None) -> str:
    parts = ["wget", "--content-disposition", "--tries=3", "--show-progress"]
    if jar:
        parts += ["--load-cookies", sh_single_quote(jar)]
    if out:
        parts += ["-O", sh_single_quote(out)]
    parts.append(sh_single_quote(url))
    return " ".join(parts)


def make_aria2c(url: str, *, out: str | None = None, jar: str | None = None) -> str:
    parts = ["aria2c", "-c", "-x", "8", "-s", "8", "--file-allocation=none"]
    if jar:
        parts += ["--load-cookies", sh_single_quote(jar)]
    if out:
        parts += ["-o", sh_single_quote(Path(out).name)]
    parts.append(sh_single_quote(url))
    return " ".join(parts)


def make_powershell(url: str, *, out: str | None = None, jar: str | None = None) -> str:
    parts = ["curl.exe", "-L", "--fail", "--retry", "3"]
    if jar:
        parts += ["-b", ps_single_quote(jar)]
    if out:
        parts += ["-o", ps_single_quote(out)]
    parts.append(ps_single_quote(url))
    return " ".join(parts)


BUILDERS = {
    "url": lambda url, out=None, jar=None: url,
    "curl": make_curl,
    "wget": make_wget,
    "aria2c": make_aria2c,
    "powershell": make_powershell,
}

FORMATS = tuple(BUILDERS)


# ---------------------------------------------------------------------------
# Row-level helpers
# ---------------------------------------------------------------------------

def _field(row: Mapping, key: str, default=None):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


def download_filename(row: Mapping) -> str:
    """A safe local filename for saving the pkg."""
    name = _field(row, "filename") or "game.pkg"
    name = str(name).strip().replace("/", "_").replace("\\", "_")
    if not name.lower().endswith(".pkg"):
        name += ".pkg"
    return name


def download_url(row: Mapping) -> str:
    url = _field(row, "download_url")
    if url:
        return str(url)
    raise ValueError("row has no download_url")


def command_for(
    row: Mapping,
    *,
    fmt: str = "curl",
    jar: str | Path | None = None,
    out: bool = True,
) -> str:
    """Build a single command (or bare URL) for *row*."""
    fmt = (fmt or "curl").lower()
    if fmt not in BUILDERS:
        raise ValueError(f"unknown link format {fmt!r}; choose from {', '.join(FORMATS)}")
    builder = BUILDERS[fmt]
    url = download_url(row)
    out_name = download_filename(row) if out else None
    if fmt == "url":
        return url
    if fmt == "powershell":
        return make_powershell(url, out=out_name, jar=None if jar is None else str(jar))
    return builder(url, out=out_name, jar=None if jar is None else str(jar))


def curl_for(row: Mapping, jar: str | Path | None = None) -> str:
    return make_curl(download_url(row), out=download_filename(row),
                     jar=None if jar is None else str(jar))


def all_formats(row: Mapping, jar: str | Path | None = None) -> dict[str, str]:
    """Every representation of the link for one row (used by the details pane)."""
    return {
        "url": download_url(row),
        "curl": curl_for(row, jar),
        "wget": make_wget(download_url(row), out=download_filename(row),
                          jar=None if jar is None else str(jar)),
        "aria2c": make_aria2c(download_url(row), out=download_filename(row),
                              jar=None if jar is None else str(jar)),
        "powershell": make_powershell(download_url(row), out=download_filename(row),
                                      jar=None if jar is None else str(jar)),
    }


# ---------------------------------------------------------------------------
# Batch export
# ---------------------------------------------------------------------------

BATCH_HEADER = """\
# ps4fpkg batch download - generated {when}
# Cookie jar: {jar}
# Each line is a ready-to-run command. Run this file with:
#     bash {script}
# (On Windows use the .ps1 export instead.)
"""


def batch_curl(
    rows: Iterable[Mapping],
    *,
    jar: str | Path | None = None,
    script_name: str = "download.sh",
    when: str | None = None,
) -> str:
    """A bash script of curl commands, one per row."""
    when = when or _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [BATCH_HEADER.format(when=when, jar=jar or "(no cookie)", script=script_name), "set -e"]
    for row in rows:
        url = download_url(row)
        lines.append("")
        lines.append(f"# {_field(row, 'title') or _field(row, 'filename')}")
        lines.append(make_curl(url, out=download_filename(row),
                               jar=None if jar is None else str(jar)))
    lines.append("")
    return "\n".join(lines)


def batch_ps1(
    rows: Iterable[Mapping],
    *,
    jar: str | Path | None = None,
    script_name: str = "download.ps1",
    when: str | None = None,
) -> str:
    """A PowerShell script of curl.exe commands, one per row."""
    when = when or _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# ps4fpkg batch download - generated {when}",
        f"# Cookie jar: {jar or '(no cookie)'}",
        f"# Run: powershell -ExecutionPolicy Bypass -File .\\{script_name}",
        "",
    ]
    for row in rows:
        lines.append(f"# {_field(row, 'title') or _field(row, 'filename')}")
        lines.append(
            make_powershell(download_url(row), out=download_filename(row),
                            jar=None if jar is None else str(jar))
        )
        lines.append("")
    return "\n".join(lines)


def batch_urls(rows: Iterable[Mapping]) -> str:
    """Just the URLs, one per line (for download managers that read URL lists)."""
    return "\n".join(download_url(row) for row in rows) + "\n"


def batch_commands(rows: Iterable[Mapping], *, fmt: str = "curl",
                   jar: str | Path | None = None) -> str:
    """One command per line, plain (no comments) - handy for pasting."""
    return "\n".join(command_for(row, fmt=fmt, jar=jar) for row in rows) + "\n"
