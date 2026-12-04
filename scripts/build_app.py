"""Build a standalone app with PyInstaller (no Python needed to run it).

    pip install pyinstaller
    python scripts/build_app.py

Output:
    Windows  dist/ps4fpkg.exe            (single file)
    macOS    dist/FPKG Catalog.app       (zipped by the release workflow)
    Linux    dist/ps4fpkg                (single file)

The GitHub release workflow runs this on each platform when a ``v*`` tag is
pushed and attaches the results to the release.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        import PyInstaller.__main__ as pyinstaller
    except ImportError:
        print("PyInstaller is not installed: pip install pyinstaller", file=sys.stderr)
        return 1

    static = ROOT / "ps4fpkg" / "webui" / "static"
    name = "FPKG Catalog" if sys.platform == "darwin" else "ps4fpkg"
    args = [
        str(ROOT / "ps4fpkg.py"),
        "--name", name,
        "--noconfirm",
        "--clean",
        "--windowed",
        "--add-data", f"{static}{os.pathsep}ps4fpkg/webui/static",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        "--hidden-import", "ps4fpkg.webui.server",
    ]
    if sys.platform == "win32":
        args += ["--icon", str(ROOT / "assets" / "icon.ico")]
    if sys.platform == "darwin":
        args += ["--osx-bundle-identifier", "io.github.ps4fpkg",
                 "--icon", str(ROOT / "assets" / "icon.png")]  # converted with Pillow
    else:
        args.append("--onefile")
    pyinstaller.run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
