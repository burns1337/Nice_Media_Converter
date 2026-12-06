"""Time charts: every series a coloured line of braille dots (2 x 4 per cell), a dim grid, a y axis and a time axis.

With the ascii or solid glyph sets there is no braille: one point per cell (`*` or `•`) instead.
"""

from __future__ import annotations

import math

from rich.console import Group
from rich.text import Text

from .model import Chart
from .theme import Palette
from .widgets import fmt

# the braille bit of the dot in row dy (0-3) and column dx (0-1) of a cell
BRAILLE_BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))


def nice_range(lo: float, hi: float, ticks: int = 4) -> tuple[float, float, float]:
    """`lo`..`hi` widened to round tick values: (low, high, step), the step 1, 2, 2.5 or 5 times a power of ten."""
    if hi - lo < 1e-9:                                   # a flat line: room around it, but no axis below zero for a zero line
        lo, hi = (0.0, 1.0) if lo == 0 else (lo - 1.0, hi + 1.0)
    raw = (hi - lo) / max(1, ticks)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw - 1e-12)
    return math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step, step


def ago(seconds: float) -> str:
    """A time axis label: -45s, -3m, -3m20s, -1h05m."""
    s = int(round(seconds))
    if s < 120:
        return f"-{s}s"
    if s < 3600:
        m, r = divmod(s, 60)
        return f"-{m}m" + (f"{r:02d}s" if r else "")
    h, r = divmod(s, 3600)
    return f"-{h}h{r // 60:02d}m"


def _legend(c: Chart) -> list[tuple[int, str, str]]:
    """(series index, name, latest value with unit) of every series."""
    out = []
    for i, s in enumerate(c.series):
        latest = next((v for v in reversed(list(s.values)) if v is not None), None)
        out.append((i, s.name, f"{fmt(latest, c.digits)}{' ' + c.unit if c.unit and c.unit != '%' else c.unit}"))
    return out


def _wrap(items: list[tuple[int, str, str]], width: int) -> list[list[tuple[int, str, str]]]:
    lines: list[list[tuple[int, str, str]]] = [[]]
    used = 0
    for item in items:
        w = 2 + len(item[1]) + 1 + len(item[2]) + 3
        if lines[-1] and used + w > width:
            lines.append([])
            used = 0
        lines[-1].append(item)
        used += w
    return lines


def extra_rows(c: Chart, width: int) -> int:
    """Rows a chart takes besides its plot: the title, the time axis and its legend lines."""
    return 2 + (len(_wrap(_legend(c), width)) if c.legend and c.series else 0)


def render_chart(c: Chart, width: int, rows: int, glyphs: str = "unicode", pal: Palette | None = None) -> Group:
    """The chart `width` columns wide with a plot of `rows` rows."""
    pal = pal or Palette()
    rows = max(2, rows)
    colors = [pal.tone(s.tone) if s.tone else pal.series(i) for i, s in enumerate(c.series)]
    present = [v for s in c.series for v in s.values if v is not None]

    # ---- y range and ticks
    if c.lo is not None and c.hi is not None and c.hi > c.lo:
        lo, hi = c.lo, c.hi
        _, _, step = nice_range(lo, hi, max(2, min(4, rows // 2)))
    else:
        data_lo = min(present) if present else 0.0
        data_hi = max(present) if present else 1.0
        lo, hi, step = nice_range(c.lo if c.lo is not None else data_lo, c.hi if c.hi is not None else data_hi, max(2, min(4, rows // 2)))
    ticks, t = [], lo
    while t <= hi + step * 1e-6:
        ticks.append(t)
        t += step
    digits = max(c.digits, 0 if step >= 1 else math.ceil(-math.log10(step) - 1e-9))     # a step of 0.25 needs two decimals
    labels = [fmt(v, digits) for v in ticks]
    gutter = max(len(x) for x in labels) + 1
    plot_w = max(4, width - gutter)

    braille = glyphs == "unicode"
    xdots, ydots = (plot_w * 2, rows * 4) if braille else (plot_w, rows)

    def ydot(v: float) -> int:
        f = 0.0 if hi == lo else (v - lo) / (hi - lo)
        return int(round((1.0 - max(0.0, min(1.0, f))) * (ydots - 1)))

    bits = [[0] * plot_w for _ in range(rows)]
    owner = [[-1] * plot_w for _ in range(rows)]

    def dot(x: int, y: int, si: int) -> None:
        if braille:
            cx, cy = x // 2, y // 4
            bits[cy][cx] |= BRAILLE_BITS[y % 4][x % 2]
        else:
            cx, cy = x, y
            bits[cy][cx] = 1
        owner[cy][cx] = si

    for si, s in enumerate(c.series):
        vals = list(s.values)[-xdots:]
        offset = xdots - len(vals)
        prev = None
        for i, v in enumerate(vals):
            if v is None:
                prev = None
                continue
            y = ydot(v)
            for yy in (range(min(prev, y), max(prev, y) + 1) if prev is not None and braille else (y,)):
                dot(offset + i, yy, si)       # a steep step stays one connected line
            prev = y

    # ---- rows: label, then the cells
    tick_rows: dict[int, str] = {}
    for v, label in zip(ticks, labels):
        tick_rows.setdefault(ydot(v) // (4 if braille else 1), label)
    point = "*" if glyphs == "ascii" else "•"
    grid = "." if glyphs == "ascii" else "┈"
    lines: list[Text] = []
    title = Text(no_wrap=True, overflow="crop")
    title.append(c.title, style=f"bold {pal.accent}")
    if c.unit:
        title.append(f"  {c.unit}", style="dim")
    if not present:
        title.append("   " + (c.note or ("no data yet" if c.series else "no sensor")), style="dim")
    lines.append(title)
    for r in range(rows):
        line = Text(no_wrap=True, overflow="crop")
        line.append(tick_rows.get(r, "").rjust(gutter - 1) + " ", style="dim")
        for cx in range(plot_w):
            if bits[r][cx]:
                line.append(chr(0x2800 + bits[r][cx]) if braille else point, style=colors[owner[r][cx]])
            elif r in tick_rows:
                line.append(grid, style=pal.track)
            else:
                line.append(" ")
        lines.append(line)

    # ---- time axis
    span = (xdots - 1) * c.step_s
    left, mid, right = ago(span), ago(span / 2), "now"
    axis = [" "] * plot_w
    for pos, text in ((0, left), (max(0, plot_w // 2 - len(mid) // 2), mid), (plot_w - len(right), right)):
        if plot_w >= len(left) + len(mid) + len(right) + 4 or text != mid:
            axis[pos:pos + len(text)] = list(text)
    lines.append(Text(" " * gutter + "".join(axis)[:plot_w], style="dim", no_wrap=True, overflow="crop"))

    # ---- legend: colour, name, latest value
    if c.legend and c.series:
        for items in _wrap(_legend(c), width):
            line = Text(no_wrap=True, overflow="crop")
            for i, name, value in items:
                line.append("━ " if glyphs != "ascii" else "- ", style=colors[i])
                line.append(name + " ", style="dim")
                line.append(value + "   ")
            lines.append(line)
    return Group(*lines)
