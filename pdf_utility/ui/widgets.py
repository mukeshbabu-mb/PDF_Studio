"""Reusable interface components."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Callable, Sequence

import customtkinter as ctk

from . import dnd
from . import theme as T
from .utils import auto_wrap, bind_click, bind_hover, open_path, reveal_in_folder, tint

# Remembers the last folder the user worked in, across all tools.
session = {"last_dir": str(Path.home())}


def remember_dir(path: str) -> None:
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    if folder:
        session["last_dir"] = folder


def shorten(text: str, limit: int = 56) -> str:
    if len(text) <= limit:
        return text
    keep = limit - 1
    return text[: keep // 2 + keep % 2] + "…" + text[-(keep // 2):]


# --------------------------------------------------------------- basics ----
class Card(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        kwargs.setdefault("fg_color", T.CARD)
        kwargs.setdefault("corner_radius", T.RADIUS)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", T.BORDER)
        super().__init__(master, **kwargs)


class IconBadge(ctk.CTkLabel):
    def __init__(self, master, icon_name: str, color: str, size: int = 40, icon_size: int | None = None):
        super().__init__(
            master, text=T.icon(icon_name), width=size, height=size,
            corner_radius=int(size * 0.3), fg_color=tint(color), text_color=color,
            font=T.icon_font(icon_size or int(size * 0.45)),
        )


class Section(Card):
    """A titled card. Put content in ``section.body``."""

    def __init__(self, master, title: str, subtitle: str | None = None, **kwargs):
        super().__init__(master, **kwargs)
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text=title, font=T.font(15, "semibold"), text_color=T.TEXT,
                     anchor="w").grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 0))
        if subtitle:
            ctk.CTkLabel(self, text=subtitle, font=T.font(12), text_color=T.MUTED, anchor="w",
                         justify="left").grid(row=1, column=0, sticky="ew", padx=22, pady=(2, 0))
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=2, column=0, sticky="nsew", padx=22, pady=(14, 20))
        self.body.grid_columnconfigure(0, weight=1)


def field_label(master, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, font=T.font(13, "semibold"), text_color=T.TEXT, anchor="w")


def hint(master, text: str, wrap: int = 520) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, font=T.font(12), text_color=T.MUTED, anchor="w",
                        justify="left", wraplength=wrap)


def entry(master, placeholder: str = "", show: str | None = None, width: int = 260) -> ctk.CTkEntry:
    kwargs = dict(placeholder_text=placeholder, height=38, width=width, corner_radius=10,
                  border_width=1, border_color=T.BORDER, fg_color=T.INPUT, text_color=T.TEXT,
                  placeholder_text_color=T.SUBTLE, font=T.font(13))
    if show:
        kwargs["show"] = show
    return ctk.CTkEntry(master, **kwargs)


def primary_button(master, text: str, command: Callable, width: int = 160, height: int = 42) -> ctk.CTkButton:
    return ctk.CTkButton(master, text=text, command=command, width=width, height=height,
                         corner_radius=10, font=T.font(14, "semibold"), fg_color=T.ACCENT,
                         hover_color=T.ACCENT_HOVER, text_color="#FFFFFF",
                         text_color_disabled=("#E0E7FF", "#A5B4FC"))


def ghost_button(master, text: str, command: Callable, width: int = 100, height: int = 34) -> ctk.CTkButton:
    return ctk.CTkButton(master, text=text, command=command, width=width, height=height,
                         corner_radius=9, font=T.font(13), fg_color="transparent",
                         hover_color=T.GHOST_HOVER, text_color=T.TEXT, border_width=1,
                         border_color=T.BORDER)


def icon_button(master, icon_name: str, command: Callable, tooltip: str | None = None,
                danger: bool = False, size: int = 32) -> ctk.CTkButton:
    btn = ctk.CTkButton(master, text=T.icon(icon_name), command=command, width=size, height=size,
                        corner_radius=8, font=T.icon_font(12), fg_color="transparent",
                        hover_color=T.DANGER_HOVER if danger else T.GHOST_HOVER,
                        text_color=T.MUTED)
    if tooltip:
        Tooltip(btn, tooltip)
    return btn


class Tooltip:
    def __init__(self, widget, text: str, delay: int = 450):
        self.widget, self.text, self.delay = widget, text, delay
        self._after = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._cancel()
        self._after = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self._after:
            self.widget.after_cancel(self._after)
            self._after = None

    def _show(self):
        if self._tip or not self.widget.winfo_ismapped():
            return
        dark = ctk.get_appearance_mode() == "Dark"
        self._tip = tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=self.text, bg="#E8EAF0" if dark else "#1E2230",
                 fg="#0F172A" if dark else "#FFFFFF", padx=8, pady=4,
                 font=(T.FONT_FAMILY, 9)).pack()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        tip.update_idletasks()
        tip.geometry(f"+{x - tip.winfo_width() // 2}+{y}")

    def _hide(self, _e=None):
        self._cancel()
        if self._tip:
            self._tip.destroy()
            self._tip = None


class Segmented(ctk.CTkFrame):
    """A pill-style segmented control. ``options`` = [(value, label), ...]."""

    SELECTED_BG = ("#FFFFFF", "#2A2E42")
    SELECTED_TEXT = ("#4338CA", "#C7D2FE")

    def __init__(self, master, options: Sequence[tuple[str, str]], value: str | None = None,
                 command: Callable[[str], None] | None = None):
        super().__init__(master, fg_color=T.INPUT, corner_radius=11, border_width=1,
                         border_color=T.BORDER)
        self._command = command
        self._buttons: dict[str, ctk.CTkButton] = {}
        last = len(options) - 1
        for i, (val, label) in enumerate(options):
            btn = ctk.CTkButton(self, text=label, height=32, width=40, corner_radius=8,
                                font=T.font(13), border_width=0,
                                command=lambda v=val: self.set(v, notify=True))
            btn.grid(row=0, column=i, sticky="ew", pady=4,
                     padx=(4 if i == 0 else 2, 4 if i == last else 2))
            self.grid_columnconfigure(i, weight=1, uniform="seg")
            self._buttons[val] = btn
        self._value = None
        self.set(value if value is not None else options[0][0])

    def set(self, value: str, notify: bool = False) -> None:
        self._value = value
        for val, btn in self._buttons.items():
            if val == value:
                btn.configure(fg_color=self.SELECTED_BG, hover_color=self.SELECTED_BG,
                              text_color=self.SELECTED_TEXT, font=T.font(13, "semibold"))
            else:
                btn.configure(fg_color="transparent", hover_color=T.GHOST_HOVER,
                              text_color=T.MUTED, font=T.font(13))
        if notify and self._command:
            self._command(value)

    def get(self) -> str:
        return self._value


class SliderField(ctk.CTkFrame):
    def __init__(self, master, label: str, from_: float, to: float, value: float,
                 fmt: Callable[[float], str] = lambda v: f"{v:.0f}", steps: int | None = None,
                 command: Callable[[float], None] | None = None):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        self._fmt, self._command = fmt, command
        field_label(self, label).grid(row=0, column=0, sticky="w")
        self._value_label = ctk.CTkLabel(self, text=fmt(value), font=T.font(12, "semibold"),
                                         text_color=T.ACCENT, fg_color=T.ACCENT_SOFT,
                                         corner_radius=6, height=22, width=48)
        self._value_label.grid(row=0, column=1, sticky="e")
        self.slider = ctk.CTkSlider(self, from_=from_, to=to, number_of_steps=steps,
                                    command=self._changed, button_color=T.ACCENT,
                                    button_hover_color=T.ACCENT_HOVER, progress_color=T.ACCENT,
                                    fg_color=T.BORDER, height=16)
        self.slider.set(value)
        self.slider.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    def _changed(self, value):
        self._value_label.configure(text=self._fmt(value))
        if self._command:
            self._command(value)

    def get(self) -> float:
        return self.slider.get()


def checkbox(master, text: str, value: bool = False) -> ctk.CTkCheckBox:
    box = ctk.CTkCheckBox(master, text=text, font=T.font(13), text_color=T.TEXT,
                          fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER, border_color=T.SUBTLE,
                          border_width=2, corner_radius=6, checkbox_width=20, checkbox_height=20)
    if value:
        box.select()
    return box


def option_menu(master, values: Sequence[str], value: str | None = None,
                command: Callable[[str], None] | None = None, width: int = 220) -> ctk.CTkOptionMenu:
    menu = ctk.CTkOptionMenu(master, values=list(values), command=command, width=width, height=38,
                             corner_radius=10, font=T.font(13), dropdown_font=T.font(13),
                             fg_color=T.INPUT, button_color=T.INPUT, button_hover_color=T.GHOST_HOVER,
                             text_color=T.TEXT, dropdown_fg_color=T.CARD,
                             dropdown_hover_color=T.GHOST_HOVER, dropdown_text_color=T.TEXT)
    if value is not None:
        menu.set(value)
    return menu


# ------------------------------------------------------------- drop zone ---
class DropZone(ctk.CTkFrame):
    def __init__(self, master, on_files: Callable[[list[str]], None], *, multiple: bool,
                 filetypes: list[tuple[str, str]], title: str, subtitle: str):
        super().__init__(master, fg_color=T.CARD, corner_radius=T.RADIUS, border_width=2,
                         border_color=T.BORDER)
        self.on_files, self.multiple, self.filetypes = on_files, multiple, filetypes
        self.grid_columnconfigure(0, weight=1)

        self._badge = IconBadge(self, "upload", T.TOOL_COLORS["merge"], size=58, icon_size=24)
        self._badge.grid(row=0, column=0, pady=(30, 12))
        drag = "Drag & drop here, or click to browse" if dnd.ENABLED else "Click to browse your computer"
        self._title = ctk.CTkLabel(self, text=title, font=T.font(17, "semibold"), text_color=T.TEXT)
        self._title.grid(row=1, column=0)
        self._sub = ctk.CTkLabel(self, text=f"{drag}  ·  {subtitle}", font=T.font(12),
                                 text_color=T.MUTED)
        self._sub.grid(row=2, column=0, pady=(2, 14))
        bind_click(self, self.browse)  # before the button so it isn't triggered twice
        primary_button(self, "Browse files" if multiple else "Choose file", self.browse,
                       width=150, height=38).grid(row=3, column=0, pady=(0, 30))

        bind_hover(self, lambda: self._highlight(True), lambda: self._highlight(False))
        dnd.register_drop(self, self._dropped, lambda: self._highlight(True),
                          lambda: self._highlight(False))

    def _highlight(self, on: bool) -> None:
        self.configure(border_color=T.ACCENT if on else T.BORDER,
                       fg_color=T.CARD_HOVER if on else T.CARD)

    def _dropped(self, paths: list[str]) -> None:
        if not self.multiple:
            paths = paths[:1]
        self.on_files(paths)

    def browse(self) -> None:
        kwargs = dict(filetypes=self.filetypes + [("All files", "*.*")],
                      initialdir=session["last_dir"], parent=self.winfo_toplevel())
        if self.multiple:
            paths = list(filedialog.askopenfilenames(title="Choose files", **kwargs))
        else:
            path = filedialog.askopenfilename(title="Choose a file", **kwargs)
            paths = [path] if path else []
        if paths:
            remember_dir(paths[0])
            self.on_files(paths)


# ------------------------------------------------------------- file list ---
class FileItem:
    def __init__(self, path: str, meta: str, thumb=None, badge: str | None = None):
        self.path, self.meta, self.thumb, self.badge = path, meta, thumb, badge
        self.name = Path(path).name
        self._images: dict[int, ctk.CTkImage] = {}

    def image(self, height: int):
        if self.thumb is None:
            return None
        if height not in self._images:
            w, h = self.thumb.size
            self._images[height] = ctk.CTkImage(light_image=self.thumb,
                                                size=(max(1, round(w * height / h)), height))
        return self._images[height]


def _thumb(master, item: FileItem, height: int, icon_name: str, color: str):
    img = item.image(height)
    if img is not None:
        frame = ctk.CTkFrame(master, fg_color=T.BORDER, corner_radius=4)
        ctk.CTkLabel(frame, text="", image=img).pack(padx=1, pady=1)
        return frame
    return IconBadge(master, icon_name, color, size=height)


class FileList(ctk.CTkFrame):
    """An ordered list of files with move up/down and remove actions."""

    def __init__(self, master, on_change: Callable[[], None], add_more: Callable[[], None],
                 icon_name: str = "document", color: str = T.TOOL_COLORS["merge"], unit: str = "file",
                 on_view: Callable[[str], None] | None = None):
        super().__init__(master, fg_color="transparent")
        self.items: list[FileItem] = []
        self.on_view = on_view
        self.on_change, self.icon_name, self.color, self.unit = on_change, icon_name, color, unit
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)
        self._count = ctk.CTkLabel(header, text="", font=T.font(13, "semibold"), text_color=T.TEXT)
        self._count.grid(row=0, column=0, sticky="w")
        ghost_button(header, "Sort A–Z", self.sort, width=84).grid(row=0, column=1, padx=(0, 6))
        ghost_button(header, "Clear all", self.clear, width=84).grid(row=0, column=2, padx=(0, 6))
        primary_button(header, "+ Add more", add_more, width=110, height=34).grid(row=0, column=3)

        self._rows = ctk.CTkFrame(self, fg_color="transparent")
        self._rows.grid(row=1, column=0, sticky="ew")
        self._rows.grid_columnconfigure(0, weight=1)
        self._render()

    @property
    def paths(self) -> list[str]:
        return [item.path for item in self.items]

    def add(self, items: Sequence[FileItem]) -> None:
        self.items.extend(items)
        self._changed()

    def remove(self, index: int) -> None:
        del self.items[index]
        self._changed()

    def move(self, index: int, delta: int) -> None:
        target = index + delta
        if 0 <= target < len(self.items):
            self.items[index], self.items[target] = self.items[target], self.items[index]
            self._changed()

    def sort(self) -> None:
        self.items.sort(key=lambda it: it.name.lower())
        self._changed()

    def clear(self) -> None:
        self.items.clear()
        self._changed()

    def _changed(self) -> None:
        self._render()
        self.on_change()

    def _render(self) -> None:
        for child in self._rows.winfo_children():
            child.destroy()
        n = len(self.items)
        self._count.configure(text=f"{n} {self.unit}{'s' if n != 1 else ''} · top to bottom = output order"
                              if n else "No files yet")
        for i, item in enumerate(self.items):
            row = ctk.CTkFrame(self._rows, fg_color=T.INPUT, corner_radius=10, border_width=1,
                               border_color=T.BORDER)
            row.grid(row=i, column=0, sticky="ew", pady=3)
            row.grid_columnconfigure(2, weight=1)
            ctk.CTkLabel(row, text=f"{i + 1:>2}", width=24, font=T.font(12, "semibold"),
                         text_color=T.SUBTLE).grid(row=0, column=0, rowspan=2, padx=(12, 6))
            _thumb(row, item, 40, self.icon_name, self.color).grid(row=0, column=1, rowspan=2,
                                                                   padx=(0, 12), pady=8)
            ctk.CTkLabel(row, text=shorten(item.name), font=T.font(13, "semibold"), text_color=T.TEXT,
                         anchor="w").grid(row=0, column=2, sticky="sw", pady=(8, 0))
            ctk.CTkLabel(row, text=item.meta, font=T.font(12), text_color=T.MUTED,
                         anchor="w").grid(row=1, column=2, sticky="nw", pady=(0, 8))
            actions = ctk.CTkFrame(row, fg_color="transparent")
            actions.grid(row=0, column=3, rowspan=2, padx=8)
            up = icon_button(actions, "up", lambda i=i: self.move(i, -1), "Move up")
            down = icon_button(actions, "down", lambda i=i: self.move(i, 1), "Move down")
            if self.on_view:
                icon_button(actions, "viewer", lambda p=item.path: self.on_view(p),
                            "Open in viewer").grid(row=0, column=0, padx=(0, 6))
            up.grid(row=0, column=1)
            down.grid(row=0, column=2)
            if i == 0:
                up.configure(state="disabled", text_color=T.BORDER)
            if i == n - 1:
                down.configure(state="disabled", text_color=T.BORDER)
            icon_button(actions, "close", lambda i=i: self.remove(i), "Remove",
                        danger=True).grid(row=0, column=3)


class FileCard(ctk.CTkFrame):
    """Shows the single selected file with Change / Remove actions."""

    def __init__(self, master, on_change: Callable[[], None], on_remove: Callable[[], None],
                 on_view: Callable[[], None] | None = None):
        super().__init__(master, fg_color=T.INPUT, corner_radius=12, border_width=1,
                         border_color=T.BORDER)
        self.grid_columnconfigure(1, weight=1)
        self._on_change, self._on_remove = on_change, on_remove
        self._thumb = None
        self._name = ctk.CTkLabel(self, text="", font=T.font(15, "semibold"), text_color=T.TEXT, anchor="w")
        self._name.grid(row=0, column=1, sticky="sw", pady=(18, 0))
        self._meta = ctk.CTkLabel(self, text="", font=T.font(12), text_color=T.MUTED, anchor="w")
        self._meta.grid(row=1, column=1, sticky="nw")
        self._badge = ctk.CTkLabel(self, text="", font=T.font(11, "semibold"), corner_radius=6,
                                   height=22, text_color=T.SUCCESS, fg_color=T.SUCCESS_SOFT)
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=0, column=2, rowspan=3, padx=16)
        if on_view:
            ghost_button(actions, "View", on_view, width=70).grid(row=0, column=0, padx=(0, 6))
        ghost_button(actions, "Change", on_change, width=86).grid(row=0, column=1, padx=(0, 4))
        icon_button(actions, "close", on_remove, "Remove file", danger=True, size=34).grid(row=0, column=2)

    def show(self, item: FileItem, icon_name: str, color: str) -> None:
        if self._thumb is not None:
            self._thumb.destroy()
        self._thumb = _thumb(self, item, 76, icon_name, color)
        self._thumb.grid(row=0, column=0, rowspan=3, padx=16, pady=14)
        self._name.configure(text=shorten(item.name, 64))
        self._meta.configure(text=item.meta)
        if item.badge:
            danger = item.badge.lower().startswith("protected")
            self._badge.configure(text=f"  {item.badge}  ",
                                  text_color=T.DANGER if danger else T.SUCCESS,
                                  fg_color=T.DANGER_SOFT if danger else T.SUCCESS_SOFT)
            self._badge.grid(row=2, column=1, sticky="nw", pady=(4, 16))
        else:
            self._badge.grid_remove()


# ------------------------------------------------------------ action bar ---
class ActionBar(Card):
    """Bottom bar with status text, progress and the main action button."""

    def __init__(self, master, text: str, command: Callable[[], None], idle_hint: str):
        super().__init__(master, corner_radius=T.RADIUS)
        self._text, self._idle_hint = text, idle_hint
        self._outputs: list[str] = []
        self.grid_columnconfigure(1, weight=1)

        self._status_icon = ctk.CTkLabel(self, text="", width=36, height=36, corner_radius=10,
                                         font=T.icon_font(15))
        self._status_icon.grid(row=0, column=0, rowspan=2, padx=(18, 12), pady=16)
        self._message = ctk.CTkLabel(self, text="", font=T.font(13, "semibold"), text_color=T.TEXT,
                                     anchor="w")
        self._message.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self._detail = ctk.CTkLabel(self, text="", font=T.font(12), text_color=T.MUTED, anchor="w",
                                    justify="left", wraplength=400)
        self._detail.grid(row=1, column=1, sticky="nw", pady=(0, 14))
        # Wrap to the space left of the main button (icon + button + paddings).
        auto_wrap(self._detail, self, margin=290, minimum=200)
        self._progress = ctk.CTkProgressBar(self, height=6, corner_radius=3, progress_color=T.ACCENT,
                                            fg_color=T.BORDER)

        self._result_buttons = ctk.CTkFrame(self, fg_color="transparent")
        self._result_buttons.grid(row=2, column=1, sticky="w", pady=(0, 14))
        ghost_button(self._result_buttons, "Open", self._open, width=70, height=30).grid(row=0, column=0)
        ghost_button(self._result_buttons, "Show in folder", self._reveal,
                     width=116, height=30).grid(row=0, column=1, padx=(6, 0))

        self.button = primary_button(self, text, command, width=170, height=44)
        self.button.grid(row=0, column=3, rowspan=3, padx=(12, 18))
        self.idle()

    def _set_icon(self, name: str | None, color=None, bg=None) -> None:
        if name is None:
            self._status_icon.configure(text="", fg_color="transparent")
        else:
            self._status_icon.configure(text=T.icon(name), text_color=color, fg_color=bg)

    def idle(self, hint: str | None = None) -> None:
        self._outputs = []
        self._detail.grid_configure(pady=(0, 14))
        self._progress.grid_remove()
        self._result_buttons.grid_remove()
        self._set_icon("info", T.ACCENT, T.ACCENT_SOFT)
        self._message.configure(text="Ready when you are")
        self._detail.configure(text=hint or self._idle_hint, text_color=T.MUTED)
        self.button.configure(state="normal", text=self._text)

    def running(self, fraction: float = 0.0, message: str = "Working…") -> None:
        self._detail.grid_configure(pady=(0, 14))
        self._result_buttons.grid_remove()
        self._set_icon("arrow", T.ACCENT, T.ACCENT_SOFT)
        self._message.configure(text=message or "Working…")
        self._detail.configure(text=f"{int(fraction * 100)}% complete", text_color=T.MUTED)
        self._progress.grid(row=3, column=0, columnspan=4, sticky="ew", padx=18, pady=(0, 14))
        self._progress.set(fraction)
        self.button.configure(state="disabled", text="Working…")

    def success(self, message: str, detail: str = "", outputs: Sequence[str] = ()) -> None:

        self._outputs = list(outputs)
        self._progress.grid_remove()
        self._set_icon("check", T.SUCCESS, T.SUCCESS_SOFT)
        self._message.configure(text=message)
        self._detail.configure(text=detail, text_color=T.MUTED)
        if self._outputs:
            self._detail.grid_configure(pady=(0, 8))
            self._result_buttons.grid()
        self.button.configure(state="normal", text=self._text)

    def error(self, message: str, detail: str = "") -> None:

        self._outputs = []
        self._progress.grid_remove()
        self._result_buttons.grid_remove()
        self._set_icon("warning", T.DANGER, T.DANGER_SOFT)
        self._message.configure(text=message)
        self._detail.configure(text=detail, text_color=T.DANGER)
        self.button.configure(state="normal", text=self._text)

    def _open(self) -> None:
        if self._outputs:
            target = self._outputs[0] if len(self._outputs) == 1 else os.path.dirname(self._outputs[0])
            open_path(target)

    def _reveal(self) -> None:
        if self._outputs:
            reveal_in_folder(self._outputs[0])


# ---------------------------------------------------------------- toast ----
class Toast(ctk.CTkFrame):
    _current: "Toast | None" = None

    KINDS = {
        "info": ("info", T.ACCENT, T.ACCENT_SOFT),
        "success": ("check", T.SUCCESS, T.SUCCESS_SOFT),
        "error": ("warning", T.DANGER, T.DANGER_SOFT),
    }

    def __init__(self, master, message: str, kind: str = "info", duration: int = 3800):
        super().__init__(master, fg_color=T.CARD, corner_radius=12, border_width=1,
                         border_color=T.BORDER)
        icon_name, color, bg = self.KINDS.get(kind, self.KINDS["info"])
        ctk.CTkLabel(self, text=T.icon(icon_name), font=T.icon_font(13), text_color=color,
                     fg_color=bg, width=30, height=30, corner_radius=8).grid(row=0, column=0, padx=(12, 10), pady=12)
        ctk.CTkLabel(self, text=message, font=T.font(13), text_color=T.TEXT, justify="left",
                     wraplength=360, anchor="w").grid(row=0, column=1, padx=(0, 16), pady=12)
        bind_click(self, self.destroy)
        if Toast._current is not None and Toast._current.winfo_exists():
            Toast._current.destroy()
        Toast._current = self
        self.place(relx=1.0, rely=0.0, x=-28, y=24, anchor="ne")
        self.lift()
        self.after(duration, self._close)

    def _close(self):
        if self.winfo_exists():
            self.destroy()
