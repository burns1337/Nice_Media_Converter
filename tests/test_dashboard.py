"""Alle Ansichten zeichnen, ohne ffmpeg: ein Converter mit erfundenem Stand."""

import io
import time
from pathlib import Path

import pytest
from rich.console import Console

from nice_media_converter import core
from nice_media_converter.core import Converter, Job
from nice_media_converter.dashboard import VIEWS, frame
from nice_media_converter.formats import Settings
from nice_media_converter.ui import render


@pytest.fixture
def conv(tmp_path: Path) -> Converter:
    c = Converter(tmp_path, tmp_path.parent / "out", "spiegel", {"webm"}, False, Settings())
    c.phase = "Umwandeln"
    jobs = [
        Job(tmp_path / "Kurs/fertig.webm", "Kurs/fertig.webm", tmp_path / "o1.mkv", 10_000_000, core.DONE, 60.0,
            new_size=4_000_000, ssim=0.9978, took=30.0, fraction=1.0, position=60.0),
        Job(tmp_path / "Kurs/eine sehr lange Bildschirmaufnahme vom Training.webm",
            "Kurs/eine sehr lange Bildschirmaufnahme vom Training.webm", tmp_path / "o2.mkv", 50_000_000, core.RUN, 120.0,
            fraction=0.4, position=48.0),
        Job(tmp_path / "wartet.webm", "wartet.webm", tmp_path / "o3.mkv", 5_000_000, core.WAIT, 20.0),
        Job(tmp_path / "kaputt.webm", "kaputt.webm", tmp_path / "o4.mkv", 1000, core.FAIL, message="kein lesbares Video"),
    ]
    c.jobs = jobs
    c.current = jobs[1]
    c.enc_wall, c.enc_started = 30.0, time.monotonic() - 20
    c.fps.extend([40, 42, 45, None, 44] * 10)
    c.speed_hist.extend([1.2, 1.4, 1.5, None, 1.3] * 10)
    c.cpu.extend([80.0, 95.0] * 25)
    c.speed = 1.3
    c.events = [("12:00:00", "accent", "Kurs/fertig.webm: 9.5 MB → 3.8 MB (−60 %)"), ("12:00:01", "red", "kaputt.webm: Fehler")]
    return c


def draw(c: Converter, view: int, width: int) -> str:
    c.width = width
    console = Console(width=width, file=io.StringIO(), color_system=None)
    console.print(render(frame(c, view), views=VIEWS, view=view, width=width, height=40, glyphs="unicode"))
    return console.file.getvalue()


@pytest.mark.parametrize("width", [60, 80, 120])
@pytest.mark.parametrize("view", range(len(VIEWS)))
def test_every_view_draws_at_every_width(conv, view, width):
    text = draw(conv, view, width)
    assert "NMC" in text and "Umwandeln" in text
    assert max(len(line) for line in text.splitlines()) <= width


def test_overview_shows_progress_speed_and_savings(conv):
    text = draw(conv, 0, 120)
    for needle in ["Datei", "Tempo", "Ersparnis", "Restzeit", "44 fps", "1.3× Echtzeit", "60 %", "Gesamt", "läuft",
                   "Fehler", "MKV · AV1 · CRF 28 · Preset 5"]:
        assert needle in text, needle


def test_tempo_view_has_charts_and_finished_files(conv):
    text = draw(conv, 2, 120)
    for needle in ["Bilder pro Sekunde", "Tempo", "CPU-Last", "Fertige Dateien", "2.00×"]:
        assert needle in text, needle


def test_protocol_view_lists_events_newest_first(conv):
    text = draw(conv, 3, 120)
    assert text.index("kaputt.webm: Fehler") < text.index("fertig.webm: 9.5 MB")


def test_finished_frame(conv):
    conv.phase, conv.current, conv.finished_at = "Fertig", None, time.monotonic()
    text = draw(conv, 0, 100)
    assert "fertig, 1 Fehler" in text and "alle erledigt" in text
