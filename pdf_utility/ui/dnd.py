"""Optional drag-and-drop support through ``tkinterdnd2``.

If the package is missing or the native tkdnd library fails to load, the app
still works - files are picked with the Browse buttons instead.
"""

from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from .utils import descendants

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _IMPORTED = True
except Exception:  # pragma: no cover - depends on the environment
    _IMPORTED = False

ENABLED = False


if _IMPORTED:

    class RootWindow(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *args, **kwargs):
            global ENABLED
            super().__init__(*args, **kwargs)
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                ENABLED = True
            except Exception:
                ENABLED = False

else:  # pragma: no cover

    class RootWindow(ctk.CTk):
        pass


def register_drop(widget, on_drop: Callable[[list[str]], None],
                  on_enter: Callable[[], None] | None = None,
                  on_leave: Callable[[], None] | None = None) -> bool:
    """Make ``widget`` and all of its children accept dropped files."""
    if not ENABLED:
        return False

    def handle_drop(event):
        paths = [p for p in widget.tk.splitlist(event.data) if p]
        if on_leave:
            on_leave()
        on_drop(paths)
        return event.action

    def handle_enter(event):
        if on_enter:
            on_enter()
        return event.action

    def handle_leave(event):
        if on_leave:
            on_leave()
        return event.action

    for w in descendants(widget):
        try:
            w.drop_target_register(DND_FILES)
            w.dnd_bind("<<Drop>>", handle_drop)
            w.dnd_bind("<<DropEnter>>", handle_enter)
            w.dnd_bind("<<DropLeave>>", handle_leave)
        except Exception:
            pass
    return True
