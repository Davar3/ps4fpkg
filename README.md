# PS4 FPKG Catalog

[![tests](https://github.com/Davar3/ps4fpkg/actions/workflows/ci.yml/badge.svg)](https://github.com/Davar3/ps4fpkg/actions/workflows/ci.yml)

Search the archive.org **PS4 FPKG** collection in a second, with covers.
Press **Enter** and the game goes straight to **JDownloader** or **Free
Download Manager**, or its download link is copied for any other tool.

**Search → click → downloading.** No browsing archive.org folders, no guessing
URL patterns, no repeated logins. Works on **Windows, macOS and Linux**.

![The app window: cover grid, search, game details and batch selection](docs/app-window.png)

> **Legal notice:** this tool only builds a local index of archive.org's file
> lists and generates links to files hosted by archive.org. It does not host,
> mirror or distribute any game content. Only download what you are legally
> entitled to. You are responsible for complying with copyright law and with
> archive.org's Terms of Service. See [Legal](#legal).

---

## Contents

- [Install](#install)
- [First run: the setup guide](#first-run-the-setup-guide)
- [Using the app](#using-the-app)
- [JDownloader and Free Download Manager](#jdownloader-and-free-download-manager)
- [Getting your archive.org cookie](#getting-your-archiveorg-cookie)
- [Command line](#command-line)
- [How it works](#how-it-works)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Legal](#legal)

---

## Install

### Option A: download the app (no Python needed)

Grab the latest build from the [**Releases**](https://github.com/Davar3/ps4fpkg/releases) page:

| System | File | How to open |
| --- | --- | --- |
| Windows 10/11 | `ps4fpkg-windows.zip` | unzip, double-click `ps4fpkg.exe`. If SmartScreen warns, click **More info → Run anyway** (the app isn't code-signed). |
| macOS (Apple Silicon) | `ps4fpkg-macos-apple-silicon.zip` | unzip, then **right-click → Open** the first time (the app isn't notarized). |

### Option B: run from source (any system with Python 3.9+)

No third-party packages are needed.

```powershell
git clone https://github.com/Davar3/ps4fpkg.git
cd ps4fpkg
```

| System | Start the app |
| --- | --- |
| **Windows** | double-click `ps4fpkg.bat`, or `python ps4fpkg.py` |
| **macOS** | double-click `ps4fpkg.command` (first time: right-click → Open), or `python3 ps4fpkg.py` |
| **Linux** | `./ps4fpkg.sh`, or `python3 ps4fpkg.py` |

Want a `ps4fpkg` command that works from any folder? `pip install .` inside the
project folder.

> **macOS + Homebrew Python:** the app window needs nothing extra. Only the old
> `gui --classic` window needs Tk (`brew install python-tk`). Python from
> python.org has everything.

### Where your data lives

| What | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Catalog, cookie, settings, covers | `%APPDATA%\ps4fpkg\` | `~/Library/Application Support/ps4fpkg/` | `~/.local/share/ps4fpkg/` |

Your catalog and cookie are kept **per user, outside the program folder**, so
they survive updates and are never committed. Delete that folder to start over.

---

## First run: the setup guide

The first time you open the app, a short guide walks you through everything:

1. **Build the catalog.** One click. It reads archive.org's public file lists
   (about a minute) so search is instant and offline afterwards.
2. **Connect your archive.org account.** The games are in a *members-only*
   collection, so downloads need your login **cookie**. The guide has buttons
   that open the archive.org sign-in page and the free **Cookie-Editor** extension
   for Chrome/Brave, Edge or Firefox. Then you export (**Export → JSON**) and
   click **Paste from clipboard**. The app checks the cookie with archive.org
   right away and tells you if it works.
3. **Connect your download manager.** JDownloader and Free Download Manager are
   detected automatically. Pick what **Enter** does.

If you skip the cookie step, the app asks again the first time you try to
download. You can reopen the guide any time from **Settings → archive.org
cookie → Open the setup guide**.

---

## Using the app

| Do this | How |
| --- | --- |
| Search | just start typing, anywhere. Results update as you type. |
| Filter | region chips (EU / US / JP), A–Z letters, sort menu |
| Grid or list | the two buttons top-right |
| See details | click a game: big cover, size, version, title ID, ready-made download commands |
| Download | **Enter**, double-click, or the **Send to JDownloader** button |
| Copy the link | **Copy link** (or set Enter to copy in Settings) |
| Several games at once | tick the box on a cover (or **Space**, **Ctrl+click**, **Shift+click** for a range), then use the bar at the bottom |
| Update the catalog | **Settings → Catalog → Update catalog** |

**Keyboard:** `/` or `Ctrl+K` search · arrow keys move · `Enter` download/copy ·
`Shift+Enter` send to JDownloader · `Space` select · `Ctrl+A` select all ·
`Esc` close/clear · `,` settings.

The window is your installed Chrome, Edge, Brave or Chromium in *app mode*
(its own window, no tabs or address bar). If none is installed it opens as a
normal browser tab. Everything runs on your computer. The app's small local
server listens only on `127.0.0.1` and needs a secret key that changes every
launch, so websites can't talk to it. Closing the window quits the app.

The original Tk window is still there: `python ps4fpkg.py gui --classic`.

---

## JDownloader and Free Download Manager

**JDownloader 2:** links are sent through JDownloader's built-in
*Click'n'Load* (port 9666, on by default) and appear in its **LinkGrabber** tab
as one package. The first time, JDownloader may ask whether to accept links
from this app. Allow it.

**Free Download Manager:** links open in FDM's "new download" window.

Your download manager does the downloading, so it also needs your archive.org
login, once:

| Manager | How |
| --- | --- |
| **JDownloader 2** | Settings → **Account Manager** → Add → **archive.org** → sign in. If it asks for a cookie, use **Copy for download manager** in the app and paste it. |
| **Free Download Manager** | add the cookie from **Copy for download manager** to FDM's cookie settings for `archive.org` |

> No download manager? The details panel has ready-to-run **curl**, **aria2**,
> **wget** and **PowerShell** commands with your cookie already included.

---

## Getting your archive.org cookie

The setup guide does all of this for you. These are the same steps by hand.

The file list is public, so the catalog builds without signing in. Downloading
returns **HTTP 401** unless the request carries your session cookies. You need two of them:

| Cookie | What it is |
| --- | --- |
| `logged-in-user` | your archive.org username (URL-encoded e-mail) |
| `logged-in-sig` | the session signature |

1. Install **Cookie-Editor**:
   [Chrome / Brave](https://chromewebstore.google.com/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm) ·
   [Edge](https://microsoftedge.microsoft.com/addons/detail/cookieeditor/neaplmfkghagebokkhpjpoebhdledlfi) ·
   [Firefox](https://addons.mozilla.org/firefox/addon/cookie-editor/)
2. Sign in at <https://archive.org/account/login>.
3. On any archive.org page click the Cookie-Editor icon → **Export** → **JSON**
   (it's copied to your clipboard).
4. In the app click **Paste from clipboard**. From the command line instead:

   ```powershell
   python ps4fpkg.py cookies paste              # paste, then Ctrl+Z Enter (Windows) / Ctrl+D (macOS, Linux)
   python ps4fpkg.py cookies import cookies.json
   python ps4fpkg.py cookies test               # -> "cookie works"
   ```

Accepted formats are detected automatically: **JSON export**, **Netscape
`cookies.txt`**, or a raw **`Cookie:` header** from DevTools. The app refuses
input that doesn't contain the login cookies, so a bad paste never replaces a
working one.

The cookie file has owner-only permissions where the OS supports it. **Treat it
like a password.** It's a live archive.org session. It is only ever sent to
`archive.org`, and it is git-ignored. Sessions expire. If downloads start
failing with `401`, export a fresh cookie and paste it again.

---

## Command line

Everything the window does also works in a terminal:

```
ps4fpkg                              open the app window
ps4fpkg limbo --copy                 search, copy the top hit's link
ps4fpkg search QUERY [--copy] [--pick N] [--letter L] [--region US]
                     [--sort relevance|title|size|date|letter]
                     [--show] [--urls] [--json] [--limit N]
ps4fpkg link QUERY [--pick N] [--print-only]
ps4fpkg build-index [--force] [--letters lmno] [--prune] [--quiet]
ps4fpkg enrich                       add official titles + covers
ps4fpkg covers [--clear]             cover cache info
ps4fpkg cookies {status|paste|import PATH|test|header|clear}
ps4fpkg config [--set key=value] [--reset]
ps4fpkg gui [--classic] [--no-browser] [--port N]
ps4fpkg doctor                       check everything at once
```

(`ps4fpkg` = `python ps4fpkg.py` when running from source.)

Batch export for managers that accept URL lists:

```powershell
python ps4fpkg.py search lego --urls > lego.txt
```

---

## How it works

```
archive.org /metadata/{item}  ──►  indexer  ──►  games.db (SQLite + FTS5)
GAMES.json + icons item       ──►  enrich   ──►  official titles, CUSA ids, covers
Cookie-Editor JSON            ──►  cookie store
                                                      │
                                               app window / CLI
                                                      │
                     JDownloader (Click'n'Load) · FDM · clipboard · curl/aria2
```

| Module | Role |
| --- | --- |
| `ps4fpkg/indexer.py` | scrapes letters a–z, parses filenames, upserts rows, links covers |
| `ps4fpkg/archive_client.py` | HTTP with rate limiting, retries, cookie auth |
| `ps4fpkg/cookies.py` | parses/stores JSON, Netscape and header formats |
| `ps4fpkg/database.py` | SQLite schema, FTS5 index, incremental build state |
| `ps4fpkg/search.py` | fuzzy ranking, filters, sort modes |
| `ps4fpkg/covers.py` | cover and thumbnail cache |
| `ps4fpkg/managers.py` | JDownloader / Free Download Manager hand-off |
| `ps4fpkg/webui/` | the app window: local server + HTML/CSS/JS interface |
| `ps4fpkg/commands.py` | URL / curl / wget / aria2c / PowerShell generators |
| `ps4fpkg/cli.py` | command line |
| `ps4fpkg/app.py` | the classic Tk window (`gui --classic`) |

**Politeness:** 2 s between catalog requests by default (jittered), exponential
backoff on `429`/`5xx`, and `401` stops immediately. Refreshes skip letters
already indexed. Covers download lazily, only for games you actually see, at
most 6 at a time, and are cached.

The collection's shape is configuration, not code:

```powershell
python ps4fpkg.py config --set rate_limit=3.5
python ps4fpkg.py config --set identifier_pattern="other-collection-{letter}"
```

---

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Downloads fail with `401` | the cookie expired. Export a fresh one and paste it (Settings → archive.org cookie) |
| "Send to JDownloader" says it isn't running | start JDownloader 2. If it's running, check Click'n'Load is on: Settings → Advanced Settings → search `ExternInterface` |
| JDownloader gets the link but can't download | add your archive.org account/cookie in JDownloader (see above) |
| No window, just a browser tab | install Chrome or Edge for the app-style window. A tab works the same. |
| Running on a server / over SSH | `ps4fpkg gui --no-browser --port 8765`, then open the printed address, or use `ps4fpkg search NAME --copy` |
| Some letters failed to build | archive.org rate-limited you. Run it again: it resumes where it stopped. |
| Clipboard empty (Linux) | install `wl-clipboard` or `xclip`. The link is printed if copying fails. |
| macOS: "can't be opened because Apple cannot check it" | right-click the app → **Open** → **Open** |

`ps4fpkg doctor` checks the catalog, cookie, connectivity, browser and download
managers in one go.

---

## Development

```powershell
python -m unittest discover -s tests -v     # 18 tests, no network, no dependencies
```

* **CI:** every push runs the tests on Windows, macOS and Linux with Python 3.9
  and 3.13 (`.github/workflows/ci.yml`).
* **Releases:** push a tag like `v1.1.0` and `.github/workflows/release.yml`
  builds `ps4fpkg.exe` (Windows) and `FPKG Catalog.app` (macOS) with PyInstaller
  and attaches them to a GitHub release. Build locally with
  `pip install pyinstaller` then `python scripts/build_app.py`.
* The interface is plain HTML/CSS/JS in `ps4fpkg/webui/static/`. There's no build
  step. Edit and reload.

See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

> A tool built around one specific copyrighted-game collection can attract DMCA /
> acceptable-use complaints even though it ships no content. If you keep it
> public long-term, consider presenting it as a **generic archive.org collection
> catalog** (the identifier pattern is already configurable).

---

## Legal

This project is for personal archiving and study of material you are entitled to
use. It contains no game data, hosts nothing, and bypasses no DRM. It reads a
public archive.org metadata API and produces ordinary URLs. Downloading
copyrighted games without authorization may be illegal where you live, and
using automation against archive.org may violate its Terms of Service. The
authors provide no warranty and accept no liability for misuse.

Keep your cookie file private. It is a live session credential.
