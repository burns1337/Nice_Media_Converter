# Teile dieser Datei stammen aus dem Terminal-Monitor von Strata (https://github.com/Niko1221/Strata),
# MIT-Lizenz, Copyright (c) 2026 Niko1221 and the Strata contributors; siehe LICENSE-STRATA und NOTICE.md.
"""The view tabs: one model for every width.

Every frame draws the same tab line, so the selected tab is always marked (in square brackets, and in colour when there is colour).
A narrow terminal keeps the tab names: shorter names first, then only the tabs around the selected one with < and > for the ones
out of sight.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from rich.text import Text


@dataclass
class Tabs:
    pieces: list[tuple[str, bool]]      # (text, selected)
    sep: str
    left: bool = False                  # tabs hidden on the left
    right: bool = False                 # tabs hidden on the right

    def width(self) -> int:
        return ((2 if self.left else 0) + (2 if self.right else 0) + sum(len(t) for t, _ in self.pieces)
                + len(self.sep) * max(0, len(self.pieces) - 1))


def keys(n: int) -> str:
    """The number keys that switch views: "1", "1-2", ... "1-9"."""
    return "1" if n <= 1 else f"1-{min(n, 9)}"


def _items(labels: Sequence[str], current: int) -> list[str]:
    return [f"[{i + 1} {label}]" if i == current else f"{i + 1} {label}" for i, label in enumerate(labels)]


def layout(names: Sequence[str], current: int, width: int, short: Sequence[str] | None = None) -> Tabs:
    """The tabs for a line `width` columns wide: all names, else short names, else only the tabs around the selected one."""
    n = len(names)
    short = list(short) if short and len(short) == n else [name[:5] for name in names]
    current = max(0, min(current, n - 1))
    for labels, sep in ((names, "  "), (short, " ")):
        tabs = Tabs([(t, i == current) for i, t in enumerate(_items(labels, current))], sep)
        if tabs.width() <= width:
            return tabs
    items = _items(short, current)
    lo = hi = current
    while True:
        grew = False
        for nxt, is_hi in ((hi + 1, True), (lo - 1, False)):
            if not 0 <= nxt < n:
                continue
            new_lo, new_hi = (lo, nxt) if is_hi else (nxt, hi)
            trial = Tabs([(items[i], i == current) for i in range(new_lo, new_hi + 1)], " ", new_lo > 0, new_hi < n - 1)
            if trial.width() <= width:
                lo, hi, grew = new_lo, new_hi, True
        if not grew:
            break
    return Tabs([(items[i], i == current) for i in range(lo, hi + 1)], " ", lo > 0, hi < n - 1)


def plain(names: Sequence[str], current: int, width: int, short: Sequence[str] | None = None) -> str:
    """The tab line as plain text, at most `width` columns."""
    tabs = layout(names, current, width, short)
    line = ("< " if tabs.left else "") + tabs.sep.join(t for t, _ in tabs.pieces) + (" >" if tabs.right else "")
    return line[:max(1, width)]


def styled(names: Sequence[str], current: int, width: int, short: Sequence[str] | None = None, *,
           accent: str = "", color: bool = True) -> Text:
    """The same line as rich Text: the selected tab in bold and the accent colour (just bold, in brackets, without colour)."""
    tabs = layout(names, current, width, short)
    out = Text(no_wrap=True, overflow="crop")
    if tabs.left:
        out.append("< ", style="dim")
    for i, (text, selected) in enumerate(tabs.pieces):
        if i:
            out.append(tabs.sep)
        out.append(text, style=(f"bold {accent}" if color and accent else "bold") if selected else "")
    if tabs.right:
        out.append(" >", style="dim")
    return out
