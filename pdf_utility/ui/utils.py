"""Small helpers: opening files, hover handling, colour maths."""

from __future__ import annotations

import os
import subprocess
import sys

import customtkinter as ctk


def open_path(path: str) -> None:
    """Open a file or folder with the system's default application."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - opening a user-chosen file
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def reveal_in_folder(path: str) -> None:
    """Show a file selected in the system file manager."""
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        subprocess.Popen(["xdg-open", folder])


def mix(color: str, base: str, amount: float) -> str:
    """Blend ``color`` into ``base``; ``amount`` 0 = base, 1 = color."""
    c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    out = [round(b[i] + (c[i] - b[i]) * amount) for i in range(3)]
    return "#" + "".join(f"{v:02X}" for v in out)


def tint(color: str) -> tuple[str, str]:
    """A soft background version of ``color`` for light and dark mode."""
    return mix(color, "#FFFFFF", 0.12), mix(color, "#191C26", 0.22)


def descendants(widget):
    """Plain Tk widgets inside ``widget`` (CustomTkinter wrappers skipped).

    A CTk widget forwards ``bind`` to its own inner canvas/label, so binding
    both the wrapper and its insides would fire every callback twice.
    """
    if not isinstance(widget, ctk.CTkBaseClass):
        yield widget
    for child in widget.winfo_children():
        yield from descendants(child)


def bind_hover(widget, on_enter, on_leave) -> None:
    """Hover callbacks for a widget made of several child widgets.

    Purely event based: moving between two children produces a <Leave>
    immediately followed by an <Enter>, so a leave is only reported if no
    child is entered again within a few milliseconds. Pointer coordinates
    are deliberately not used - with display scaling and multiple monitors
    Tk's pointer and window coordinates can disagree, which left items stuck
    in the hovered state.
    """
    state = {"inside": False, "pending": None}

    def cancel_pending():
        if state["pending"] is not None:
            try:
                widget.after_cancel(state["pending"])
            except Exception:
                pass
            state["pending"] = None

    def enter(_event=None):
        cancel_pending()
        if not state["inside"]:
            state["inside"] = True
            on_enter()

    def finish():
        state["pending"] = None
        if state["inside"]:
            state["inside"] = False
            try:
                if widget.winfo_exists():
                    on_leave()
            except Exception:
                pass

    def leave(_event=None):
        cancel_pending()
        state["pending"] = widget.after(40, finish)

    for w in descendants(widget):
        w.bind("<Enter>", enter, add="+")
        w.bind("<Leave>", leave, add="+")


def auto_wrap(label, container=None, margin: int = 0, minimum: int = 120) -> None:
    """Keep ``label`` wrapped to the width of ``container`` minus ``margin``."""
    container = container or label.master

    def update(_event=None):
        scale = ctk.ScalingTracker.get_widget_scaling(label)
        wrap = max(minimum, int(container.winfo_width() / scale) - margin)
        if wrap != label.cget("wraplength"):
            label.configure(wraplength=wrap)

    container.bind("<Configure>", update, add="+")


def bind_click(widget, callback) -> None:
    for w in descendants(widget):
        w.bind("<Button-1>", lambda _e: callback(), add="+")
        try:
            w.configure(cursor="hand2")
        except Exception:
            pass
