# Teile dieser Datei stammen aus dem Terminal-Monitor von Strata (https://github.com/Niko1221/Strata),
# MIT-Lizenz, Copyright (c) 2026 Niko1221 and the Strata contributors; siehe LICENSE-STRATA und NOTICE.md.
"""Draws a `Dashboard` into one rich renderable: heading, tabs, rule, state line, tiles, gauges beside a table, key hints.

The layout is the Strata terminal monitor's Overview (https://github.com/Niko1221/Strata, MIT), made independent of its data.
"""

from __future__ import annotations

import time
from typing import Any, Sequence

from rich.cells import cell_len
from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import nav
from .chart import extra_rows, render_chart
from .model import Cell, Chart, Dashboard, Gauge, Meter, Phase, Series, Spark, TableSection, Tile
from .theme import Palette
from .widgets import bar, fmt, spark, tile

MARKERS = {"live": "LIVE", "stale": "STALE", "connecting": "CONNECTING", "error": "ERROR"}
STALE_AFTER_S = 6.0
MIN_TILE = 18


def default_hints(views: int) -> str:
    return (f"{nav.keys(views)} views   " if views > 1 else "") + "/ filter   Space freeze   r refresh   t theme   ? help   q quit"


def marker(state: str, frozen: bool, age: float | None) -> str:
    """[LIVE], or why not: FROZEN, STALE (also when the sample is older than six seconds), CONNECTING, ERROR."""
    if frozen:
        return "FROZEN"
    m = MARKERS.get(state, "STALE")
    return "STALE" if m == "LIVE" and age is not None and age > STALE_AFTER_S else m


def _heading(d: Dashboard, view: str, width: int, mark: str, pal: Palette, ascii_mode: bool, bullet: str) -> Text:
    head = Text(no_wrap=True, overflow="crop")
    head.append(f"{d.app}  {view}   ", style=f"bold {pal.accent}")
    tag = Text(f"[{mark}]", style=f"bold {pal.accent}" if mark == "LIVE" else f"bold {pal.red}" if mark == "ERROR" else "bold yellow")
    status = Text(("* " if ascii_mode else bullet + " ") + d.status + "   ",
                  style=pal.tone(d.status_tone) if d.status_tone != "plain" else "dim") if d.status else Text()
    subtitle = d.subtitle + "   " if d.subtitle else ""
    # a narrow line gives up the label first, then the subtitle, then the status; the [LIVE] tag stays
    room = width - len(head.plain) - len(tag.plain) - 2
    if len(status.plain) > room:
        status = Text()
    room -= len(status.plain)
    label = d.label if len(subtitle) + len(d.label) <= room else ""
    head.append(subtitle if len(subtitle) <= room - len(label) else "", style=f"bold {pal.accent}")
    head.append(label, style="bold")
    right = status + tag
    head.append(" " * max(2, width - len(head.plain) - len(right.plain)))
    head.append_text(right)
    return head


def _phase(p: Phase, width: int, glyphs: str, pal: Palette) -> list[RenderableType]:
    tone = p.tones.get(p.current)
    color = pal.tone(tone) if tone else "default"
    if p.done is not None and p.total:
        pct = int(round(100 * p.done / p.total))
        right = f"{fmt(p.done)} / {fmt(p.total)}{' ' + p.unit if p.unit else ''} · {pct}%"
        fraction: float | None = p.done / p.total
    else:
        right, fraction = p.note, p.fraction
    every = sum(len(n) + 2 for n in p.states) + 2 + len(p.title) + len(right) + 2 <= width
    if not every and len(p.title) + len(p.current) + 6 + len(right) > width:
        right = f"{round(100 * fraction)}%" if fraction is not None and p.total else ""
    line = Text(no_wrap=True, overflow="crop")
    line.append(f"{p.title}  ", style=f"bold {pal.accent}")
    for name in p.states if every else [p.current]:          # a narrow line names only the current state
        current = name == p.current
        line.append((f"[{name}]" if current else name) + "  ",
                    style=(color if current and tone and tone != "plain" else "bold" if current else "dim"))
    line.append(" " * max(2, width - len(line.plain) - len(right)) + right, style="dim")
    return [line, bar(fraction, max(20, width - 2), glyphs, color if tone and tone != "plain" else pal.accent, pal.track)]


def _tiles(tiles: Sequence[Tile], width: int, glyphs: str, pal: Palette) -> list[Table]:
    cols = 4 if width >= 4 * MIN_TILE + 3 else 2 if width >= 2 * MIN_TILE + 1 else 1
    tile_w = max(MIN_TILE, (width - (cols - 1)) // cols)
    inner = tile_w - 4
    rows = []
    for start in range(0, len(tiles), cols):
        grid = Table.grid(padding=(0, 1))
        panels: list[Panel] = []
        for t in tiles[start:start + cols]:
            accent = pal.tone(t.tone)
            series = (bar(t.fill, inner, glyphs, accent, pal.track) if t.fill is not None else
                      spark(t.history, inner, glyphs, t.lo, t.hi))
            panels.append(tile(t.title, t.value, t.note, series, tile_w, accent=accent, glyphs=glyphs))
        for _ in panels:
            grid.add_column(width=tile_w)
        grid.add_row(*panels)
        rows.append(grid)
    return rows


def _gauges(gauges: Sequence[Gauge], width: int, glyphs: str, pal: Palette) -> list[Text]:
    pad = max((len(g.label) for g in gauges if not g.heading), default=0) + 3
    lines: list[Text] = []
    for g in gauges:
        t = Text(no_wrap=True, overflow="crop")
        if g.heading:
            t.append(g.label + "  ", style=f"bold {pal.accent}")
            t.append(g.detail)
        else:
            t.append(g.label.ljust(pad))
            t.append(g.detail, style="dim")
        warn = g.warn_above is not None and g.fraction is not None and g.fraction > g.warn_above
        lines += [t, bar(g.fraction, width, glyphs, pal.red if warn else pal.tone(g.tone), pal.track)]
    return lines


def _charts(rows: Sequence[Sequence[Chart]], width: int, room: int, glyphs: str, pal: Palette,
            filter_text: str) -> tuple[list[Table], int]:
    """The chart rows, side by side by weight, and the lines they take; the plots share `room` rows between them. The filter
    keeps the matching series (each keeps its colour)."""
    if filter_text:
        rows = [[Chart(**{**c.__dict__, "series": [Series(s.name, s.values, s.tone or f"series:{i}")
                                                     for i, s in enumerate(c.series) if filter_text.lower() in s.name.lower()]})
                 for c in row] for row in rows]
    gap = 3
    laid: list[list[tuple[Chart, int]]] = []
    for row in rows:
        total = sum(max(1, c.weight) for c in row) or 1
        free = width - gap * (len(row) - 1)
        widths = [free * max(1, c.weight) // total for c in row]
        widths[-1] += free - sum(widths)
        laid.append(list(zip(row, widths)))
    overhead = sum(max(extra_rows(c, w) for c, w in row) for row in laid) + len(laid) - 1
    plot = max(3, (room - overhead) // max(1, len(laid)))
    out, lines = [], 0
    for i, row in enumerate(laid):
        grid = Table.grid(padding=(0, gap))
        for _, w in row:
            grid.add_column(width=w)
        grid.add_row(*(render_chart(c, w, min(c.height, plot), glyphs, pal) for c, w in row))
        if i:
            out.append(Text(""))
        out.append(grid)
        lines += max(min(c.height, plot) + extra_rows(c, w) for c, w in row) + (1 if i else 0)
    return out, lines


def _cell(c: Cell, pal: Palette, glyphs: str = "unicode") -> Text:
    if isinstance(c, Text):
        return c
    if isinstance(c, Spark):
        line = spark(c.values, c.width, glyphs, c.lo, c.hi)
        out = Text(style=pal.tone(c.tone))
        out.append_text(line) if isinstance(line, Text) else out.append(line)
        return out
    if isinstance(c, Meter):
        warn = c.warn_above is not None and c.fraction is not None and c.fraction > c.warn_above
        return bar(c.fraction, c.width, glyphs, pal.red if warn else pal.tone(c.tone), pal.track)
    if isinstance(c, tuple):
        text, tone = c
        return Text(str(text), style=pal.tone(tone))
    return Text(str(c))


def matches(row: Sequence[Cell], needle: str) -> bool:
    """The filter: a case-insensitive substring of any cell."""
    if not needle:
        return True
    hay = " ".join(c.plain if isinstance(c, Text) else str(c[0]) if isinstance(c, tuple) else "" if isinstance(c, (Spark, Meter)) else str(c)
                   for c in row)
    return needle.lower() in hay.lower()


def _cell_width(c: Cell) -> int:
    if isinstance(c, (Spark, Meter)):
        return c.width
    if isinstance(c, Text):
        return c.cell_len
    return cell_len(str(c[0]) if isinstance(c, tuple) else str(c))


def _keep(s: TableSection, rows: Sequence[Sequence[Cell]], width: int | None) -> list[int]:
    """The columns that fit `width`: the `drop` ones go first, in their order, while the natural width is too much."""
    keep = list(range(len(s.columns)))
    if width is None:
        return keep
    natural = [max([cell_len(col if isinstance(col, str) else col[0])] + [_cell_width(r[i]) for r in rows if i < len(r)])
               for i, col in enumerate(s.columns)]
    for i in s.drop:
        if sum(natural[j] for j in keep) + 2 * (len(keep) - 1) <= width:      # one space of padding on each side between columns
            break
        if i in keep:
            keep.remove(i)
    return keep


def _table(s: TableSection, max_rows: int, filter_text: str, pal: Palette, glyphs: str = "unicode", width: int | None = None) -> Group:
    t = Table(box=None, padding=(0, 1), show_header=True, header_style="dim", pad_edge=False)
    rows = [r for r in s.rows if matches(r, filter_text)]
    shown = rows[:max(0, max_rows)]
    keep = _keep(s, shown, width)
    for i in keep:
        col = s.columns[i]
        name, just = (col, "left") if isinstance(col, str) else col
        t.add_column(name, justify=just, no_wrap=True)  # type: ignore[arg-type]
    for r in shown:
        t.add_row(*(_cell(r[i], pal, glyphs) if i < len(r) else Text("") for i in keep))
    title = Text(s.title, style=f"bold {pal.accent}")
    if filter_text:
        title.append(f"   Filter: {filter_text}", style="dim")
    if not rows:                                         # the note on its own line: empty columns would squeeze it
        return Group(title, Text(f"Kein Treffer für „{filter_text}“" if filter_text and s.rows else s.empty, style="dim"))
    return Group(title, t)


def render(d: Dashboard, *, views: Sequence[str] = ("Overview",), view: int = 0, short: Sequence[str] | None = None,
           width: int = 110, height: int = 40, theme: str = "terminal", glyphs: str = "unicode", color: bool = True,
           frozen: bool = False, state: str = "live", filter_text: str = "", hints: str | None = None,
           max_width: int = 110, now: float | None = None, bullet: str = "●") -> Group:
    """One frame. `state` is the connection: live, stale, connecting or error."""
    now = time.time() if now is None else now
    pal = Palette.for_(theme, glyphs, color)
    ascii_mode = glyphs == "ascii"
    w = max(30, min(width, max_width))
    age = None if d.sampled_at is None else now - d.sampled_at
    view = max(0, min(view, len(views) - 1))

    parts: list[Any] = [
        _heading(d, views[view], max(30, width), marker(state, frozen, age), pal, ascii_mode, bullet),
        nav.styled(views, view, w, short, accent=pal.accent, color=color),
        Text(("-" if ascii_mode else "─") * w, style="dim"),
    ]
    used = 3
    if d.phase is not None:
        parts += _phase(d.phase, w, glyphs, pal) + [Text("")]
        used += 3
    if d.tiles:
        rows = _tiles(d.tiles, w, glyphs, pal)
        parts += rows
        used += 5 * len(rows)
    if d.charts:
        below = (2 * len(d.gauges) if d.gauges else 0)
        below = max(below, 5 if d.table is not None else 0) + (1 if d.body is not None else 0) + 2
        drawn, lines = _charts([row for row in d.charts if row], w, height - used - below, glyphs, pal, filter_text)
        parts += drawn
        used += lines

    if d.gauges or d.table is not None:
        both = bool(d.gauges) and d.table is not None
        left_w = max(24, w * 2 // 5) if both else w
        table_rows = max(2, height - used - 6)
        left = Group(*_gauges(d.gauges, left_w, glyphs, pal)) if d.gauges else None
        right = _table(d.table, table_rows, filter_text, pal, glyphs, w - left_w - 3 if both else w) if d.table is not None else None
        if both:
            bottom = Table.grid(padding=(0, 3))
            bottom.add_column(width=left_w)
            bottom.add_column()
            bottom.add_row(left, right)
            parts.append(bottom)
        else:
            parts.append(left or right)
    if d.body is not None:
        parts.append(d.body)
    parts += [Text(""), Text(hints if hints is not None else default_hints(len(views)), style="dim", no_wrap=True, overflow="crop")]
    return Group(*parts)
