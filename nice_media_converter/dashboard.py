"""Der Stand eines `Converter` als Bilder für die Anzeige im Strata-Design: Übersicht, Dateien, Tempo, Protokoll."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from .core import (BIGGER, CHECK, DONE, EXISTS, FAIL, NOVIDEO, OWN, RUN, STOP, TONES, WAIT, Converter, Job, delta,
                   dur_str, eta_str, short, size_str)
from .ui import Chart, Dashboard, Gauge, Meter, Phase, Series, TableSection, Tile

VIEWS = ["Übersicht", "Dateien", "Tempo", "Protokoll"]
HINTS = "1-4 / ← → Ansichten  / Filter  Leertaste einfrieren  t Theme  ? Hilfe  q beenden"
STATES = ["Suchen", "Umwandeln", "Fertig"]
STEP_S = 0.5                                    # ffmpeg meldet den Fortschritt alle 0,5 s


def _layout(width: int) -> tuple:
    """Breiten wie in ui/render.py: Inhalt höchstens 110 Spalten, Kacheln in 4/2/1 Spalten."""
    w = max(30, min(width - 2, 110))
    cols = 4 if w >= 75 else 2 if w >= 37 else 1
    return w, max(18, (w - (cols - 1)) // cols) - 4


def _path(path: Path, room: int) -> str:
    """Der Quellordner für die Kopfzeile: ~ statt Home-Ordner, in der Mitte gekürzt, damit die Einstellungen daneben passen."""
    text = str(path)
    home = str(Path.home())
    if text == home or text.startswith(home + "/"):
        text = "~" + text[len(home):]
    return short(text, max(16, room))


def frame(c: Converter, view: int) -> Dashboard:
    with c.lock:
        t = c.totals()
        jobs = list(c.jobs)
        cur = c.current
        events = list(c.events)
        phase = c.phase
        fps = list(c.fps)
        speeds = list(c.speed_hist)
        cpu = list(c.cpu)
        speed = c.speed
        probed = c.probed
        elapsed = (c.finished_at or time.monotonic()) - c.started
    w, inner = _layout(c.width)
    overall = t["media_done"] / t["media_total"] if t["media_total"] else (1.0 if phase == "Fertig" else None)

    # Statuszeile: der Ablauf mit Gesamtfortschritt
    if phase == "Suchen":
        p = Phase(STATES, phase, title="Ablauf", tones={"Suchen": "blue"},
                  fraction=probed / len(jobs) if jobs else None, note=f"{len(jobs)} Datei(en) gefunden, {probed} geprüft")
    elif phase == "Umwandeln":
        pct = f" · {round(100 * overall)} %" if overall is not None else ""
        p = Phase(STATES, phase, title="Ablauf", tones={"Umwandeln": "accent"}, fraction=overall,
                  note=f"{t['finished']} / {len(t['todo'])} Dateien{pct} · noch {eta_str(t['eta'])}")
    else:
        p = Phase(STATES, phase, title="Ablauf", tones={"Fertig": "amber" if t["fails"] else "accent"}, fraction=1.0,
                  note=f"{len(t['done'])} umgewandelt · {t['skipped']} übersprungen · {t['fails']} Fehler · {dur_str(elapsed)}")
    status, tone = {"Suchen": ("sucht", "blue"), "Umwandeln": ("läuft", "accent")}.get(
        phase, (f"fertig, {t['fails']} Fehler" if t["fails"] else "fertig", "amber" if t["fails"] else "accent"))
    common = dict(app="NMC", subtitle=_path(c.root, c.width - len(c.settings.label) - 52), label=c.settings.label,
                  status=status, status_tone=tone, phase=p, sampled_at=time.time())

    if view == 3:
        rows = [[when, ("●", tn), text] for when, tn, text in reversed(events)]
        return Dashboard(**common, table=TableSection("Protokoll", ["ZEIT", "", "MELDUNG"], rows, empty="Noch nichts"))

    if view == 2:
        return _tempo(common, c, jobs, fps, speeds, cpu, t, w)

    def row(j: Job, wide: bool, room: int) -> list:
        d = delta(j.size, j.new_size if j.status in (DONE, BIGGER, CHECK, EXISTS) else None)
        progress = (Meter(j.fraction, "blue") if j.status in (RUN, CHECK) and j.fraction is not None else
                    dur_str(j.position) if j.status in (RUN, CHECK) else "")
        cells = [(j.status, TONES[j.status]), short(j.rel, room), dur_str(j.duration), size_str(j.size),
                 size_str(j.new_size) if j.new_size is not None else "–", d,
                 f"{j.ssim:.4f}" if j.ssim is not None else "–", progress]
        if wide:
            cells.append(dur_str(j.took) if j.took is not None else "")
        return cells

    cols = ["STATUS", "DATEI", ("LÄNGE", "right"), ("ALT", "right"), ("NEU", "right"), ("Δ", "right"), ("SSIM", "right"),
            "FORTSCHRITT"]
    if view == 1:
        return Dashboard(**common, table=TableSection("Dateien", cols + [("ZEIT", "right")],
                                                      [row(j, True, max(20, w - 36)) for j in jobs],
                                                      empty="Noch keine Dateien gefunden", drop=(8, 6, 2, 3)))

    order = {RUN: 0, CHECK: 0, FAIL: 1, DONE: 2, BIGGER: 2, STOP: 2, WAIT: 3, EXISTS: 4, OWN: 4, NOVIDEO: 4}
    recent = {id(j): i for i, j in enumerate(reversed(jobs))}
    shown = sorted(jobs, key=lambda j: (order[j.status], recent[id(j)] if order[j.status] == 2 else 0))

    fill = cur.fraction if cur else None
    name = short(Path(cur.rel).name, inner) if cur else ("alle erledigt" if phase == "Fertig" else "–")
    saved = (1 - t["new"] / t["old"]) if t["old"] else None
    last_fps = next((v for v in reversed(fps) if v is not None), None)
    tiles = [
        Tile("Datei", f"{round(100 * fill)} %" if fill is not None else ("–" if not cur else dur_str(cur.position)),
             name, fill=fill if fill is not None else 0.0, tone="blue"),
        Tile("Tempo", f"{last_fps:.0f} fps" if last_fps is not None and cur else "–",
             f"{speed:.1f}× Echtzeit" if speed and cur else "", history=fps[-60:], lo=0),
        Tile("Ersparnis", f"{100 * saved:.0f} %" if saved is not None else "–",
             f"{size_str(t['old'])}→{size_str(t['new'])}" if t["old"] else "noch nichts fertig",
             fill=max(0.0, saved) if saved is not None else 0.0, tone="accent" if (saved or 0) >= 0 else "amber"),
        Tile("Restzeit", eta_str(t["eta"]) if phase == "Umwandeln" else ("0 min" if phase == "Fertig" else "–"),
             f"seit {dur_str(elapsed)}", fill=overall if overall is not None else 0.0),
    ]
    gauges = [Gauge("Gesamt", f"{dur_str(t['media_done'])} / {dur_str(t['media_total'])} Videolänge", overall, heading=True)]
    if cur is not None:
        gauges.append(Gauge("Datei", f"{dur_str(cur.position)} / {dur_str(cur.duration)}", cur.fraction, tone="blue"))
    if t["old"]:
        gauges.append(Gauge("Neu / alt", f"{size_str(t['new'])} / {size_str(t['old'])}", t["new"] / t["old"],
                            tone="blue", warn_above=1.0))
    target = c.out_root or c.root
    try:
        usage = shutil.disk_usage(target if target.exists() else c.root)
        gauges.append(Gauge("Ziel-Laufwerk", f"{size_str(usage.free)} frei", usage.used / usage.total, warn_above=0.9))
    except OSError:
        pass
    room = max(12, w - max(24, w * 2 // 5) - 3 - 24)
    return Dashboard(**common, tiles=tiles, gauges=gauges,
                     table=TableSection("Dateien", cols, [row(j, False, room) for j in shown],
                                        empty="Noch keine Dateien gefunden", drop=(7, 2, 6, 3)))


def _tempo(common: dict, c: Converter, jobs: list, fps: list, speeds: list, cpu: list, t: dict, w: int) -> Dashboard:
    """Verlaufsdiagramme: Bilder pro Sekunde, Echtzeit-Faktor und CPU-Last."""
    charts = [[Chart("Bilder pro Sekunde", [Series("aktuell", fps)], unit="fps", lo=0, step_s=STEP_S, height=8, weight=1),
               Chart("Tempo", [Series("Echtzeit-Faktor", speeds)], unit="×", lo=0, step_s=STEP_S, height=8, digits=1, weight=1)]]
    if any(v is not None for v in cpu):
        charts.append([Chart("CPU-Last", [Series("alle Kerne", cpu, tone="amber")], unit="%", lo=0, hi=100, step_s=STEP_S,
                             height=6)])
    rows = []
    for j in jobs:
        if j.took and j.duration and j.status in (DONE, BIGGER):
            rows.append([short(j.rel, max(20, w - 40)), dur_str(j.duration), dur_str(j.took), f"{j.duration / j.took:.2f}×",
                         delta(j.size, j.new_size)])
    rows.reverse()
    rate = t["rate"]
    note = f"Schnitt {rate:.2f}× Echtzeit" if rate else ""
    return Dashboard(**common, charts=charts,
                     table=TableSection(f"Fertige Dateien   {note}".rstrip(),
                                        ["DATEI", ("LÄNGE", "right"), ("ZEIT", "right"), ("TEMPO", "right"), ("Δ", "right")],
                                        rows, empty="Noch keine Datei fertig", drop=(1,)))
