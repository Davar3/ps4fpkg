# Changelog

## 1.3.0

- **The 1.1.0 setup guide and Settings are back.** People found them clearer.
  The guide has four steps (Welcome, Catalog, archive.org login, Download
  manager) with explanations, links, a paste box and a live check. Settings has
  four tabs: cookie, catalog, download managers, shortcuts. The main screen
  stays minimal.
- Settings can again test the cookie, copy it for JDownloader/FDM, remove it,
  do a full rebuild with a live log, stop a build and open the data folder.
- **Clearer launchers:** `FPKG Catalog.bat` (Windows) and `FPKG Catalog.command`
  (macOS) replace `ps4fpkg.bat` / `ps4fpkg.command`. Missing Python now shows a
  message instead of nothing.
- **New `ps4fpkg shortcut`:** adds an FPKG Catalog icon to the Windows Desktop
  and Start menu.
- **App icon:** `assets/icon.ico` / `icon.png`, also used by the downloadable apps.
- Dialogs no longer animate in (animations stalled in background windows).

## 1.2.0

Simplified everything.

- **One screen:** search bar, region filter, cover grid, and a detail panel with
  **Download** and **Copy link**. Selecting several games turns the panel into
  a batch panel.
- **Settings is three rows:** archive.org connection, where downloads go,
  catalog update.
- **Setup is one sheet:** four numbered steps and a Paste button. The catalog
  builds by itself on first launch. Cookies are checked with archive.org as soon
  as they're pasted.
- Removed: letter strip, sort menu, list view, status chips, banner, hover
  buttons, download-command panel, multi-step onboarding, the shortcuts page and
  all helper text.
- Removed the classic Tk window (`gui --classic`). The app window replaces it.
- Server: 9 endpoints in one `ROUTES` table, down from 17. UI code is about
  half its former size.
- Added `AGENTS.md`. Shorter README.
- CI: bash on every OS. Python 3.9 is skipped on Apple-silicon macOS, which
  GitHub doesn't provide.

## 1.1.0

### New app window
- A modern interface replaces the old window: a cover grid (or compact list),
  search as you type, region/letter filters, sorting, and a details panel with
  the big cover, size, version, title ID and ready-made download commands.
- Opens as its own app-style window using your installed Chrome/Edge/Brave/
  Chromium, or as a browser tab if none is installed. Follows your system's
  light/dark theme. Closing the window quits the app.
- Select several games (checkboxes, Space, Ctrl/Shift+click) and send or copy
  them all at once.
- Full keyboard control: `/` search, arrow keys, Enter, Shift+Enter, Space, Esc.
- The original Tk window is still available with `gui --classic`.

### Easier setup
- A first-run guide builds the catalog, explains the archive.org cookie, opens
  the archive.org sign-in page and the Cookie-Editor extension for your browser,
  reads the exported cookie from the clipboard and checks it with archive.org.
- The app asks for the cookie the first time you try to download without one.
- Pasted cookies without the archive.org login are refused instead of replacing
  a working cookie.

### Download managers
- **Send to JDownloader** adds links straight to JDownloader's LinkGrabber
  (via Click'n'Load). No copy/paste.
- **Send to Free Download Manager** opens links in FDM.
- Choose what Enter does: copy the link, send to JDownloader, or send to FDM.

### Covers and metadata
- Official game titles, CUSA title IDs and cover art (`ps4fpkg enrich`).
- Covers download lazily as small thumbnails and are cached on disk.

### Platforms and packaging
- macOS and Linux launchers: `ps4fpkg.command` (double-click on macOS) and
  `ps4fpkg.sh`.
- Downloadable apps: a Windows `.exe` and a macOS `.app` are built
  automatically for each tagged release. No Python needed.
- Tests run automatically on Windows, macOS and Linux (Python 3.9 and 3.13).
- `doctor` also reports the app-window browser and the download managers.

### Fixes
- Tests now run under `python -m unittest` (previously none were found).
- `.gitattributes` keeps line endings consistent (no more LF/CRLF warnings).

## 1.0.0

- Initial release: offline catalog of the archive.org PS4 FPKG collection,
  fuzzy search, cookie-authenticated download links, clipboard copy, Tk window
  and CLI.
