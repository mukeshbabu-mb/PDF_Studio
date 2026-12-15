"""Main application window."""

from __future__ import annotations

import queue
import sys
import threading
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from .. import APP_NAME, APP_TAGLINE, __version__
from . import dnd
from . import theme as T
from .pages import FEATURED, TOOL_GROUPS, TOOLS
from .pages.home import HomePage
from .utils import bind_click, bind_hover
from .widgets import Segmented, Toast

ASSETS = Path(__file__).resolve().parent.parent / "assets"


class NavItem(ctk.CTkFrame):
    SELECTED_TEXT = ("#4338CA", "#C7D2FE")

    def __init__(self, master, key: str, text: str, on_click: Callable[[str], None]):
        super().__init__(master, fg_color="transparent", corner_radius=9, height=36)
        self.key = key
        self._selected = False
        self._indicator = ctk.CTkFrame(self, width=3, height=18, corner_radius=2, fg_color="transparent")
        self._indicator.grid(row=0, column=0, padx=(4, 0))
        self._icon = ctk.CTkLabel(self, text=T.icon(key), font=T.icon_font(14), width=28, height=26,
                                  text_color=T.MUTED)
        self._icon.grid(row=0, column=1, sticky="w", padx=(8, 0), pady=3)
        self._label = ctk.CTkLabel(self, text=text, font=T.font(13), text_color=T.TEXT, anchor="w",
                                   height=26)
        self._label.grid(row=0, column=2, sticky="ew", padx=(8, 12), pady=3)
        self.grid_columnconfigure(2, weight=1)
        bind_click(self, lambda: on_click(key))
        bind_hover(self, lambda: self._hover(True), lambda: self._hover(False))

    def _hover(self, on: bool) -> None:
        if not self._selected:
            self.configure(fg_color=T.GHOST_HOVER if on else "transparent")

    def select(self, selected: bool) -> None:
        self._selected = selected
        self.configure(fg_color=T.ACCENT_SOFT if selected else "transparent")
        self._indicator.configure(fg_color=T.ACCENT if selected else "transparent")
        self._icon.configure(text_color=self.SELECTED_TEXT if selected else T.MUTED)
        self._label.configure(text_color=self.SELECTED_TEXT if selected else T.TEXT,
                              font=T.font(13, "semibold") if selected else T.font(13))


class Sidebar(ctk.CTkFrame):
    def __init__(self, master, app: "PdfStudioApp"):
        super().__init__(master, fg_color=T.SIDEBAR, corner_radius=0, width=250)
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.items: dict[str, NavItem] = {}

        brand = ctk.CTkFrame(self, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 12))
        ctk.CTkLabel(brand, text=T.icon("document"), font=T.icon_font(18), width=40, height=40,
                     corner_radius=12, fg_color=T.ACCENT, text_color="#FFFFFF").grid(row=0, column=0, rowspan=2)
        ctk.CTkLabel(brand, text=APP_NAME, font=T.font(17, "bold"), text_color=T.TEXT,
                     anchor="w").grid(row=0, column=1, sticky="sw", padx=(12, 0))
        ctk.CTkLabel(brand, text=APP_TAGLINE, font=T.font(11), text_color=T.MUTED,
                     anchor="w").grid(row=1, column=1, sticky="nw", padx=(12, 0))

        # Scrollable so every tool stays reachable on short screens; the
        # scrollbar blends into the sidebar until it is hovered.
        nav = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0,
                                     scrollbar_button_color=T.SIDEBAR,
                                     scrollbar_button_hover_color=T.BORDER)
        nav.grid(row=1, column=0, sticky="nsew", padx=(8, 0))
        nav.grid_columnconfigure(0, weight=1)
        row = 0
        self._add(nav, row, "home", "Home", app.show)
        row += 1
        for page in FEATURED:
            self._add(nav, row, page.key, page.title, app.show)
            row += 1
        for group, pages in TOOL_GROUPS:
            ctk.CTkLabel(nav, text=group.upper(), font=T.font(10, "semibold"), text_color=T.SUBTLE,
                         anchor="w", height=20).grid(row=row, column=0, sticky="ew", padx=12, pady=(12, 2))
            row += 1
            for page in pages:
                self._add(nav, row, page.key, page.title, app.show)
                row += 1

        self.grid_rowconfigure(1, weight=1)
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=16, pady=(8, 16))
        footer.grid_columnconfigure(0, weight=1)

        self.theme = Segmented(footer, [("light", "Light"), ("dark", "Dark"), ("system", "Auto")],
                               value="system", command=app.set_theme)
        self.theme.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(footer, text=f"Version {__version__}  ·  Ctrl+O open  ·  Ctrl+Enter run",
                     font=T.font(10), text_color=T.SUBTLE).grid(row=1, column=0, sticky="w", pady=(8, 0))

    def _add(self, parent, row, key, text, on_click):
        item = NavItem(parent, key, text, on_click)
        item.grid(row=row, column=0, sticky="ew", pady=1, padx=(0, 4))
        self.items[key] = item

    def select(self, key: str) -> None:
        for k, item in self.items.items():
            item.select(k == key)


class PdfStudioApp(dnd.RootWindow):
    def __init__(self):
        ctk.set_appearance_mode("system")
        super().__init__()
        self.title(APP_NAME)
        self.geometry(self._initial_geometry())
        self.minsize(940, 600)
        self.configure(fg_color=T.BG)
        self._set_icon()

        self.is_busy = False
        self.pages: dict[str, ctk.CTkFrame] = {}
        self.current: str | None = None

        self.grid_columnconfigure(2, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.sidebar = Sidebar(self, self)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        ctk.CTkFrame(self, width=1, corner_radius=0, fg_color=T.BORDER).grid(row=0, column=1, sticky="ns")
        self.content = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0)
        self.content.grid(row=0, column=2, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.show("home")
        self.bind_all("<Control-o>", lambda _e: self._shortcut_open())
        self.bind_all("<Control-Return>", lambda _e: self._shortcut_run())
        self.bind_all("<Control-f>", lambda _e: self._shortcut_search())

    # ------------------------------------------------------------- window --
    def _initial_geometry(self) -> str:
        # Screen size is in physical pixels; CustomTkinter geometry is in
        # scaled (logical) pixels, so convert before sizing the window.
        scale = ctk.ScalingTracker.get_window_scaling(self) or 1.0
        sw, sh = self.winfo_screenwidth() / scale, self.winfo_screenheight() / scale
        w, h = int(min(1260, sw * 0.88)), int(min(840, sh * 0.85))
        return f"{w}x{h}+{int((sw - w) / 2)}+{int(max(0, (sh - h) / 2 - 24))}"

    def _set_icon(self) -> None:
        ico, png = ASSETS / "icon.ico", ASSETS / "icon.png"
        try:
            if png.exists():
                from PIL import Image, ImageTk
                self._icon_photo = ImageTk.PhotoImage(Image.open(png))
                self.iconphoto(True, self._icon_photo)
            if sys.platform == "win32" and ico.exists():
                # CustomTkinter sets its own icon shortly after start-up; override it afterwards.
                self.after(250, lambda: self.iconbitmap(str(ico)))
        except Exception:
            pass

    def set_theme(self, mode: str) -> None:
        ctk.set_appearance_mode(mode)

    # --------------------------------------------------------- navigation --
    def show(self, key: str) -> None:
        if key == self.current:
            return
        if key not in self.pages:
            page_cls = HomePage if key == "home" else TOOLS[key]
            self.pages[key] = page_cls(self.content, self)
        if self.current:
            self.pages[self.current].grid_forget()
        self.pages[key].grid(row=0, column=0, sticky="nsew")
        self.current = key
        self.sidebar.select(key)

    def _shortcut_open(self):
        page = self.pages.get(self.current)
        if hasattr(page, "browse"):
            page.browse()

    def _shortcut_run(self):
        page = self.pages.get(self.current)
        if hasattr(page, "run"):
            page.run()

    def _shortcut_search(self):
        viewer = self.pages.get("viewer")
        if self.current == "viewer" and viewer is not None and viewer.doc is not None:
            viewer.focus_search()
            return
        self.show("home")
        self.pages["home"].focus_search()

    def open_in_viewer(self, path: str) -> None:
        self.show("viewer")
        self.update_idletasks()
        self.pages["viewer"].open(path)

    # ------------------------------------------------------------- toasts --
    def toast(self, message: str, kind: str = "info") -> None:
        Toast(self.content, message, kind)

    # ---------------------------------------------------- background jobs --
    def run_task(self, job, on_progress, on_done, on_error) -> None:
        """Run ``job(progress)`` on a worker thread; callbacks run on the UI thread."""
        self.is_busy = True
        messages: queue.Queue = queue.Queue()

        def progress(fraction: float, message: str = "") -> None:
            messages.put(("progress", fraction, message))

        def worker():
            try:
                messages.put(("done", job(progress)))
            except BaseException as exc:  # noqa: BLE001 - reported to the user
                messages.put(("error", exc))

        def poll():
            latest = None
            while True:
                try:
                    msg = messages.get_nowait()
                except queue.Empty:
                    break
                if msg[0] == "progress":
                    latest = msg
                    continue
                self.is_busy = False
                (on_done if msg[0] == "done" else on_error)(msg[1])
                return
            if latest:
                on_progress(latest[1], latest[2])
            self.after(40, poll)

        on_progress(0.0, "Starting…")
        threading.Thread(target=worker, daemon=True).start()
        self.after(40, poll)


def run(argv: list[str] | None = None) -> None:
    """Start the app. A PDF path in ``argv`` is opened in the viewer."""
    if sys.platform == "win32":
        try:  # give the app its own taskbar icon instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PDFStudio.Desktop")
        except Exception:
            pass
    app = PdfStudioApp()
    files = [a for a in (argv or []) if a.lower().endswith(".pdf") and Path(a).is_file()]
    if files:
        app.after(400, lambda: app.open_in_viewer(str(Path(files[0]).resolve())))
    app.mainloop()
