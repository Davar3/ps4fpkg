# PS4 FPKG Catalog

A local, offline-searchable catalog of the archive.org **PS4 FPKG** collection
folders. Type a game name, press **Enter**, and a cookie-authenticated direct
download link is placed on your clipboard — ready to paste into **jDownloader**,
**Free Download Manager**, aria2, or curl.

**Search → copy → download.** No browsing archive.org, no guessing URL patterns,
no repeated logins.

![The app: search "lego", select a game, copy the link](docs/screenshot-crop.png)

> **Legal notice** — this tool only builds a local metadata index and generates
> links to files hosted by archive.org. It does not host, mirror, or distribute
> any game content. Only use it for material you are legally entitled to
> download. You are responsible for complying with copyright law and with
> archive.org's Terms of Service. See [Legal](#legal).

---

## Contents

- [Quick start](#quick-start)
- [Getting your archive.org cookie (Cookie-Editor)](#getting-your-archiveorg-cookie-cookie-editor)
- [Using the link in jDownloader / FDM](#using-the-link-in-jdownloader--fdm)
- [The app window](#the-app-window)
- [How it works](#how-it-works)
- [CLI reference](#cli-reference)
- [Publishing this on GitHub](#publishing-this-on-github)
- [Troubleshooting](#troubleshooting)
- [Legal](#legal)

---

## Quick start

Requires **Python 3.9+** and nothing else — no third-party packages.

**A. Run it in place** (nothing to install):

```powershell
git clone https://github.com/Davar3/ps4fpkg.git
cd ps4fpkg
python ps4fpkg.py build-index      # one time, ~1 minute
python ps4fpkg.py gui              # the window
```

**B. Install the `ps4fpkg` command** so it works from any folder:

```powershell
pip install -e .
ps4fpkg build-index
ps4fpkg gui
ps4fpkg limbo --copy
```

**Windows convenience:** `ps4fpkg.bat` in the project folder — double-click it for
the window, or `ps4fpkg.bat search limbo --copy` for the clipboard.

### Where everything lives

| What | Where |
| --- | --- |
| Program (source) | the folder you cloned, e.g. `C:\Users\you\ps4fpkg` |
| Game catalog (`games.db`) | `%APPDATA%\ps4fpkg\games.db` |
| Your cookie (`cookies.txt`) | `%APPDATA%\ps4fpkg\cookies.txt` |
| Settings (`config.json`) | `%APPDATA%\ps4fpkg\config.json` |

On Linux/macOS the data folder is `~/.local/share/ps4fpkg` or
`~/Library/Application Support/ps4fpkg`. Your index and cookie are kept **per
user, outside the repo**, so they survive updates and are never committed. Delete
the data folder to start over (you'll need to rebuild and re-import cookies).

---

## Getting your archive.org cookie (Cookie-Editor)

The files live in archive.org's `loggedin` collection. The **file list is
public** (so indexing works signed-out), but downloading returns **HTTP 401**
unless the request carries your session cookies. You need two of them:

| Cookie name | What it is |
| --- | --- |
| `logged-in-user` | your archive.org username (URL-encoded e-mail) |
| `logged-in-sig` | the session signature |

The easiest way to get them is the free **Cookie-Editor** browser extension.

### Step by step

1. **Install Cookie-Editor**
   - Chrome / Edge: [Cookie-Editor on the Chrome Web Store](https://chromewebstore.google.com/detail/cookie-editor/hlkenndednhfkekhgcdicdfddnkalmdm)
   - Firefox: [Cookie-Editor on addons.mozilla.org](https://addons.mozilla.org/firefox/addon/cookie-editor/)

2. **Log in to archive.org** at <https://archive.org/account/login> in that browser
   and make sure you are actually signed in (your username appears top-right).

3. **Open archive.org** — any page on `archive.org` is fine.

4. **Click the Cookie-Editor icon** in the toolbar.

5. Click **Export** at the bottom, then choose **JSON**
   (it copies the JSON straight to your clipboard).

6. **Give it to the app**, any of these ways:

   ```powershell
   # a) save the clipboard to a file and import it
   python ps4fpkg.py cookies import C:\path\to\archive-cookies.json

   # b) paste interactively (Ctrl+Z then Enter on Windows, Ctrl+D elsewhere)
   python ps4fpkg.py cookies paste

   # c) in the GUI: the yellow "Add cookie" banner -> paste -> Save
   python ps4fpkg.py gui
   ```

   The app also **asks for it automatically** the first time you copy a link
   without a cookie saved.

7. **Confirm it works:**

   ```powershell
   python ps4fpkg.py cookies test
   # HEAD TowerFall Dark World Expansion.pkg -> HTTP 200
   # cookie works: the generated links download for you
   ```

The accepted formats are auto-detected: **JSON export**, **Netscape
`cookies.txt`**, or a raw **`Cookie:` header** copied from DevTools.

### Where it is stored

```
%APPDATA%\ps4fpkg\cookies.txt        (Windows)
~/.local/share/ps4fpkg/cookies.txt   (Linux)
~/Library/Application Support/ps4fpkg/cookies.txt  (macOS)
```

Owner-only permissions where the OS supports it. **Treat this file like a
password** — it is a live archive.org session. It is never sent anywhere except
`archive.org` itself, and it is git-ignored.

Sessions expire. If downloads start returning `401`, export fresh cookies and
re-import.

---

## Using the link in jDownloader / FDM

**Step 1 — copy the link.** In the GUI press **Enter**; in the CLI use `--copy`.
The link is fully percent-encoded, so brackets and spaces can't be mangled by
the receiving app.

**Step 2 — give your download manager the archive.org cookie once.** Copy the
`Cookie:` string with:

```powershell
python ps4fpkg.py cookies header
```

or press **Copy cookie for download manager** in the GUI, then:

| Manager | Where to paste it |
| --- | --- |
| **jDownloader 2** | Settings → Advanced Settings → `cookies` → *Cookies* panel → add site `archive.org` → paste |
| **Free Download Manager** | Settings → Network → **Cookies** → add `archive.org` → paste |

**Step 3 — paste the link** via *Add URL* / *Paste Links*.

> Don't want to configure a manager? Every link also has a ready-to-run command
> with the cookie baked in (`--show`, or the **Copy command** button):
>
> ```
> curl -L --fail --retry 3 --progress-bar -b 'cookies.txt' -o 'LIMBO.pkg' 'https://archive.org/download/...'
> ```

---

## The app window

```
+---------------------------------------------------------------+
| [ search games... ]  [all ▾]  [ Index / Refresh ]             |
| ! No archive.org cookie saved            [ Add cookie ]        |
+---------------------------------------------------------------+
| Game                                  Size  Region Ver Folder |
| L.A. Noire                          7.54 GB   US   1.04    L |
| LEGO Batman 3 Beyond Gotham         7.54 GB   EU   1.03    L |
+---------------------------------------------------------------+
| L.A. Noire · 7.54 GB                                          |
| Link  [https://archive.org/download/...][Copy]                |
| Cmd   [curl -L --fail ...][Copy]                              |
| [Copy link (Enter)] [Copy command] [Copy cookie] [Open page]   |
+---------------------------------------------------------------+
| cookie: logged in · 872 games · 13.7 TB · built 2026-12-04    |
+---------------------------------------------------------------+
```

| Action | How |
| --- | --- |
| Search | just type — results update as you type |
| Copy link | **Enter**, double-click, or **Copy link** |
| Copy a ready command | **Copy command** (style picker bottom-right) |
| Copy cookie for a manager | **Copy cookie for download manager** |
| Filter by letter folder | dropdown next to search |
| Rebuild catalog | **Index / Refresh** or `F5` |
| Add/replace cookies | the **Add cookie** banner, or `Ctrl+K` → type |

---

## How it works

```
archive.org /metadata/{item}  ──►  indexer  ──►  games.db (SQLite + FTS5)
                                                       │
Cookie-Editor JSON  ──►  cookie store  ────────────────┤
                                                       ▼
                                                [ search UI ]
                                                       │
                                               "Copy link"
                                                       ▼
                     https://archive.org/download/ps4-fpkg-collection-english-l/LIMBO.pkg
```

| Module | Role |
| --- | --- |
| `ps4fpkg/indexer.py` | scrapes letters a–z, parses filenames, upserts rows |
| `ps4fpkg/archive_client.py` | HTTP with rate limiting, retries, cookie auth |
| `ps4fpkg/cookies.py` | parses/stores JSON, Netscape and header formats |
| `ps4fpkg/database.py` | SQLite schema, FTS5 index, incremental build state |
| `ps4fpkg/search.py` | fuzzy ranking, filters, sort modes |
| `ps4fpkg/commands.py` | URL / curl / wget / aria2c / PowerShell generators |
| `ps4fpkg/app.py` | desktop window |
| `ps4fpkg/cli.py` | command line |

### Data source

The original plan assumed a `…/{letter}_files.xml` file per folder. That URL
**404s** for these collections. The indexer therefore uses archive.org's
paginated JSON metadata endpoint (`/metadata/{identifier}`), which returns the
complete file list with sizes and MD5s. The `_files.xml` path is still tried as
fallback #2, and HTML directory scraping as fallback #3.

### Politeness

* default **2 s** between requests, jittered
* exponential backoff on `429` / `5xx`
* `401` stops immediately rather than retrying
* one-time build ≈ 1 minute; refreshes skip letters already indexed

Collection shape is configuration, not code:

```powershell
python ps4fpkg.py config
python ps4fpkg.py config --set rate_limit=3.5
python ps4fpkg.py config --set identifier_pattern="other-collection-{letter}"
python ps4fpkg.py config --set download_url="https://archive.org/download/{item}/{path}"
```

---

## CLI reference

```
ps4fpkg build-index [--force] [--letters lmno] [--prune] [--quiet]
ps4fpkg search QUERY [--copy] [--pick N] [--letter L] [--region US]
                     [--sort relevance|title|size|date|letter]
                     [--show] [--urls] [--json] [--limit N]
ps4fpkg link QUERY [--pick N] [--print-only]
ps4fpkg cookies {status|paste|import PATH|test|header|clear}
ps4fpkg config [--set key=value] [--reset]
ps4fpkg gui
ps4fpkg doctor
```

Shorthand: `ps4fpkg limbo` ≡ `ps4fpkg search limbo`, and
`ps4fpkg limbo --copy` ≡ `ps4fpkg link limbo`.

Batch export for managers that accept URL lists:

```powershell
python ps4fpkg.py search lego --urls > lego.txt
python ps4fpkg.py search lego --copy --pick 3
```

---

## Publishing this on GitHub

The repo already includes `pyproject.toml`, `LICENSE`, `.gitignore` and the test
suite, so a fresh clone is runnable with nothing but Python.

```powershell
git init
git add .
git commit -m "PS4 FPKG catalog: offline search + clipboard links"
git branch -M main
git remote add origin https://github.com/<you>/ps4fpkg.git
git push -u origin main
```

Before you push, check:

- **`cookies.txt` is not tracked** — `.gitignore` covers `cookies.txt`,
  `*.json` cookie exports and `games.db`.
- **Run the tests:** `python tests/test_ps4fpkg.py` → `16/16 checks passed`.
- **Screenshots** (optional): put them in `docs/` and link them from the README.

Good first-improvement issues for contributors: macOS/Linux clipboard edge
cases, an aria2 multi-connection default, and a `--watch` refresh that only
re-scrapes letters whose `filesxml` timestamp changed.

> Be aware: a tool whose explicit purpose is downloading a specific
> copyrighted-game collection can attract DMCA / acceptable-use complaints, even
> though the tool itself ships no content. If you want it public long-term,
> consider framing it as a **generic archive.org collection catalog** (the
> identifier pattern is already configurable) rather than one named collection.

---

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `401` / downloads fail | export fresh cookies with Cookie-Editor, then `cookies import` |
| "no games indexed yet" | `python ps4fpkg.py build-index` |
| Some letters failed to build | rate limited — re-run; it resumes where it stopped |
| No window opens (headless/SSH) | use `ps4fpkg search NAME --copy` |
| Clipboard empty | non-Windows without `xclip`/`wl-copy` — the link is printed instead |
| Collection renamed | update `identifier_pattern`, then `build-index --force` |
| Cookie rejected after a while | sessions expire; re-export and re-import |

`python ps4fpkg.py doctor` checks the index, cookies and connectivity at once.

## Tests

```powershell
python tests/test_ps4fpkg.py     # 16 checks, no network, no dependencies
```

## Scope

**v1:** local index · offline search · cookie-authenticated links · clipboard
output · incremental refresh.

**Not included:** in-app downloading, resume/parallel management, progress bars,
automatic update checks. The link is handed to a download manager, which already
does those better.

## Legal

This project is for personal archiving and study of material you are entitled to
use. It contains no game data, hosts nothing, and bypasses no DRM — it reads a
public archive.org metadata API and produces ordinary URLs. Downloading
copyrighted games without authorization may be illegal where you live, and
using automation against archive.org may violate its Terms of Service. The
authors provide no warranty and accept no liability for misuse.

Keep your cookie file private: it is a live session credential.
