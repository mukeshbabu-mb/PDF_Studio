"""Dashboard with a searchable grid of all tools."""

from __future__ import annotations

from datetime import datetime

import customtkinter as ctk

from .. import theme as T
from ..utils import auto_wrap, bind_click, bind_hover
from ..widgets import IconBadge, entry
from . import FEATURED, TOOL_GROUPS


class ToolCard(ctk.CTkFrame):
    def __init__(self, master, page_cls, on_open):
        super().__init__(master, fg_color=T.CARD, corner_radius=T.RADIUS, border_width=1,
                         border_color=T.BORDER, height=150)
        self.page_cls = page_cls
        self.grid_columnconfigure(0, weight=1)
        color = T.TOOL_COLORS[page_cls.key]
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 0))
        top.grid_columnconfigure(1, weight=1)
        IconBadge(top, page_cls.key, color, size=46, icon_size=19).grid(row=0, column=0, sticky="w")
        self._arrow = ctk.CTkLabel(top, text=T.icon("arrow"), font=T.icon_font(13), text_color=T.CARD)
        self._arrow.grid(row=0, column=2, sticky="ne")
        ctk.CTkLabel(self, text=page_cls.title, font=T.font(15, "semibold"), text_color=T.TEXT,
                     anchor="w").grid(row=1, column=0, sticky="ew", padx=20, pady=(14, 0))
        self._blurb = ctk.CTkLabel(self, text=page_cls.blurb, font=T.font(12), text_color=T.MUTED,
                                   anchor="w", justify="left", wraplength=180)
        self._blurb.grid(row=2, column=0, sticky="ew", padx=20, pady=(2, 20))
        auto_wrap(self._blurb, self, margin=44)
        bind_click(self, lambda: on_open(page_cls.key))
        bind_hover(self, lambda: self._hover(True), lambda: self._hover(False))


    def _hover(self, on: bool):
        self.configure(border_color=T.ACCENT if on else T.BORDER, fg_color=T.CARD_HOVER if on else T.CARD)
        self._arrow.configure(text_color=T.ACCENT if on else T.CARD)

    def matches(self, query: str) -> bool:
        haystack = f"{self.page_cls.title} {self.page_cls.blurb} {self.page_cls.subtitle}".lower()
        return all(word in haystack for word in query.lower().split())


class HomePage(ctk.CTkFrame):
    key = "home"
    title = "Home"

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        hero = ctk.CTkFrame(self, fg_color="transparent")
        hero.grid(row=0, column=0, sticky="ew", padx=36, pady=(32, 8))
        hero.grid_columnconfigure(0, weight=1)
        hour = datetime.now().hour
        greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
        ctk.CTkLabel(hero, text=greeting.upper(), font=T.font(12, "semibold"), text_color=T.ACCENT,
                     anchor="w").grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(hero, text="What would you like to do today?", font=T.font(26, "bold"),
                     text_color=T.TEXT, anchor="w").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 2))
        ctk.CTkLabel(hero, text="Every tool runs on this computer. Your files are never uploaded anywhere.",
                     font=T.font(13), text_color=T.MUTED, anchor="w").grid(row=2, column=0, columnspan=2,
                                                                          sticky="w")

        self.search = entry(hero, "Search tools  (Ctrl+F)", width=240)
        self.search.grid(row=3, column=1, sticky="e", padx=(16, 0), pady=(14, 0))
        self.search.bind("<KeyRelease>", lambda _e: self._layout(force=True))
        self.search.bind("<Escape>", lambda _e: (self.search.delete(0, "end"), self._layout(force=True)))

        chips = ctk.CTkFrame(hero, fg_color="transparent")
        chips.grid(row=3, column=0, sticky="w", pady=(14, 0))
        for i, text in enumerate(("Works offline", "No uploads", "Drag & drop")):
            ctk.CTkLabel(chips, text=T.icon("check"), font=T.icon_font(10), text_color=T.SUCCESS,
                         width=14).grid(row=0, column=i * 2, padx=(0 if i == 0 else 18, 6))
            ctk.CTkLabel(chips, text=text, font=T.font(12), text_color=T.MUTED).grid(row=0, column=i * 2 + 1)

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=T.BORDER,
                                             scrollbar_button_hover_color=T.SUBTLE)
        self.scroll.grid(row=1, column=0, sticky="nsew", padx=(22, 14), pady=(10, 20))

        classes = FEATURED + [cls for _, group in TOOL_GROUPS for cls in group]
        self.cards = [ToolCard(self.scroll, cls, app.show) for cls in classes]
        self._empty = ctk.CTkLabel(self.scroll, text="No tools match your search.", font=T.font(13),
                                   text_color=T.MUTED)
        self._columns = 0
        # add="+" keeps CTkScrollableFrame's own <Configure> handler, which
        # updates the canvas scrollregion; replacing it disables scrolling.
        self.scroll.bind("<Configure>", lambda _e: self._layout(), add="+")
        self.after(50, self._layout)

    def _layout(self, force: bool = False):
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        width = self.scroll.winfo_width() / scale
        columns = max(2, min(4, int(width // 250))) if width > 1 else 3
        if columns == self._columns and not force:
            return
        self._columns = columns
        for i in range(6):
            self.scroll.grid_columnconfigure(i, weight=1 if i < columns else 0, uniform="cards" if i < columns else "")
        query = self.search.get().strip()
        visible = [card for card in self.cards if not query or card.matches(query)]
        for card in self.cards:
            card.grid_forget()
        for idx, card in enumerate(visible):
            card.grid(row=idx // columns, column=idx % columns, sticky="nsew", padx=7, pady=7)
        if visible:
            self._empty.grid_forget()
        else:
            self._empty.grid(row=0, column=0, columnspan=columns, pady=40)

    def focus_search(self):
        self.search.focus_set()
