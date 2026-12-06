# Teile dieser Datei stammen aus dem Terminal-Monitor von Strata (https://github.com/Niko1221/Strata),
# MIT-Lizenz, Copyright (c) 2026 Niko1221 and the Strata contributors; siehe LICENSE-STRATA und NOTICE.md.
"""Colours, themes and glyph sets of the look.

The palette is the one of the Strata terminal monitor: a mint accent on near-black, blue for "reading", amber for warm values and
queues, red for errors, a grey track under every bar. Three themes: `terminal` (the terminal's own colours, the default), `dark`
and `light`. Three glyph sets: `unicode` (▁▂▃▄▅▆▇█ sparklines, █░ bars, rounded boxes), `solid` (only full and half blocks, for
fonts that fringe dithered shades) and `ascii`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

ACCENT = "#34d399"
ACCENT_LIGHT = "#0c8a60"
BLUE = "#5aa9ff"
AMBER = "#f5c56b"
RED = "#f28b82"
GREY = "#59636b"

# (screen background, panel background, text, muted text) for the Textual shell
THEMES: dict[str, tuple[str, str, str, str]] = {
    "dark": ("#0e1113", "#161a1d", "#eef1f3", "#8e979f"),
    "light": ("#f9fafb", "#ffffff", "#221e1f", "#6f6f6f"),
    "terminal": ("transparent", "transparent", "ansi_default", "ansi_default"),
}
THEME_ORDER = ("terminal", "dark", "light")
GLYPH_SETS = ("unicode", "solid", "ascii")

TONES = ("accent", "blue", "amber", "red", "plain")   # and "series:N", the N-th line colour of a chart

# distinct line colours for charts with many series (every series its own colour)
SERIES_DARK = ("#34d399", "#5aa9ff", "#f5c56b", "#f28b82", "#c4a7ff", "#67e8f9", "#f9a8d4", "#bef264", "#fdba74", "#a5b4fc",
               "#5eead4", "#fde047")
SERIES_LIGHT = ("#0c8a60", "#2563eb", "#b45309", "#dc2626", "#7c3aed", "#0e7490", "#db2777", "#4d7c0f", "#c2410c", "#4f46e5",
                "#0f766e", "#a16207")
SERIES_SOLID = ("bright_green", "bright_blue", "yellow", "red", "bright_magenta", "bright_cyan", "magenta", "green", "bright_yellow",
                "blue", "cyan", "bright_red")


@dataclass(frozen=True)
class Palette:
    """The colours one frame is drawn with; every one is "default" without colour."""

    accent: str = ACCENT
    blue: str = BLUE
    amber: str = AMBER
    red: str = RED
    track: str = GREY
    color: bool = True
    lines: tuple = SERIES_DARK

    @classmethod
    def for_(cls, theme: str = "terminal", glyphs: str = "unicode", color: bool = True) -> "Palette":
        if not color:
            return cls("default", "default", "default", "default", "default", False, ("default",))
        if glyphs == "solid":                    # the 16 palette colours: they map onto any console
            return cls("bright_green", "bright_blue", "yellow", "red", "bright_black", lines=SERIES_SOLID)
        if theme == "light":
            return cls(accent=ACCENT_LIGHT, lines=SERIES_LIGHT)
        return cls()

    def series(self, index: int) -> str:
        """The line colour of the index-th chart series (the list repeats)."""
        return self.lines[index % len(self.lines)]

    def tone(self, name: str | None) -> str:
        """The colour of a tone name ("accent", "blue", "amber", "red", "plain", "series:N"); any other string is used as a colour."""
        if not name or name == "plain":
            return "default"
        if name.startswith("series:") and name[7:].isdigit():
            return self.series(int(name[7:]))
        return {"accent": self.accent, "blue": self.blue, "amber": self.amber, "red": self.red}.get(name, name if self.color else "default")


def choose_glyphs(requested: str = "auto", encoding: str | None = None, term: str | None = None) -> str:
    """Unicode when the output stream can encode the graph cells, else ASCII. NMC_GLYPHS overrides `auto`."""
    if requested != "auto":
        return requested
    forced = os.environ.get("NMC_GLYPHS", "").strip().lower()
    if forced in GLYPH_SETS:
        return forced
    if term == "dumb" or not encoding:
        return "ascii"
    try:
        "▁█░─╭".encode(encoding)
    except (LookupError, UnicodeEncodeError):
        return "ascii"
    return "unicode"


def color_wanted(requested: str = "auto") -> bool:
    """`never` and NO_COLOR (https://no-color.org) switch colour off."""
    return requested != "never" and os.environ.get("NO_COLOR") is None
