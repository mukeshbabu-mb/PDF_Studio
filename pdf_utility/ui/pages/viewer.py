"""Built-in PDF viewer.

* Continuous scrolling with lazy rendering: only pages near the viewport are
  rendered, on a background thread that owns its own copy of the document,
  so scrolling and zooming never block the interface.
* Thumbnail sidebar, page navigation, zoom (fit width / fit page / %),
  view rotation, drag-to-pan, Ctrl+wheel zoom.
* Text search with highlighted matches.
* Password prompt for protected documents.
"""

from __future__ import annotations

import bisect
import itertools
import os
import queue
import threading
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
import pymupdf
from PIL import ImageTk

from ... import core
from ...core import PdfError
from .. import dnd
from .. import theme as T
from ..utils import open_path
from ..widgets import (Card, DropZone, IconBadge, entry, ghost_button, icon_button,
                       primary_button, remember_dir, shorten)
from .base import PDF_FILETYPES, plural

VIEW_BG = ("#E8EAF1", "#0B0D12")
PAGE_SHADOW = ("#D2D5DF", "#050608")
PAGE_BORDER = ("#D9DCE5", "#1E2230")
PT_TO_PX = 96 / 72  # 100 % zoom = a point is 1/72 inch on a 96 DPI screen
ZOOM_MIN, ZOOM_MAX = 0.1, 6.0
ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
ZOOM_MENU = ["Fit width", "Fit page", "50%", "75%", "100%", "125%", "150%", "200%", "300%"]


# --------------------------------------------------------------------------- #
# Background rendering
# --------------------------------------------------------------------------- #
class Renderer:
    """Renders page images on a worker thread with its own Document.

    MuPDF documents must not be shared between threads, so the worker opens
    the file itself. The UI thread sets ``wanted`` to the keys it still needs;
    stale requests (pages scrolled past) are skipped instead of rendered.
    """

    def __init__(self, path: str, password: str | None):
        self.results: queue.Queue = queue.Queue()
        self.wanted: frozenset = frozenset()
        self._jobs: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = itertools.count()
        self._doc = pymupdf.open(path)
        if password:
            self._doc.authenticate(password)
        threading.Thread(target=self._run, daemon=True).start()

    def request(self, key, priority: int, pno: int, scale: float, rotation: int,
                highlights=(), current=None) -> None:
        self._jobs.put((priority, next(self._seq), key, pno, scale, rotation, tuple(highlights), current))

    def close(self) -> None:
        self._jobs.put((-1, next(self._seq), None, 0, 0, 0, (), None))

    def _run(self) -> None:
        try:
            while True:
                _, _, key, pno, scale, rotation, highlights, current = self._jobs.get()
                if key is None:
                    break
                if key not in self.wanted:
                    self.results.put((key, None))  # skipped - lets the UI ask again later
                    continue
                try:
                    img = core.render_page(self._doc[pno], scale, rotation, highlights, current)
                except Exception:
                    img = None
                self.results.put((key, img))
        finally:
            self._doc.close()


# --------------------------------------------------------------------------- #
# Vertically stacked pages on a canvas (shared by main view and thumbnails)
# --------------------------------------------------------------------------- #
class PageStack(ctk.CTkFrame):
    GAP = 16
    MARGIN = 24
    LABEL_H = 0
    PRIORITY = 0

    def __init__(self, master, viewer: "ViewerPage", horizontal: bool = False):
        super().__init__(master, fg_color=VIEW_BG, corner_radius=0)
        self.viewer = viewer
        self.sizes: list[tuple[float, float]] = []   # page sizes in points (page rotation applied)
        self.boxes: list[list[float]] = []           # x, y, w, h in canvas pixels
        self._tops: list[float] = []
        self.images: dict[int, tuple] = {}           # pno -> (key, PhotoImage, item id)
        self.requested: dict[int, tuple] = {}
        self.wanted: set = set()
        self.total_h = 1
        self._update_job = None
        self._layout_job = None
        self._last_width = 0

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, takefocus=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vbar = ctk.CTkScrollbar(self, orientation="vertical", command=self._yview, width=14,
                                     fg_color=VIEW_BG, button_color=("#C5C9D6", "#2A2F3D"),
                                     button_hover_color=T.SUBTLE)
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=self._yscroll)
        self.hbar = None
        if horizontal:
            self.hbar = ctk.CTkScrollbar(self, orientation="horizontal", command=self._xview, height=14,
                                         fg_color=VIEW_BG, button_color=("#C5C9D6", "#2A2F3D"),
                                         button_hover_color=T.SUBTLE)
            self.canvas.configure(xscrollcommand=self._xscroll)

        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._wheel_steps(-3, e))
        self.canvas.bind("<Button-5>", lambda e: self._wheel_steps(3, e))
        self._apply_colors()

    # ------------------------------------------------------------ colours --
    def _set_appearance_mode(self, mode_string):
        super()._set_appearance_mode(mode_string)
        self._apply_colors()
        if self.sizes:
            self.layout()

    def _apply_colors(self):
        self.canvas.configure(bg=self._apply_appearance_mode(VIEW_BG))

    def color(self, value) -> str:
        return self._apply_appearance_mode(value)

    @property
    def scaling(self) -> float:
        return ctk.ScalingTracker.get_widget_scaling(self)

    # ----------------------------------------------------------- override --
    def page_px(self, pno: int) -> tuple[float, float]:
        raise NotImplementedError

    def key(self, pno: int):
        raise NotImplementedError

    def request(self, pno: int, key, priority: int) -> None:
        raise NotImplementedError

    def draw_extras(self, pno: int, x: float, y: float, w: float, h: float) -> None:
        pass

    def after_layout(self) -> None:
        pass

    def on_viewport(self, first: int, last: int) -> None:
        pass

    # ------------------------------------------------------------ content --
    def load(self, sizes: list[tuple[float, float]]) -> None:
        self.sizes = sizes
        self.images.clear()
        self.requested.clear()
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)
        self.layout(keep_position=False)

    def clear(self) -> None:
        self.sizes = []
        self.boxes = []
        self._tops = []
        self.images.clear()
        self.requested.clear()
        self.wanted = set()
        self.canvas.delete("all")

    def rotated(self, pno: int) -> tuple[float, float]:
        w, h = self.sizes[pno]
        return (h, w) if self.viewer.rotation % 180 else (w, h)

    def layout(self, keep_position: bool = True) -> None:
        """(Re)create the page placeholders for the current zoom and size."""
        if not self.sizes:
            return
        anchor = self._anchor() if keep_position else None
        c = self.canvas
        c.delete("all")
        s = self.scaling
        gap, margin, label_h = self.GAP * s, self.MARGIN * s, self.LABEL_H * s
        boxes, y, widest = [], margin, 0.0
        for pno in range(len(self.sizes)):
            w, h = self.page_px(pno)
            boxes.append([0.0, y, w, h])
            y += h + label_h + gap
            widest = max(widest, w)
        canvas_w = max(c.winfo_width(), 1)
        content_w = max(canvas_w, widest + 2 * margin)
        for box in boxes:
            # Centre each page in the visible width; only pages wider than
            # the view extend into the horizontally scrollable area.
            box[0] = max(margin, (canvas_w - box[2]) / 2)
        self.boxes = boxes
        self._tops = [b[1] for b in boxes]
        self.total_h = y - gap + margin
        c.configure(scrollregion=(0, 0, content_w, self.total_h))

        shadow, border = self.color(PAGE_SHADOW), self.color(PAGE_BORDER)
        for pno, (x, y0, w, h) in enumerate(boxes):
            c.create_rectangle(x + 2 * s, y0 + 3 * s, x + w + 2 * s, y0 + h + 3 * s, fill=shadow, outline="")
            c.create_rectangle(x, y0, x + w, y0 + h, fill="#FFFFFF", outline=border)
            self.draw_extras(pno, x, y0, w, h)
        # Re-place images that are still valid for this zoom level.
        for pno, (key, photo, _item) in list(self.images.items()):
            if key == self.key(pno):
                x, y0 = boxes[pno][:2]
                self.images[pno] = (key, photo, c.create_image(x, y0, image=photo, anchor="nw"))
            else:
                del self.images[pno]
        self.after_layout()
        if self.hbar is not None:
            if content_w > canvas_w + 1:
                self.hbar.grid(row=1, column=0, sticky="ew")
            else:
                self.hbar.grid_remove()
                c.xview_moveto(0)
        if anchor:
            self._restore(anchor)
        self.update_visible()

    # ----------------------------------------------------------- geometry --
    def page_at(self, y: float) -> int:
        if not self._tops:
            return 0
        return max(0, min(len(self._tops) - 1, bisect.bisect_right(self._tops, y) - 1))

    def visible_range(self) -> tuple[int, int]:
        top = self.canvas.canvasy(0)
        bottom = self.canvas.canvasy(max(self.canvas.winfo_height(), 1))
        return self.page_at(top), self.page_at(bottom)

    def _anchor(self):
        if not self.boxes:
            return None
        y = self.canvas.canvasy(0)
        pno = self.page_at(y)
        _, top, _, h = self.boxes[pno]
        return pno, (y - top) / max(h, 1)

    def _restore(self, anchor) -> None:
        pno, frac = anchor
        if pno < len(self.boxes):
            _, top, _, h = self.boxes[pno]
            self.canvas.yview_moveto(max(0.0, (top + frac * h) / self.total_h))

    def go_to(self, pno: int, offset: float = 0.0) -> None:
        if not self.boxes:
            return
        pno = max(0, min(pno, len(self.boxes) - 1))
        top = self.boxes[pno][1] - self.GAP * self.scaling / 2 + offset
        self.canvas.yview_moveto(max(0.0, top / self.total_h))
        self.update_visible()

    # ---------------------------------------------------------- scrolling --
    def _yview(self, *args):
        self.canvas.yview(*args)

    def _xview(self, *args):
        self.canvas.xview(*args)

    def _yscroll(self, first, last):
        self.vbar.set(first, last)
        self.schedule_update()

    def _xscroll(self, first, last):
        if self.hbar is not None:
            self.hbar.set(first, last)
        self.schedule_update()

    def _on_wheel(self, event):
        steps = -event.delta / 120 * 3
        steps = int(steps) or (-1 if event.delta > 0 else 1)
        return self._wheel_steps(steps, event)

    def _wheel_steps(self, steps: int, event):
        if event.state & 0x0004:  # Ctrl
            self.on_ctrl_wheel(-1 if steps > 0 else 1)
        elif event.state & 0x0001:  # Shift
            self.canvas.xview_scroll(steps, "units")
        else:
            self.canvas.yview_scroll(steps, "units")
        return "break"

    def on_ctrl_wheel(self, direction: int) -> None:
        pass

    def _on_configure(self, event):
        self.canvas.configure(yscrollincrement=int(24 * self.scaling), xscrollincrement=int(24 * self.scaling))
        if event.width != self._last_width:
            self._last_width = event.width
            if self._layout_job:
                self.after_cancel(self._layout_job)
            self._layout_job = self.after(60, self._resized)
        else:
            self.schedule_update()

    def _resized(self):
        self._layout_job = None
        self.layout()

    # ---------------------------------------------------------- rendering --
    def schedule_update(self) -> None:
        if self._update_job is None:
            self._update_job = self.after(16, self.update_visible)

    def update_visible(self) -> None:
        if self._update_job is not None:
            try:
                self.after_cancel(self._update_job)
            except Exception:
                pass
            self._update_job = None
        if not self.boxes or self.viewer.renderer is None:
            return
        first, last = self.visible_range()
        n = len(self.boxes)
        keep = range(max(0, first - 1), min(n, last + 2))
        wanted = set()
        for pno in keep:
            key = self.key(pno)
            wanted.add(key)
            cached = self.images.get(pno)
            if (cached is None or cached[0] != key) and self.requested.get(pno) != key:
                self.requested[pno] = key
                self.request(pno, key, self.PRIORITY + (0 if first <= pno <= last else 1))
        # Free page images well outside the viewport.
        for pno in list(self.images):
            if pno < first - 3 or pno > last + 3:
                self.canvas.delete(self.images.pop(pno)[2])
        self.wanted = wanted
        self.viewer.sync_wanted()
        self.on_viewport(first, last)

    def on_image(self, key, img) -> None:
        pno = key[1]
        if self.requested.get(pno) == key:
            del self.requested[pno]
        if img is None:
            self.schedule_update()  # skipped or failed: ask again if still needed
            return
        if pno >= len(self.boxes) or key != self.key(pno):
            return
        photo = ImageTk.PhotoImage(img)
        old = self.images.get(pno)
        if old:
            self.canvas.delete(old[2])
        x, y = self.boxes[pno][:2]
        item = self.canvas.create_image(x, y, image=photo, anchor="nw")
        self.images[pno] = (key, photo, item)
        self.after_layout()


class PageView(PageStack):
    """The main, zoomable continuous page view."""

    def __init__(self, master, viewer):
        super().__init__(master, viewer, horizontal=True)
        self._current = -1
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _e: self.canvas.configure(cursor=""))
        for seq, fn in {
            "<Next>": lambda: self.canvas.yview_scroll(1, "pages"),
            "<Prior>": lambda: self.canvas.yview_scroll(-1, "pages"),
            "<space>": lambda: self.canvas.yview_scroll(1, "pages"),
            "<Down>": lambda: self.canvas.yview_scroll(2, "units"),
            "<Up>": lambda: self.canvas.yview_scroll(-2, "units"),
            "<Right>": lambda: viewer.go_to(viewer.current_page + 1),
            "<Left>": lambda: viewer.go_to(viewer.current_page - 1),
            "<Home>": lambda: viewer.go_to(0),
            "<End>": lambda: viewer.go_to(len(self.sizes) - 1),
            "<Control-plus>": lambda: viewer.zoom_step(1),
            "<Control-equal>": lambda: viewer.zoom_step(1),
            "<Control-minus>": lambda: viewer.zoom_step(-1),
            "<Control-Key-0>": lambda: viewer.set_fit("width"),
        }.items():
            self.canvas.bind(seq, lambda _e, fn=fn: (fn(), "break")[1])

    @property
    def scale(self) -> float:
        return self.viewer.zoom * PT_TO_PX * self.scaling

    def page_px(self, pno):
        w, h = self.rotated(pno)
        return w * self.scale, h * self.scale

    def key(self, pno):
        return ("page", pno, round(self.scale, 4), self.viewer.rotation, self.viewer.hl_version.get(pno, 0))

    def request(self, pno, key, priority):
        highlights, current = self.viewer.highlights_for(pno)
        self.viewer.renderer.request(key, priority, pno, self.scale, self.viewer.rotation, highlights, current)

    def on_ctrl_wheel(self, direction):
        self.viewer.zoom_step(direction)

    def _resized(self):
        self._layout_job = None
        if self.viewer.fit:
            self.viewer.apply_fit()
        else:
            self.layout()

    def on_viewport(self, first, last):
        if not self.boxes:
            return
        probe = self.canvas.canvasy(self.canvas.winfo_height() * 0.35)
        current = self.page_at(probe)
        if self.canvas.canvasy(0) <= 1:
            current = 0
        elif self.canvas.canvasy(self.canvas.winfo_height()) >= self.total_h - 2:
            current = len(self.boxes) - 1
        if current != self._current:
            self._current = current
            self.viewer.on_page_changed(current)

    def _press(self, event):
        self.canvas.focus_set()
        self.canvas.scan_mark(event.x, event.y)

    def _drag(self, event):
        self.canvas.configure(cursor="fleur")
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self.schedule_update()

    def scroll_to_rect(self, pno: int, rect) -> None:
        """Scroll so a search hit (unrotated page coordinates) is in view."""
        page = self.viewer.doc[pno]
        matrix = pymupdf.Matrix(self.scale, self.scale).prerotate(self.viewer.rotation)
        bbox = page.rect * matrix
        r = pymupdf.Rect(rect) * page.rotation_matrix * matrix
        r.normalize()
        x0, y0 = self.boxes[pno][:2]
        y = y0 + (r.y0 - bbox.y0)
        x = x0 + (r.x0 - bbox.x0)
        height = self.canvas.winfo_height()
        self.canvas.yview_moveto(max(0.0, (y - height * 0.35) / self.total_h))
        width = self.canvas.winfo_width()
        region_w = float(self.canvas.cget("scrollregion").split()[2])
        left = self.canvas.canvasx(0)
        if not left <= x <= left + width - 40:
            self.canvas.xview_moveto(max(0.0, (x - width / 3) / region_w))
        self.update_visible()


class ThumbStrip(PageStack):
    """Sidebar with page thumbnails; click to jump."""

    THUMB_W = 108
    GAP = 14
    MARGIN = 16
    LABEL_H = 22
    PRIORITY = 2

    def __init__(self, master, viewer):
        super().__init__(master, viewer)
        self._selected = 0
        self._sel_item = None
        self.canvas.configure(cursor="hand2")
        self.canvas.bind("<ButtonPress-1>", self._click)

    def page_px(self, pno):
        w, h = self.rotated(pno)
        width = self.THUMB_W * self.scaling
        return width, h * width / max(w, 1)

    def key(self, pno):
        return ("thumb", pno, self.viewer.rotation, round(self.scaling, 3))

    def request(self, pno, key, priority):
        w, _h = self.rotated(pno)
        scale = self.THUMB_W * self.scaling / max(w, 1)
        self.viewer.renderer.request(key, priority, pno, scale, self.viewer.rotation)

    def draw_extras(self, pno, x, y, w, h):
        s = self.scaling
        self.canvas.create_text(x + w / 2, y + h + 12 * s, text=str(pno + 1), fill=self.color(T.MUTED),
                                font=(T.FONT_FAMILY, 9))

    def after_layout(self):
        self._draw_selection()

    def _draw_selection(self):
        if self._sel_item:
            self.canvas.delete(self._sel_item)
            self._sel_item = None
        if not self.boxes or self._selected >= len(self.boxes):
            return
        x, y, w, h = self.boxes[self._selected]
        pad = 4 * self.scaling
        self._sel_item = self.canvas.create_rectangle(x - pad, y - pad, x + w + pad, y + h + pad,
                                                      outline=self.color(T.ACCENT), width=max(2, int(2.5 * self.scaling)))

    def select(self, pno: int) -> None:
        self._selected = pno
        self._draw_selection()
        if not self.boxes:
            return
        top, bottom = self.canvas.canvasy(0), self.canvas.canvasy(self.canvas.winfo_height())
        _, y, _, h = self.boxes[pno]
        if y < top or y + h > bottom:
            target = y - (bottom - top - h) / 2
            self.canvas.yview_moveto(max(0.0, target / self.total_h))

    def _click(self, event):
        if self.boxes:
            self.viewer.go_to(self.page_at(self.canvas.canvasy(event.y) + self.GAP * self.scaling / 2))


# --------------------------------------------------------------------------- #
# Password prompt
# --------------------------------------------------------------------------- #
class PasswordDialog(ctk.CTkToplevel):
    def __init__(self, master, filename: str, error: str | None = None):
        super().__init__(master)
        self.result: str | None = None
        self.title("Password required")
        self.resizable(False, False)
        self.configure(fg_color=T.CARD)
        self.transient(master.winfo_toplevel())
        self.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=24, pady=(22, 6))
        IconBadge(head, "protect", T.TOOL_COLORS["protect"], size=42, icon_size=17).grid(row=0, column=0, rowspan=2)
        ctk.CTkLabel(head, text="This PDF is protected", font=T.font(16, "semibold"), text_color=T.TEXT,
                     anchor="w").grid(row=0, column=1, sticky="sw", padx=(12, 0))
        ctk.CTkLabel(head, text=f"Enter the password to open {shorten(filename, 40)}", font=T.font(12),
                     text_color=T.MUTED, anchor="w").grid(row=1, column=1, sticky="nw", padx=(12, 0))

        self.entry = entry(self, "Password", show="•", width=340)
        self.entry.grid(row=1, column=0, padx=24, pady=(12, 0), sticky="ew")
        self._error = ctk.CTkLabel(self, text=error or "", font=T.font(12), text_color=T.DANGER, anchor="w")
        self._error.grid(row=2, column=0, padx=24, sticky="w")

        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=3, column=0, sticky="e", padx=24, pady=(8, 22))
        ghost_button(buttons, "Cancel", self._cancel, width=90, height=38).grid(row=0, column=0, padx=(0, 8))
        primary_button(buttons, "Open", self._ok, width=110, height=38).grid(row=0, column=1)

        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._center(master.winfo_toplevel())
        self.after(120, self._activate)

    def _center(self, parent):
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _activate(self):
        try:
            self.lift()
            self.grab_set()
            self.entry.focus_force()
        except tk.TclError:
            pass

    def _ok(self):
        self.result = self.entry.get()
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()

    def ask(self) -> str | None:
        self.wait_window()
        return self.result


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #
class ViewerPage(ctk.CTkFrame):
    key = "viewer"
    title = "PDF Viewer"
    subtitle = "Read, zoom and search any PDF."
    blurb = "Read, zoom and search PDFs."

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.doc: pymupdf.Document | None = None
        self.renderer: Renderer | None = None
        self.path: str | None = None
        self.password: str | None = None
        self.zoom = 1.0
        self.fit: str | None = "width"
        self.rotation = 0
        self.current_page = 0
        self.hl_version: dict[int, int] = {}
        self.hits: list[tuple[int, pymupdf.Rect]] = []
        self.hits_by_page: dict[int, list] = {}
        self.hit_index = -1
        self._query = ""
        self._search_gen = 0
        self._search_q: queue.Queue = queue.Queue()
        self._poll_job = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._build_toolbar()
        self._build_body()
        self._show_empty()

    # ------------------------------------------------------------- layout --
    def _build_toolbar(self):
        bar = Card(self, corner_radius=T.RADIUS)
        bar.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 12))
        bar.grid_columnconfigure(2, weight=1)
        self._thumb_btn = icon_button(bar, "menu", self.toggle_thumbs, "Show or hide page thumbnails", size=36)
        self._thumb_btn.grid(row=0, column=0, rowspan=2, padx=(12, 4), pady=12)
        self._badge = IconBadge(bar, "viewer", T.TOOL_COLORS["viewer"], size=38, icon_size=16)
        self._badge.grid(row=0, column=1, rowspan=2, padx=(4, 12), pady=12)
        self._name = ctk.CTkLabel(bar, text="PDF Viewer", font=T.font(15, "semibold"), text_color=T.TEXT,
                                  anchor="w")
        self._name.grid(row=0, column=2, sticky="sw", pady=(10, 0))
        self._meta = ctk.CTkLabel(bar, text="Open a PDF to start reading", font=T.font(12),
                                  text_color=T.MUTED, anchor="w")
        self._meta.grid(row=1, column=2, sticky="nw", pady=(0, 10))

        self._search_box = ctk.CTkFrame(bar, fg_color="transparent")
        self._search_box.grid(row=0, column=3, rowspan=2, padx=(8, 4))
        self.search = entry(self._search_box, "Search  (Ctrl+F)", width=170)
        self.search.grid(row=0, column=0)
        self.search.bind("<Return>", lambda _e: self.find(backwards=False))
        self.search.bind("<Shift-Return>", lambda _e: self.find(backwards=True))
        self.search.bind("<Escape>", lambda _e: self.clear_search())
        self._hit_label = ctk.CTkLabel(self._search_box, text="", font=T.font(12), text_color=T.MUTED, width=8)
        self._hit_label.grid(row=0, column=1, padx=(6, 0))
        icon_button(self._search_box, "up", lambda: self.find(backwards=True), "Previous match").grid(row=0, column=2)
        icon_button(self._search_box, "down", lambda: self.find(backwards=False), "Next match").grid(row=0, column=3)

        actions = ctk.CTkFrame(bar, fg_color="transparent")
        actions.grid(row=0, column=4, rowspan=2, padx=(8, 12))
        icon_button(actions, "folder", self.browse, "Open a PDF (Ctrl+O)", size=36).grid(row=0, column=0)
        self._external_btn = icon_button(actions, "open", self._open_external, "Open in your default PDF app", size=36)
        self._external_btn.grid(row=0, column=1)
        self._close_btn = icon_button(actions, "close", self.close_document, "Close document", danger=True, size=36)
        self._close_btn.grid(row=0, column=2)

    def _build_body(self):
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 22))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self._drop = DropZone(self.body, self.open_files, multiple=False, filetypes=PDF_FILETYPES,
                              title="Open a PDF to read", subtitle="PDF files")

        self._doc_view = Card(self.body, corner_radius=T.RADIUS, fg_color=VIEW_BG)
        self._doc_view.grid_columnconfigure(2, weight=1)
        self._doc_view.grid_rowconfigure(0, weight=1)
        self.thumbs = ThumbStrip(self._doc_view, self)
        self.thumbs.configure(width=150)
        self.thumbs.grid(row=0, column=0, sticky="ns", padx=(2, 0), pady=2)
        self.thumbs.grid_propagate(False)
        self._divider = ctk.CTkFrame(self._doc_view, width=1, corner_radius=0, fg_color=T.BORDER)
        self._divider.grid(row=0, column=1, sticky="ns", pady=2)
        self.view = PageView(self._doc_view, self)
        self.view.grid(row=0, column=2, sticky="nsew", padx=(0, 2), pady=2)
        self._build_controls()
        dnd.register_drop(self._doc_view, self.open_files)

    def _build_controls(self):
        """Floating pill with page navigation and zoom."""
        pill = ctk.CTkFrame(self.view, fg_color=T.CARD, bg_color=VIEW_BG, corner_radius=14,
                            border_width=1, border_color=T.BORDER)
        self._pill = pill
        col = itertools.count()
        icon_button(pill, "prev", lambda: self.go_to(self.current_page - 1), "Previous page").grid(
            row=0, column=next(col), padx=(8, 0), pady=6)
        self.page_entry = ctk.CTkEntry(pill, width=46, height=30, justify="center", corner_radius=8,
                                       border_width=1, border_color=T.BORDER, fg_color=T.INPUT,
                                       text_color=T.TEXT, font=T.font(13))
        self.page_entry.grid(row=0, column=next(col), padx=(4, 0))
        self.page_entry.bind("<Return>", self._page_entered)
        self.page_entry.bind("<FocusOut>", lambda _e: self._show_page_number())
        self._of_label = ctk.CTkLabel(pill, text="of 0", font=T.font(13), text_color=T.MUTED)
        self._of_label.grid(row=0, column=next(col), padx=(6, 2))
        icon_button(pill, "next", lambda: self.go_to(self.current_page + 1), "Next page").grid(row=0, column=next(col))
        ctk.CTkFrame(pill, width=1, height=22, fg_color=T.BORDER).grid(row=0, column=next(col), padx=6)
        icon_button(pill, "zoom_out", lambda: self.zoom_step(-1), "Zoom out (Ctrl + -)").grid(row=0, column=next(col))
        self.zoom_menu = ctk.CTkOptionMenu(pill, values=ZOOM_MENU, command=self._zoom_menu, width=104, height=30,
                                           corner_radius=8, font=T.font(13), dropdown_font=T.font(13),
                                           fg_color=T.INPUT, button_color=T.INPUT, button_hover_color=T.GHOST_HOVER,
                                           text_color=T.TEXT, dropdown_fg_color=T.CARD,
                                           dropdown_hover_color=T.GHOST_HOVER, dropdown_text_color=T.TEXT)
        self.zoom_menu.grid(row=0, column=next(col), padx=2)
        icon_button(pill, "zoom_in", lambda: self.zoom_step(1), "Zoom in (Ctrl + +)").grid(row=0, column=next(col))
        ctk.CTkFrame(pill, width=1, height=22, fg_color=T.BORDER).grid(row=0, column=next(col), padx=6)
        icon_button(pill, "fit_width", lambda: self.set_fit("width"), "Fit width").grid(row=0, column=next(col))
        icon_button(pill, "fit_page", lambda: self.set_fit("page"), "Fit page").grid(row=0, column=next(col))
        icon_button(pill, "rotate", self.rotate_view, "Rotate view").grid(row=0, column=next(col), padx=(0, 8))
        pill.place(relx=0.5, rely=1.0, y=-18, anchor="s")

    def _show_empty(self):
        self._doc_view.grid_forget()
        self._drop.grid(row=0, column=0, sticky="ew", padx=40)
        self._name.configure(text="PDF Viewer")
        self._meta.configure(text="Open a PDF to start reading")
        for widget in (self._search_box, self._external_btn, self._close_btn, self._thumb_btn):
            widget.grid_remove()
        self._badge.grid()

    def _show_document(self):
        self._drop.grid_forget()
        self._doc_view.grid(row=0, column=0, sticky="nsew")
        for widget in (self._search_box, self._external_btn, self._close_btn, self._thumb_btn):
            widget.grid()
        self._badge.grid_remove()  # give the file name the room

    # ----------------------------------------------------------- opening --
    def browse(self):
        self._drop.browse()

    def open_files(self, paths):
        pdfs, _ = core.filter_paths(paths, core.PDF_EXTENSIONS)
        if not pdfs:
            self.app.toast("Only PDF files can be opened in the viewer.", "error")
            return
        self.open(pdfs[0])

    def open(self, path: str) -> None:
        name = Path(path).name
        try:
            info = core.get_info(path)
        except PdfError as exc:
            self.app.toast(str(exc), "error")
            return
        password = None
        if info.needs_password:
            error = None
            while True:
                password = PasswordDialog(self, name, error).ask()
                if password is None:
                    return
                with pymupdf.open(path) as probe:
                    if probe.authenticate(password):
                        break
                error = "That password is incorrect. Please try again."
        try:
            doc = core.open_pdf(path, password)
            sizes = [(page.rect.width, page.rect.height) for page in doc]
            renderer = Renderer(path, password)
        except Exception as exc:
            self.app.toast(f"Could not open {name}: {exc}", "error")
            return
        if not sizes:
            doc.close()
            renderer.close()
            self.app.toast(f"{name} has no pages.", "error")
            return

        self.close_document(show_empty=False)
        remember_dir(path)
        self.doc, self.renderer, self.path, self.password = doc, renderer, path, password
        self.rotation, self.current_page, self.fit = 0, 0, "width"
        self._name.configure(text=shorten(name, 42))
        meta = f"{plural(len(sizes), 'page')}  ·  {core.human_size(info.size_bytes)}"
        if info.encrypted:
            meta += "  ·  Protected"
        self._meta.configure(text=meta)
        self._of_label.configure(text=f"of {len(sizes)}")
        self._show_document()
        self.update_idletasks()
        self.thumbs.load(sizes)
        self.view.sizes = sizes
        self.view.canvas.yview_moveto(0)
        self.view.canvas.xview_moveto(0)
        self.apply_fit(keep_position=False)
        self._show_page_number()
        self._poll()
        self.view.canvas.focus_set()

    def close_document(self, show_empty: bool = True) -> None:
        if self._poll_job:
            self.after_cancel(self._poll_job)
            self._poll_job = None
        if self.renderer:
            self.renderer.close()
        if self.doc:
            self.doc.close()
        self.doc = self.renderer = self.path = self.password = None
        self._search_gen += 1
        self.hits, self.hits_by_page, self.hit_index, self._query = [], {}, -1, ""
        self.hl_version.clear()
        self._hit_label.configure(text="")
        self.search.delete(0, "end")
        self.view.clear()
        self.thumbs.clear()
        if show_empty:
            self._show_empty()

    def _open_external(self):
        if self.path and os.path.exists(self.path):
            open_path(self.path)

    # -------------------------------------------------------- rendering ---
    def sync_wanted(self):
        if self.renderer:
            self.renderer.wanted = frozenset(self.view.wanted | self.thumbs.wanted)

    def _poll(self):
        self._poll_job = None
        if not self.renderer:
            return
        for _ in range(12):
            try:
                key, img = self.renderer.results.get_nowait()
            except queue.Empty:
                break
            (self.view if key[0] == "page" else self.thumbs).on_image(key, img)
        self._drain_search()
        self._poll_job = self.after(20, self._poll)

    # ------------------------------------------------------- navigation ---
    def go_to(self, pno: int) -> None:
        if not self.doc:
            return
        pno = max(0, min(pno, self.doc.page_count - 1))
        self.view.go_to(pno)
        self.on_page_changed(pno)

    def on_page_changed(self, pno: int) -> None:
        self.current_page = pno
        self.view._current = pno
        self._show_page_number()
        self.thumbs.select(pno)

    def _show_page_number(self):
        try:
            if self.focus_get() is self.page_entry._entry:
                return
        except (KeyError, tk.TclError):
            pass
        self.page_entry.delete(0, "end")
        if self.doc:
            self.page_entry.insert(0, str(self.current_page + 1))

    def _page_entered(self, _event=None):
        try:
            self.go_to(int(self.page_entry.get().strip()) - 1)
        except ValueError:
            pass
        self.view.canvas.focus_set()
        self._show_page_number()

    def toggle_thumbs(self):
        if self.thumbs.winfo_ismapped():
            self.thumbs.grid_remove()
            self._divider.grid_remove()
        else:
            self.thumbs.grid()
            self._divider.grid()

    # -------------------------------------------------------------- zoom --
    def _fit_zoom(self, mode: str) -> float:
        canvas = self.view.canvas
        s = self.view.scaling
        width = max(canvas.winfo_width(), 200) - 2 * PageStack.MARGIN * s - 4
        height = max(canvas.winfo_height(), 200) - 2 * PageStack.MARGIN * s - 60 * s
        # Like most viewers, fit to the page being read (not the widest page),
        # so one landscape page doesn't shrink a whole portrait document.
        w, h = self.view.rotated(min(self.current_page, len(self.view.sizes) - 1))
        zoom = width / (w * PT_TO_PX * s)
        if mode == "page":
            zoom = min(zoom, height / (h * PT_TO_PX * s))
        return max(ZOOM_MIN, min(ZOOM_MAX, zoom))

    def apply_fit(self, keep_position: bool = True):
        if not self.view.sizes or not self.fit:
            return
        self.zoom = self._fit_zoom(self.fit)
        self.zoom_menu.set("Fit width" if self.fit == "width" else "Fit page")
        self.view.layout(keep_position=keep_position)
        if self.fit == "page" and keep_position:
            self.view.go_to(self.current_page)

    def set_fit(self, mode: str):
        if not self.doc:
            return
        self.fit = mode
        self.apply_fit()

    def set_zoom(self, zoom: float):
        if not self.doc:
            return
        self.fit = None
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        self.zoom_menu.set(f"{round(self.zoom * 100)}%")
        self.view.layout()

    def zoom_step(self, direction: int):
        if not self.doc:
            return
        if direction > 0:
            target = next((z for z in ZOOM_STEPS if z > self.zoom + 0.001), ZOOM_STEPS[-1])
        else:
            target = next((z for z in reversed(ZOOM_STEPS) if z < self.zoom - 0.001), ZOOM_STEPS[0])
        self.set_zoom(target)

    def _zoom_menu(self, value: str):
        if value == "Fit width":
            self.set_fit("width")
        elif value == "Fit page":
            self.set_fit("page")
        else:
            self.set_zoom(int(value.rstrip("%")) / 100)
        self.view.canvas.focus_set()

    def rotate_view(self):
        if not self.doc:
            return
        page = self.current_page
        self.rotation = (self.rotation + 90) % 360
        self.thumbs.layout(keep_position=False)
        if self.fit:
            self.apply_fit(keep_position=False)
        else:
            self.view.layout(keep_position=False)
        self.go_to(page)

    # ------------------------------------------------------------ search --
    def highlights_for(self, pno: int):
        rects = self.hits_by_page.get(pno, [])
        current = None
        if 0 <= self.hit_index < len(self.hits) and self.hits[self.hit_index][0] == pno:
            current = self.hits[self.hit_index][1]
        return rects, current

    def _bump(self, *pages):
        for pno in pages:
            if pno is not None and pno >= 0:
                self.hl_version[pno] = self.hl_version.get(pno, 0) + 1

    def find(self, backwards: bool = False):
        if not self.doc:
            return
        query = self.search.get().strip()
        if not query:
            self.clear_search()
            return
        if query == self._query and self.hits:
            step = -1 if backwards else 1
            self._select_hit((self.hit_index + step) % len(self.hits))
            return
        self._start_search(query)

    def _start_search(self, query: str):
        self._search_gen += 1
        gen, path, password = self._search_gen, self.path, self.password
        self._query = query
        self._hit_label.configure(text="Searching…", text_color=T.MUTED)

        def work():
            hits = []
            try:
                with pymupdf.open(path) as doc:
                    if password:
                        doc.authenticate(password)
                    for pno in range(doc.page_count):
                        if gen != self._search_gen:
                            return
                        hits.extend((pno, rect) for rect in doc[pno].search_for(query))
            except Exception as exc:
                self._search_q.put((gen, "error", str(exc)))
                return
            self._search_q.put((gen, "done", hits))

        threading.Thread(target=work, daemon=True).start()

    def _drain_search(self):
        while True:
            try:
                gen, kind, payload = self._search_q.get_nowait()
            except queue.Empty:
                return
            if gen != self._search_gen:
                continue
            if kind == "error":
                self._hit_label.configure(text="Error", text_color=T.DANGER)
                continue
            old_pages = list(self.hits_by_page)
            self.hits = payload
            self.hits_by_page = {}
            for pno, rect in payload:
                self.hits_by_page.setdefault(pno, []).append(rect)
            self._bump(*old_pages, *self.hits_by_page)
            if not self.hits:
                self.hit_index = -1
                self._hit_label.configure(text="No matches", text_color=T.DANGER)
                self.view.update_visible()
                continue
            # Start at the first match on or after the page being read.
            first = next((i for i, (pno, _) in enumerate(self.hits) if pno >= self.current_page), 0)
            self.hit_index = -1
            self._select_hit(first)

    def _select_hit(self, index: int):
        old = self.hits[self.hit_index][0] if 0 <= self.hit_index < len(self.hits) else None
        self.hit_index = index
        pno, rect = self.hits[index]
        self._bump(old, pno)
        self._hit_label.configure(text=f"{index + 1} of {len(self.hits)}", text_color=T.MUTED)
        self.view.scroll_to_rect(pno, rect)
        self.on_page_changed(pno)

    def clear_search(self):
        self._search_gen += 1
        self._bump(*self.hits_by_page)
        self.hits, self.hits_by_page, self.hit_index, self._query = [], {}, -1, ""
        self._hit_label.configure(text="")
        self.search.delete(0, "end")
        self.view.update_visible()
        self.view.canvas.focus_set()

    def focus_search(self):
        if self.doc:
            self.search.focus_set()
            self.search.select_range(0, "end")
