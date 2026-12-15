"""Colours, fonts and icons shared by the whole interface.

Colours are ``(light, dark)`` tuples, which CustomTkinter switches between
automatically when the appearance mode changes.
"""

from __future__ import annotations

import sys
import tkinter.font as tkfont

import customtkinter as ctk

# ----------------------------------------------------------------- colours --
ACCENT = ("#4F46E5", "#6366F1")
ACCENT_HOVER = ("#4338CA", "#818CF8")
ACCENT_SOFT = ("#EEF2FF", "#24264A")

BG = ("#F5F6FA", "#0E1016")
SIDEBAR = ("#FFFFFF", "#141720")
CARD = ("#FFFFFF", "#191C26")
CARD_HOVER = ("#F5F6FF", "#1F2330")
INPUT = ("#F8F9FC", "#11141C")
BORDER = ("#E5E7EF", "#272B38")
DIVIDER = ("#ECEEF4", "#22252F")

TEXT = ("#0F172A", "#E8EAF0")
MUTED = ("#64748B", "#8B93A7")
SUBTLE = ("#94A3B8", "#5E6577")

SUCCESS = ("#059669", "#34D399")
SUCCESS_SOFT = ("#ECFDF5", "#0F2A22")
DANGER = ("#DC2626", "#F87171")
DANGER_SOFT = ("#FEF2F2", "#2D1416")
DANGER_HOVER = ("#FEE2E2", "#3A1A1D")

GHOST_HOVER = ("#EEF0F6", "#232736")

# One accent per tool, used for the icon badges.
TOOL_COLORS = {
    "viewer": "#0891B2",
    "merge": "#6366F1",
    "split": "#F59E0B",
    "compress": "#10B981",
    "rotate": "#0EA5E9",
    "organize": "#8B5CF6",
    "pdf2img": "#EC4899",
    "img2pdf": "#F97316",
    "protect": "#EF4444",
    "unlock": "#14B8A6",
    "watermark": "#3B82F6",
    "numbers": "#A855F7",
    "text": "#64748B",
}

RADIUS = 14
RADIUS_SM = 10

# ------------------------------------------------------------------- fonts --
if sys.platform == "win32":
    FONT_FAMILY = "Segoe UI"
    FONT_FAMILY_BOLD = "Segoe UI Semibold"
elif sys.platform == "darwin":
    FONT_FAMILY = FONT_FAMILY_BOLD = "SF Pro Text"
else:
    FONT_FAMILY = FONT_FAMILY_BOLD = "Ubuntu"

_font_cache: dict[tuple, ctk.CTkFont] = {}


def font(size: int = 13, weight: str = "normal", family: str | None = None) -> ctk.CTkFont:
    """Cached CTkFont. Must be called after the root window exists."""
    if family is None:
        family = FONT_FAMILY_BOLD if weight == "semibold" else FONT_FAMILY
    tk_weight = "bold" if weight == "bold" else "normal"
    key = (family, size, tk_weight)
    if key not in _font_cache:
        _font_cache[key] = ctk.CTkFont(family=family, size=size, weight=tk_weight)
    return _font_cache[key]


# ------------------------------------------------------------------- icons --
# Glyphs from the "Segoe MDL2 Assets" icon font that ships with Windows 10/11,
# with plain Unicode fallbacks for other systems.
_ICONS = {
    #  name        (MDL2,     fallback)
    "home":      ("", "⌂"),
    "viewer":    ("", "◉"),
    "zoom_in":   ("", "+"),
    "zoom_out":  ("", "−"),
    "search":    ("", "⌕"),
    "prev":      ("", "‹"),
    "next":      ("", "›"),
    "menu":      ("", "☰"),
    "fit_width": ("", "↔"),
    "fit_page":  ("", "▢"),
    "merge":     ("", "⧉"),
    "split":     ("", "✂"),
    "compress":  ("", "⇲"),
    "rotate":    ("", "↻"),
    "organize":  ("", "▦"),
    "pdf2img":   ("", "▣"),
    "img2pdf":   ("", "⇪"),
    "protect":   ("", "🔒"),
    "unlock":    ("", "🔓"),
    "watermark": ("", "A"),
    "numbers":   ("", "#"),
    "text":      ("", "≡"),
    "document":  ("", "▤"),
    "image":     ("", "▣"),
    "folder":    ("", "📁"),
    "add":       ("", "+"),
    "close":     ("", "✕"),
    "up":        ("", "▲"),
    "down":      ("", "▼"),
    "check":     ("", "✓"),
    "delete":    ("", "🗑"),
    "upload":    ("", "⇧"),
    "sun":       ("", "☀"),
    "moon":      ("", "☾"),
    "open":      ("", "↗"),
    "copy":      ("", "⧉"),
    "save":      ("", "💾"),
    "eye":       ("", "👁"),
    "info":      ("", "ⓘ"),
    "warning":   ("", "⚠"),
    "error":     ("", "⨯"),
    "arrow":     ("", "→"),
}

_icon_family: str | None = None


def icon_family() -> str:
    global _icon_family
    if _icon_family is None:
        families = set(tkfont.families())
        for candidate in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
            if candidate in families:
                _icon_family = candidate
                break
        else:
            _icon_family = ""
    return _icon_family


def icon(name: str) -> str:
    glyph, fallback = _ICONS.get(name, ("", "•"))
    return glyph if icon_family() else fallback


def icon_font(size: int = 16) -> ctk.CTkFont:
    family = icon_family() or FONT_FAMILY
    return font(size, family=family)
