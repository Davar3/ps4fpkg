"""Component C - the desktop UI.

Deliberately minimal: one search box, one list, one primary action.

    +-----------------------------------------------------------+
    |  PS4 FPKG Catalog                            [Refresh]     |
    |  [ Search games...                                     ]   |
    |  ! No cookie yet                             [Add cookie]  |
    +-----------------------------------------------------------+
    |  Game                              Size      Region        |
    |  LEGO Batman 3 Beyond Gotham      7.54 GB     EU           |
    |  LEGO CITY UNDERCOVER             10.6 GB     US           |
    +-----------------------------------------------------------+
    |  LEGO Batman 3 Beyond Gotham                               |
    |  7.54 GB  ·  EU  ·  v1.03  ·  modified 2025-04-17          |
    |  [ Copy link ]  [ Copy command ]  [ Open page ]            |
    +-----------------------------------------------------------+
    |  14 games   ·   cookie: logged in   ·   872 games          |
    +-----------------------------------------------------------+

Enter / double-click copies the direct link, which is what jDownloader and
Free Download Manager want pasted into "Add URL".
"""

from __future__ import annotations

import math
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import commands, cookies, covers, search
from .config import Config
from .database import Database
from .indexer import build_index
from .utils import copy_to_clipboard, format_size, format_ts

PLACEHOLDER = "Search games…"

if os.name == "nt":
    UI_FONT = "Segoe UI"
elif sys.platform == "darwin":
    UI_FONT = "Helvetica Neue"
else:
    UI_FONT = "DejaVu Sans"


# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------

DARK = {
    "bg": "#101216",
    "panel": "#181b21",
    "panel2": "#232830",
    "fg": "#eef0f4",
    "muted": "#8a919e",
    "accent": "#4caf7d",
    "accent_hover": "#5cc48e",
    "select": "#25382d",
    "line": "#2b313b",
    "warn": "#e0b155",
    "err": "#e26a68",
}

LIGHT = {
    "bg": "#f4f6f8",
    "panel": "#ffffff",
    "panel2": "#eceff4",
    "fg": "#171a1f",
    "muted": "#68707d",
    "accent": "#2c7d52",
    "accent_hover": "#358f5f",
    "select": "#dcece2",
    "line": "#d8dde5",
    "warn": "#a97400",
    "err": "#b3261e",
}


class App:
    def __init__(self, root: tk.Tk, config: Config | None = None,
                 db: Database | None = None):
        self.root = root
        self.config = config or Config()
        self.db = db or Database()
        self.palette = DARK if self.config["theme"] != "light" else LIGHT
        self._after_id: str | None = None
        self._rows: list = []
        self._selected_index: int | None = None
        self._build_thread: threading.Thread | None = None
        self._build_stop = threading.Event()
        self._log_queue: queue.Queue = queue.Queue()
        self._flash_job: str | None = None
        self.last_copied: str = ""
        self._initial = True
        self._cover_seq = 0
        self._cover_images: dict[str, tk.PhotoImage] = {}

        self.root.title("PS4 FPKG Catalog")
        self.root.geometry("940x700")
        self.root.minsize(720, 520)
        self.root.configure(bg=self.palette["bg"])

        self._build_styles()
        self._build_widgets()
        self._bind_keys()
        self.refresh_header()
        self.populate("")
        self.root.after(120, self._drain_log_queue)

    # -- appearance ---------------------------------------------------------

    def _build_styles(self) -> None:
        p = self.palette
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=p["bg"], foreground=p["fg"],
                        fieldbackground=p["panel2"], bordercolor=p["line"],
                        font=(UI_FONT, 10))
        style.configure("TFrame", background=p["bg"])
        style.configure("Panel.TFrame", background=p["panel"])
        style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        style.configure("Title.TLabel", background=p["bg"], foreground=p["fg"],
                        font=(UI_FONT, 15, "bold"))
        style.configure("Muted.TLabel", background=p["bg"], foreground=p["muted"],
                        font=(UI_FONT, 9))
        style.configure("Status.TLabel", background=p["bg"], foreground=p["muted"],
                        font=(UI_FONT, 9))
        style.configure("TButton", background=p["panel2"], foreground=p["fg"],
                        bordercolor=p["line"], font=(UI_FONT, 10), padding=(12, 7))
        style.map("TButton",
                  background=[("active", p["panel2"]), ("disabled", p["panel"])],
                  foreground=[("disabled", p["muted"])])
        style.configure("Accent.TButton", background=p["accent"], foreground="#ffffff",
                        bordercolor=p["accent"], font=(UI_FONT, 10, "bold"),
                        padding=(20, 9))
        style.map("Accent.TButton", background=[("active", p["accent_hover"])])
        style.configure("Link.TButton", background=p["bg"], foreground=p["muted"],
                        borderwidth=0, font=(UI_FONT, 9), padding=(4, 2))
        style.map("Link.TButton", background=[("active", p["bg"])],
                  foreground=[("active", p["fg"])])
        style.configure("TEntry", fieldbackground=p["panel2"], foreground=p["fg"],
                        insertcolor=p["fg"], bordercolor=p["line"], padding=10)
        style.configure("TCombobox", fieldbackground=p["panel2"], background=p["panel2"],
                        foreground=p["fg"], arrowcolor=p["muted"], bordercolor=p["line"])
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", p["panel2"]), ("active", p["panel2"])],
            foreground=[("readonly", p["fg"]), ("active", p["fg"])],
            selectbackground=[("readonly", p["panel2"])],
            selectforeground=[("readonly", p["fg"])],
        )
        self.root.option_add("*TCombobox*Listbox.background", p["panel2"])
        self.root.option_add("*TCombobox*Listbox.foreground", p["fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", p["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        style.configure("Treeview", background=p["panel"], fieldbackground=p["panel"],
                        foreground=p["fg"], rowheight=32, borderwidth=0,
                        font=(UI_FONT, 10))
        style.configure("Treeview.Heading", background=p["bg"], foreground=p["muted"],
                        relief="flat", font=(UI_FONT, 9, "bold"), padding=(6, 6))
        style.map("Treeview", background=[("selected", p["select"])],
                  foreground=[("selected", p["fg"])])
        style.map("Treeview.Heading", background=[("active", p["bg"])])
        style.configure("Vertical.TScrollbar", background=p["panel2"], troughcolor=p["bg"],
                        bordercolor=p["bg"], arrowcolor=p["muted"], width=12)
        style.configure("TProgressbar", background=p["accent"], troughcolor=p["panel2"],
                        bordercolor=p["panel2"], thickness=4)

    # -- layout -------------------------------------------------------------

    def _build_widgets(self) -> None:
        p = self.palette
        root = self.root

        # Header ------------------------------------------------------------
        header = ttk.Frame(root, padding=(20, 16, 20, 6))
        header.pack(fill="x")

        title_row = ttk.Frame(header)
        title_row.pack(fill="x")
        ttk.Label(title_row, text="PS4 FPKG Catalog", style="Title.TLabel").pack(side="left")
        self.refresh_btn = ttk.Button(title_row, text="Refresh", command=self.start_build)
        self.refresh_btn.pack(side="right")
        self.cookie_btn = ttk.Button(title_row, text="Add cookie", command=self.ask_cookie)
        self.cookie_btn.pack(side="right", padx=(0, 8))

        search_wrap = tk.Frame(header, bg=p["panel2"], highlightthickness=0)
        search_wrap.pack(fill="x", pady=(12, 0))
        self.search_var = tk.StringVar(value=PLACEHOLDER)
        self.search_entry = tk.Entry(
            search_wrap, textvariable=self.search_var, relief="flat", bd=0,
            bg=p["panel2"], fg=p["muted"], insertbackground=p["fg"],
            font=(UI_FONT, 13), highlightthickness=0,
        )
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=11, padx=(14, 10))
        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self.search_entry.bind("<Escape>", lambda _e: self._clear_search())
        self.search_var.trace_add("write", lambda *_: self._on_typing())

        # Cookie banner -----------------------------------------------------
        self.cookie_banner = tk.Frame(header, bg=p["warn"])
        tk.Label(self.cookie_banner,
                 text="No archive.org cookie saved - links copy, downloads return 401.",
                 bg=p["warn"], fg="#1b1b1b", font=(UI_FONT, 9), anchor="w",
                 padx=12, pady=6).pack(side="left", fill="x", expand=True)
        tk.Button(self.cookie_banner, text="Add cookie", command=self.ask_cookie,
                  bg="#1b1b1b", fg="#ffffff", relief="flat", bd=0,
                  font=(UI_FONT, 9, "bold"), padx=12, pady=3, cursor="hand2",
                  activebackground="#333333", activeforeground="#ffffff"
                  ).pack(side="right", padx=8, pady=6)

        # Results -----------------------------------------------------------
        mid = ttk.Frame(root, padding=(20, 10, 20, 0))
        mid.pack(fill="both", expand=True)
        columns = ("title", "size", "region")
        self.tree = ttk.Treeview(mid, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("title", text="Game")
        self.tree.heading("size", text="Size")
        self.tree.heading("region", text="Region")
        self.tree.column("title", width=520, anchor="w", stretch=True)
        self.tree.column("size", width=110, anchor="e", stretch=False)
        self.tree.column("region", width=90, anchor="center", stretch=False)
        scroll = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())
        self.tree.bind("<Double-1>", lambda _e: self.copy_link())

        # Details -----------------------------------------------------------
        details = ttk.Frame(root, padding=(20, 12, 20, 4))
        details.pack(fill="x")

        # Cover box: fixed 136x136 so the layout never jumps while loading.
        self.cover_box = tk.Frame(details, bg=p["panel2"], width=136, height=136)
        self.cover_box.pack(side="left", padx=(0, 16))
        self.cover_box.pack_propagate(False)
        self.cover_label = tk.Label(self.cover_box, bg=p["panel2"], bd=0)
        self.cover_label.pack(fill="both", expand=True)

        info = ttk.Frame(details)
        info.pack(side="left", fill="both", expand=True)

        self.title_label = tk.Label(
            info, text="", bg=p["bg"], fg=p["fg"], font=(UI_FONT, 13, "bold"),
            anchor="w", justify="left",
        )
        self.title_label.pack(fill="x")
        self.meta_label = tk.Label(
            info, text="", bg=p["bg"], fg=p["muted"], font=(UI_FONT, 9),
            anchor="w", justify="left",
        )
        self.meta_label.pack(fill="x", pady=(2, 10))

        actions = ttk.Frame(info)
        actions.pack(fill="x")
        self.copy_btn = ttk.Button(actions, text="Copy link  (Enter)",
                                   style="Accent.TButton", command=self.copy_link)
        self.copy_btn.pack(side="left")
        ttk.Button(actions, text="Copy command", command=self.copy_command).pack(
            side="left", padx=(8, 0))
        ttk.Button(actions, text="Open page", command=self.open_page).pack(
            side="left", padx=(8, 0))
        ttk.Button(actions, text="Copy cookie", command=self.copy_cookie).pack(
            side="left", padx=(8, 0))

        self.format_var = tk.StringVar(value=str(self.config["link_format"]))
        fmt = ttk.Combobox(actions, textvariable=self.format_var, width=9,
                           state="readonly", values=list(commands.FORMATS))
        fmt.pack(side="right")
        ttk.Label(actions, text="Command", style="Muted.TLabel").pack(
            side="right", padx=(0, 8))
        fmt.bind("<<ComboboxSelected>>", lambda _e: self._on_format_change())

        # Status bar --------------------------------------------------------
        status = ttk.Frame(root, padding=(20, 6, 20, 12))
        status.pack(fill="x")
        self.status_var = tk.StringVar(value="")
        self.status_label = ttk.Label(status, textvariable=self.status_var,
                                      style="Status.TLabel")
        self.status_label.pack(side="left")
        self.progress = ttk.Progressbar(status, mode="determinate", length=160)
        self.progress.pack(side="right", padx=(10, 0))
        self.progress.pack_forget()
        self.stats_var = tk.StringVar(value="")
        ttk.Label(status, textvariable=self.stats_var, style="Status.TLabel").pack(
            side="right")

        # Hidden but kept: the selected game's ready-to-run command.
        self.url_var = tk.StringVar()
        self.cmd_var = tk.StringVar()

    def _bind_keys(self) -> None:
        self.root.bind("<Control-f>", lambda _e: self._focus_search())
        self.root.bind("<Control-k>", lambda _e: self._focus_search())
        self.root.bind("<slash>", lambda _e: self._focus_search())
        self.root.bind("<Control-c>", lambda _e: self.copy_link())
        self.root.bind("<F5>", lambda _e: self.start_build())

    # -- search placeholder -------------------------------------------------

    def _on_search_focus_in(self, _event=None) -> None:
        if self.search_var.get() == PLACEHOLDER:
            self.search_var.set("")
            self.search_entry.configure(fg=self.palette["fg"])

    def _on_search_focus_out(self, _event=None) -> None:
        if not self.search_var.get().strip():
            self.search_var.set(PLACEHOLDER)
            self.search_entry.configure(fg=self.palette["muted"])

    def _focus_search(self) -> None:
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    def _clear_search(self) -> None:
        self.search_var.set("")
        self.search_entry.configure(fg=self.palette["fg"])
        self.search_entry.focus_set()

    # -- data flow ----------------------------------------------------------

    def _on_typing(self) -> None:
        if self._after_id:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._after_id = self.root.after(110, lambda: self.populate(self.search_var.get()))

    def populate(self, query: str) -> None:
        query = (query or "").strip()
        if query == PLACEHOLDER:
            query = ""
        total_games = self.db.count()

        # First paint: a calm empty state beats 500 rows of noise.
        if self._initial and not query:
            self._initial = False
            self._rows = []
            self._selected_index = None
            self.tree.delete(*self.tree.get_children())
            if total_games:
                self._show_placeholder(
                    f"Type a name to search {total_games:,} games."
                )
                self.set_status("Search to begin - press Enter to copy a link.")
            else:
                self._show_placeholder(
                    "Nothing indexed yet — press Refresh to build the catalog."
                )
                self.set_status("No catalog yet.")
            return
        self._initial = False

        try:
            result = search.search(self.db, query, limit=500)
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"search failed: {exc}", error=True)
            return

        self._rows = list(result.rows)
        self._selected_index = None
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self._rows):
            self.tree.insert(
                "", "end", iid=str(index),
                values=(
                    row["title"],
                    format_size(row["size"]) if row["size"] else "—",
                    row["region"] or "—",
                ),
            )

        if self._rows:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self._on_select()
        else:
            empty = self.db.count() == 0
            self._show_placeholder(
                "Nothing indexed yet — press Refresh to build the catalog."
                if empty else f"No games match “{query}”."
            )

        noun = "game" if result.total == 1 else "games"
        shown = f"{result.total} {noun}"
        if query:
            shown += f" matching “{query}”"
        self.set_status(shown)

    def _show_placeholder(self, text: str) -> None:
        self._selected_index = None
        self.title_label.configure(text=text)
        self.meta_label.configure(text="")
        self.url_var.set("")
        self.cmd_var.set("")
        self._clear_cover()

    # -- covers -------------------------------------------------------------

    def _clear_cover(self) -> None:
        self._cover_seq += 1  # invalidate any in-flight download
        try:
            self.cover_label.configure(image="")
        except tk.TclError:
            pass

    def _show_cover_for(self, row) -> None:
        try:
            title_id = row["title_id"]
        except (IndexError, KeyError):
            title_id = ""
        if not title_id:
            self._clear_cover()
            return

        cached = self._cover_images.get(title_id)
        if cached is not None:
            self._cover_seq += 1
            self.cover_label.configure(image=cached)
            return

        self._cover_seq += 1
        seq = self._cover_seq
        self.cover_label.configure(image="")

        path = covers.local_path(title_id)
        if path.exists() and path.stat().st_size > 0:
            self._apply_cover(title_id, path, seq)
            return

        def worker() -> None:
            fetched = covers.fetch(title_id, self.config)
            if fetched is None:
                return
            try:
                self.root.after(0, lambda: self._apply_cover(title_id, fetched, seq))
            except tk.TclError:
                pass

        threading.Thread(target=worker, daemon=True, name="cover").start()

    def _apply_cover(self, title_id: str, path, seq: int) -> None:
        """Decode and fit a cover (main thread only - Tk images are not threadsafe)."""
        if seq != self._cover_seq:
            return  # selection moved on while this was downloading
        try:
            image = tk.PhotoImage(file=str(path))
        except tk.TclError:
            return
        factor = max(1, math.ceil(max(image.width(), image.height()) / 136))
        if factor > 1:
            image = image.subsample(factor, factor)
        self._cover_images[title_id] = image  # keep a reference or Tk discards it
        try:
            self.cover_label.configure(image=image)
        except tk.TclError:
            pass

    def _on_select(self) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        try:
            index = int(selection[0])
        except ValueError:
            return
        if index < 0 or index >= len(self._rows):
            return
        self._selected_index = index
        row = self._rows[index]

        self.title_label.configure(text=row["title"] or row["filename"])
        bits = []
        try:
            if row["title_id"]:
                bits.append(row["title_id"])
        except (IndexError, KeyError):
            pass
        bits.append(format_size(row["size"]))
        if row["region"]:
            bits.append(row["region"])
        if row["language"]:
            bits.append(row["language"])
        if row["version"]:
            bits.append(f"v{row['version']}")
        if row["mtime"]:
            bits.append(f"modified {format_ts(row['mtime'])}")
        self.meta_label.configure(text="   ·   ".join(b for b in bits if b))

        self.url_var.set(row["download_url"])
        self.cmd_var.set(self._build_command(row))
        self._show_cover_for(row)

    def _build_command(self, row) -> str:
        fmt = self.format_var.get()
        jar = str(cookies.constants.COOKIE_PATH) if cookies.constants.COOKIE_PATH.exists() else None
        try:
            return commands.command_for(dict(row), fmt=fmt, jar=jar, out=(fmt != "url"))
        except Exception as exc:  # noqa: BLE001
            return f"(command unavailable: {exc})"

    def _on_format_change(self) -> None:
        self.config["link_format"] = self.format_var.get()
        try:
            self.config.save()
        except OSError:
            pass
        if self._selected_index is not None:
            self._on_select()

    # -- actions ------------------------------------------------------------

    def _selected_row(self):
        if self._selected_index is None or self._selected_index >= len(self._rows):
            return None
        return self._rows[self._selected_index]

    def copy_link(self) -> None:
        row = self._selected_row()
        if row is None:
            self.set_status("Pick a game first.", error=True)
            return
        url = row["download_url"]
        if copy_to_clipboard(url):
            self.last_copied = url
            self._flash(self.copy_btn, "Copied ✓")
            self.set_status("Link copied - paste into jDownloader / FDM → Add URL.")
        else:
            self.set_status("Clipboard unavailable - select the URL and press Ctrl+C.",
                            error=True)

    def copy_command(self) -> None:
        row = self._selected_row()
        if row is None:
            self.set_status("Pick a game first.", error=True)
            return
        if copy_to_clipboard(self._build_command(row)):
            self.set_status("Download command copied.")
        else:
            self.set_status("Clipboard unavailable.", error=True)

    def copy_cookie(self) -> None:
        jar = cookies.load_cookies_optional()
        if not jar:
            self.set_status("No cookie saved yet - click Add cookie, or run: ps4fpkg cookies paste",
                            error=True)
            return
        header = "; ".join(f"{name}={value}" for name, value in cookies.cookie_dict(jar).items())
        if copy_to_clipboard(header):
            self.set_status(
                "Cookie copied - paste into jDownloader (Settings → cookies) "
                "or FDM (Settings → Network → Cookies)."
            )
        else:
            self.set_status("Clipboard unavailable.", error=True)

    def open_page(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        try:
            import webbrowser

            webbrowser.open(f"https://archive.org/details/{row['item']}")
            self.set_status("Opened the archive.org page in your browser.")
        except Exception:  # noqa: BLE001
            self.set_status(f"https://archive.org/details/{row['item']}")

    def _flash(self, button: ttk.Button, text: str, ms: int = 1400) -> None:
        """Temporarily change a button's label to confirm an action."""
        if self._flash_job:
            try:
                self.root.after_cancel(self._flash_job)
            except tk.TclError:
                pass
        original = button.cget("text")
        button.configure(text=text)
        self._flash_job = self.root.after(ms, lambda: button.configure(text=original))

    # -- status -------------------------------------------------------------

    def set_status(self, text: str, *, error: bool = False) -> None:
        self.status_var.set(text)
        try:
            self.status_label.configure(
                foreground=self.palette["err" if error else "muted"])
        except tk.TclError:
            pass

    def refresh_header(self) -> None:
        info = search.stats(self.db)
        built = format_ts(info["last_built"]) if info["last_built"] else "never"
        cookie_txt = "cookie: none"
        jar = cookies.status()
        if jar["error"]:
            cookie_txt = "cookie: unreadable"
        elif jar["logged_in"]:
            cookie_txt = "cookie: logged in"
        elif jar["exists"]:
            cookie_txt = "cookie: incomplete"
        self.stats_var.set(
            f"{cookie_txt}   ·   {info['games']} games   ·   "
            f"{format_size(info['size_bytes'])}   ·   built {built}"
        )
        self.cookie_btn.configure(
            text="Add cookie" if not jar["logged_in"] else "Replace cookie")
        self._update_cookie_banner()

    def _update_cookie_banner(self) -> None:
        info = cookies.status()
        if info["logged_in"]:
            self.cookie_banner.pack_forget()
        elif not self.cookie_banner.winfo_manager():
            self.cookie_banner.pack(fill="x", pady=(10, 0))

    def ask_cookie(self) -> None:
        """Paste-a-cookie dialog: accepts header text, JSON export or netscape file."""
        p = self.palette
        dialog = tk.Toplevel(self.root)
        dialog.title("Add archive.org cookie")
        dialog.configure(bg=p["panel"])
        dialog.geometry("700x420")
        dialog.transient(self.root)
        dialog.grab_set()

        tk.Label(
            dialog,
            text="Paste cookies from Cookie-Editor (Export → JSON) or a 'Cookie:' header.\n"
                 "Kept on this machine only, in a private file.",
            bg=p["panel"], fg=p["muted"], font=(UI_FONT, 9), justify="left",
        ).pack(anchor="w", padx=16, pady=(14, 8))

        text = tk.Text(dialog, bg=p["bg"], fg=p["fg"], insertbackground=p["fg"],
                       relief="flat", font=("Consolas", 9), wrap="none", padx=10, pady=10,
                       highlightthickness=1, highlightbackground=p["line"],
                       highlightcolor=p["accent"])
        text.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        text.focus_set()

        status = tk.Label(dialog, text="", bg=p["panel"], fg=p["err"],
                          font=(UI_FONT, 9), anchor="w")
        status.pack(anchor="w", padx=16)

        buttons = tk.Frame(dialog, bg=p["panel"])
        buttons.pack(fill="x", padx=16, pady=(6, 14))

        def save() -> None:
            raw = text.get("1.0", "end").strip()
            if not raw:
                status.configure(text="Nothing pasted.")
                return
            try:
                path = cookies.save_raw(raw)
            except cookies.CookieError as exc:
                status.configure(text=f"Could not parse: {exc}", fg=p["err"])
                return
            info = cookies.status(path)
            if not info["logged_in"]:
                status.configure(
                    text="Saved, but archive.org login cookies were not found in that text.",
                    fg=p["warn"])
                return
            dialog.destroy()
            self.refresh_header()
            self.set_status("Cookie saved - links will now download with your session.")

        def browse() -> None:
            chosen = filedialog.askopenfilename(
                parent=dialog, title="Choose a cookie file",
                filetypes=[("Cookie files", "*.json *.txt"), ("All files", "*.*")])
            if not chosen:
                return
            try:
                raw = open(chosen, encoding="utf-8", errors="replace").read()
            except OSError as exc:
                status.configure(text=str(exc), fg=p["err"])
                return
            text.delete("1.0", "end")
            text.insert("1.0", raw)

        ttk.Button(buttons, text="Import file…", command=browse).pack(side="left")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=save).pack(
            side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(
            side="right", padx=(0, 8))

    # -- index build --------------------------------------------------------

    def _append_log(self, message: str) -> None:
        self._log_queue.put(message)

    def start_build(self) -> None:
        if self._build_thread and self._build_thread.is_alive():
            self.set_status("An index build is already running.")
            return
        if self.db.count() > 0 and not messagebox.askyesno(
            "Refresh catalog?",
            "Re-scrape every letter folder from archive.org?\n\n"
            "Takes about a minute (rate-limited). Existing entries are updated "
            "and new games are added.",
        ):
            self.set_status("Refresh cancelled - keeping the current catalog.")
            return

        self._build_stop.clear()
        self.refresh_btn.configure(state="disabled")
        self.progress.pack(side="right", padx=(10, 0), before=self.stats_var)
        self.progress.configure(value=0, maximum=26)
        self.set_status("Building catalog from archive.org (~2 s per folder)…")

        def worker() -> None:
            try:
                report = build_index(
                    config=self.config, log=self._append_log,
                    should_stop=self._build_stop.is_set,
                )
                self._append_log(f"__done__{report.summary()}")
            except Exception as exc:  # noqa: BLE001
                self._append_log(f"__error__{exc}")

        self._build_thread = threading.Thread(target=worker, daemon=True, name="indexer")
        self._build_thread.start()

    def _drain_log_queue(self) -> None:
        try:
            while True:
                message = self._log_queue.get_nowait()
                if message.startswith("__done__"):
                    self._finish_build(message[len("__done__"):])
                    continue
                if message.startswith("__error__"):
                    self._finish_build(None, error=message[len("__error__"):])
                    continue
                self.set_status(message)
                try:
                    self.progress.step(1)
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        self.root.after(120, self._drain_log_queue)

    def _finish_build(self, summary: str | None, error: str | None = None) -> None:
        self.refresh_btn.configure(state="normal")
        self.progress.pack_forget()
        self.refresh_header()
        self.populate(self.search_var.get())
        if error:
            self.set_status(f"Build failed: {error}", error=True)
        else:
            self.set_status(f"Catalog ready - {summary or 'done'}")

    def on_close(self) -> None:
        self._build_stop.set()
        try:
            self.config.save()
        except OSError:
            pass
        try:
            self.db.close()
        except Exception:  # noqa: BLE001
            pass
        self.root.destroy()


def run(config: Config | None = None) -> int:
    """Launch the desktop UI (blocking)."""
    config = config or Config()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError(f"cannot open a window: {exc}") from exc
    app = App(root, config=config)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
    return 0
