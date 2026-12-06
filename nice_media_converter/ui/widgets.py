# Teile dieser Datei stammen aus dem Terminal-Monitor von Strata (https://github.com/Niko1221/Strata),
# MIT-Lizenz, Copyright (c) 2026 Niko1221 and the Strata contributors; siehe LICENSE-STRATA und NOTICE.md.
"""The building blocks: sparklines, bars, tiles and number formatting. Plain functions that return rich renderables."""

from __future__ import annotations

from typing import Sequence

from rich import box
from rich.panel import Panel
from rich.text import Text

from .theme import GREY

Series = Sequence["float | None"]


def num(v: object) -> float | None:
    """A finite number, or None (never a made-up zero)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return float(v)


def fmt(v: float | None, digits: int = 0, unit: str = "") -> str:
    """`1,234.5 unit`, or `--` where there is no value."""
    v = num(v)
    return "--" if v is None else f"{v:,.{digits}f}{unit}"


def k(v: float | None) -> str:
    """Token-style sizes: 32768 -> 32K."""
    v = num(v)
    if v is None:
        return "--"
    return f"{v / 1024:.0f}K" if v >= 1024 else f"{v:.0f}"


def frac(used: float | None, total: float | None) -> float | None:
    used, total = num(used), num(total)
    return used / total if used is not None and total else None


def solid_spark(values: Series, width: int, lo: float | None, hi: float | None, track: str = "bright_black") -> Text:
    """The solid-look sparkline: only solid blocks, no dithered shades: a dim ▄ for the lowest quarter, ▄ for the middle, █ for the top."""
    vals = list(values)[-width:]
    present = [v for v in vals if v is not None]
    if not present:
        return Text(" " * width)
    out = Text(" " * (width - len(vals)))
    low = min(present) if lo is None else lo
    high = max(present) if hi is None else hi
    if high - low < 1e-9:
        high = low + 1.0
    for v in vals:
        if v is None:
            out.append(" ")
            continue
        f = (v - low) / (high - low)
        out.append("▄", style=track) if f < 0.25 else out.append("▄" if f < 0.6 else "█")
    return out


def spark(values: Series, width: int, glyphs: str = "unicode", lo: float | None = None, hi: float | None = None) -> str | Text:
    """One row of block characters for the last `width` samples; blanks where a sample is missing; an ASCII ramp when `glyphs` is
    ascii, solid blocks (a Text) in the solid look. `lo`/`hi` fix the scale (else the samples' own min and max)."""
    if glyphs == "solid":
        return solid_spark(values, width, lo, hi)
    ramp = ".:-=+*#@" if glyphs == "ascii" else "▁▂▃▄▅▆▇█"
    vals = list(values)[-width:]
    present = [v for v in vals if v is not None]
    if not present:
        return " " * width
    low = min(present) if lo is None else lo
    high = max(present) if hi is None else hi
    if high - low < 1e-9:
        high = low + 1.0
    cells = [" " if v is None else ramp[min(7, max(0, int((v - low) / (high - low) * 7.999)))] for v in vals]
    return " " * (width - len(cells)) + "".join(cells)


def bar(fraction: float | None, width: int, glyphs: str = "unicode", color: str = "default", empty: str = GREY) -> Text:
    """A horizontal fill bar: █ for the filled part over a ░ track; all track where there is no value."""
    t = Text(no_wrap=True)
    if glyphs == "solid":                       # solid █ and a thin ▄ track: no dithered shades
        n = 0 if fraction is None else int(round(max(0.0, min(1.0, fraction)) * width))
        t.append("█" * n, style=color)
        t.append("▄" * (width - n), style="bright_black")
        return t
    full, hollow = ("#", ".") if glyphs == "ascii" else ("█", "░")
    if fraction is None:
        t.append(hollow * width, style=empty)
        return t
    n = int(round(max(0.0, min(1.0, fraction)) * width))
    t.append(full * n, style=color)
    t.append(hollow * (width - n), style=empty)
    return t


def box_for(glyphs: str) -> box.Box:
    """Rounded corners where the font has them, square ones otherwise."""
    return box.SQUARE if glyphs in ("ascii", "solid") else box.ROUNDED


def tile(title: str, big: str, sub: str, series: str | Text, width: int, *, accent: str, glyphs: str = "unicode",
         big_style: str = "bold") -> Panel:
    """A metric tile: a dim title in the frame, the value in bold, a dim note, and a sparkline (or bar) in the accent colour."""
    body = Text(no_wrap=True, overflow="crop")
    body.append(big + "\n", style=big_style)
    body.append(sub + "\n", style="dim")
    if isinstance(series, Text):                # a bar or a solid sparkline carries its own styles
        styled = Text(style=accent)
        styled.append_text(series)
        body.append_text(styled)
    else:
        body.append(series, style=accent)
    return Panel(body, title=Text(title, style="dim"), title_align="left", box=box_for(glyphs), padding=(0, 1), width=width,
                 border_style="dim")
