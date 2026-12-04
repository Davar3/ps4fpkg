#!/usr/bin/env python3
"""Launcher: ``python ps4fpkg.py [command]`` works from anywhere."""

import sys
from pathlib import Path

# Make ``python ps4fpkg.py`` work even when the CWD is elsewhere.
sys.path.insert(0, str(Path(__file__).resolve().parent))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

from ps4fpkg.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
