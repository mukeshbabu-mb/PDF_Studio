"""Merge, split, organize and rotate."""

from __future__ import annotations

from pathlib import Path

import customtkinter as ctk

from ... import core
from ...core import PdfError
from .. import theme as T
from ..widgets import Segmented, checkbox, entry, field_label, hint
from .base import ToolPage, plural


class MergePage(ToolPage):
    key = "merge"
    title = "Merge PDF"
    subtitle = "Combine several PDFs into a single document, in the order you choose."
    blurb = "Combine multiple PDFs into one file."
    action_text = "Merge PDFs"
    idle_hint = "Add two or more PDF files, put them in order, then merge."
    multiple = True
    drop_title = "Drop PDF files here"

    def build_options(self):
        body = self.add_section("Options")
        self.bookmarks = checkbox(body, "Add a bookmark for each file", value=True)
        self.bookmarks.grid(row=0, column=0, sticky="w")
        hint(body, "Bookmarks let readers jump straight to where each original document starts. "
                   "Existing bookmarks are kept and nested underneath.").grid(row=1, column=0, sticky="w",
                                                                             padx=(30, 0), pady=(2, 0))

    def on_input_changed(self):
        items = self.file_list.items
        if items:
            pages = sum(getattr(it, "info").pages for it in items)
            note = "" if len(items) > 1 else " Add at least one more file."
            self.action_bar.idle(f"{plural(len(items), 'file')} · {plural(pages, 'page')} in total.{note}")

    def prepare(self):
        paths = self.file_list.paths
        if len(paths) < 2:
            raise PdfError("Add at least two PDF files to merge.")
        out = self.ask_save("", base=str(Path(paths[0]).parent / "merged"))
        if not out:
            return None
        if any(Path(out).resolve() == Path(p).resolve() for p in paths):
            raise PdfError("Choose a different name - an input file can't be overwritten.")
        bookmarks = bool(self.bookmarks.get())
        return lambda progress: core.merge_pdfs(paths, out, bookmarks=bookmarks, progress=progress)

    def on_success(self, out):
        info = core.get_info(out)
        self.action_bar.success("PDFs merged", f"{Path(out).name}  ·  {plural(info.pages, 'page')}  ·  "
                                               f"{core.human_size(info.size_bytes)}", [out])


class _PageSpecMixin:
    """Helper for an optional page-selection entry."""

    def page_entry(self, master, placeholder="e.g. 1-3, 5, 8-", width=300):
        box = entry(master, placeholder, width=width)
        box.bind("<KeyRelease>", lambda _e: self.update_summary())
        return box

    def update_summary(self):
        pass


class SplitPage(_PageSpecMixin, ToolPage):
    key = "split"
    title = "Split PDF"
    subtitle = "Break a PDF into separate files - every page, fixed-size parts or custom ranges."
    blurb = "Separate pages into multiple files."
    action_text = "Split PDF"
    idle_hint = "Add a PDF and choose how to split it."

    def build_options(self):
        body = self.add_section("How do you want to split it?")
        self.mode = Segmented(body, [("each", "Every page"), ("chunks", "Every N pages"),
                                     ("ranges", "Custom ranges")], command=lambda _v: self._mode_changed())
        self.mode.grid(row=0, column=0, sticky="w")

        self._field = ctk.CTkFrame(body, fg_color="transparent")
        self._field.grid(row=1, column=0, sticky="ew", pady=(16, 0))
        self._field_label = field_label(self._field, "")
        self._field_label.grid(row=0, column=0, sticky="w")
        self.chunk = entry(self._field, "e.g. 2", width=120)
        self.chunk.insert(0, "2")
        self.chunk.bind("<KeyRelease>", lambda _e: self.update_summary())
        self.ranges = self.page_entry(self._field, "e.g. 1-3, 4-6, 7-")
        self._field_hint = hint(self._field, "")
        self._field_hint.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self._mode_changed()

    def _mode_changed(self):
        mode = self.mode.get()
        self.chunk.grid_forget()
        self.ranges.grid_forget()
        if mode == "each":
            self._field.grid_remove()
        else:
            self._field.grid()
            if mode == "chunks":
                self._field_label.configure(text="Pages per file")
                self.chunk.grid(row=1, column=0, sticky="w", pady=(6, 0))
                self._field_hint.configure(text="The last file gets whatever pages are left over.")
            else:
                self._field_label.configure(text="Page ranges")
                self.ranges.grid(row=1, column=0, sticky="w", pady=(6, 0))
                self._field_hint.configure(text="Each comma-separated range becomes one file. "
                                                "Use 8- for \"page 8 to the end\".")
        self.update_summary()

    def _groups(self) -> int:
        n = self.page_count
        mode = self.mode.get()
        if mode == "each":
            return n
        if mode == "chunks":
            try:
                size = int(self.chunk.get().strip())
                assert size >= 1
            except (ValueError, AssertionError):
                raise PdfError("Pages per file must be a whole number of at least 1.") from None
            return -(-n // size)
        parts = [p for p in self.ranges.get().replace(";", ",").split(",") if p.strip()]
        if not parts:
            raise PdfError("Enter at least one page range, e.g. 1-3, 4-6.")
        for part in parts:
            core.parse_page_spec(part, n)
        return len(parts)

    def update_summary(self):
        if not self.item:
            return
        try:
            count = self._groups()
            self.action_bar.idle(f"{plural(self.page_count, 'page')} → will create {plural(count, 'file')}.")
        except PdfError as exc:
            self.action_bar.idle(str(exc))

    def on_input_changed(self):
        self.update_summary()

    def prepare(self):
        path = self.require_file()
        self._groups()  # validate before asking for a folder
        folder = self.ask_folder(f"{Path(path).stem}_split")
        if not folder:
            return None
        mode = self.mode.get()
        value = self.chunk.get() if mode == "chunks" else self.ranges.get()
        return lambda progress: core.split_pdf(path, folder, mode, value, progress=progress)

    def on_success(self, outputs):
        folder = str(Path(outputs[0]).parent) if outputs else ""
        self.action_bar.success(f"Split into {plural(len(outputs), 'file')}", f"Saved in {folder}", outputs)


class OrganizePage(_PageSpecMixin, ToolPage):
    key = "organize"
    title = "Organize Pages"
    subtitle = "Delete pages, pull out the ones you need, reorder or reverse the document."
    blurb = "Delete, extract or reorder pages."
    action_text = "Apply changes"
    idle_hint = "Add a PDF and choose what to do with its pages."

    HINTS = {
        "delete": "Pages listed here are removed. Example: 2, 5-7",
        "extract": "Only these pages are kept, in exactly the order you type - so this also reorders. "
                   "Example: 3, 1, 2, 4-",
        "reverse": "The last page becomes the first. No page numbers needed.",
    }

    def build_options(self):
        body = self.add_section("What would you like to do?")
        self.action = Segmented(body, [("delete", "Delete pages"), ("extract", "Extract / reorder"),
                                       ("reverse", "Reverse order")], command=lambda _v: self._changed())
        self.action.grid(row=0, column=0, sticky="w")
        self._label = field_label(body, "Pages")
        self._label.grid(row=1, column=0, sticky="w", pady=(16, 0))
        self.pages = self.page_entry(body)
        self.pages.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self._hint = hint(body, "")
        self._hint.grid(row=3, column=0, sticky="w", pady=(6, 0))
        self._changed()

    def _changed(self):
        action = self.action.get()
        if action == "reverse":
            self._label.grid_remove()
            self.pages.grid_remove()
        else:
            self._label.grid()
            self.pages.grid()
        self._hint.configure(text=self.HINTS[action])
        self.update_summary()

    def update_summary(self):
        if not self.item:
            return
        n = self.page_count
        action = self.action.get()
        spec = self.pages.get().strip()
        try:
            if action == "reverse":
                msg = f"All {plural(n, 'page')} will be reversed."
            elif not spec:
                msg = f"The document has {plural(n, 'page')}. Enter the pages to {action}."
            else:
                pages = core.parse_page_spec(spec, n, allow_duplicates=action == "extract")
                left = n - len(pages) if action == "delete" else len(pages)
                msg = f"{plural(n, 'page')} → result will have {plural(left, 'page')}."
        except PdfError as exc:
            msg = str(exc)
        self.action_bar.idle(msg)

    def on_input_changed(self):
        self.update_summary()

    def prepare(self):
        path = self.require_file()
        action = self.action.get()
        spec = self.pages.get()
        if action != "reverse":
            if not spec.strip():
                raise PdfError("Enter the page numbers first.")
            core.parse_page_spec(spec, self.page_count)
        suffix = {"delete": "edited", "extract": "extracted", "reverse": "reversed"}[action]
        out = self.ask_save(suffix)
        if not out:
            return None
        return lambda progress: core.organize_pages(path, out, action, spec, progress=progress)

    def on_success(self, out):
        info = core.get_info(out)
        self.action_bar.success("Pages updated", f"{Path(out).name}  ·  {plural(info.pages, 'page')}", [out])


class RotatePage(_PageSpecMixin, ToolPage):
    key = "rotate"
    title = "Rotate PDF"
    subtitle = "Turn pages that are sideways or upside down - all of them or just a few."
    blurb = "Fix sideways or upside-down pages."
    action_text = "Rotate"
    idle_hint = "Add a PDF and pick a direction."

    def build_options(self):
        body = self.add_section("Direction")
        self.angle = Segmented(body, [("90", "90° clockwise"), ("180", "180°"),
                                      ("270", "90° counter-clockwise")])
        self.angle.grid(row=0, column=0, sticky="w")

        body = self.add_section("Which pages?")
        self.scope = Segmented(body, [("all", "All pages"), ("custom", "Specific pages")],
                               command=lambda _v: self._scope_changed())
        self.scope.grid(row=0, column=0, sticky="w")
        self.pages = self.page_entry(body, "e.g. 1, 3-5")
        self._hint = hint(body, "Separate pages with commas. Use ranges like 3-5.")
        self._scope_changed()

    def _scope_changed(self):
        if self.scope.get() == "custom":
            self.pages.grid(row=1, column=0, sticky="w", pady=(14, 0))
            self._hint.grid(row=2, column=0, sticky="w", pady=(6, 0))
        else:
            self.pages.grid_remove()
            self._hint.grid_remove()

    def prepare(self):
        path = self.require_file()
        spec = self.pages.get() if self.scope.get() == "custom" else ""
        if self.scope.get() == "custom" and not spec.strip():
            raise PdfError("Enter the pages to rotate, or choose All pages.")
        core.parse_page_spec(spec, self.page_count)
        out = self.ask_save("rotated")
        if not out:
            return None
        angle = int(self.angle.get())
        return lambda progress: core.rotate_pdf(path, out, angle, spec, progress=progress)

    def on_success(self, out):
        self.action_bar.success("Pages rotated", Path(out).name, [out])
