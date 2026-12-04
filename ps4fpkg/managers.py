"""Hand links straight to a download manager - no copy/paste.

* **JDownloader 2** - via its built-in *Click'n'Load* listener on
  ``127.0.0.1:9666`` (on by default). Links land in the LinkGrabber as one
  package; JDownloader uses its own archive.org login/cookie to download. The
  first time, JDownloader may ask whether to accept links from this app.
* **Free Download Manager** - by launching ``fdm`` with the URL, which opens
  FDM's "new download" dialog.

Everything here is local: nothing is sent anywhere except the manager running
on this computer.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Iterable

JD_HOST = "127.0.0.1"
JD_PORT = 9666


class ManagerError(Exception):
    pass


# ---------------------------------------------------------------------------
# JDownloader (Click'n'Load)
# ---------------------------------------------------------------------------

def jdownloader_running(port: int = JD_PORT, timeout: float = 0.4) -> bool:
    """True when JDownloader's Click'n'Load listener answers."""
    try:
        with socket.create_connection((JD_HOST, port), timeout=timeout):
            pass
    except OSError:
        return False
    try:
        with urllib.request.urlopen(f"http://{JD_HOST}:{port}/jdcheck.js",
                                    timeout=max(timeout, 1.0)) as response:
            return b"jdownloader=true" in response.read(200)
    except (OSError, urllib.error.URLError):
        return False


def send_to_jdownloader(urls: Iterable[str], *, package: str = "",
                        port: int = JD_PORT, timeout: float = 5.0) -> int:
    """Add *urls* to JDownloader's LinkGrabber. Returns how many were sent."""
    links = [str(url).strip() for url in urls if str(url).strip()]
    if not links:
        raise ManagerError("nothing to send")
    form = {"urls": "\r\n".join(links), "source": "ps4fpkg"}
    if package:
        form["package"] = package
    body = urllib.parse.urlencode(form).encode("utf-8")
    request = urllib.request.Request(
        f"http://{JD_HOST}:{port}/flash/add",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = response.read(200).decode("utf-8", "replace").strip().lower()
    except (OSError, urllib.error.URLError) as exc:
        raise ManagerError(
            "JDownloader isn't answering on port 9666. Start JDownloader 2 "
            "(Click'n'Load is on by default) and try again."
        ) from exc
    if reply and "success" not in reply:
        raise ManagerError(f"JDownloader replied: {reply[:80]}")
    return len(links)


# ---------------------------------------------------------------------------
# Free Download Manager
# ---------------------------------------------------------------------------

_FDM_WINDOWS = (
    r"%ProgramFiles%\Softdeluxe\Free Download Manager\fdm.exe",
    r"%ProgramFiles(x86)%\Softdeluxe\Free Download Manager\fdm.exe",
    r"%LocalAppData%\Programs\Softdeluxe\Free Download Manager\fdm.exe",
)
_FDM_MAC_APP = "/Applications/Free Download Manager.app"


def find_fdm() -> list[str] | None:
    """The command prefix that opens a URL in FDM, or None if not installed."""
    if os.name == "nt":
        for raw in _FDM_WINDOWS:
            path = Path(os.path.expandvars(raw))
            if path.is_file():
                return [str(path)]
        found = shutil.which("fdm")
        return [found] if found else None
    if sys.platform == "darwin":
        if Path(_FDM_MAC_APP).exists():
            return ["open", "-a", "Free Download Manager"]
        return None
    found = shutil.which("fdm")
    return [found] if found else None


def send_to_fdm(urls: Iterable[str]) -> int:
    """Open each URL in Free Download Manager. Returns how many were sent."""
    links = [str(url).strip() for url in urls if str(url).strip()]
    if not links:
        raise ManagerError("nothing to send")
    prefix = find_fdm()
    if not prefix:
        raise ManagerError("Free Download Manager isn't installed (or wasn't found).")
    for url in links:
        try:
            subprocess.Popen([*prefix, url], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise ManagerError(f"could not start Free Download Manager: {exc}") from exc
    return len(links)


def available() -> dict[str, bool]:
    """Which managers can receive links right now."""
    return {"jdownloader": jdownloader_running(), "fdm": find_fdm() is not None}
