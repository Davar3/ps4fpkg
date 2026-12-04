"""Small, dependency-free helpers shared by the indexer, CLI and GUI."""

from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

# Characters that act as word separators for normalisation.
_SEP_RE = re.compile(r"[^0-9a-z]+")
_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)

_UNITS = ("B", "KB", "MB", "GB", "TB")


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def format_size(num_bytes) -> str:
    """Render a byte count as a compact human-readable string."""
    if num_bytes is None:
        return "?"
    try:
        value = float(num_bytes)
    except (TypeError, ValueError):
        return "?"
    if value <= 0:
        return "0 B"
    for unit in _UNITS:
        if value < 1024.0 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}" if value < 10 else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} TB"


def format_ts(ts) -> str:
    """Render a unix timestamp *or* ISO-8601 string as a local date/time."""
    if not ts:
        return ""
    if isinstance(ts, str):
        text = ts.strip()
        if not text:
            return ""
        # Already human-readable (contains a space/colon but not a T separator).
        try:
            parsed = _dt.datetime.fromisoformat(text)
            return parsed.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return text[:16]
    try:
        return _dt.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return ""


# ---------------------------------------------------------------------------
# Text normalisation
# ---------------------------------------------------------------------------

def normalise(text: str) -> str:
    """Fold text for search: NFKC, lower-case, punctuation -> single spaces."""
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", str(text)).casefold()
    folded = folded.replace("&", " and ")
    return _SEP_RE.sub(" ", folded).strip()


def sort_key(title: str) -> str:
    """Sort key that ignores a leading definite/indefinite article."""
    key = normalise(title)
    return _LEADING_ARTICLE_RE.sub("", key)


def compact(text: str) -> str:
    """Normalised text with all spaces removed ('L.A. Noire' -> 'lanoire')."""
    return normalise(text).replace(" ", "")


def unique(items):
    """Order-preserving de-duplication."""
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ---------------------------------------------------------------------------
# Filesystem
# ---------------------------------------------------------------------------

def ensure_data_dir(path: Path | None = None) -> Path:
    """Create the data directory (private where the OS supports it)."""
    path = Path(path) if path is not None else _default_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    return path


def _default_data_dir() -> Path:
    from . import constants

    return constants.DATA_DIR


def restrict_permissions(path: Path) -> None:
    """Best-effort chmod 600 on a secrets file (no-op on Windows)."""
    if os.name == "nt":
        return
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def atomic_write(path: Path, text: str, *, private: bool = False) -> None:
    """Write text via a temp file + replace so a crash cannot truncate data."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    if private:
        restrict_permissions(tmp)
    os.replace(tmp, path)
    if private:
        restrict_permissions(path)


# ---------------------------------------------------------------------------
# Clipboard
# ---------------------------------------------------------------------------

def copy_to_clipboard(text: str, *, use_tk: bool = True) -> bool:
    """Put text on the OS clipboard. Returns True when it worked.

    Pass ``use_tk=False`` from background threads: Tk must run on the main
    thread (macOS crashes otherwise), so only the OS tools are used then.
    """
    # 1. tkinter (bundled with CPython on Windows/macOS).
    try:
        if not use_tk:
            raise RuntimeError("tk disabled")
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return True
    except Exception:  # noqa: BLE001 - GUI may be unavailable
        pass

    # 2. OS specific fallbacks.
    try:
        if os.name == "nt":
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Set-Clipboard"],
                input=text,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            return proc.returncode == 0
        if sys.platform == "darwin":
            proc = subprocess.run(
                ["pbcopy"], input=text, text=True, capture_output=True, timeout=10, check=False
            )
            return proc.returncode == 0
        for tool in ("wl-copy", "xclip", "xsel"):
            exe = shutil.which(tool)
            if not exe:
                continue
            args = [exe]
            if tool == "xclip":
                args += ["-selection", "clipboard"]
            elif tool == "xsel":
                args += ["--clipboard", "--input"]
            proc = subprocess.run(
                args, input=text, text=True, capture_output=True, timeout=10, check=False
            )
            if proc.returncode == 0:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def read_clipboard() -> str | None:
    """Text currently on the OS clipboard, or None if it can't be read.

    Uses OS tools only (safe from any thread).
    """
    try:
        if os.name == "nt":
            args = ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"]
        elif sys.platform == "darwin":
            args = ["pbpaste"]
        else:
            args = None
            for tool, extra in (("wl-paste", ["--no-newline"]),
                                ("xclip", ["-selection", "clipboard", "-o"]),
                                ("xsel", ["--clipboard", "--output"])):
                exe = shutil.which(tool)
                if exe:
                    args = [exe, *extra]
                    break
            if args is None:
                return None
        proc = subprocess.run(args, capture_output=True, timeout=10, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0:
            return None
        return proc.stdout.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None


def open_path(path: Path) -> bool:
    """Open a file or folder with the OS default handler."""
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:  # noqa: BLE001
        return False
