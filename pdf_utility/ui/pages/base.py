"""Base class shared by every tool page."""

from __future__ import annotations

import os
from pathlib import Path
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageOps

from ... import core
from ...core import PdfError
from .. import dnd
from .. import theme as T
from ..widgets import (ActionBar, DropZone, FileCard, FileItem, FileList, IconBadge, Section,
                       remember_dir, session)

Job = Callable[[Callable[[float, str], None]], object]

PDF_FILETYPES = [("PDF files", "*.pdf")]
IMAGE_FILETYPES = [("Images", " ".join(f"*{e}" for e in core.IMAGE_EXTENSIONS))]


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def describe_pdf(path: str, allow_protected: bool = False) -> FileItem:
    info = core.get_info(path)
    if info.needs_password and not allow_protected:
        raise PdfError(f"'{Path(path).name}' is password protected. Unlock it first with Unlock PDF.")
    parts = []
    if not info.needs_password:
        parts.append(plural(info.pages, "page"))
    parts.append(core.human_size(info.size_bytes))
    if info.needs_password:
        badge = "Protected · password required"
    elif info.encrypted:
        badge = "Protected · permission restrictions"
    else:
        badge = None
    thumb = None if info.needs_password else core.render_thumbnail(path, width=140)
    item = FileItem(path, "  ·  ".join(parts), thumb, badge)
    item.info = info
    return item


def describe_image(path: str) -> FileItem:
    try:
        with Image.open(path) as im:
            fmt = im.format or Path(path).suffix.upper().lstrip(".")
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            thumb = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
            thumb.thumbnail((160, 160))
    except Exception as exc:
        raise PdfError(f"Could not read image '{Path(path).name}'.") from exc
    meta = f"{w} × {h} px  ·  {fmt}  ·  {core.human_size(os.path.getsize(path))}"
    return FileItem(path, meta, thumb)


class ToolPage(ctk.CTkFrame):
    key = ""
    title = ""
    subtitle = ""
    action_text = "Start"
    idle_hint = "Add a file and choose your options."
    multiple = False
    images = False  # accept images instead of PDFs
    allow_protected = False
    drop_title = "Drop your PDF here"

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.color = T.TOOL_COLORS[self.key]
        self.item: FileItem | None = None
        self._section_row = 1
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=36, pady=(28, 16))
        header.grid_columnconfigure(1, weight=1)
        IconBadge(header, self.key, self.color, size=52, icon_size=22).grid(row=0, column=0, rowspan=2,
                                                                            padx=(0, 16))
        ctk.CTkLabel(header, text=self.title, font=T.font(24, "bold"), text_color=T.TEXT,
                     anchor="w").grid(row=0, column=1, sticky="sw")
        ctk.CTkLabel(header, text=self.subtitle, font=T.font(13), text_color=T.MUTED,
                     anchor="w").grid(row=1, column=1, sticky="nw")

        # Scrollable body
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                           scrollbar_button_color=T.BORDER,
                                           scrollbar_button_hover_color=T.SUBTLE)
        self.body.grid(row=1, column=0, sticky="nsew", padx=(22, 14))
        self.body.grid_columnconfigure(0, weight=1)

        self._build_input()
        self.build_options()

        self.action_bar = ActionBar(self, self.action_text, self.run, self.idle_hint)
        self.action_bar.grid(row=2, column=0, sticky="ew", padx=36, pady=(10, 26))

    # ------------------------------------------------------------ layout --
    def add_section(self, title: str, subtitle: str | None = None) -> ctk.CTkFrame:
        section = Section(self.body, title, subtitle)
        section.grid(row=self._section_row, column=0, sticky="ew", padx=14, pady=(0, 14))
        self._section_row += 1
        return section.body

    def build_options(self) -> None:
        """Override to add option sections."""

    # ------------------------------------------------------------- input --
    @property
    def extensions(self):
        return core.IMAGE_EXTENSIONS if self.images else core.PDF_EXTENSIONS

    @property
    def filetypes(self):
        return IMAGE_FILETYPES if self.images else PDF_FILETYPES

    def describe(self, path: str) -> FileItem:
        if self.images:
            return describe_image(path)
        return describe_pdf(path, self.allow_protected)

    def _build_input(self) -> None:
        kind = "images" if self.images else ("PDF files" if self.multiple else "PDF file")
        sub = f"{'Multiple ' + kind if self.multiple else 'One ' + kind}"
        self._drop = DropZone(self.body, self.add_files, multiple=self.multiple,
                              filetypes=self.filetypes, title=self.drop_title, subtitle=sub)
        self._drop.grid(row=0, column=0, sticky="ew", padx=14, pady=(0, 14))

        if self.multiple:
            self._list_section = Section(self.body, "Your files" if not self.images else "Your images")
            self.file_list = FileList(self._list_section.body, self._list_changed, self.browse,
                                      icon_name="image" if self.images else "document",
                                      color=self.color, unit="image" if self.images else "file",
                                      on_view=None if self.images else self.app.open_in_viewer)
            self.file_list.grid(row=0, column=0, sticky="ew")
        else:
            self._card = FileCard(self.body, self.browse, self.clear_file,
                                  on_view=lambda: self.path and self.app.open_in_viewer(self.path))

    def browse(self) -> None:
        self._drop.browse()

    def add_files(self, paths: list[str]) -> None:
        if self.app.is_busy:
            self.app.toast("Please wait for the current task to finish.", "info")
            return
        accepted, rejected = core.filter_paths(paths, self.extensions)
        errors = []
        if rejected:
            kind = "images" if self.images else "PDF files"
            errors.append(f"{plural(len(rejected), 'file')} skipped (only {kind} are supported).")
        if not self.multiple:
            accepted = accepted[:1]
        existing = set(self.file_list.paths) if self.multiple else set()
        items = []
        for path in accepted:
            if os.path.abspath(path) in {os.path.abspath(p) for p in existing}:
                continue
            try:
                items.append(self.describe(path))
            except PdfError as exc:
                errors.append(str(exc))
        if items:
            remember_dir(items[0].path)
        if errors:
            self.app.toast("\n".join(errors[:3]), "error")
        if not items:
            return
        if self.multiple:
            self.file_list.add(items)
        else:
            self._set_item(items[0])

    def _set_item(self, item: FileItem | None) -> None:
        self.item = item
        if item is None:
            self._card.grid_forget()
            self._drop.grid(row=0, column=0, sticky="ew", padx=14, pady=(0, 14))
        else:
            self._drop.grid_forget()
            self._card.show(item, "document", self.color)
            self._card.grid(row=0, column=0, sticky="ew", padx=14, pady=(0, 14))
            dnd.register_drop(self._card, self.add_files)
        self.action_bar.idle(self.loaded_hint())
        self.on_input_changed()

    def clear_file(self) -> None:
        self._set_item(None)

    def _list_changed(self) -> None:
        if self.file_list.items:
            self._drop.grid_forget()
            self._list_section.grid(row=0, column=0, sticky="ew", padx=14, pady=(0, 14))
            dnd.register_drop(self._list_section, self.add_files)
        else:
            self._list_section.grid_forget()
            self._drop.grid(row=0, column=0, sticky="ew", padx=14, pady=(0, 14))
        self.action_bar.idle(self.loaded_hint())
        self.on_input_changed()

    def loaded_hint(self) -> str:
        has_input = bool(self.file_list.items) if self.multiple else self.item is not None
        if not has_input:
            return self.idle_hint
        return f"All set. Adjust the options, then press “{self.action_text}”."

    def on_input_changed(self) -> None:
        """Override to react to a new file selection."""

    @property
    def path(self) -> str | None:
        return self.item.path if self.item else None

    @property
    def page_count(self) -> int:
        info = getattr(self.item, "info", None)
        return info.pages if info else 0

    def require_file(self) -> str:
        if not self.path:
            raise PdfError("Add a PDF file first.")
        if not os.path.exists(self.path):
            raise PdfError("The selected file no longer exists.")
        return self.path

    # ------------------------------------------------------------ output --
    def ask_save(self, suffix: str, ext: str = ".pdf", filetypes=None, base: str | None = None) -> str | None:
        base_path = Path(base or self.path or "document")
        initial_dir = base_path.parent if base_path.parent.exists() and str(base_path.parent) != "." \
            else Path(session["last_dir"])
        name = f"{base_path.stem}_{suffix}{ext}" if suffix else f"{base_path.stem}{ext}"
        path = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(), title="Save as", defaultextension=ext,
            initialfile=name, initialdir=str(initial_dir),
            filetypes=filetypes or [("PDF files", "*.pdf")])
        if not path:
            return None
        if self.path and os.path.abspath(path) == os.path.abspath(self.path):
            raise PdfError("Choose a different name - the original file can't be overwritten.")
        remember_dir(path)
        return path

    def ask_folder(self, folder_name: str) -> str | None:
        initial = Path(self.path).parent if self.path else Path(session["last_dir"])
        folder = filedialog.askdirectory(parent=self.winfo_toplevel(), initialdir=str(initial),
                                         title="Choose where to save the files", mustexist=True)
        if not folder:
            return None
        remember_dir(folder)
        return core.unique_path(Path(folder) / folder_name)

    # --------------------------------------------------------------- run --
    def prepare(self) -> Job | None:
        """Validate options, ask for an output location and return the job."""
        raise NotImplementedError

    def on_success(self, result) -> None:
        self.action_bar.success("Done!", "", [result] if isinstance(result, str) else [])

    def run(self) -> None:
        if self.app.is_busy:
            self.app.toast("Another task is still running.", "info")
            return
        try:
            job = self.prepare()
        except PdfError as exc:
            self.action_bar.error("Not ready yet", str(exc))
            return
        if job is None:
            return
        self.app.run_task(job, on_progress=lambda f, m: self.action_bar.running(f, m),
                          on_done=self._finished, on_error=self._failed)

    def _finished(self, result) -> None:
        self.on_success(result)

    def _failed(self, exc: BaseException) -> None:
        if isinstance(exc, PdfError):
            self.action_bar.error("Couldn't complete the task", str(exc))
        else:
            self.action_bar.error("Something went wrong", f"{type(exc).__name__}: {exc}")
