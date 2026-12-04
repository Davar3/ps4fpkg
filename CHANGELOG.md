# Changelog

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
