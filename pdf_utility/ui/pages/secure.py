"""Protect, unlock, watermark and page numbers."""

from __future__ import annotations

from pathlib import Path
from tkinter import colorchooser
from typing import Callable

import customtkinter as ctk
import pymupdf

from ... import core
from ...core import PdfError
from .. import theme as T
from ..widgets import SliderField, checkbox, entry, field_label, ghost_button, hint, option_menu
from .base import ToolPage, plural


# ------------------------------------------------------------ security -----
def password_strength(pw: str) -> tuple[str, tuple[str, str], float]:
    score = 0
    if len(pw) >= 8:
        score += 1
    if len(pw) >= 12:
        score += 1
    if any(c.islower() for c in pw) and any(c.isupper() for c in pw):
        score += 1
    if any(c.isdigit() for c in pw):
        score += 1
    if any(not c.isalnum() for c in pw):
        score += 1
    if not pw:
        return "", T.BORDER, 0
    if score <= 1:
        return "Weak", T.DANGER, 0.25
    if score <= 3:
        return "Good", ("#D97706", "#FBBF24"), 0.6
    return "Strong", T.SUCCESS, 1.0


class ProtectPage(ToolPage):
    key = "protect"
    title = "Protect PDF"
    subtitle = "Lock a PDF with a password using strong AES-256 encryption."
    blurb = "Add a password and permissions."
    action_text = "Protect PDF"
    idle_hint = "Add a PDF, then choose a password."

    def build_options(self):
        body = self.add_section("Password", "Anyone opening the PDF will need this password.")
        field_label(body, "Password").grid(row=0, column=0, sticky="w")
        self.pw = entry(body, "Enter a password", show="•", width=320)
        self.pw.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.pw.bind("<KeyRelease>", lambda _e: self._update_strength())

        meter = ctk.CTkFrame(body, fg_color="transparent")
        meter.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self._bar = ctk.CTkProgressBar(meter, width=200, height=5, corner_radius=3, fg_color=T.BORDER)
        self._bar.set(0)
        self._bar.grid(row=0, column=0)
        self._strength = ctk.CTkLabel(meter, text="", font=T.font(12, "semibold"), width=60, anchor="w")
        self._strength.grid(row=0, column=1, padx=(10, 0))

        field_label(body, "Confirm password").grid(row=3, column=0, sticky="w", pady=(14, 0))
        self.pw2 = entry(body, "Type it again", show="•", width=320)
        self.pw2.grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.show = checkbox(body, "Show passwords")
        self.show.configure(command=self._toggle_show)
        self.show.grid(row=5, column=0, sticky="w", pady=(12, 0))

        body = self.add_section("Permissions", "What people can do after opening the document.")
        body.grid_columnconfigure((0, 1), weight=1)
        self.allow_print = checkbox(body, "Allow printing", value=True)
        self.allow_copy = checkbox(body, "Allow copying text and images")
        self.allow_modify = checkbox(body, "Allow editing")
        self.allow_annotate = checkbox(body, "Allow comments and form filling")
        for i, box in enumerate((self.allow_print, self.allow_copy, self.allow_modify, self.allow_annotate)):
            box.grid(row=i // 2, column=i % 2, sticky="w", pady=6)

    def _toggle_show(self):
        char = "" if self.show.get() else "•"
        self.pw.configure(show=char)
        self.pw2.configure(show=char)

    def _update_strength(self):
        label, color, value = password_strength(self.pw.get())
        self._bar.configure(progress_color=color)
        self._bar.set(value)
        self._strength.configure(text=label, text_color=color)

    def prepare(self):
        path = self.require_file()
        pw, pw2 = self.pw.get(), self.pw2.get()
        if not pw:
            raise PdfError("Enter a password.")
        if pw != pw2:
            raise PdfError("The two passwords don't match.")
        out = self.ask_save("protected")
        if not out:
            return None
        opts = dict(allow_print=bool(self.allow_print.get()), allow_copy=bool(self.allow_copy.get()),
                    allow_modify=bool(self.allow_modify.get()),
                    allow_annotate=bool(self.allow_annotate.get()))
        return lambda progress: core.protect_pdf(path, out, pw, progress=progress, **opts)

    def on_success(self, out):
        self.action_bar.success("PDF protected", f"{Path(out).name} now needs the password to open. "
                                                 "Keep it somewhere safe - it can't be recovered.", [out])


class UnlockPage(ToolPage):
    key = "unlock"
    title = "Unlock PDF"
    subtitle = "Remove the password and restrictions from a PDF you have the password for."
    blurb = "Remove a known password."
    action_text = "Unlock PDF"
    idle_hint = "Add a protected PDF."
    allow_protected = True

    def build_options(self):
        body = self.add_section("Password")
        self._body = body
        field_label(body, "Current password").grid(row=0, column=0, sticky="w")
        self.pw = entry(body, "Enter the PDF's password", show="•", width=320)
        self.pw.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.pw.bind("<Return>", lambda _e: self.run())
        self._hint = hint(body, "Only use this on documents you're allowed to unlock.")
        self._hint.grid(row=2, column=0, sticky="w", pady=(8, 0))

    def on_input_changed(self):
        info = getattr(self.item, "info", None)
        if not info:
            return
        if info.needs_password:
            self.pw.configure(state="normal")
            self.action_bar.idle("This PDF needs a password to open. Enter it above.")
            self.pw.focus_set()
        elif info.encrypted:
            self.pw.configure(state="normal")
            self.action_bar.idle("No password is needed to open this PDF, but it has restrictions. "
                                 "Unlocking removes them.")
        else:
            self.action_bar.idle("This PDF isn't protected - there's nothing to unlock.")

    def prepare(self):
        path = self.require_file()
        info = self.item.info
        if not info.encrypted:
            raise PdfError("This PDF isn't protected - there's nothing to unlock.")
        pw = self.pw.get()
        if info.needs_password:
            if not pw:
                raise PdfError("Enter the password first.")
            with pymupdf.open(path) as doc:
                if not doc.authenticate(pw):
                    raise PdfError("The password is incorrect.")
        out = self.ask_save("unlocked")
        if not out:
            return None
        return lambda progress: core.unlock_pdf(path, out, pw, progress=progress)

    def on_success(self, out):
        self.action_bar.success("PDF unlocked", f"{Path(out).name} opens without a password now.", [out])


# ------------------------------------------------------------ stamping -----
class StampPreview(ctk.CTkFrame):
    """Renders the first page with the stamp applied, updated as options change."""

    def __init__(self, master, apply: Callable[[pymupdf.Document], int], width: int = 230):
        super().__init__(master, fg_color="transparent")
        self._apply, self._width = apply, width
        self._path = None
        self._after = None
        self._image = None
        ctk.CTkLabel(self, text="LIVE PREVIEW", font=T.font(11, "semibold"),
                     text_color=T.SUBTLE).grid(row=0, column=0, sticky="w", pady=(0, 8))
        self._frame = ctk.CTkFrame(self, fg_color=T.INPUT, corner_radius=10, border_width=1,
                                   border_color=T.BORDER, width=width + 24, height=int(width * 1.414) + 24)
        self._frame.grid(row=1, column=0)
        self._frame.grid_propagate(False)
        self._frame.grid_columnconfigure(0, weight=1)
        self._frame.grid_rowconfigure(0, weight=1)
        self._label = ctk.CTkLabel(self._frame, text="Add a PDF to\nsee a preview", font=T.font(12),
                                   text_color=T.SUBTLE)
        self._label.grid(row=0, column=0)

    def set_path(self, path: str | None):
        self._path = path
        self.refresh()

    def refresh(self):
        if self._after:
            self.after_cancel(self._after)
        self._after = self.after(180, self._render)

    def _render(self):
        self._after = None
        if not self._path:
            self._label.configure(image=None, text="Add a PDF to\nsee a preview")
            self._image = None
            return
        try:
            with core.open_pdf(self._path) as doc:
                pno = self._apply(doc)
                page = doc[pno]
                ratio = page.rect.height / max(page.rect.width, 1)
                max_h = int(self._width * 1.414)
                width = self._width if self._width * ratio <= max_h else int(max_h / ratio)
                img = core.render_page_image(page, width * 2)
            self._image = ctk.CTkImage(light_image=img, size=(width, int(width * ratio)))
            self._label.configure(image=self._image, text="")
        except Exception:
            self._image = None
            self._label.configure(image=None, text="Preview\nunavailable")


def _hex_to_rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


class ColorSwatches(ctk.CTkFrame):
    PRESETS = ["#808080", "#E11D48", "#2563EB", "#059669", "#111827"]

    def __init__(self, master, value: str, command: Callable[[], None]):
        super().__init__(master, fg_color="transparent")
        self._value, self._command = value, command
        self._buttons = {}
        for i, color in enumerate(self.PRESETS):
            btn = ctk.CTkButton(self, text="", width=28, height=28, corner_radius=14, fg_color=color,
                                hover_color=color, border_width=3, command=lambda c=color: self.set(c))
            btn.grid(row=0, column=i, padx=(0, 8))
            self._buttons[color] = btn
        ghost_button(self, "Custom…", self._custom, width=80, height=30).grid(row=0, column=len(self.PRESETS))
        self.set(value, notify=False)

    def _custom(self):
        result = colorchooser.askcolor(color=self._value, parent=self.winfo_toplevel(),
                                       title="Choose watermark colour")
        if result and result[1]:
            self.set(result[1].upper())

    def set(self, color: str, notify: bool = True):
        self._value = color
        for c, btn in self._buttons.items():
            btn.configure(border_color=T.ACCENT if c == color else T.CARD)
        if notify:
            self._command()

    def get(self) -> str:
        return self._value


class WatermarkPage(ToolPage):
    key = "watermark"
    title = "Add Watermark"
    subtitle = "Stamp text such as CONFIDENTIAL or DRAFT across your pages."
    blurb = "Stamp text over every page."
    action_text = "Add watermark"
    idle_hint = "Add a PDF and design your watermark."

    def build_options(self):
        body = self.add_section("Watermark")
        body.grid_columnconfigure(0, weight=1)
        form = ctk.CTkFrame(body, fg_color="transparent")
        form.grid(row=0, column=0, sticky="new", padx=(0, 28))
        form.grid_columnconfigure(0, weight=1)
        refresh = lambda *_: self.preview.refresh()  # noqa: E731

        field_label(form, "Text").grid(row=0, column=0, sticky="w")
        self.text = entry(form, "e.g. CONFIDENTIAL", width=300)
        self.text.insert(0, "CONFIDENTIAL")
        self.text.grid(row=1, column=0, sticky="ew", pady=(6, 16))
        self.text.bind("<KeyRelease>", refresh)

        self.font_size = SliderField(form, "Font size", 16, 140, 64, lambda v: f"{v:.0f} pt", steps=124, command=refresh)
        self.font_size.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        self.opacity = SliderField(form, "Opacity", 5, 100, 25, lambda v: f"{v:.0f}%", steps=95, command=refresh)
        self.opacity.grid(row=3, column=0, sticky="ew", pady=(0, 14))
        self.angle = SliderField(form, "Angle", -90, 90, 45, lambda v: f"{v:.0f}°", steps=36, command=refresh)
        self.angle.grid(row=4, column=0, sticky="ew", pady=(0, 16))

        field_label(form, "Colour").grid(row=5, column=0, sticky="w")
        self.color = ColorSwatches(form, "#808080", refresh)
        self.color.grid(row=6, column=0, sticky="w", pady=(6, 16))

        field_label(form, "Pages").grid(row=7, column=0, sticky="w")
        self.pages = entry(form, "All pages  (or e.g. 1-3, 5)", width=300)
        self.pages.grid(row=8, column=0, sticky="ew", pady=(6, 0))

        self.preview = StampPreview(body, self._apply_preview)
        self.preview.grid(row=0, column=1, sticky="ne")

    def _stamp_options(self):
        return dict(fontsize=self.font_size.get(), opacity=self.opacity.get() / 100,
                    angle=self.angle.get(), color=_hex_to_rgb(self.color.get()))

    def _apply_preview(self, doc):
        text = self.text.get().strip()
        if text:
            core.stamp_watermark(doc[0], text, **self._stamp_options())
        return 0

    def on_input_changed(self):
        self.preview.set_path(self.path)

    def prepare(self):
        path = self.require_file()
        text = self.text.get().strip()
        if not text:
            raise PdfError("Enter the watermark text.")
        spec = self.pages.get()
        core.parse_page_spec(spec, self.page_count)
        out = self.ask_save("watermarked")
        if not out:
            return None
        opts = self._stamp_options()
        return lambda progress: core.watermark_pdf(path, out, text, spec=spec, progress=progress, **opts)

    def on_success(self, out):
        self.action_bar.success("Watermark added", Path(out).name, [out])


class PageNumbersPage(ToolPage):
    key = "numbers"
    title = "Page Numbers"
    subtitle = "Number your pages with the position and style you like."
    blurb = "Add page numbers to a document."
    action_text = "Add numbers"
    idle_hint = "Add a PDF and choose a numbering style."

    POSITIONS = {
        "Bottom centre": "bottom-center", "Bottom right": "bottom-right", "Bottom left": "bottom-left",
        "Top centre": "top-center", "Top right": "top-right", "Top left": "top-left",
    }
    FORMATS = {
        "1": "{n}", "Page 1": "Page {n}", "Page 1 of N": "Page {n} of {total}",
        "1 / N": "{n} / {total}", "- 1 -": "- {n} -",
    }

    def build_options(self):
        body = self.add_section("Numbering")
        body.grid_columnconfigure(0, weight=1)
        form = ctk.CTkFrame(body, fg_color="transparent")
        form.grid(row=0, column=0, sticky="new", padx=(0, 28))
        form.grid_columnconfigure(0, weight=1)
        refresh = lambda *_: self.preview.refresh()  # noqa: E731

        field_label(form, "Position").grid(row=0, column=0, sticky="w")
        self.position = option_menu(form, list(self.POSITIONS), "Bottom centre", refresh, width=240)
        self.position.grid(row=1, column=0, sticky="w", pady=(6, 16))

        field_label(form, "Style").grid(row=2, column=0, sticky="w")
        self.fmt = option_menu(form, list(self.FORMATS), "Page 1 of N", refresh, width=240)
        self.fmt.grid(row=3, column=0, sticky="w", pady=(6, 16))

        field_label(form, "Start counting at").grid(row=4, column=0, sticky="w")
        self.start = entry(form, "1", width=100)
        self.start.insert(0, "1")
        self.start.grid(row=5, column=0, sticky="w", pady=(6, 16))
        self.start.bind("<KeyRelease>", refresh)

        self.font_size = SliderField(form, "Font size", 7, 24, 11, lambda v: f"{v:.0f} pt", steps=17, command=refresh)
        self.font_size.grid(row=6, column=0, sticky="ew", pady=(0, 14))

        self.skip_first = checkbox(form, "Don't number the first page (cover)")
        self.skip_first.configure(command=refresh)
        self.skip_first.grid(row=7, column=0, sticky="w")

        self.preview = StampPreview(body, self._apply_preview)
        self.preview.grid(row=0, column=1, sticky="ne")

    def _start(self) -> int:
        try:
            return int(self.start.get().strip() or "1")
        except ValueError:
            raise PdfError("'Start counting at' must be a whole number.") from None

    def _apply_preview(self, doc):
        try:
            start = self._start()
        except PdfError:
            start = 1
        pno = 1 if self.skip_first.get() and doc.page_count > 1 else 0
        if not (self.skip_first.get() and pno == 0):
            label = self.FORMATS[self.fmt.get()].format(n=start + pno, total=doc.page_count + start - 1)
            core.stamp_page_number(doc[pno], label, position=self.POSITIONS[self.position.get()],
                                   fontsize=self.font_size.get())
        return pno

    def on_input_changed(self):
        self.preview.set_path(self.path)
        if self.item:
            self.action_bar.idle(f"{plural(self.page_count, 'page')} will be numbered.")

    def prepare(self):
        path = self.require_file()
        start = self._start()
        out = self.ask_save("numbered")
        if not out:
            return None
        opts = dict(position=self.POSITIONS[self.position.get()], fmt=self.FORMATS[self.fmt.get()],
                    start=start, fontsize=self.font_size.get(), skip_first=bool(self.skip_first.get()))
        return lambda progress: core.add_page_numbers(path, out, progress=progress, **opts)

    def on_success(self, out):
        self.action_bar.success("Page numbers added", Path(out).name, [out])
