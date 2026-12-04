# AGENTS.md

One purpose: find a game in the archive.org PS4 FPKG collection and hand its
download link to a download manager.

## Rules

- **Standard library only.** No runtime dependencies, no frontend build step.
- **Nothing breaks silently.** Run the tests before and after a change.
- **Main screen stays minimal**: search, region filter, grid, detail panel. No
  taglines or helper text there.
- **Setup guide and Settings explain in plain words.** People found the
  step-by-step guide and the tabbed Settings clearer than a terse version, so
  keep their explanations.
- Never commit `cookies.txt`, `games.db` or anything under the user data folder.

## Layout

| Path | What it does |
| --- | --- |
| `ps4fpkg/cli.py` | command line; `gui` starts the app window |
| `ps4fpkg/indexer.py` | builds the catalog from archive.org metadata |
| `ps4fpkg/database.py` | SQLite + FTS5 catalog (`games.db`) |
| `ps4fpkg/search.py` | ranking and filters |
| `ps4fpkg/cookies.py` | parses and stores the archive.org login cookie |
| `ps4fpkg/covers.py` | cover / thumbnail cache |
| `ps4fpkg/managers.py` | send links to JDownloader (Click'n'Load) or FDM |
| `ps4fpkg/webui/server.py` | local HTTP server; the whole API is the `ROUTES` table |
| `ps4fpkg/webui/static/` | the UI: `index.html`, `app.css`, `app.js` (plain, no build) |
| `tests/test_ps4fpkg.py` | all tests; no network |
| `FPKG Catalog.bat` / `.command`, `ps4fpkg.sh` | double-click launchers (Windows / macOS / Linux) |
| `assets/` | app icon, drawn by `scripts/make_icon.py` |

## Commands

```powershell
python -m unittest discover -s tests -v       # tests
python ps4fpkg.py gui --no-browser --port 8765  # run the UI, open the printed URL
python ps4fpkg.py search lego --json          # machine-readable search
python scripts/build_app.py                   # standalone app (pip install pyinstaller)
python ps4fpkg.py shortcut                    # Desktop + Start menu shortcut (Windows)
```

## Adding an API endpoint

1. Write `def get_x(app, data) -> dict` or `post_x` in `webui/server.py`.
   Raise `ApiError("message for the user")` for expected failures.
2. Add it to `ROUTES`.
3. Call it from `app.js` with `api('/api/x')` (GET) or `api('/api/x', body)` (POST).
4. Add a case to `web_ui_server_api_and_security` in the tests.

The server binds 127.0.0.1 only and every `/api` call must carry the per-launch
token. Keep it that way.
