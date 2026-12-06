# Teile dieser Datei stammen aus dem Terminal-Monitor von Strata (https://github.com/Niko1221/Strata),
# MIT-Lizenz, Copyright (c) 2026 Niko1221 and the Strata contributors; siehe LICENSE-STRATA und NOTICE.md.
"""The interactive shell: a Textual app around `render`, with the Strata monitor's keys.

1-9 and Left/Right switch views, Space freezes the display (collection continues), r refreshes now, t cycles the theme
(terminal, dark, light), / filters the table, ? shows the keys, q quits.
"""

from __future__ import annotations

import asyncio
import os
import random
import sys
import time
from typing import Callable, Sequence

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Input, Static

from .model import Dashboard
from .render import render
from .theme import THEME_ORDER, THEMES, choose_glyphs, color_wanted

Source = Callable[[int], Dashboard]   # view index -> the frame for that view; may raise, the shell then shows STALE / ERROR


def _clean(text: str, limit: int = 80) -> str:
    """Filter text without control characters."""
    return "".join(ch for ch in text if ch.isprintable())[:limit]


class NiceApp(App):
    TITLE = "Nice Media Converter"
    CSS = """
    Screen { background: #0e1113; color: #eef1f3; }
    #shell { width: 100%; height: 100%; background: #161a1d; padding: 0 1; }
    #content { width: 100%; height: 1fr; color: #eef1f3; }
    #filter { height: 3; display: none; border: solid #34d399; }
    #message { height: 1; color: #8e979f; }
    """
    BINDINGS = [Binding(str(i + 1), f"view({i})", show=False) for i in range(9)] + [
        Binding("q", "quit", "Quit"), Binding("ctrl+c", "quit", "Quit", show=False),
        Binding("space", "freeze", "Freeze"), Binding("r", "refresh", "Refresh"),
        Binding("t", "theme_cycle", "Theme"), Binding("slash", "filter_open", "Filter"),
        Binding("escape", "filter_clear", "Clear filter", show=False),
        Binding("left", "step_view(-1)", "Previous view", show=False),
        Binding("right", "step_view(1)", "Next view", show=False),
        Binding("question_mark", "help", "Help"), Binding("f1", "help", "Help", show=False),
    ]

    def __init__(self, source: Source, views: Sequence[str] = ("Overview",), *, short: Sequence[str] | None = None,
                 title: str | None = None, interval: float = 1.0, theme: str = "terminal", color: str = "auto",
                 glyphs: str = "auto", idle_message: str = "q beendet", hints: str | None = None):
        super().__init__()
        if title:
            self.title = title
        self.source = source
        self.views = list(views)[:9]
        self.short = short
        self.interval = interval
        self.idle_message = idle_message
        self.hints = hints
        self.view = 0
        self.frames: dict[int, Dashboard] = {}
        self.state = "connecting"
        self.frozen = False
        self.filter_text = ""
        self.message: str | None = None
        self.polling = False
        self.closing = False
        self.failures = 0
        self.next_poll_at = 0.0
        self.theme_choice = theme if theme in THEMES else "terminal"
        self.color = color_wanted(color)
        self.glyphs = choose_glyphs(glyphs, sys.stdout.encoding, os.environ.get("TERM"))

    def compose(self) -> ComposeResult:
        with Vertical(id="shell"):
            yield Static("", id="content", markup=False)
            yield Input(placeholder="Tabelle filtern, dann Enter (Esc löscht)", max_length=80, id="filter")
            yield Static(self.idle_message, id="message", markup=False)

    def on_mount(self) -> None:
        self._apply_theme()
        self.query_one("#filter", Input).disabled = True
        self.set_focus(None)
        self.set_interval(self.interval, self._schedule_poll)
        self._schedule_poll(force=True)
        self._paint()

    # ------------------------------------------------------------------------------------------- drawing

    def _apply_theme(self) -> None:
        bg, panel, fg, mute = THEMES[self.theme_choice if self.color else "terminal"]
        self.screen.styles.background = bg
        self.query_one("#shell").styles.background = panel
        self.query_one("#content").styles.color = fg
        self.query_one("#message").styles.color = mute

    def _paint(self, size=None) -> None:
        size = self.screen.size if size is None else size
        frame = self.frames.get(self.view)
        if frame is None:
            frame = Dashboard(status="startet", status_tone="plain")
        display = render(frame, views=self.views, view=self.view, short=self.short, width=max(30, size.width - 2),
                         height=max(8, size.height - 2), theme=self.theme_choice, glyphs=self.glyphs, color=self.color,
                         frozen=self.frozen, state=self.state, filter_text=self.filter_text, hints=self.hints)
        self.query_one("#content", Static).update(display)
        msg = self.message or ("Anzeige eingefroren, die Arbeit läuft weiter" if self.frozen else
                               "Startet" if self.state == "connecting" else self.idle_message)
        self.query_one("#message", Static).update(msg)

    def on_resize(self, event) -> None:
        self._paint(event.size)

    # ------------------------------------------------------------------------------------------- polling

    def _schedule_poll(self, force: bool = False) -> None:
        if not self.closing and not self.polling and (force or time.monotonic() >= self.next_poll_at):
            self.polling = True  # claim the cycle before create_task can be called again
            asyncio.create_task(self._poll())

    async def _poll(self) -> None:
        view = self.view
        try:
            fresh = await asyncio.to_thread(self.source, view)
            if not self.frozen:
                self.frames[view] = fresh
            self.state, self.failures, self.next_poll_at = "live", 0, 0.0
            if self.message and self.message.startswith("Fehler:"):
                self.message = None
        except Exception as e:                           # noqa: BLE001 - any source failure: keep the last frame, back off
            self.failures += 1
            self.state = "stale" if self.frames and self.failures < 3 else "error"
            self.message = f"Fehler: {_clean(str(e) or type(e).__name__, 120)}"
            self.next_poll_at = time.monotonic() + min(30.0, 2.0 ** min(self.failures, 5) * random.uniform(0.8, 1.2))
        finally:
            self.polling = False
            if not self.closing and self.is_mounted:
                self._paint()

    # ------------------------------------------------------------------------------------------- keys

    def action_view(self, index: int) -> None:
        if 0 <= index < len(self.views):
            self.view = index
            self.message = None
            self._paint()
            self._schedule_poll(force=True)

    def action_step_view(self, step: int) -> None:
        self.action_view((self.view + step) % len(self.views))

    def action_quit(self) -> None:
        self.closing = True
        self.exit()

    def action_freeze(self) -> None:
        self.frozen = not self.frozen
        self._paint()
        if not self.frozen:
            self._schedule_poll(force=True)

    def action_refresh(self) -> None:
        self._schedule_poll(force=True)

    def action_theme_cycle(self) -> None:
        self.theme_choice = THEME_ORDER[(THEME_ORDER.index(self.theme_choice) + 1) % len(THEME_ORDER)]
        self.message = f"Theme: {self.theme_choice}"
        self._apply_theme()
        self._paint()

    def action_help(self) -> None:
        n = len(self.views)
        self.message = (f"1-{n} / ← → Ansichten  " if n > 1 else "") + "/ Filter  Esc löschen  Leertaste einfrieren  r aktualisieren  t Theme  q beenden"
        self._paint()


    def action_filter_open(self) -> None:
        field = self.query_one("#filter", Input)
        field.disabled = False
        field.styles.display = "block"
        field.value = self.filter_text
        field.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        cleaned = _clean(event.value)
        if event.value != cleaned:
            event.input.value = cleaned

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.filter_text = _clean(event.value)
        self._close_filter()

    def action_filter_clear(self) -> None:
        self.filter_text = ""
        self._close_filter()

    def _close_filter(self) -> None:
        field = self.query_one("#filter", Input)
        field.styles.display = "none"
        field.disabled = True
        self.set_focus(None)
        self._paint()
