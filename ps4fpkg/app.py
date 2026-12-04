"""Component C - the desktop UI.

Layout::

    +--------------------------------------------------------------+
    | [ search games...            ]  [x] letter  [theme]  [Index] |
    |--------------------------------------------------------------|
    |  TITLE                          SIZE    REGION  VER  LETTER  |
    |  ...                                                         |
    |--------------------------------------------------------------|
    |  selected game details                                       |
    |  [ direct link ................................................][Copy]
    |  [ curl command ..............................................][Copy]
    |  [ Copy link ] [Copy command] [Copy cookie] [Open page]        |
    +--------------------------------------------------------------+
    | cookies: logged in | 812 games | built 2026-12-04 17:40      |
    +--------------------------------------------------------------+

Enter / double-click copies the direct link to the clipboard, which is what
jDownloader and Free Download Manager want pasted into "Add URL".
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from . import commands, cookies, search
from .archive_client import ArchiveClient
from .config import Config
from .database import Database
from .indexer import build_index
from .utils import copy_to_clipboard, format_size, format_ts


# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------

DARK = {
    "bg": "#14161b",
    "panel": "#1b1e24",
    "panel2": "#22262e",
    "fg": "#e6e8ec",
    "muted": "#8b919d",
    "accent": "#4f9d69",
    "accent_hover": "#5cb37a",
    "select": "#2c3a31",
    "line": "#2a2f38",
    "warn": "#d9a441",
    "err": "#d9534f",
}

LIGHT = {
    "bg": "#f6f7f9",
    "panel": "#ffffff",
    "panel2": "#eef0f4",
    "fg": "#1d2026",
    "muted": "#6b7280",
    "accent": "#2f7d4f",
    "accent_hover": "#3a9660",
    "select": "#d9ece0",
    "line": "#d7dbe2",
    "warn": "#a86a00",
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
        self.last_copied: str = ""

        self.root.title("PS4 FPKG Catalog")
        self.root.geometry("1080x720")
        self.root.minsize(820, 560)
        self.root.configure(bg=self.palette["bg"])

        self._build_styles()
        self._build_widgets()
        self._bind_keys()
        self.refresh_header()
        self.populate("")
        self.root.after(150, self._drain_log_queue)

    # -- appearance ---------------------------------------------------------

    def _build_styles(self) -> None:
        p = self.palette
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=p["bg"], foreground=p["fg"],
                        fieldbackground=p["panel2"], bordercolor=p["line"])
        style.configure("TFrame", background=p["bg"])
        style.configure("Panel.TFrame", background=p["panel"])
        style.configure("TLabel", background=p["bg"], foreground=p["fg"])
        style.configure("Muted.TLabel", background=p["bg"], foreground=p["muted"])
        style.configure("Status.TLabel", background=p["panel"], foreground=p["muted"])
        style.configure("Section.TLabel", background=p["panel"], foreground=p["muted"],
                        font=("Segoe UI", 9, "bold"))
        style.configure("TButton", background=p["panel2"], foreground=p["fg"],
                        bordercolor=p["line"], focuscolor=p["accent"], padding=(10, 6))
        style.map("TButton",
                  background=[("active", p["panel2"]), ("disabled", p["panel"])],
                  foreground=[("disabled", p["muted"])])
        style.configure("Accent.TButton", background=p["accent"], foreground="#ffffff",
                        bordercolor=p["accent"], padding=(14, 7),
                        font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", p["accent_hover"])])
        style.configure("TEntry", fieldbackground=p["panel2"], foreground=p["fg"],
                        insertcolor=p["fg"], bordercolor=p["line"], padding=8)
        # The clam theme draws readonly comboboxes white-on-light-grey, which
        # makes the selected value invisible on this dark palette.
        style.configure("TCombobox", fieldbackground=p["panel2"], background=p["panel2"],
                        foreground=p["fg"], arrowcolor=p["muted"], bordercolor=p["line"])
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", p["panel2"]), ("active", p["panel2"])],
            foreground=[("readonly", p["fg"]), ("active", p["fg"])],
            selectbackground=[("readonly", p["panel2"])],
            selectforeground=[("readonly", p["fg"])],
        )
        # Dropdown list itself (classic Tk option database, not ttk styling).
        self.root.option_add("*TCombobox*Listbox.background", p["panel2"])
        self.root.option_add("*TCombobox*Listbox.foreground", p["fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", p["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        style.configure("Treeview", background=p["panel"], fieldbackground=p["panel"],
                        foreground=p["fg"], rowheight=26, borderwidth=0)
        style.configure("Treeview.Heading", background=p["panel2"], foreground=p["muted"],
                        relief="flat", font=("Segoe UI", 9, "bold"))
        style.map("Treeview",
                  background=[("selected", p["select"])],
                  foreground=[("selected", p["fg"])])
        style.map("Treeview.Heading", background=[("active", p["panel2"])])
        style.configure("Vertical.TScrollbar", background=p["panel2"], troughcolor=p["bg"],
                        bordercolor=p["bg"], arrowcolor=p["muted"])
        style.configure("TProgressbar", background=p["accent"], troughcolor=p["panel2"],
                        bordercolor=p["panel2"])

    # -- widgets ------------------------------------------------------------

    def _build_widgets(self) -> None:
        p = self.palette
        root = self.root

        # Header: search + index controls
        header = ttk.Frame(root, padding=(16, 14, 16, 8))
        header.pack(fill="x")
        top_row = ttk.Frame(header)
        top_row.pack(fill="x")
        self.search_var = tk.StringVar()
        entry = ttk.Entry(top_row, textvariable=self.search_var, font=("Segoe UI", 14))
        entry.pack(side="left", fill="x", expand=True)
        entry.insert(0, "")
        self.search_entry = entry
        self.search_var.trace_add("write", lambda *_: self._on_typing())
        entry.bind("<Escape>", lambda _e: self._clear_search())
        entry.focus_set()

        self.letter_var = tk.StringVar(value="all")
        self.letter_combo = ttk.Combobox(top_row, textvariable=self.letter_var, width=6,
                                         state="readonly", values=["all"])
        self.letter_combo.pack(side="left", padx=(10, 0))
        self.letter_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_typing(immediate=True))

        self.index_btn = ttk.Button(top_row, text="Index / Refresh", command=self.start_build)
        self.index_btn.pack(side="left", padx=(10, 0))

        # First-run banner: links 401 until a session cookie is stored. Lives
        # inside the header so it sits directly under the search box.
        self.cookie_banner = tk.Frame(header, bg=p["warn"])
        self.cookie_banner_label = tk.Label(
            self.cookie_banner,
            text="No archive.org cookie saved — links will copy, but downloads return 401.",
            bg=p["warn"], fg="#1b1b1b", font=("Segoe UI", 9), anchor="w", padx=12, pady=5,
        )
        self.cookie_banner_label.pack(side="left", fill="x", expand=True)
        tk.Button(
            self.cookie_banner, text="Add cookie", command=self.ask_cookie,
            bg=p["panel"], fg=p["fg"], relief="flat", font=("Segoe UI", 9, "bold"),
            padx=10, pady=3, cursor="hand2", activebackground=p["accent"],
        ).pack(side="right", padx=(0, 8), pady=4)

        # Results table
        mid = ttk.Frame(root, padding=(16, 0, 16, 0))
        mid.pack(fill="both", expand=True)
        columns = ("title", "size", "region", "version", "letter")
        self.tree = ttk.Treeview(mid, columns=columns, show="headings", selectmode="browse")
        widths = {"title": 520, "size": 100, "region": 70, "version": 70, "letter": 60}
        labels = {"title": "Game", "size": "Size", "region": "Region",
                  "version": "Version", "letter": "Folder"}
        for col in columns:
            self.tree.heading(col, text=labels[col])
            anchor = "w" if col == "title" else "center"
            self.tree.column(col, width=widths[col], anchor=anchor,
                             stretch=(col == "title"))
        scroll = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())
        self.tree.bind("<Double-1>", lambda _e: self.copy_link())
        self.tree.bind("<Return>", lambda _e: self.copy_link())

        # Details panel
        details = ttk.Frame(root, padding=(16, 10, 16, 6))
        details.pack(fill="x")
        panel = ttk.Frame(details, style="Panel.TFrame", padding=12)
        panel.pack(fill="x")
        panel.configure(borderwidth=0)

        self.title_label = tk.Label(panel, text="Search a game, then copy its link.",
                                    bg=p["panel"], fg=p["fg"],
                                    font=("Segoe UI", 12, "bold"), anchor="w")
        self.title_label.pack(fill="x")
        self.meta_label = tk.Label(panel, text="", bg=p["panel"], fg=p["muted"],
                                   font=("Segoe UI", 9), anchor="w", justify="left")
        self.meta_label.pack(fill="x", pady=(2, 8))

        # Direct link row
        row1 = ttk.Frame(panel, style="Panel.TFrame")
        row1.pack(fill="x", pady=(0, 6))
        ttk.Label(row1, text="Link", style="Section.TLabel", width=6).pack(side="left")
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(row1, textvariable=self.url_var, state="readonly")
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(row1, text="Copy", command=self.copy_link).pack(side="left")

        # Download-command row
        row2 = ttk.Frame(panel, style="Panel.TFrame")
        row2.pack(fill="x", pady=(0, 6))
        ttk.Label(row2, text="Cmd", style="Section.TLabel", width=6).pack(side="left")
        self.cmd_var = tk.StringVar()
        self.cmd_entry = ttk.Entry(row2, textvariable=self.cmd_var, state="readonly")
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(row2, text="Copy", command=self.copy_command).pack(side="left")

        # Actions
        actions = ttk.Frame(panel, style="Panel.TFrame")
        actions.pack(fill="x", pady=(6, 0))
        self.copy_btn = ttk.Button(actions, text="Copy link  (Enter)", style="Accent.TButton",
                                   command=self.copy_link)
        self.copy_btn.pack(side="left")
        ttk.Button(actions, text="Copy command", command=self.copy_command).pack(
            side="left", padx=(8, 0))
        ttk.Button(actions, text="Copy cookie for download manager",
                   command=self.copy_cookie).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="Open archive.org page", command=self.open_page).pack(
            side="left", padx=(8, 0))

        self.format_var = tk.StringVar(value=str(self.config["link_format"]))
        fmt = ttk.Combobox(actions, textvariable=self.format_var, width=10,
                           state="readonly", values=list(commands.FORMATS))
        fmt.pack(side="right")
        ttk.Label(actions, text="Command style", style="Section.TLabel").pack(
            side="right", padx=(0, 8))
        fmt.bind("<<ComboboxSelected>>", lambda _e: self._on_format_change())

        # Status bar
        status = ttk.Frame(root, padding=(16, 6, 16, 10))
        status.pack(fill="x")
        self.status_var = tk.StringVar(value="")
        self.status_label = ttk.Label(status, textvariable=self.status_var,
                                      style="Status.TLabel")
        self.status_label.pack(side="left")

        self.progress = ttk.Progressbar(status, mode="determinate", length=220)
        self.progress.pack(side="right", padx=(10, 0))
        self.progress.pack_forget()

        self.stats_var = tk.StringVar(value="")
        ttk.Label(status, textvariable=self.stats_var, style="Status.TLabel").pack(
            side="right", padx=(0, 12))

    def _bind_keys(self) -> None:
        self.root.bind("<Control-f>", lambda _e: self._focus_search())
        self.root.bind("<Control-k>", lambda _e: self._focus_search())
        self.root.bind("<Control-c>", lambda _e: self.copy_link())
        self.root.bind("<F5>", lambda _e: self.start_build())

    # -- data flow ----------------------------------------------------------

    def _focus_search(self) -> None:
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    def _clear_search(self) -> None:
        self.search_var.set("")
        self.search_entry.focus_set()

    def _on_typing(self, immediate: bool = False) -> None:
        if self._after_id:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        delay = 0 if immediate else 120
        self._after_id = self.root.after(delay, lambda: self.populate(self.search_var.get()))

    def populate(self, query: str) -> None:
        query = query or ""
        letter_choice = self.letter_var.get()
        letter = None if letter_choice in ("", "all") else letter_choice
        try:
            result = search.search(self.db, query, limit=400, letter=letter)
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"search failed: {exc}", error=True)
            return

        self._rows = list(result.rows)
        self._selected_index = None
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self._rows):
            self.tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    row["title"],
                    format_size(row["size"]) if row["size"] else "?",
                    row["region"],
                    row["version"],
                    row["letter"].upper(),
                ),
            )

        if self._rows:
            self.tree.selection_set("0")
            self.tree.focus("0")
            self._on_select()
        else:
            self._show_placeholder(
                "No games indexed yet. Click “Index / Refresh” to build the catalog."
                if self.db.count() == 0
                else f"No match for “{query}”."
            )

        noun = "game" if result.total == 1 else "games"
        if query:
            self.set_status(f"{result.total} {noun} matching “{query}”")
        else:
            self.set_status(f"{result.total} {noun} in catalog")
        if letter:
            self.letter_combo.set(letter_choice)

    def _show_placeholder(self, text: str) -> None:
        p = self.palette
        self._selected_index = None
        self.title_label.configure(text=text)
        self.meta_label.configure(text="")
        self.url_var.set("")
        self.cmd_var.set("")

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

        title = row["title"] or row["filename"]
        self.title_label.configure(text=f"{title}   ·   {format_size(row['size'])}")

        bits = [f"Folder {row['letter'].upper()}"]
        if row["region"]:
            bits.append(row["region"])
        if row["language"]:
            bits.append(row["language"])
        if row["version"]:
            bits.append(f"v{row['version']}" if not row["version"].lower().startswith("v")
                        else row["version"])
        if row["mtime"]:
            bits.append(f"modified {format_ts(row['mtime'])}")
        bits.append(row["filename"])
        self.meta_label.configure(text="   ·   ".join(bits))

        self.url_var.set(row["download_url"])
        self.cmd_var.set(self._build_command(row))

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

    # -- clipboard actions ---------------------------------------------------

    def _selected_row(self):
        if self._selected_index is None or self._selected_index >= len(self._rows):
            return None
        return self._rows[self._selected_index]

    def copy_link(self) -> None:
        row = self._selected_row()
        if row is None:
            self.set_status("Nothing selected - search and click a game first.", error=True)
            return
        url = row["download_url"]
        if copy_to_clipboard(url):
            self.last_copied = url
            self.set_status("Link copied - paste it into jDownloader / FDM → Add URL.")
        else:
            self.set_status("Could not access the clipboard; select the link field and Ctrl+C.",
                            error=True)

    def copy_command(self) -> None:
        row = self._selected_row()
        if row is None:
            self.set_status("Nothing selected.", error=True)
            return
        text = self._build_command(row)
        if copy_to_clipboard(text):
            self.set_status("Download command copied.")
        else:
            self.set_status("Could not access the clipboard.", error=True)

    def copy_cookie(self) -> None:
        jar = cookies.load_cookies_optional()
        if not jar:
            self.set_status("No cookie saved yet - add one with: ps4fpkg cookies paste", error=True)
            return
        header = "; ".join(f"{name}={value}" for name, value in cookies.cookie_dict(jar).items())
        if copy_to_clipboard(header):
            self.set_status(
                "Cookie header copied. In jDownloader: Settings → Basic → 'Cookies' / "
                "paste into the site cookie field. In FDM: Settings → Network → Cookies."
            )
        else:
            self.set_status("Could not access the clipboard.", error=True)

    def open_page(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        url = f"https://archive.org/details/{row['item']}"
        try:
            import webbrowser

            webbrowser.open(url)
            self.set_status("Opened archive.org details page in your browser.")
        except Exception:  # noqa: BLE001
            self.set_status(url)

    # -- status -------------------------------------------------------------

    def set_status(self, text: str, *, error: bool = False) -> None:
        self.status_var.set(text)
        try:
            self.status_label.configure(foreground=self.palette["err" if error else "muted"])
        except tk.TclError:
            pass

    def refresh_header(self) -> None:
        info = search.stats(self.db)
        letters = ["all"] + [ch.upper() for ch in info["letters"]]
        self.letter_combo.configure(values=letters)
        if self.letter_var.get() not in letters:
            self.letter_var.set("all")

        jar = cookies.status()
        if jar["error"]:
            cookie_txt = "cookie file unreadable"
        elif jar["logged_in"]:
            cookie_txt = "cookie: logged in"
        elif jar["exists"]:
            cookie_txt = "cookie: incomplete"
        else:
            cookie_txt = "cookie: none"

        built = format_ts(info["last_built"]) if info["last_built"] else "never"
        self.stats_var.set(
            f"{cookie_txt}   ·   {info['games']} games   ·   "
            f"{format_size(info['size_bytes'])}   ·   built {built}"
        )
        # Show the "add a cookie" banner only while downloads would fail.
        self._update_cookie_banner()

    def _update_cookie_banner(self) -> None:
        info = cookies.status()
        if info["logged_in"]:
            self.cookie_banner.pack_forget()
        elif not self.cookie_banner.winfo_manager():
            self.cookie_banner.pack(fill="x", pady=(8, 0))

    def ask_cookie(self) -> None:
        """Paste-a-cookie dialog: accepts header text, JSON export or netscape file."""
        p = self.palette
        dialog = tk.Toplevel(self.root)
        dialog.title("Add archive.org cookie")
        dialog.configure(bg=p["panel"])
        dialog.geometry("720x420")
        dialog.transient(self.root)
        dialog.grab_set()

        tk.Label(
            dialog,
            text="Paste cookies from Cookie-Editor (Export → JSON) or a 'Cookie:' header.\n"
                 "It stays on this machine, in a private file.",
            bg=p["panel"], fg=p["muted"], font=("Segoe UI", 9), justify="left",
        ).pack(anchor="w", padx=14, pady=(12, 6))

        text = tk.Text(dialog, bg=p["bg"], fg=p["fg"], insertbackground=p["fg"],
                       relief="flat", font=("Consolas", 9), wrap="none", padx=8, pady=8)
        text.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        text.focus_set()

        status = tk.Label(dialog, text="", bg=p["panel"], fg=p["err"], font=("Segoe UI", 9))
        status.pack(anchor="w", padx=14)

        buttons = tk.Frame(dialog, bg=p["panel"])
        buttons.pack(fill="x", padx=14, pady=(4, 12))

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
                    fg=p["warn"],
                )
                return
            dialog.destroy()
            self.refresh_header()
            self.set_status("Cookie saved — links will now download with your session.")

        def browse() -> None:
            from tkinter import filedialog

            chosen = filedialog.askopenfilename(
                parent=dialog,
                title="Choose a cookie file",
                filetypes=[("Cookie files", "*.json *.txt"), ("All files", "*.*")],
            )
            if not chosen:
                return
            try:
                from pathlib import Path

                raw = Path(chosen).read_text(encoding="utf-8", errors="replace")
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
            self.set_status("Index build already running.")
            return
        if self.db.count() > 0 and not messagebox.askyesno(
            "Refresh index?",
            "Re-scrape all letters from archive.org?\n\n"
            "This takes about a minute (rate-limited) and updates existing entries. "
            "New games are picked up automatically.",
        ):
            self.set_status("Refresh cancelled - existing index kept.")
            return

        self._build_stop.clear()
        self.progress.pack(side="right", padx=(10, 0))
        self.progress.configure(value=0, maximum=26)
        self.index_btn.configure(state="disabled")
        self.set_status("Building index from archive.org (politely, ~2 s per letter)...")

        def worker() -> None:
            try:
                report = build_index(
                    config=self.config,
                    log=self._append_log,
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
        self.root.after(150, self._drain_log_queue)

    def _finish_build(self, summary: str | None, error: str | None = None) -> None:
        self.index_btn.configure(state="normal")
        self.progress.pack_forget()
        self.refresh_header()
        self.populate(self.search_var.get())
        if error:
            self.set_status(f"Index build failed: {error}", error=True)
        else:
            self.set_status(f"Index ready — {summary or 'done'}")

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
