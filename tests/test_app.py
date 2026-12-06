"""Die interaktive Shell: Ansichten umschalten, q fragt nach, solange gearbeitet wird."""

import asyncio
import threading
from pathlib import Path

import pytest

pytest.importorskip("textual")

from nice_media_converter.cli import make_app  # noqa: E402
from nice_media_converter.core import Converter  # noqa: E402
from nice_media_converter.formats import Settings  # noqa: E402


def test_quit_asks_while_busy_and_views_switch(tmp_path: Path):
    c = Converter(tmp_path, tmp_path.parent / "out", "spiegel", {"webm"}, False, Settings())
    gate = threading.Event()
    c.thread = threading.Thread(target=gate.wait, daemon=True)   # "arbeitet", bis der Test es freigibt
    c.thread.start()
    app = make_app(c, glyphs="ascii")

    async def go():
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause(0.6)
            for key in "2341":
                await pilot.press(key)
                await pilot.pause(0.2)
            assert app.view == 0
            await pilot.press("q")
            await pilot.pause(0.2)
            assert app.is_running and app.message.startswith("Läuft noch")
            await pilot.press("q")
            await pilot.pause(0.2)
            assert not app.is_running

    asyncio.run(go())
    gate.set()
    assert c.width == 100


def test_quit_is_immediate_when_done(tmp_path: Path):
    c = Converter(tmp_path, tmp_path.parent / "out", "spiegel", {"webm"}, False, Settings())
    app = make_app(c)

    async def go():
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause(0.3)
            await pilot.press("q")
            await pilot.pause(0.2)
            assert not app.is_running

    asyncio.run(go())
