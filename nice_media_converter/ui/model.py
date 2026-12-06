"""What a frame shows, as plain data. A data source fills these; `render` draws them. Nothing here needs a terminal."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence, Union

from rich.console import RenderableType
from rich.text import Text



@dataclass
class Spark:
    """A table cell: a small sparkline, drawn with the frame's glyph set."""

    values: Sequence[float | None] = ()
    tone: str = "accent"
    lo: float | None = None
    hi: float | None = None
    width: int = 12


@dataclass
class Meter:
    """A table cell: a small fill bar."""

    fraction: float | None = None
    tone: str = "accent"
    width: int = 10
    warn_above: float | None = None  # red above this fraction


# a table cell: plain text, rich Text, (text, tone) where tone is "accent", "blue", "amber", "red", "plain", "series:N" or a
# colour, or a Spark / Meter
Cell = Union[str, Text, "tuple[str, str]", Spark, Meter]


@dataclass
class Tile:
    """One boxed metric: title in the frame, a big value, a dim note and the last minute as a sparkline (or a bar with `fill`)."""

    title: str
    value: str
    note: str = ""
    history: Sequence[float | None] = ()
    lo: float | None = None          # fixed scale of the sparkline (else the samples' min and max)
    hi: float | None = None
    tone: str = "accent"
    fill: float | None = None        # 0..1: draw a fill bar instead of the sparkline


@dataclass
class Series:
    """One line of a chart: the samples oldest first, one per `Chart.step_s`; None leaves a gap."""

    name: str
    values: Sequence[float | None] = ()
    tone: str = ""                   # "" takes the series' own colour from the line palette ("series:N" by position)


@dataclass
class Chart:
    """A time chart: every series a coloured line drawn with braille dots (2 x 4 per cell), the newest sample at the right edge."""

    title: str
    series: Sequence[Series] = ()
    unit: str = ""                   # shown after the title and on the y axis labels' meaning
    lo: float | None = None          # fixed y range (else rounded from the samples)
    hi: float | None = None
    height: int = 10                 # plot rows wanted; a short terminal gets fewer
    step_s: float = 1.0              # seconds between samples, for the time axis
    legend: bool = True              # a line under the plot: colour, name and the latest value of every series
    weight: int = 1                  # share of the row's width next to other charts
    digits: int = 0                  # decimals of the axis labels and the legend values
    note: str = ""                   # said after the title while there is no data, e.g. why a sensor is missing


@dataclass
class Gauge:
    """A labelled bar: `Context fill  10K / 32K  30%` over ████░░░░."""

    label: str
    detail: str = ""
    fraction: float | None = None
    tone: str = "accent"
    heading: bool = False            # the label in bold accent, the detail in normal text (else label normal, detail dim)
    warn_above: float | None = None  # the bar turns red above this fraction


@dataclass
class Phase:
    """The state line: every state named, the current one in [brackets] and its colour, and a progress bar under it."""

    states: Sequence[str]
    current: str
    done: float | None = None
    total: float | None = None
    unit: str = ""
    title: str = "State"
    tones: Mapping[str, str] = field(default_factory=dict)   # state -> tone; a state without one is drawn plain
    note: str = ""                                           # right-hand text when there is no done / total
    fraction: float | None = None                            # the bar's fill when there is no done / total


@dataclass
class TableSection:
    """A titled table without borders: dim headers, numbers right-aligned."""

    title: str
    columns: Sequence[str | tuple[str, str]]                 # "NAME" or ("NAME", "left"|"right"|"center")
    rows: Sequence[Sequence[Cell]] = ()
    empty: str = "Nothing yet"
    drop: Sequence[int] = ()                                 # column indices left out, in this order, while the table is too wide


@dataclass
class Dashboard:
    """One frame of one view."""

    app: str = "NICE"                # the bold name at the top left
    subtitle: str = ""               # e.g. the address of what is shown
    label: str = ""                  # bold, after the subtitle (e.g. the model or host)
    status: str = ""                 # top right, after a bullet
    status_tone: str = "accent"
    phase: Phase | None = None
    tiles: Sequence[Tile] = ()
    charts: Sequence[Sequence[Chart]] = ()   # rows of charts, drawn side by side within a row, below the tiles
    gauges: Sequence[Gauge] = ()
    table: TableSection | None = None
    body: RenderableType | None = None   # anything else rich can draw, below the sections
    sampled_at: float | None = None      # epoch seconds: an old sample turns [LIVE] into [STALE]
