# PS4 FPKG Catalog

[![tests](https://github.com/Davar3/ps4fpkg/actions/workflows/ci.yml/badge.svg)](https://github.com/Davar3/ps4fpkg/actions/workflows/ci.yml)

Search the archive.org PS4 FPKG collection and send games to JDownloader or
Free Download Manager. Windows, macOS and Linux.

![The app window](docs/app-window.jpg)

> This tool indexes archive.org's file lists and builds links to files hosted
> there. It hosts and distributes nothing. Only download what you're legally
> entitled to. See [Legal](#legal).

## Install

**App (no Python needed):** download from
[Releases](https://github.com/Davar3/ps4fpkg/releases), unzip and open.
Windows SmartScreen: **More info → Run anyway**. macOS, the first time:
**right-click → Open**. The builds aren't code-signed.

**From source (Python 3.9+, no dependencies):**

```powershell
git clone https://github.com/Davar3/ps4fpkg.git
cd ps4fpkg
python ps4fpkg.py
```

Then open it the easy way:

| System | Open it |
| --- | --- |
| Windows | double-click **`FPKG Catalog.bat`**, or run `python ps4fpkg.py shortcut` once to get an **FPKG Catalog** icon on your Desktop and in the Start menu |
| macOS | double-click **`FPKG Catalog.command`** (the first time: right-click → Open) |
| Linux | `./ps4fpkg.sh` |

`pip install .` adds a `ps4fpkg` command.

## Use

The first launch opens a setup guide: **Welcome → Catalog → archive.org login →
Download manager**. The catalog builds by itself (about a minute). The collection
is members-only, so downloads need your archive.org login cookie. The guide walks you through it:

1. Sign in to archive.org.
2. Install the free Cookie-Editor extension
   ([Chrome](https://chromewebstore.google.com/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm) ·
   [Edge](https://microsoftedge.microsoft.com/addons/detail/cookieeditor/neaplmfkghagebokkhpjpoebhdledlfi) ·
   [Firefox](https://addons.mozilla.org/firefox/addon/cookie-editor/)).
3. On archive.org: Cookie-Editor → **Export** → **JSON**.
4. In the app: **Paste from clipboard**. It checks the cookie with archive.org right away.

Then type to search. **Enter** or double-click downloads.

| Key | Action |
| --- | --- |
| `/` or `Ctrl+K` | search |
| arrows | move |
| `Enter` | download (or copy, see Settings) |
| `Space`, `Ctrl`/`Shift`+click | select several |
| `Ctrl+A` | select all loaded |
| `Esc` | clear selection, then search |
| `,` | settings |

**Settings** (top-right button) has four tabs: **archive.org cookie** (status,
paste/replace, test, copy for your download manager), **Catalog** (stats,
update, full rebuild), **Download managers** (what's detected and where
**Download** sends games), and **Shortcuts & about**.

**Download managers** need your archive.org login too. In JDownloader: Settings →
Account Manager → Add → archive.org. JDownloader receives links through
Click'n'Load (port 9666, on by default). The first time, it may ask you to allow
them.

## Command line

```
ps4fpkg                          open the app
ps4fpkg limbo --copy             copy the top result's link
ps4fpkg search QUERY [--copy] [--pick N] [--region US] [--json] [--urls] [--show]
ps4fpkg build-index [--force]    build or refresh the catalog
ps4fpkg cookies {status|paste|import PATH|test|header|clear}
ps4fpkg gui [--no-browser] [--port N]
ps4fpkg doctor                   check everything
```

`ps4fpkg search QUERY --json` is the stable, machine-readable interface for scripts and agents.

## Data

Catalog, cookie, settings and cover cache live in `%APPDATA%\ps4fpkg` (Windows),
`~/Library/Application Support/ps4fpkg` (macOS) or `~/.local/share/ps4fpkg`
(Linux). The cookie file is owner-only and only ever sent to archive.org. Treat
it like a password. If downloads fail with `401`, the session expired.
Reconnect in Settings.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `401` when downloading | Settings → archive.org cookie → paste a fresh export |
| "JDownloader isn't answering" | start JDownloader 2 |
| Opens as a browser tab | install Chrome or Edge for a separate app window |
| Over SSH / headless | `ps4fpkg gui --no-browser`, or `ps4fpkg search NAME --copy` |
| Some letters failed to build | rate-limited. Settings → Catalog → Update catalog. It resumes. |

## Development

See [AGENTS.md](AGENTS.md) for the layout and conventions.

```powershell
python -m unittest discover -s tests     # no network, no dependencies
python scripts/build_app.py              # standalone app (needs: pip install pyinstaller)
```

CI runs the tests on Windows, macOS and Linux. Pushing a `v*` tag builds the
Windows and macOS apps and attaches them to a release.

## Legal

For personal archiving of material you are entitled to use. It contains no game
data, hosts nothing and bypasses no DRM. It reads archive.org's public
metadata and produces ordinary URLs. Downloading copyrighted games without
authorization may be illegal where you live, and automated access may violate
archive.org's Terms of Service. No warranty. The authors accept no liability for
misuse.
