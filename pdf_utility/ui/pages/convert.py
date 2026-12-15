"""Compress, PDF to images, images to PDF and text extraction."""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog
from typing import Callable, Sequence

import customtkinter as ctk

from ... import core
from ...core import PdfError
from .. import theme as T
from ..utils import auto_wrap, bind_click, bind_hover
from ..widgets import Segmented, checkbox, entry, field_label, ghost_button, hint, remember_dir
from .base import ToolPage, plural


class ChoiceCards(ctk.CTkFrame):
    """Large selectable cards - a friendlier radio group."""

    def __init__(self, master, options: Sequence[tuple[str, str, str, str]], value: str,
                 command: Callable[[str], None] | None = None):
        super().__init__(master, fg_color="transparent")
        self._value, self._command = value, command
        self._cards = {}
        for i, (val, title, tag, desc) in enumerate(options):
            card = ctk.CTkFrame(self, corner_radius=12, border_width=2, fg_color=T.INPUT)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == len(options) - 1 else 6))
            self.grid_columnconfigure(i, weight=1, uniform="cards")
            card.grid_columnconfigure(0, weight=1)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 0))
            top.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(top, text=title, font=T.font(14, "semibold"), text_color=T.TEXT,
                         anchor="w").grid(row=0, column=0, sticky="w")
            dot = ctk.CTkLabel(top, text="", width=18, height=18, corner_radius=9)
            dot.grid(row=0, column=1, sticky="e")
            ctk.CTkLabel(card, text=tag, font=T.font(11, "semibold"), text_color=T.ACCENT,
                         anchor="w").grid(row=1, column=0, sticky="w", padx=16)
            desc_label = ctk.CTkLabel(card, text=desc, font=T.font(12), text_color=T.MUTED, anchor="nw",
                                      justify="left", wraplength=150)
            desc_label.grid(row=2, column=0, sticky="nw", padx=16, pady=(4, 16))
            auto_wrap(desc_label, card, margin=36)
            bind_click(card, lambda v=val: self.set(v, notify=True))
            bind_hover(card, lambda c=card, v=val: self._hover(c, v, True),
                       lambda c=card, v=val: self._hover(c, v, False))
            self._cards[val] = (card, dot)
        self.set(value)

    def _hover(self, card, val, on):
        if val != self._value:
            card.configure(fg_color=T.CARD_HOVER if on else T.INPUT)

    def set(self, value: str, notify: bool = False):
        self._value = value
        for val, (card, dot) in self._cards.items():
            selected = val == value
            card.configure(border_color=T.ACCENT if selected else T.BORDER,
                           fg_color=T.ACCENT_SOFT if selected else T.INPUT)
            dot.configure(fg_color=T.ACCENT if selected else T.BORDER,
                          text=T.icon("check") if selected else "", text_color="#FFFFFF",
                          font=T.icon_font(9))
        if notify and self._command:
            self._command(value)

    def get(self) -> str:
        return self._value


class CompressPage(ToolPage):
    key = "compress"
    title = "Compress PDF"
    subtitle = "Shrink file size for email and uploads while keeping the document readable."
    blurb = "Reduce file size, keep good quality."
    action_text = "Compress"
    idle_hint = "Add a PDF and pick a compression level."

    def build_options(self):
        body = self.add_section("Compression level")
        self.level = ChoiceCards(body, [
            ("low", "Light", "LOSSLESS", "Cleans up and recompresses the file. Quality is untouched."),
            ("medium", "Recommended", "BALANCED", "Images reduced to 150 DPI. Great for sharing and on-screen reading."),
            ("high", "Strong", "SMALLEST FILE", "Images reduced to 96 DPI. Fine for screens, not for printing."),
        ], value="medium")
        self.level.grid(row=0, column=0, sticky="ew")

    def on_input_changed(self):
        if self.item:
            self.action_bar.idle(f"Current size: {core.human_size(self.item.info.size_bytes)}. "
                                 "Choose a level and press Compress.")

    def prepare(self):
        path = self.require_file()
        out = self.ask_save("compressed")
        if not out:
            return None
        self._out = out
        level = self.level.get()
        return lambda progress: core.compress_pdf(path, out, level, progress=progress)

    def on_success(self, sizes):
        before, after = sizes
        saved = (before - after) / before * 100 if before else 0
        sizes_text = f"{core.human_size(before)}  →  {core.human_size(after)}  ·  {Path(self._out).name}"
        if saved < 0.5:
            self.action_bar.success("Already well optimised",
                                    f"This file couldn't be made smaller, so a copy of the original was saved. "
                                    f"{sizes_text}", [self._out])
        else:
            self.action_bar.success(f"{saved:.0f}% smaller", sizes_text, [self._out])


class PdfToImagesPage(ToolPage):
    key = "pdf2img"
    title = "PDF to Images"
    subtitle = "Save every page - or just some - as high-quality PNG or JPG images."
    blurb = "Export pages as PNG or JPG."
    action_text = "Convert"
    idle_hint = "Add a PDF and choose the image settings."

    def build_options(self):
        body = self.add_section("Image settings")
        body.grid_columnconfigure((0, 1), weight=1)
        field_label(body, "Format").grid(row=0, column=0, sticky="w")
        self.fmt = Segmented(body, [("png", "PNG"), ("jpg", "JPG")])
        self.fmt.grid(row=1, column=0, sticky="w", pady=(6, 0))
        hint(body, "PNG is sharp and lossless. JPG files are smaller.", wrap=260).grid(
            row=2, column=0, sticky="w", pady=(6, 0))
        field_label(body, "Resolution").grid(row=0, column=1, sticky="w")
        self.dpi = Segmented(body, [("72", "72 DPI"), ("150", "150 DPI"), ("300", "300 DPI")], value="150")
        self.dpi.grid(row=1, column=1, sticky="w", pady=(6, 0))
        hint(body, "150 for screens, 300 for printing.", wrap=260).grid(row=2, column=1, sticky="w", pady=(6, 0))

        body = self.add_section("Pages", "Leave empty to convert every page.")
        self.pages = entry(body, "All pages  (or e.g. 1-3, 5)", width=300)
        self.pages.grid(row=0, column=0, sticky="w")

    def prepare(self):
        path = self.require_file()
        spec = self.pages.get()
        core.parse_page_spec(spec, self.page_count)
        folder = self.ask_folder(f"{Path(path).stem}_images")
        if not folder:
            return None
        fmt, dpi = self.fmt.get(), int(self.dpi.get())

        return lambda progress: core.pdf_to_images(path, folder, fmt=fmt, dpi=dpi, spec=spec, progress=progress)

    def on_success(self, outputs):
        folder = str(Path(outputs[0]).parent) if outputs else ""
        self.action_bar.success(f"{plural(len(outputs), 'image')} created", f"Saved in {folder}", outputs)


class ImagesToPdfPage(ToolPage):
    key = "img2pdf"
    title = "Images to PDF"
    subtitle = "Turn photos, scans and screenshots into a single, tidy PDF document."
    blurb = "Combine JPG, PNG and more into a PDF."
    action_text = "Create PDF"
    idle_hint = "Add images, arrange them, then create your PDF."
    multiple = True
    images = True
    drop_title = "Drop images here"

    def build_options(self):
        body = self.add_section("Page setup")
        body.grid_columnconfigure((0, 1), weight=1)
        field_label(body, "Page size").grid(row=0, column=0, sticky="w")
        self.page_size = Segmented(body, [("fit", "Fit to image"), ("a4", "A4"), ("letter", "US Letter")])
        self.page_size.grid(row=1, column=0, sticky="w", pady=(6, 0))
        field_label(body, "Margin").grid(row=0, column=1, sticky="w")
        self.margin = Segmented(body, [("none", "None"), ("small", "Small"), ("large", "Large")], value="small")
        self.margin.grid(row=1, column=1, sticky="w", pady=(6, 0))
        hint(body, "With A4 or Letter, landscape images get landscape pages automatically. "
                   "Photo orientation (EXIF) is respected.").grid(row=2, column=0, columnspan=2,
                                                                  sticky="w", pady=(10, 0))

    def on_input_changed(self):
        n = len(self.file_list.items)
        if n:
            self.action_bar.idle(f"{plural(n, 'image')} → {plural(n, 'page')}, in the order shown above.")

    def prepare(self):
        paths = self.file_list.paths
        if not paths:
            raise PdfError("Add at least one image.")
        out = self.ask_save("", base=paths[0])
        if not out:
            return None
        size, margin = self.page_size.get(), self.margin.get()
        return lambda progress: core.images_to_pdf(paths, out, page_size=size, margin=margin, progress=progress)

    def on_success(self, out):
        info = core.get_info(out)
        self.action_bar.success("PDF created", f"{Path(out).name}  ·  {plural(info.pages, 'page')}  ·  "
                                               f"{core.human_size(info.size_bytes)}", [out])


class ExtractTextPage(ToolPage):
    key = "text"
    title = "Extract Text"
    subtitle = "Pull the text out of a PDF to copy, search or save as a plain .txt file."
    blurb = "Copy or save the text inside a PDF."
    action_text = "Extract text"
    idle_hint = "Add a PDF, then extract its text."

    def build_options(self):
        body = self.add_section("Options")
        field_label(body, "Pages").grid(row=0, column=0, sticky="w")
        self.pages = entry(body, "All pages  (or e.g. 1-3, 5)", width=300)
        self.pages.grid(row=1, column=0, sticky="w", pady=(6, 12))
        self.headers = checkbox(body, "Mark where each page starts", value=True)
        self.headers.grid(row=2, column=0, sticky="w")

        self._result = self.add_section("Extracted text")
        self._result_section = self._result.master
        self._result_section.grid_remove()
        tools = ctk.CTkFrame(self._result, fg_color="transparent")
        tools.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tools.grid_columnconfigure(0, weight=1)
        self._stats = ctk.CTkLabel(tools, text="", font=T.font(12), text_color=T.MUTED, anchor="w")
        self._stats.grid(row=0, column=0, sticky="w")
        ghost_button(tools, "Copy all", self._copy, width=90).grid(row=0, column=1, padx=(0, 6))
        ghost_button(tools, "Save as .txt", self._save, width=110).grid(row=0, column=2)
        self.textbox = ctk.CTkTextbox(self._result, height=320, corner_radius=10, border_width=1,
                                      border_color=T.BORDER, fg_color=T.INPUT, text_color=T.TEXT,
                                      font=ctk.CTkFont(family="Consolas" if T.FONT_FAMILY == "Segoe UI"
                                                       else "Courier", size=12), wrap="word")
        self.textbox.grid(row=1, column=0, sticky="nsew")

    def on_input_changed(self):
        self._result_section.grid_remove()

    def prepare(self):
        path = self.require_file()
        spec = self.pages.get()
        core.parse_page_spec(spec, self.page_count)
        headers = bool(self.headers.get())
        return lambda progress: core.extract_text(path, spec, page_headers=headers, progress=progress)

    def on_success(self, text: str):
        self._text = text
        self.textbox.configure(state="normal")
        self.textbox.delete("1.0", "end")
        self.textbox.insert("1.0", text)
        self.textbox.configure(state="disabled")
        self._result_section.grid()
        body_chars = len("".join(line for line in text.splitlines() if not line.startswith("────────")).strip())
        words = len(text.split())
        self._stats.configure(text=f"{words:,} words  ·  {len(text):,} characters")
        if body_chars == 0:
            self.action_bar.success("No text found",
                                    "This PDF probably contains scanned images rather than real text.")
        else:
            self.action_bar.success("Text extracted", "Copy it or save it as a .txt file below.")
        self.after(50, lambda: self.body._parent_canvas.yview_moveto(1.0))

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(getattr(self, "_text", ""))
        self.app.toast("Text copied to the clipboard.", "success")

    def _save(self):
        if not getattr(self, "_text", None):
            return
        try:
            out = self.ask_save("", ext=".txt", filetypes=[("Text files", "*.txt")])
        except PdfError as exc:
            self.app.toast(str(exc), "error")
            return
        if not out:
            return
        Path(out).write_text(self._text, encoding="utf-8")
        remember_dir(out)
        self.action_bar.success("Text saved", Path(out).name, [out])
