import os
import sys
import json
import queue
import signal
import shutil
import time
import threading
import subprocess
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from datetime import datetime

# ============================================================
# Theme: Liquid Glass + Cyberpunk
# ============================================================
BG           = "#05070f"
BG_TOP       = "#0a1030"
BG_BOTTOM    = "#170a2e"
GLASS        = "#0c1426"
GLASS_ALT    = "#16233d"
GLASS_HOVER  = "#1e3355"
SHINE        = "#1f4a6b"
TEXT         = "#e8f3ff"
MUTED        = "#7f95b3"
ACCENT       = "#00e5ff"
ACCENT_HOVER = "#7ff3ff"
ACCENT_2     = "#ff2bd6"
ACCENT_TEXT  = "#031018"
SUCCESS      = "#39ff88"
ERROR        = "#ff4d6d"
WARNING      = "#ffd166"
BORDER       = "#1b3554"
BORDER_HI    = "#2de2ff"
ENTRY_BG     = "#070d1a"
DISABLED_BG  = "#121a29"
DISABLED_FG  = "#4f5f78"

FONT         = ("Segoe UI", 10)
FONT_BOLD    = ("Segoe UI", 10, "bold")
FONT_SMALL   = ("Segoe UI", 9)
FONT_TINY    = ("Segoe UI", 8)
FONT_MONO    = ("Consolas", 9)

CONFIG_FILE = Path.home() / ".app_builder_gui.json"

# Modules that are rarely needed in a packaged app.
# Excluding them lowers exe size and start time.
LIGHT_EXCLUDES = (
    "test",
    "unittest",
    "pydoc",
    "doctest",
    "idlelib",
    "lib2to3",
    "ensurepip",
    "venv",
)


# ============================================================
# Color & Drawing Helpers
# ============================================================
def _hex_to_rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def blend(c1, c2, t):
    """Mix two hex colors. t=0 gives c1, t=1 gives c2."""
    a = _hex_to_rgb(c1)
    b = _hex_to_rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))


def draw_gradient(canvas, top, bottom, tag):
    width = max(canvas.winfo_width(), 1)
    height = max(canvas.winfo_height(), 1)
    for y in range(height):
        canvas.create_line(
            0, y, width, y,
            fill=blend(top, bottom, y / max(height - 1, 1)),
            tags=tag,
        )


def draw_glow(canvas, cx, cy, rx, ry, color, base, steps, tag):
    """Soft glow made of nested ovals."""
    for i in range(steps, 0, -1):
        t = i / steps
        canvas.create_oval(
            cx - rx * t, cy - ry * t, cx + rx * t, cy + ry * t,
            fill=blend(color, base, t),
            outline="",
            tags=tag,
        )


# ============================================================
# Clipboard Helper
# ============================================================
def _copy_windows(text):
    """Copy text to the Windows clipboard with the Win32 API."""
    import ctypes
    from ctypes import wintypes

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.restype = wintypes.BOOL

    data = text.encode("utf-16-le") + b"\x00\x00"
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise OSError("GlobalAlloc failed")

    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        raise OSError("GlobalLock failed")
    try:
        ctypes.memmove(ptr, data, len(data))
    finally:
        kernel32.GlobalUnlock(handle)

    opened = False
    for _ in range(5):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.02)
    if not opened:
        kernel32.GlobalFree(handle)
        raise OSError("OpenClipboard failed")

    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            raise OSError("SetClipboardData failed")
        handle = None  # The clipboard now owns the memory.
    finally:
        user32.CloseClipboard()
        if handle:
            kernel32.GlobalFree(handle)


def copy_to_clipboard(widget, text):
    """Copy text to the system clipboard. Returns True on success."""
    if sys.platform == "win32":
        try:
            _copy_windows(text)
            return True
        except Exception:
            pass
    try:
        widget.clipboard_clear()
        widget.clipboard_append(text)
        widget.update_idletasks()
        return True
    except Exception:
        return False


# ============================================================
# Build Command Helper
# ============================================================
def sanitize_name(raw, fallback):
    name = re.sub(r'[\\/*?:"<>|]', "", raw or "").strip()
    return name or fallback


def build_pyinstaller_args(script_path, custom_name, opts, temp_dist, temp_build, upx_dir=None):
    """Return the PyInstaller command line for the given options."""
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        f"--name={custom_name}",
        f"--workpath={temp_build}",
        f"--distpath={temp_dist}",
        f"--specpath={Path(script_path).parent}",
        "--onefile" if opts.get("onefile", True) else "--onedir",
    ]

    if opts.get("windowed"):
        cmd.append("--windowed")

    if opts.get("optimize", True):
        cmd.append("--optimize=2")
        for mod in LIGHT_EXCLUDES:
            cmd.append(f"--exclude-module={mod}")
        if sys.platform != "win32":
            cmd.append("--strip")

    if opts.get("upx"):
        if upx_dir:
            cmd.append(f"--upx-dir={upx_dir}")
    else:
        cmd.append("--noupx")

    icon_path = opts.get("icon_path")
    if icon_path and os.path.exists(icon_path):
        cmd.append(f"--icon={icon_path}")

    add_data = (opts.get("add_data") or "").strip()
    if add_data:
        # Entries use | or newline. Inside one entry, ; separates SOURCE;DEST.
        for entry in re.split(r"[|\r\n]+", add_data):
            entry = entry.strip()
            if entry:
                cmd.append(f"--add-data={entry}")

    hidden = (opts.get("hidden_imports") or "").strip()
    if hidden:
        for mod in hidden.replace(";", ",").split(","):
            mod = mod.strip()
            if mod:
                cmd.append(f"--hidden-import={mod}")

    cmd.append(script_path)
    return cmd


# ============================================================
# Config Persistence
# ============================================================
def load_config():
    defaults = {
        "recent": [],
        "geometry": "980x780",
        "output_dest": "portables",  # "portables" or "same_folder"
        "onefile": True,
        "windowed": False,
        "upx": False,
        "optimize": True,
        "auto_run": True,
        "install_deps": True,
        "custom_name": "",
        "add_data": "",
        "hidden_imports": "",
    }
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                defaults.update(data)
        except Exception:
            pass
    return defaults


def save_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# ============================================================
# Main Application GUI
# ============================================================
class AppBuilderGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()

        self.title("ByteForge - PY to EXE")
        self.geometry(self.cfg.get("geometry", "980x780"))
        self.minsize(880, 660)
        self.configure(bg=BG)

        self.log_queue = queue.Queue()
        self.build_process = None
        self.is_building = False
        self.cancel_requested = False
        self.last_exe_path = None

        # Form variables
        self.script_path_var    = tk.StringVar()
        self.icon_path_var      = tk.StringVar()
        self.output_dest_var    = tk.StringVar(value=self.cfg.get("output_dest", "portables"))
        self.custom_name_var    = tk.StringVar(value=self.cfg.get("custom_name", ""))
        self.add_data_var       = tk.StringVar(value=self.cfg.get("add_data", ""))
        self.hidden_imports_var = tk.StringVar(value=self.cfg.get("hidden_imports", ""))

        self.auto_run_var       = tk.BooleanVar(value=self.cfg.get("auto_run", True))
        self.install_deps_var   = tk.BooleanVar(value=self.cfg.get("install_deps", True))
        self.onefile_var        = tk.BooleanVar(value=self.cfg.get("onefile", True))
        self.windowed_var       = tk.BooleanVar(value=self.cfg.get("windowed", False))
        self.upx_var            = tk.BooleanVar(value=self.cfg.get("upx", False))
        self.optimize_var       = tk.BooleanVar(value=self.cfg.get("optimize", True))
        self.autoscroll_var     = tk.BooleanVar(value=True)
        self.status_var         = tk.StringVar(value="Ready")

        self._build_ui()
        self.after(50, self._process_log_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ----------------------------------------------------------
    # Glass Card Helper
    # ----------------------------------------------------------
    def _glass_card(self, parent, edge=BORDER):
        """Return (outer, content). Pack outer; put widgets in content."""
        outer = tk.Frame(parent, bg=edge)
        body = tk.Frame(outer, bg=GLASS)
        body.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Frame(body, bg=SHINE, height=1).pack(fill="x", side="top")
        content = tk.Frame(body, bg=GLASS)
        content.pack(fill="both", expand=True)
        return outer, content

    # ----------------------------------------------------------
    # UI Layout
    # ----------------------------------------------------------
    def _build_ui(self):
        self._configure_ttk()

        root = tk.Frame(self, bg=BG)
        root.pack(fill="both", expand=True, padx=14, pady=12)

        # Neon gradient header
        self.header_canvas = tk.Canvas(
            root, height=76, bg=BG_TOP, highlightthickness=0, bd=0,
        )
        self.header_canvas.pack(fill="x", pady=(0, 10))
        self.header_canvas.bind("<Configure>", self._draw_header)
        self._draw_header()

        # Configuration card
        card_outer, inner = self._glass_card(root)
        card_outer.pack(fill="x", expand=False, pady=(0, 10))
        inner_pad = tk.Frame(inner, bg=GLASS)
        inner_pad.pack(fill="x", padx=16, pady=12)

        self._build_script_row(inner_pad)

        self._path_row(
            inner_pad,
            "Icon (.ico)",
            self.icon_path_var,
            self.browse_icon,
            "Select an optional icon file",
        )

        # Destination & flags
        settings_bar = tk.Frame(inner_pad, bg=GLASS)
        settings_bar.pack(fill="x", pady=(2, 6))

        tk.Label(settings_bar, text="Save to:", bg=GLASS, fg=ACCENT, font=FONT_BOLD).pack(
            side="left", padx=(0, 8)
        )
        self._radio(settings_bar, self.output_dest_var, "portables", "portables/ folder")
        self._radio(settings_bar, self.output_dest_var, "same_folder", "Same folder as script")

        tk.Frame(settings_bar, width=1, bg=BORDER).pack(side="left", fill="y", padx=10, pady=2)
        self._checkbox(settings_bar, self.install_deps_var, "Install requirements.txt")
        self._checkbox(settings_bar, self.auto_run_var, "Auto-run on success")

        # PyInstaller options
        adv_bar = tk.Frame(inner_pad, bg=GLASS)
        adv_bar.pack(fill="x", pady=(2, 6))

        tk.Label(adv_bar, text="Mode:", bg=GLASS, fg=ACCENT, font=FONT_BOLD).pack(
            side="left", padx=(0, 8)
        )
        self._checkbox(adv_bar, self.onefile_var, "Single File (--onefile)")
        self._checkbox(adv_bar, self.windowed_var, "No Console (--windowed)")
        self._checkbox(adv_bar, self.upx_var, "UPX Compress")
        self._checkbox(adv_bar, self.optimize_var, "Light & Fast (--optimize=2)")

        # Compact 2-column inputs
        inputs_grid = tk.Frame(inner_pad, bg=GLASS)
        inputs_grid.pack(fill="x", pady=(2, 6))

        col1 = tk.Frame(inputs_grid, bg=GLASS)
        col1.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._field(col1, "EXE Name:", self.custom_name_var, width=11)
        self._field(col1, "Add Data:", self.add_data_var, width=11)

        col2 = tk.Frame(inputs_grid, bg=GLASS)
        col2.pack(side="left", fill="x", expand=True, padx=(8, 0))

        self._field(col2, "Hidden Imports:", self.hidden_imports_var, width=14)

        r_hint = tk.Frame(col2, bg=GLASS)
        r_hint.pack(fill="x", pady=2)
        tk.Label(
            r_hint,
            text="Tip: imports: a, b  ·  data: src;dest | src2;dest2",
            bg=GLASS,
            fg=MUTED,
            font=FONT_TINY,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        # Action buttons
        actions = tk.Frame(inner_pad, bg=GLASS)
        actions.pack(fill="x", pady=(8, 0))

        self.build_btn = self._button(actions, "Build Executable", self.start_build, accent=True)
        self.build_btn.pack(side="left")

        self.cancel_btn = self._button(actions, "Cancel", self.cancel_build, accent=False)
        self.cancel_btn.pack(side="left", padx=(8, 0))
        self.cancel_btn.configure(state="disabled")

        self._button(actions, "Open Output Folder", self.open_output, accent=False).pack(
            side="left", padx=(8, 0)
        )
        self._button(actions, "Copy EXE Path", self.copy_exe_path, accent=False).pack(
            side="left", padx=(8, 0)
        )

        # Progress bar
        prog_frame = tk.Frame(inner_pad, bg=GLASS)
        prog_frame.pack(fill="x", pady=(10, 0))

        self.progress = ttk.Progressbar(
            prog_frame, mode="determinate", maximum=100, style="Cyber.Horizontal.TProgressbar"
        )
        self.progress.pack(side="left", fill="x", expand=True)

        tk.Label(
            prog_frame, textvariable=self.status_var, bg=GLASS, fg=ACCENT_2, font=FONT_SMALL
        ).pack(side="left", padx=(10, 0))

        # Log card (fills remaining space)
        log_card, log_content = self._glass_card(root)
        log_card.pack(fill="both", expand=True)

        log_header = tk.Frame(log_content, bg=GLASS)
        log_header.pack(fill="x", padx=12, pady=(8, 4))

        tk.Label(
            log_header, text="BUILD OUTPUT & DIAGNOSTICS", bg=GLASS, fg=ACCENT, font=FONT_BOLD
        ).pack(side="left")

        self._button(log_header, "Clear Log", self.clear_log, accent=False, small=True).pack(
            side="right", padx=(4, 0)
        )
        self._button(log_header, "Copy Log", self.copy_log, accent=False, small=True).pack(
            side="right", padx=(4, 0)
        )
        self._checkbox(log_header, self.autoscroll_var, "Auto-scroll").pack(
            side="right", padx=(10, 4)
        )

        log_body = tk.Frame(log_content, bg=ENTRY_BG)
        log_body.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        scrollbar = ttk.Scrollbar(
            log_body, orient="vertical", style="Cyber.Vertical.TScrollbar"
        )
        scrollbar.pack(side="right", fill="y")

        self.log_text = tk.Text(
            log_body,
            bg=ENTRY_BG,
            fg=TEXT,
            insertbackground=ACCENT,
            selectbackground="#0e3a52",
            selectforeground=TEXT,
            relief="flat",
            highlightthickness=0,
            font=FONT_MONO,
            wrap="word",
            padx=10,
            pady=8,
            yscrollcommand=scrollbar.set,
        )
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.log_text.yview)

        self.log_text.tag_configure("info", foreground=TEXT)
        self.log_text.tag_configure("muted", foreground=MUTED)
        self.log_text.tag_configure("success", foreground=SUCCESS)
        self.log_text.tag_configure("error", foreground=ERROR)
        self.log_text.tag_configure("warning", foreground=WARNING)
        self.log_text.tag_configure("cmd", foreground=ACCENT)

        self._log("Ready. Select a target Python script and click Build Executable.", "muted")

    def _configure_ttk(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Cyber.Horizontal.TProgressbar",
            troughcolor=ENTRY_BG,
            background=ACCENT,
            bordercolor=BORDER,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=8,
        )
        style.configure(
            "Cyber.Vertical.TScrollbar",
            troughcolor=ENTRY_BG,
            background=GLASS_ALT,
            bordercolor=ENTRY_BG,
            arrowcolor=ACCENT,
            lightcolor=GLASS_ALT,
            darkcolor=GLASS_ALT,
            gripcount=0,
        )
        style.map(
            "Cyber.Vertical.TScrollbar",
            background=[("active", ACCENT), ("pressed", ACCENT)],
        )

    def _draw_header(self, event=None):
        c = self.header_canvas
        w = max(c.winfo_width(), 1)
        h = max(c.winfo_height(), 1)
        c.delete("bg")
        draw_gradient(c, BG_TOP, BG_BOTTOM, "bg")

        # Neon horizon grid
        cx = w // 2
        base_y = h
        for k in range(-9, 10):
            c.create_line(
                cx + k * 8, base_y - 22,
                cx + k * (w // 12), base_y,
                fill="#123a5a", tags="bg",
            )
        for off in (22, 14, 8, 4):
            y = base_y - off
            c.create_line(0, y, w, y, fill="#123a5a", tags="bg")
        c.create_line(0, base_y - 22, w, base_y - 22, fill="#1a5b7e", tags="bg")

        # Soft glows
        draw_glow(c, int(w * 0.82), 6, 170, 70, "#ff2bd6", BG_BOTTOM, 14, "bg")
        draw_glow(c, 30, h - 10, 150, 60, "#00b8ff", BG_BOTTOM, 14, "bg")

        # Title with neon shadow
        c.create_text(
            26, 30, text="BYTEFORGE", anchor="w",
            fill=ACCENT_2, font=("Segoe UI", 20, "bold"), tags="bg",
        )
        c.create_text(
            23, 27, text="BYTEFORGE", anchor="w",
            fill=ACCENT, font=("Segoe UI", 20, "bold"), tags="bg",
        )
        c.create_text(
            24, 56, text="L I Q U I D   G L A S S   ·   C Y B E R P U N K   B U I L D E R",
            anchor="w", fill="#7fd7ee", font=FONT_SMALL, tags="bg",
        )
        c.create_text(
            w - 16, 20, text="v2.0", anchor="e",
            fill=ACCENT_2, font=FONT_SMALL, tags="bg",
        )

    # ----------------------------------------------------------
    # Input Helpers
    # ----------------------------------------------------------
    def _entry(self, parent, var, font=FONT_SMALL):
        return tk.Entry(
            parent,
            textvariable=var,
            bg=ENTRY_BG,
            fg=TEXT,
            insertbackground=ACCENT,
            selectbackground="#0e3a52",
            selectforeground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            font=font,
        )

    def _field(self, parent, label, var, width):
        row = tk.Frame(parent, bg=GLASS)
        row.pack(fill="x", pady=2)
        tk.Label(
            row, text=label, bg=GLASS, fg=MUTED, font=FONT_SMALL, width=width, anchor="w"
        ).pack(side="left")
        self._entry(row, var).pack(side="left", fill="x", expand=True, ipady=3)

    def _build_script_row(self, parent):
        row = tk.Frame(parent, bg=GLASS)
        row.pack(fill="x", pady=(0, 6))

        tk.Label(
            row, text="Target Script:", bg=GLASS, fg=TEXT, font=FONT_BOLD, width=12, anchor="w"
        ).pack(side="left")

        self._entry(row, self.script_path_var, font=FONT).pack(
            side="left", fill="x", expand=True, ipady=4
        )

        self._button(row, "Browse", self.browse_script, accent=False).pack(side="left", padx=(6, 0))
        self.recent_btn = self._button(row, "Recent", self._show_recent_menu, accent=False)
        self.recent_btn.pack(side="left", padx=(4, 0))

    def _path_row(self, parent, label, var, browse_cmd, hint):
        row = tk.Frame(parent, bg=GLASS)
        row.pack(fill="x", pady=(0, 6))

        tk.Label(
            row, text=label + ":", bg=GLASS, fg=TEXT, font=FONT_BOLD, width=12, anchor="w"
        ).pack(side="left")

        self._entry(row, var, font=FONT).pack(side="left", fill="x", expand=True, ipady=4)
        self._button(row, "Browse", browse_cmd, accent=False).pack(side="left", padx=(6, 0))

    def _button(self, parent, text, command, accent=True, small=False):
        bg = ACCENT if accent else GLASS_ALT
        hover = ACCENT_HOVER if accent else GLASS_HOVER
        fg = ACCENT_TEXT if accent else TEXT
        edge = ACCENT if accent else BORDER
        padx = 9 if small else 12
        pady = 4 if small else 6
        font = FONT_SMALL if small else FONT_BOLD

        btn = tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            padx=padx,
            pady=pady,
            font=font,
            cursor="hand2",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=edge,
            highlightcolor=ACCENT,
            takefocus=1,
        )

        def on_enter(_):
            if btn.state != "disabled":
                btn.configure(bg=hover, highlightbackground=ACCENT)

        def on_leave(_):
            if btn.state != "disabled":
                btn.configure(bg=bg, highlightbackground=edge)

        def on_click(_):
            if btn.state != "disabled":
                command()

        btn.bind("<Enter>", on_enter)
        btn.bind("<Leave>", on_leave)
        btn.bind("<Button-1>", on_click)
        btn.bind("<Return>", on_click)
        btn.bind("<space>", on_click)

        def configure(**kwargs):
            if "state" in kwargs:
                btn.state = kwargs["state"]
                if kwargs["state"] == "disabled":
                    tk.Label.configure(
                        btn, bg=DISABLED_BG, fg=DISABLED_FG,
                        cursor="arrow", highlightbackground=BORDER,
                    )
                else:
                    tk.Label.configure(btn, bg=bg, fg=fg, cursor="hand2", highlightbackground=edge)
            else:
                tk.Label.configure(btn, **kwargs)

        btn.configure = configure
        btn.state = "normal"
        return btn

    def _checkbox(self, parent, var, text):
        cb = tk.Checkbutton(
            parent,
            text=text,
            variable=var,
            bg=GLASS,
            fg=TEXT,
            selectcolor="#0b3b4d",
            activebackground=GLASS,
            activeforeground=ACCENT,
            font=FONT_SMALL,
            anchor="w",
            relief="flat",
            highlightthickness=0,
            bd=0,
        )
        cb.pack(side="left", padx=(0, 12))
        return cb

    def _radio(self, parent, var, value, text):
        rb = tk.Radiobutton(
            parent,
            text=text,
            variable=var,
            value=value,
            bg=GLASS,
            fg=TEXT,
            selectcolor="#0b3b4d",
            activebackground=GLASS,
            activeforeground=ACCENT,
            font=FONT_SMALL,
            relief="flat",
            highlightthickness=0,
            bd=0,
        )
        rb.pack(side="left", padx=(0, 10))
        return rb

    # ----------------------------------------------------------
    # Recent Scripts Menu
    # ----------------------------------------------------------
    def _show_recent_menu(self):
        recent = self.cfg.get("recent", [])
        menu = tk.Menu(
            self, tearoff=0,
            bg=GLASS, fg=TEXT,
            activebackground=ACCENT, activeforeground=ACCENT_TEXT,
            bd=1, relief="flat",
        )

        if not recent:
            menu.add_command(label="(No recent scripts)", state="disabled")
        else:
            for p in recent:
                menu.add_command(label=p, command=lambda path=p: self._select_recent(path))
            menu.add_separator()
            menu.add_command(label="Clear History", command=self._clear_recent)

        try:
            x = self.recent_btn.winfo_rootx()
            y = self.recent_btn.winfo_rooty() + self.recent_btn.winfo_height()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _select_recent(self, path):
        if os.path.exists(path):
            self.script_path_var.set(path)
        else:
            messagebox.showwarning("Missing File", f"File no longer exists:\n{path}")

    def _clear_recent(self):
        self.cfg["recent"] = []
        save_config(self.cfg)

    # ----------------------------------------------------------
    # Thread-Safe Logging & UI Queue
    # ----------------------------------------------------------
    def _log(self, msg, tag="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert("end", f"[{ts}] {msg}\n", tag)
        if self.autoscroll_var.get():
            self.log_text.see("end")

    def _queue_log(self, msg, tag="info"):
        self.log_queue.put(("log", (msg, tag)))

    def _queue_progress(self, val, status=None):
        self.log_queue.put(("progress", (val, status)))

    def _queue_finished(self, status_text, success=False, exe_path=None):
        self.log_queue.put(("finished", (status_text, success, exe_path)))

    def _process_log_queue(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                item_type, data = self.log_queue.get_nowait()
                if item_type == "log":
                    msg, tag = data
                    self._log(msg, tag)
                elif item_type == "progress":
                    val, status = data
                    self.progress["value"] = val
                    if status is not None:
                        self.status_var.set(status)
                elif item_type == "finished":
                    status_text, success, exe_path = data
                    self.is_building = False
                    self.build_process = None
                    self.build_btn.configure(state="normal")
                    self.cancel_btn.configure(state="disabled")
                    self.status_var.set(status_text)
                    if success and exe_path:
                        self.last_exe_path = exe_path
                    self._save_cfg()
        except queue.Empty:
            pass
        self.after(50, self._process_log_queue)

    def _save_cfg(self):
        self.cfg.update({
            "output_dest": self.output_dest_var.get(),
            "onefile": self.onefile_var.get(),
            "windowed": self.windowed_var.get(),
            "upx": self.upx_var.get(),
            "optimize": self.optimize_var.get(),
            "auto_run": self.auto_run_var.get(),
            "install_deps": self.install_deps_var.get(),
            "custom_name": self.custom_name_var.get(),
            "add_data": self.add_data_var.get(),
            "hidden_imports": self.hidden_imports_var.get(),
            "geometry": self.geometry(),
        })
        save_config(self.cfg)

    def clear_log(self):
        self.log_text.delete("1.0", "end")
        self._log("Log cleared.", "muted")

    def copy_log(self):
        content = self.log_text.get("1.0", "end-1c")
        if content:
            if copy_to_clipboard(self, content):
                self.status_var.set("Log copied to clipboard")
            else:
                self.status_var.set("Copy failed")

    # ----------------------------------------------------------
    # File & Path Helpers
    # ----------------------------------------------------------
    def browse_script(self):
        path = filedialog.askopenfilename(
            title="Select Python script",
            filetypes=[("Python files", "*.py"), ("All files", "*.*")],
        )
        if path:
            self.script_path_var.set(path)
            self._add_recent(path)

    def browse_icon(self):
        path = filedialog.askopenfilename(
            title="Select icon file",
            filetypes=[("Icon files", "*.ico"), ("All files", "*.*")],
        )
        if path:
            self.icon_path_var.set(path)

    def _add_recent(self, path):
        recent = self.cfg.get("recent", [])
        path = str(Path(path).resolve())
        if path in recent:
            recent.remove(path)
        recent.insert(0, path)
        self.cfg["recent"] = recent[:10]
        save_config(self.cfg)

    def open_output(self):
        if self.last_exe_path and Path(self.last_exe_path).exists():
            folder = Path(self.last_exe_path).parent
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        else:
            messagebox.showinfo("No output", "No successful build has completed yet.")

    def copy_exe_path(self):
        if self.last_exe_path and Path(self.last_exe_path).exists():
            if copy_to_clipboard(self, self.last_exe_path):
                self.status_var.set("Path copied")
                self._log(f"Copied to clipboard: {self.last_exe_path}", "success")
            else:
                self._log("Clipboard copy failed.", "error")
        else:
            messagebox.showinfo("No output", "No successful build has completed yet.")

    # ----------------------------------------------------------
    # Build Control
    # ----------------------------------------------------------
    def start_build(self):
        if self.is_building:
            return

        script_path = self.script_path_var.get().strip()
        icon_path = self.icon_path_var.get().strip() or None

        if not script_path:
            messagebox.showerror("Missing script", "Please select a target Python script.")
            return
        if not os.path.exists(script_path):
            messagebox.showerror("Invalid path", f"Script not found:\n{script_path}")
            return
        if icon_path and not os.path.exists(icon_path):
            messagebox.showerror("Invalid icon", f"Icon not found:\n{icon_path}")
            return

        self._add_recent(script_path)
        self.is_building = True
        self.cancel_requested = False
        self.last_exe_path = None
        self.build_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress["value"] = 0
        self.status_var.set("Starting…")

        # Read all Tk values here on the main thread.
        opts = {
            "script_path": script_path,
            "icon_path": icon_path,
            "output_dest": self.output_dest_var.get(),
            "custom_name": self.custom_name_var.get().strip(),
            "add_data": self.add_data_var.get().strip(),
            "hidden_imports": self.hidden_imports_var.get().strip(),
            "onefile": self.onefile_var.get(),
            "windowed": self.windowed_var.get(),
            "upx": self.upx_var.get(),
            "optimize": self.optimize_var.get(),
            "auto_run": self.auto_run_var.get(),
            "install_deps": self.install_deps_var.get(),
        }
        threading.Thread(target=self._build_worker, args=(opts,), daemon=True).start()

    def _kill_process(self, proc):
        if proc is None or proc.poll() is not None:
            return
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    check=False,
                )
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception as e:
            self._queue_log(f"Process termination warning: {e}", "warning")

    def cancel_build(self):
        if not self.is_building:
            return
        self.cancel_requested = True
        self._queue_log("Cancel requested by user…", "warning")
        self._kill_process(self.build_process)

    def _run_streaming(self, cmd, cwd=None):
        self._queue_log(f"$ {' '.join(str(c) for c in cmd)}", "cmd")

        kwargs = {
            "cwd": cwd,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "bufsize": 1,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if sys.platform != "win32":
            kwargs["preexec_fn"] = os.setsid

        try:
            self.build_process = subprocess.Popen(cmd, **kwargs)
        except FileNotFoundError as e:
            self._queue_log(f"Executable not found: {e}", "error")
            return 127

        proc = self.build_process
        try:
            for line in proc.stdout:
                if self.cancel_requested:
                    break
                line = line.rstrip()
                if not line:
                    continue
                lower = line.lower()
                if any(x in lower for x in ("error", "failed", "traceback")):
                    tag = "error"
                elif "warning" in lower:
                    tag = "warning"
                else:
                    tag = "info"
                self._queue_log(line, tag)
        except Exception as e:
            self._queue_log(f"Stream read error: {e}", "error")

        if self.cancel_requested:
            self._kill_process(proc)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._kill_process(proc)
            proc.wait()
        return proc.returncode

    # ----------------------------------------------------------
    # Core Build Worker
    # ----------------------------------------------------------
    def _build_worker(self, opts):
        started = time.monotonic()
        script_path = str(Path(opts["script_path"]).resolve())
        script_dir  = Path(script_path).parent
        base_name   = Path(script_path).stem
        custom_name = sanitize_name(opts.get("custom_name"), base_name)

        if opts.get("output_dest") == "same_folder":
            out_dir = script_dir
        else:
            out_dir = script_dir / "portables"

        temp_dist  = script_dir / ".pybuilder_dist"
        temp_build = script_dir / ".pybuilder_build"
        temp_spec  = script_dir / f"{custom_name}.spec"
        is_onefile = opts.get("onefile", True)

        def cleanup():
            for p in (temp_dist, temp_build):
                if p.exists():
                    shutil.rmtree(p, ignore_errors=True)
            if temp_spec.exists():
                try:
                    temp_spec.unlink()
                except Exception:
                    pass

        try:
            # ---------------- Step 1: Requirements ----------------
            self._queue_progress(5, "Checking requirements…")
            self._queue_log("Step 1/4  →  Checking dependencies", "info")

            req_file = script_dir / "requirements.txt"
            if req_file.exists():
                self._queue_log(f"Using existing requirements file: {req_file.name}", "muted")
            else:
                has_pipreqs = False
                try:
                    check = subprocess.run(
                        [sys.executable, "-m", "pipreqs.pipreqs", "--version"],
                        capture_output=True,
                        text=True,
                    )
                    has_pipreqs = (check.returncode == 0)
                except Exception:
                    has_pipreqs = False

                if has_pipreqs:
                    self._run_streaming(
                        [sys.executable, "-m", "pipreqs.pipreqs", str(script_dir), "--force"],
                        cwd=str(script_dir),
                    )
                    if self.cancel_requested:
                        raise RuntimeError("Cancelled")
                    self._queue_log("Generated requirements.txt with pipreqs.", "muted")
                else:
                    self._queue_log(
                        "Note: no requirements.txt and pipreqs not found. Using active environment.",
                        "muted",
                    )

            # ---------------- Step 2: Install Dependencies --------
            if opts.get("install_deps") and req_file.exists():
                self._queue_progress(20, "Installing dependencies…")
                self._queue_log("Step 2/4  →  Installing dependencies", "info")
                rc = self._run_streaming(
                    [sys.executable, "-m", "pip", "install", "-r", str(req_file)],
                    cwd=str(script_dir),
                )
                if self.cancel_requested:
                    raise RuntimeError("Cancelled")
                if rc != 0:
                    self._queue_log(
                        "Dependency installation reported warnings or errors.", "warning"
                    )
            else:
                self._queue_progress(25, "Skipping dependency installation…")

            # ---------------- Step 3: PyInstaller ----------------
            self._queue_progress(35, "Compiling executable…")
            self._queue_log("Step 3/4  →  Compiling with PyInstaller", "info")

            for p in (temp_dist, temp_build):
                if p.exists():
                    shutil.rmtree(p, ignore_errors=True)

            upx_dir = None
            if opts.get("upx"):
                upx_bin = shutil.which("upx")
                if upx_bin:
                    upx_dir = str(Path(upx_bin).parent)
                    self._queue_log(f"UPX found: {upx_bin}", "muted")
                else:
                    self._queue_log("UPX not found. Build continues without compression.", "warning")

            if opts.get("optimize", True):
                self._queue_log(
                    "Light & Fast mode: --optimize=2, unused stdlib modules excluded.", "muted"
                )

            if opts.get("icon_path"):
                self._queue_log(f"Icon configured: {opts['icon_path']}", "muted")

            cmd = build_pyinstaller_args(
                script_path, custom_name, opts, temp_dist, temp_build, upx_dir=upx_dir
            )
            rc = self._run_streaming(cmd, cwd=str(script_dir))

            if self.cancel_requested:
                raise RuntimeError("Cancelled")
            if rc != 0:
                raise RuntimeError("PyInstaller build returned a non-zero exit code")

            # ---------------- Step 4: Finalize ----------------
            self._queue_progress(85, "Finalizing output…")
            self._queue_log("Step 4/4  →  Moving executable & cleaning temporary files", "info")

            out_dir.mkdir(parents=True, exist_ok=True)
            ext = ".exe" if sys.platform == "win32" else ""

            if is_onefile:
                src_exe = temp_dist / f"{custom_name}{ext}"
                if not src_exe.exists():
                    possible = list(temp_dist.rglob(f"{custom_name}{ext}"))
                    if possible:
                        src_exe = possible[0]
                    else:
                        raise RuntimeError(f"Executable not found in {temp_dist}")

                dest_exe = out_dir / f"{custom_name}{ext}"
                if dest_exe.exists():
                    try:
                        dest_exe.unlink()
                    except Exception as e:
                        self._queue_log(f"Replacing existing file: {e}", "warning")

                shutil.move(str(src_exe), str(dest_exe))
            else:
                src_dir = temp_dist / custom_name
                dest_dir = out_dir / custom_name
                if not src_dir.exists():
                    possible_dirs = [d for d in temp_dist.iterdir() if d.is_dir()]
                    if possible_dirs:
                        src_dir = possible_dirs[0]
                    else:
                        raise RuntimeError("Directory output not found after onedir build")

                if dest_dir.exists():
                    shutil.rmtree(dest_dir, ignore_errors=True)

                shutil.move(str(src_dir), str(dest_dir))
                dest_exe = dest_dir / f"{custom_name}{ext}"

            cleanup()

            size_mb = dest_exe.stat().st_size / (1024 * 1024)
            elapsed = time.monotonic() - started
            resolved_exe = str(dest_exe.resolve())

            self._queue_progress(100, "Build Complete")
            self._queue_log("✓  Build successful!", "success")
            self._queue_log(f"   Destination: {out_dir}", "success")
            self._queue_log(
                f"   Executable : {dest_exe.name}  ({size_mb:.2f} MB, {elapsed:.1f}s)",
                "success",
            )
            self._queue_finished("Build complete", success=True, exe_path=resolved_exe)

            if opts.get("auto_run"):
                self._queue_log("Launching executable…", "info")
                try:
                    subprocess.Popen([resolved_exe], cwd=str(dest_exe.parent))
                    self._queue_log("App launched.", "success")
                except Exception as e:
                    self._queue_log(f"Launch failed: {e}", "error")

        except RuntimeError as e:
            if "Cancelled" in str(e):
                self._queue_log("Build cancelled by user.", "warning")
                self._queue_finished("Cancelled", success=False)
            else:
                self._queue_log(f"Build failed: {e}", "error")
                self._queue_finished("Failed", success=False)
            cleanup()

        except Exception as e:
            self._queue_log(f"Unexpected error: {e}", "error")
            self._queue_finished("Error", success=False)
            cleanup()

    def _on_close(self):
        if self.is_building:
            if messagebox.askyesno("Build running", "Cancel the current build and exit?"):
                self.cancel_build()
                self.after(500, self.destroy)
            return
        self._save_cfg()
        self.destroy()


# ============================================================
# Entry Point
# ============================================================
if __name__ == "__main__":
    app = AppBuilderGUI()
    app.mainloop()
