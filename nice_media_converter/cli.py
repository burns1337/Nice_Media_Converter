"""Die Kommandozeile `nmc` (auch `nice-media-converter`)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from . import CREDITS, __version__
from .core import (FAIL, SUBDIR, Converter, ffmpeg_encoders, ffmpeg_version, find_videos, plan_targets, select, short,
                   size_str)
from .formats import AUDIO_MODES, CONTAINERS, ENCODERS, LABELS, VIDEO_CODECS, settings_for

FOOTER = "Design: Strata · Kodierung: FFmpeg"

# Profile setzen Format, Codec und Qualität auf einmal; einzelne Optionen gehen trotzdem vor.
PROFILES = {
    "klein":      dict(format="mkv", codec="av1", help="kleinste Dateien, kaum sichtbarer Verlust (Standard)"),
    "beste":      dict(format="mkv", codec="av1", crf=22, preset="4", help="noch weniger Verlust, größer und langsamer"),
    "schnell":    dict(format="mkv", codec="av1", crf=30, preset="8", help="deutlich schneller, etwas größer"),
    "kompatibel": dict(format="mp4", codec="h264", help="MP4 mit H.264 und AAC: läuft auf praktisch jedem Gerät"),
    "apple":      dict(format="mp4", codec="hevc", help="MP4 mit HEVC und AAC: iPhone, Mac, Apple TV, viele Fernseher"),
    "web":        dict(format="webm", codec="av1", help="WebM mit AV1 und Opus: für Browser und Webseiten"),
    "turbo":      dict(format="mkv", codec="av1", gpu=True, help="AV1 auf der Grafikkarte (VAAPI): viel schneller, Dateien größer"),
    "umpacken":   dict(format="mp4", codec="copy", ton="kopieren",
                       help="nur in MP4 umpacken, ohne neu zu kodieren: verlustfrei, aber nicht kleiner"),
}

EXAMPLES = """\
Beispiele:
  nmc                                   Assistent: führt Schritt für Schritt durch alles
  nmc ~/Videos                          alle WebM/MKV darunter → ~/Videos_komprimiert/ (gleiche Ordner)
  nmc ~/Videos -l                       nur zeigen, welche Datei wohin käme
  nmc ~/Videos -p kompatibel            MP4 mit H.264, läuft überall
  nmc ~/Videos -f mp4 -c av1            MP4 mit AV1 (klein, für neuere Geräte)
  nmc ~/Videos -z /mnt/platte/Videos    Ergebnis an einen anderen Ort
  nmc ~/Videos --ablage daneben         clip.mkv neben clip.webm
  nmc ~/Videos -e webm,mkv,mp4,mov      auch MP4- und MOV-Dateien umwandeln
  nmc ~/Videos --nur "Woche 1/*"        nur einen Unterordner
  nmc ~/Videos --gpu                    auf der Grafikkarte (AMD/Intel, VAAPI): schneller, Dateien größer
  nmc --pruefen                         ffmpeg, Encoder und Grafikkarte prüfen

Profile (-p):
""" + "\n".join(f"  {name:<11} {p['help']}" for name, p in PROFILES.items()) + """

Die Originale werden nie verändert. Fertige Dateien werden beim nächsten Lauf übersprungen,
ein Abbruch löscht nur die halbfertige Datei. Exit-Code: 0 alles gut, 1 Fehler oder Abbruch, 2 falsche Eingabe.

Credits: Kodierung FFmpeg (ffmpeg.org) · Terminal-Design Strata (github.com/Niko1221/Strata) · Menü-Stil OpenClaw.
Mehr: nmc --credits
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="nmc", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=EXAMPLES,
        description="Nice Media Converter: Videos samt Unterordnern verlustarm komprimieren und umwandeln, "
                    "mit Live-Anzeige im Strata-Design.")
    ap.add_argument("quelle", nargs="?", help="Ordner, der samt Unterordnern durchsucht wird")
    g = ap.add_argument_group("Format")
    g.add_argument("-p", "--profil", choices=PROFILES, help="Voreinstellung für Format, Codec und Qualität (siehe unten)")
    g.add_argument("-f", "--format", choices=CONTAINERS, help="Container der Ergebnisse (Standard: mkv)")
    g.add_argument("-c", "--codec", choices=VIDEO_CODECS,
                   help="Videocodec: av1 (Standard, kleinste Dateien), hevc, vp9, h264 (überall abspielbar), "
                        "copy (nicht neu kodieren)")
    g.add_argument("--crf", type=int, metavar="ZAHL",
                   help="Qualität: kleiner = besser und größer (Standard: AV1 28, HEVC 22, VP9 31, H.264 18)")
    g.add_argument("--preset", metavar="WERT", help="Tempo des Encoders: AV1 0-13 (Standard 5), HEVC/H.264 slow/medium/fast")
    g.add_argument("--ton", choices=AUDIO_MODES,
                   help="auto (Standard): übernehmen, was passt; kopieren: möglichst unverändert; opus / aac: umwandeln")
    g = ap.add_argument_group("Ablage und Auswahl")
    g.add_argument("--ablage", choices=("spiegel", "daneben", "unterordner"), default="spiegel",
                   help="spiegel: eigener Ordner mit gleicher Struktur (Standard); daneben: neben dem Original; "
                        f"unterordner: <ordner>/{SUBDIR}/")
    g.add_argument("-z", "--ziel", type=Path, metavar="ORDNER", help="Spiegel-Ordner (Standard: <quelle>_komprimiert)")
    g.add_argument("-e", "--endungen", default="webm,mkv", metavar="LISTE", help="Dateiendungen, mit Komma (Standard: webm,mkv)")
    g.add_argument("--versteckte", action="store_true", help="auch versteckte Ordner und Dateien (.name) durchsuchen")
    g.add_argument("--nur", action="append", default=[], metavar="MUSTER",
                   help='nur passende Dateien/Ordner, relativ zur Quelle, mehrfach möglich: --nur "Woche 1/*"')
    g = ap.add_argument_group("Grafikkarte")
    g.add_argument("--gpu", action="store_true",
                   help="auf der Grafikkarte kodieren (VAAPI: AMD z. B. RX 7900 XTX, Intel): viel schneller, Dateien größer")
    g.add_argument("--gpu-geraet", metavar="PFAD", help="Render-Knoten, z. B. /dev/dri/renderD129 (Standard: der erste, der geht)")
    g = ap.add_argument_group("Ablauf")
    g.add_argument("-l", "--liste", action="store_true", help="nur anzeigen, welche Datei wohin käme; nichts umwandeln")
    g.add_argument("-y", "--ja", action="store_true", help="ohne Rückfrage starten")
    g.add_argument("--vergleich", action="store_true", help="nach jeder Datei die Bildqualität messen (SSIM, 1.0 = identisch)")
    g.add_argument("--anzeige", choices=("auto", "interaktiv", "live", "text"), default="auto",
                   help="interaktiv: mit Tasten und Ansichten; live: nur Anzeige; text: Zeilen, z. B. für Logs")
    g.add_argument("--keine-meldung", action="store_true", help="am Ende keine Desktop-Benachrichtigung")
    g = ap.add_argument_group("Darstellung")
    g.add_argument("--theme", choices=("terminal", "dark", "light"), default="terminal")
    g.add_argument("--glyphs", choices=("auto", "unicode", "solid", "ascii"), default="auto")
    g.add_argument("--color", choices=("auto", "never"), default="auto")
    g = ap.add_argument_group("Info")
    g.add_argument("-a", "--assistent", action="store_true", help="geführter Einstieg (startet auch, wenn nmc ohne Ordner läuft)")
    g.add_argument("--pruefen", action="store_true", help="ffmpeg, Encoder, Grafikkarte und Anzeige prüfen")
    g.add_argument("--credits", action="store_true", help="Credits und Lizenzen")
    g.add_argument("-V", "--version", action="version", version=f"Nice Media Converter {__version__}")
    return ap


# ----------------------------------------------------------------------------------------------- Ausgabe

class Out:
    """Farbige Zeilen im Strata-Stil, wenn rich da ist; sonst schlichter Text."""

    def __init__(self, color: str = "auto"):
        self.console = None
        try:
            from rich.console import Console
            self.console = Console(no_color=color == "never" or bool(os.environ.get("NO_COLOR")), highlight=False)
        except ImportError:
            pass

    def line(self, text: str = "", style: str = "") -> None:
        if self.console is not None:
            self.console.print(text, style=style or None, markup=False, soft_wrap=True)
        else:
            print(text)

    def field(self, label: str, value: str, note: str = "") -> None:
        if self.console is not None:
            from rich.text import Text
            t = Text(f"{label:<9}", style="bold #34d399")
            t.append(value)
            if note:
                t.append(f"   {note}", style="dim")
            self.console.print(t, soft_wrap=True)
        else:
            print(f"{label:<9}{value}" + (f"   {note}" if note else ""))

    def check(self, ok: bool, label: str, text: str) -> None:
        mark = "✓" if ok else "✗"
        if self.console is not None:
            from rich.text import Text
            t = Text(f"{mark} ", style="bold #34d399" if ok else "bold red")
            t.append(f"{label:<17}", style="bold")
            t.append(text, style="" if ok else "dim")
            self.console.print(t, soft_wrap=True)
        else:
            print(f"{mark} {label:<17}{text}")


# ----------------------------------------------------------------------------------------------- Selbsttest

def doctor(out: Out) -> int:
    out.line(f"Nice Media Converter {__version__}", "bold #34d399")
    ok_all = True
    version = ffmpeg_version() if shutil.which("ffmpeg") else ""
    out.check(bool(version), "ffmpeg", version or "fehlt: sudo apt install ffmpeg  /  sudo dnf install ffmpeg-free")
    out.check(bool(shutil.which("ffprobe")), "ffprobe", "vorhanden" if shutil.which("ffprobe") else "fehlt (kommt mit ffmpeg)")
    ok_all &= bool(version) and bool(shutil.which("ffprobe"))
    enc = ffmpeg_encoders() if version else ""
    for codec, names in ENCODERS.items():
        have = [n for n in names if f" {n} " in enc]
        out.check(bool(have), LABELS[codec], ", ".join(have) if have else f"fehlt ({', '.join(names)})")
        if codec == "av1":
            ok_all &= bool(have)
    for name, label in (("libopus", "Opus-Ton"), ("aac", "AAC-Ton")):
        out.check(f" {name} " in enc, label, name if f" {name} " in enc else "fehlt")
    from importlib.metadata import PackageNotFoundError, version as pv
    try:
        out.check(True, "Anzeige", f"rich {pv('rich')}, textual {pv('textual')}")
    except PackageNotFoundError as e:
        out.check(False, "Anzeige", f"{e.name} fehlt: nur Textmodus (pip install rich textual)")
    from . import gpu
    devs = gpu.devices()
    if not devs:
        out.check(False, "Grafikkarte", "keine unter /dev/dri gefunden (für --gpu: AMD oder Intel mit VAAPI)")
    for dev in devs:
        for codec in ("av1", "hevc", "h264"):
            ok, why = gpu.works(dev.path, codec) if version else (False, "ffmpeg fehlt")
            out.check(ok, f"GPU {LABELS[codec]}", f"{dev.label} ({dev.path})" if ok else gpu.hint(codec, why)[:160])
    notify = bool(shutil.which("notify-send"))
    out.check(notify, "Desktop-Meldung", "notify-send" if notify else "notify-send fehlt (libnotify), ohne Meldung")
    out.line()
    out.line("Alles bereit." if ok_all else "Es fehlt etwas, siehe oben.", "bold" if ok_all else "bold red")
    return 0 if ok_all else 1


# ----------------------------------------------------------------------------------------------- Vorschau und Rückfrage

def preview(root: Path, out_root: Optional[Path], mode: str, exts: set, hidden: bool, ext: str, only: tuple = ()) -> list:
    """(Quelle, Ziel, Zustand, Größe) je gefundener Datei, ohne sie umzuwandeln. Zustand: neu, vorhanden oder eigene
    (die Datei ist selbst eine frühere Ausgabe)."""
    files = select(find_videos(root, exts, out_root if mode == "spiegel" else None, hidden, mode), root, only)
    rows = []
    for f, target in plan_targets(files, root, mode, out_root or root, ext):
        try:
            size = f.stat().st_size
        except OSError:
            size = 0
        state = "eigene" if target is None else "vorhanden" if target.exists() else "neu"
        rows.append((f, target, state, size))
    return rows


def show_list(out: Out, root: Path, rows: list) -> None:
    for src, target, state, size in rows:
        where = f"→  {target}" if target is not None else "(frühere Ausgabe, wird übersprungen)"
        out.line(f"{state:<10}{size_str(size):>9}   {src.relative_to(root)}  {where}", "" if state == "neu" else "dim")
    out.line()
    todo = [r for r in rows if r[2] == "neu"]
    out.line(f"{len(rows)} Datei(en), davon {len(todo)} neu ({size_str(sum(r[3] for r in todo))})", "bold")


def free_space(path: Path) -> Optional[int]:
    for p in (path, *path.parents):
        if p.exists():
            try:
                return shutil.disk_usage(p).free
            except OSError:
                return None
    return None


def confirm(out: Out, root: Path, target: str, label: str, rows: list, free: Optional[int], ask: bool) -> bool:
    todo = [r for r in rows if r[2] == "neu"]
    size = sum(r[3] for r in todo)
    out.line(f"Nice Media Converter {__version__}", "bold #34d399")
    out.field("Quelle", str(root), f"{len(rows)} Datei(en)")
    out.field("Ziel", target)
    out.field("Format", label)
    out.field("Zu tun", f"{len(todo)} Datei(en), {size_str(size)}",
              f"{len(rows) - len(todo)} schon erledigt, werden übersprungen" if len(rows) > len(todo) else "")
    if free is not None:
        out.field("Frei", f"{size_str(free)} am Ziel",
                  "knapp: die Ergebnisse brauchen meist 30–60 % der Originale" if free < size * 0.6 else "")
    if not todo:
        out.line("Nichts zu tun.")
        return False
    if not ask:
        return True
    try:
        answer = input("Starten? [J/n] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in ("", "j", "ja", "y", "yes")


# ----------------------------------------------------------------------------------------------- Anzeigen

def ui_available(interactive: bool) -> bool:
    from importlib.util import find_spec
    return find_spec("rich") is not None and (not interactive or find_spec("textual") is not None)


def make_app(c: Converter, theme: str = "terminal", color: str = "auto", glyphs: str = "auto"):
    """Die interaktive Shell (ui/app.py) um den Converter; q fragt nach, solange noch gearbeitet wird."""
    from .dashboard import HINTS, VIEWS, frame
    from .ui.app import NiceApp

    class App(NiceApp):
        quit_asked = 0.0

        def _paint(self, size=None) -> None:
            c.width = (self.screen.size if size is None else size).width
            super()._paint(size)

        def action_quit(self) -> None:
            if c.busy() and time.monotonic() - self.quit_asked > 4:
                self.quit_asked = time.monotonic()
                self.message = "Läuft noch: q noch einmal bricht ab (nur die halbfertige Datei wird gelöscht)"
                self._paint()
                self.set_timer(4, self._forget_quit)
                return
            super().action_quit()

        def _forget_quit(self) -> None:
            if self.message and self.message.startswith("Läuft noch"):
                self.message = None
                self._paint()

    return App(lambda view: frame(c, view), VIEWS, title="Nice Media Converter", interval=0.5, theme=theme, color=color,
               glyphs=glyphs, idle_message=f"{FOOTER}  |  q beendet", hints=HINTS)


def _render(c: Converter, args, width: int, height: int, hints: str):
    from .dashboard import VIEWS, frame
    from .ui.render import render
    from .ui.theme import choose_glyphs, color_wanted
    c.width = width
    return render(frame(c, 0), views=VIEWS, view=0, width=width, height=height, theme=args.theme,
                  glyphs=choose_glyphs(args.glyphs, sys.stdout.encoding, os.environ.get("TERM")),
                  color=color_wanted(args.color), hints=hints)


def run_live(c: Converter, args) -> None:
    """Die Strata-Anzeige ohne Tasten (wenn textual fehlt oder --anzeige live)."""
    from rich.console import Console
    from rich.live import Live
    console = Console()

    def draw():
        size = shutil.get_terminal_size((110, 40))
        return _render(c, args, size.columns, size.lines - 1, f"Strg+C bricht ab   ·   {FOOTER}")

    try:
        with Live(draw(), console=console, refresh_per_second=2, transient=False) as live:
            while c.busy():
                time.sleep(0.5)
                live.update(draw())
            live.update(draw())
    except KeyboardInterrupt:
        console.print("Abbruch …")
        c.stop()
        c.wait(15)


def run_text(c: Converter) -> None:
    tty = sys.stdout.isatty()
    seen = 0
    try:
        while True:
            alive = c.busy()
            with c.lock:
                new_events, seen = c.events[seen:], len(c.events)
                cur = c.current
                line = ""
                if cur is not None and tty:
                    pct = f"{round(100 * cur.fraction)} %" if cur.fraction is not None else ""
                    fps = next((v for v in reversed(c.fps) if v is not None), None)
                    line = f"  {cur.status} {short(cur.rel, 50)}  {pct}" + (f"  {fps:.0f} fps" if fps else "")
            if tty:
                print("\r\033[K", end="")
            for when, _, text in new_events:
                print(f"{when}  {text}")
            if line:
                print(line[: shutil.get_terminal_size().columns - 1], end="", flush=True)
            if not alive:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        if tty:
            print("\r\033[K", end="")
        print("Abbruch …")
        c.stop()
        c.wait(15)


def notify(c: Converter) -> None:
    """Desktop-Benachrichtigung am Ende, wenn notify-send und eine grafische Sitzung da sind."""
    if not shutil.which("notify-send") or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return
    with c.lock:
        t = c.totals()
    body = f"{len(t['done'])} umgewandelt, {t['fails']} Fehler"
    if t["old"]:
        body += f", {size_str(t['old'])} → {size_str(t['new'])}"
    try:
        subprocess.run(["notify-send", "-a", "Nice Media Converter", "-i", "video-x-generic",
                        "Abgebrochen" if c.aborted else "Fertig", body], timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


# ----------------------------------------------------------------------------------------------- Start

def _passthrough(args) -> list:
    """Darstellungs-Optionen, die beim Aufruf des Assistenten angegeben waren, an den eigentlichen Lauf weitergeben."""
    extra = []
    for name in ("theme", "glyphs", "color", "anzeige"):
        value = getattr(args, name)
        if value not in ("terminal", "auto"):
            extra += [f"--{name}", value]
    return extra + (["--keine-meldung"] if args.keine_meldung else [])


def main(argv: Optional[list] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    out = Out(args.color)

    if args.credits:
        out.line(CREDITS.format(version=__version__))
        return 0
    if args.pruefen:
        return doctor(out)
    if args.assistent or (not args.quelle and sys.stdin.isatty() and sys.stdout.isatty()):
        from .prompts import Prompter
        from .wizard import run as wizard
        chosen = wizard(Prompter())
        return 0 if chosen is None else main(chosen + ["-y"] + _passthrough(args))
    if not args.quelle:
        out.line(f"Nice Media Converter {__version__}", "bold #34d399")
        out.line("Aufruf: nmc ORDNER [Optionen]      alle Optionen: nmc -h")
        out.line()
        out.line(EXAMPLES)
        return 0

    root = Path(args.quelle).expanduser().resolve()
    if not root.is_dir():
        ap.error(f"Ordner nicht gefunden: {root}")
    profile = PROFILES[args.profil or "klein"]
    container = args.format or profile["format"]
    video = args.codec or profile["codec"]
    audio = args.ton or profile.get("ton", "auto")
    crf = args.crf if args.crf is not None else profile.get("crf")
    preset = args.preset or profile.get("preset")
    exts = {e.strip().lower().lstrip(".") for e in args.endungen.split(",") if e.strip()}
    if not exts:
        ap.error("--endungen ist leer")

    out_root = None
    if args.ablage == "spiegel":
        out_root = args.ziel.expanduser().resolve() if args.ziel else root.parent / f"{root.name or 'root'}_komprimiert"
        if out_root == root:
            ap.error("--ziel darf nicht der Quellordner selbst sein (dafür gibt es --ablage daneben)")
    elif args.ziel:
        ap.error("--ziel gilt nur für --ablage spiegel")

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("ffmpeg fehlt.  Ubuntu/Debian: sudo apt install ffmpeg   Fedora: sudo dnf install ffmpeg-free\n"
                 "Danach prüfen mit: nmc --pruefen")
    hw = ""
    if (args.gpu or args.gpu_geraet or profile.get("gpu")) and video != "copy":
        from . import gpu
        if args.gpu_geraet:
            ok, why = gpu.works(args.gpu_geraet, video)
            if not ok:
                sys.exit(f"Die Grafikkarte {args.gpu_geraet} kodiert kein {LABELS[video]}: {gpu.hint(video, why)}")
            hw = args.gpu_geraet
        else:
            dev = gpu.best(video)
            if dev is None and not gpu.devices():
                sys.exit("Keine Grafikkarte unter /dev/dri gefunden. Ohne --gpu läuft es auf dem Prozessor.")
            if dev is None:
                why = gpu.works(gpu.devices()[0].path, video)[1]
                sys.exit(f"Keine Grafikkarte kodiert {LABELS[video]}: {gpu.hint(video, why)}\nOhne --gpu läuft es auf dem Prozessor.")
            hw = dev.path
    try:
        settings = settings_for(container, video, ffmpeg_encoders(), crf, preset, audio, args.vergleich, hw)
    except ValueError as e:
        ap.error(str(e))

    rows = preview(root, out_root, args.ablage, exts, args.versteckte, settings.ext, tuple(args.nur))
    if args.nur and not rows:
        out.line(f"Keine Datei passt zu --nur {' '.join(args.nur)}")
        return 0
    if args.liste:
        show_list(out, root, rows)
        return 0
    mode = {"spiegel": "Spiegel-Ordner mit gleicher Struktur", "daneben": "neben den Originalen",
            "unterordner": f"je Ordner in {SUBDIR}/"}[args.ablage]
    target = f"{out_root}   ({mode})" if out_root else mode
    ask = not args.ja and sys.stdin.isatty() and sys.stdout.isatty()
    label = f"{settings.label} · Ton {audio}" + (f" · Profil {args.profil}" if args.profil else "")
    if not rows:
        out.line(f"Keine Dateien mit der Endung {', '.join(sorted(exts))} in {root}")
        return 0
    if not confirm(out, root, target, label, rows, free_space(out_root or root), ask):
        return 0
    if out_root is not None:
        try:
            out_root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            sys.exit(f"Kann den Ordner {out_root} nicht anlegen ({e.strerror or e}). Mit -z einen anderen wählen.")

    shown = args.anzeige
    if shown == "auto":
        shown = ("interaktiv" if ui_available(True) else "live" if ui_available(False) else "text") \
            if sys.stdout.isatty() else "text"
    elif shown in ("interaktiv", "live") and not ui_available(shown == "interaktiv"):
        out.line("Die Anzeige braucht rich und textual (pip install rich textual); nutze den Textmodus.", "yellow")
        shown = "text"

    c = Converter(root, out_root, args.ablage, exts, args.versteckte, settings, tuple(args.nur))
    c.start()
    try:
        if shown == "interaktiv":
            make_app(c, args.theme, args.color, args.glyphs).run()
        elif shown == "live":
            run_live(c, args)
        else:
            run_text(c)
    finally:
        if c.busy():
            c.stop()
            c.wait(15)
    if shown == "interaktiv":                       # das letzte Bild bleibt im Terminal stehen
        from rich.console import Console
        size = shutil.get_terminal_size((110, 40))
        Console().print(_render(c, args, size.columns, min(60, 16 + len(c.jobs)), FOOTER))
    out.line()
    out.line(c.summary())
    if not args.keine_meldung:
        notify(c)
    return 1 if c.aborted or any(j.status == FAIL for j in c.jobs) else 0
