"""Suchen, Prüfen und Umwandeln. Nur Standardbibliothek: läuft auch ohne die Anzeige (rich/textual)."""

from __future__ import annotations

import fnmatch
import functools
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import __version__
from .formats import EVEN, TAG, Settings, plan

SUBDIR = "komprimiert"          # Ordnername bei --ablage unterordner
TEMP = ".unfertig"              # halbfertige Dateien heißen <name>.unfertig.<format>
SAME = ".komprimiert"           # Name, wenn das Ergebnis sonst die Quelle überschreiben würde

WAIT, RUN, CHECK, DONE, BIGGER = "wartet", "läuft", "prüft", "fertig", "größer"
EXISTS, OWN, NOVIDEO, FAIL, STOP = "vorhanden", "eigene", "kein Video", "Fehler", "abgebrochen"
TONES = {WAIT: "plain", RUN: "blue", CHECK: "blue", DONE: "accent", BIGGER: "amber", EXISTS: "plain", OWN: "plain",
         NOVIDEO: "plain", FAIL: "red", STOP: "amber"}
SKIPPED = (EXISTS, OWN, NOVIDEO)


# ----------------------------------------------------------------------------------------------- Formatierung

def size_str(b: Optional[float]) -> str:
    if b is None:
        return "–"
    for unit, div in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if b >= div:
            v = b / div
            return f"{v:.1f} {unit}" if v < 100 else f"{v:.0f} {unit}"
    return f"{int(b)} B"


def dur_str(s: Optional[float]) -> str:
    if s is None:
        return "–"
    s = int(round(s))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def eta_str(s: Optional[float]) -> str:
    if s is None:
        return "–"
    if s < 60:
        return "< 1 min"
    if s < 3600:
        return f"{round(s / 60)} min"
    h, m = divmod(round(s / 60), 60)
    return f"{h} h {m:02} min"


def delta(old: int, new: Optional[int]) -> tuple[str, str]:
    """("−38 %", Ton) für die Größenänderung."""
    if new is None or not old:
        return ("–", "plain")
    pct = (new - old) * 100 / old
    return (f"{pct:+.0f} %".replace("-", "−"), "accent" if new < old else "amber")


def short(text: str, n: int) -> str:
    """In der Mitte kürzen, damit Anfang und Dateiname sichtbar bleiben."""
    return text if len(text) <= n else text[: max(1, n // 2 - 1)] + "…" + text[-(n - n // 2):]


def num(value) -> Optional[float]:
    try:
        return float(str(value).rstrip("x"))
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------------------------------- Dateien finden

@dataclass
class Job:
    src: Path
    rel: str                         # Pfad relativ zum Quellordner, für die Anzeige
    out: Path
    size: int
    status: str = WAIT
    duration: Optional[float] = None  # Sekunden
    streams: list = field(default_factory=list)
    position: float = 0.0             # Sekunden schon kodiert
    fraction: Optional[float] = None
    new_size: Optional[int] = None
    ssim: Optional[float] = None
    took: Optional[float] = None
    message: str = ""


def find_videos(root: Path, exts: set, skip: Optional[Path], hidden: bool, mode: str) -> list:
    """Alle Dateien mit passender Endung unter `root`, sortiert; folgt keinen Ordner-Symlinks."""
    found = []
    skip_real = skip.resolve() if skip else None
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        dirnames[:] = [d for d in sorted(dirnames, key=str.casefold)
                       if (hidden or not d.startswith("."))
                       and not (mode == "unterordner" and d == SUBDIR)
                       and (skip_real is None or (here / d).resolve() != skip_real)]
        for f in sorted(filenames, key=str.casefold):
            p = here / f
            if (p.suffix.lower().lstrip(".") in exts and TEMP not in p.name and not p.stem.endswith(SAME)
                    and (hidden or not f.startswith(".")) and p.is_file()):
                found.append(p)
    return found


def matches(rel: str, patterns) -> bool:
    """Passt der relative Pfad (mit /) zu einem der Muster? Ein Ordnername oder "Ordner/*" wählt alles darunter."""
    for pat in patterns:
        pat = pat.strip("/")
        if fnmatch.fnmatchcase(rel, pat) or rel == pat or rel.startswith(pat + "/") \
                or (pat.endswith("/*") and rel.startswith(pat[:-1])):
            return True
    return False


def select(files: list, root: Path, patterns) -> list:
    """Nur die Dateien, die zu `patterns` passen (leer: alle)."""
    if not patterns:
        return files
    return [f for f in files if matches(f.relative_to(root).as_posix(), patterns)]


def target_for(src: Path, root: Path, mode: str, out_root: Path, ext: str, taken: set, sources: frozenset = frozenset(),
               ours: Callable[[Path], bool] = lambda p: False) -> Path:
    """Wohin die umgewandelte Datei kommt. Überschreibt nie eine Quelle und vergibt keinen Namen doppelt.
    `ours(pfad)` sagt, ob eine Datei eine frühere Ausgabe dieses Programms ist: die darf als Ziel wiedererkannt werden."""
    if mode == "spiegel":
        folder = out_root / src.relative_to(root).parent
    elif mode == "unterordner":
        folder = src.parent / SUBDIR
    else:
        folder = src.parent
    out = folder / (src.stem + ext)
    if out == src or (out in sources and not ours(out)):
        out = folder / (src.stem + SAME + ext)
    if out in taken:                                    # clip.webm und clip.mkv im selben Ordner
        out = folder / (src.name + ext)
    taken.add(out)
    return out


@functools.lru_cache(maxsize=None)
def is_ours(path: Path) -> bool:
    """Trägt die Datei das Kennzeichen, das Nice Media Converter in jede Ausgabe schreibt?"""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=60)
        tags = (json.loads(r.stdout or "{}").get("format") or {}).get("tags") or {}
    except (subprocess.SubprocessError, OSError, ValueError):
        return False
    return any(k.upper() == TAG for k in tags)


def plan_targets(files: list, root: Path, mode: str, out_root: Path, ext: str) -> list:
    """(Quelle, Ziel oder None) je Datei; None heißt: die Datei ist selbst eine frühere Ausgabe (nur bei --ablage daneben
    möglich, sonst liegen die Ausgaben außerhalb der Suche)."""
    check = mode == "daneben"
    sources = frozenset(files)
    taken: set = set()
    result = []
    for f in files:
        if check and f.suffix.lower() == ext and is_ours(f):
            result.append((f, None))
        else:
            result.append((f, target_for(f, root, mode, out_root, ext, taken, sources, is_ours if check else lambda p: False)))
    return result


def temp_for(out: Path) -> Path:
    return out.with_name(out.stem + TEMP + out.suffix)


# ----------------------------------------------------------------------------------------------- ffmpeg

class Runner:
    """Startet ffmpeg mit -progress, meldet den Fortschritt und lässt sich aus einem anderen Thread anhalten."""

    def __init__(self) -> None:
        self.proc: Optional[subprocess.Popen] = None
        self.lock = threading.Lock()
        self.stopped = False
        self.env = dict(os.environ)
        self.env.setdefault("SVT_LOG", "1")              # SVT-AV1: nur Fehler

    def run(self, args: list, on_progress: Callable[[dict], None] = lambda info: None) -> tuple:
        with tempfile.TemporaryFile() as err:
            with self.lock:
                if self.stopped:
                    return -1, "abgebrochen"
                # eigene Sitzung: Strg+C im Terminal trifft nur dieses Programm, ffmpeg wird gezielt beendet
                self.proc = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-progress", "pipe:1", *args],
                                             stdout=subprocess.PIPE, stderr=err, text=True, env=self.env,
                                             start_new_session=True)
            proc = self.proc
            info: dict = {}
            assert proc.stdout is not None
            for line in proc.stdout:
                key, _, value = line.strip().partition("=")
                info[key] = value
                if key == "progress":
                    on_progress(info)
                    info = {}
            code = proc.wait()
            with self.lock:
                self.proc = None
            err.seek(0)
            return code, err.read().decode(errors="replace")

    def stop(self) -> None:
        with self.lock:
            self.stopped = True
            proc = self.proc
        if proc and proc.poll() is None:
            proc.terminate()
            threading.Timer(3.0, lambda: proc.poll() is None and proc.kill()).start()


@dataclass
class Probe:
    streams: list
    duration: Optional[float]
    has_video: bool
    ours: bool = False               # von Nice Media Converter selbst geschrieben
    error: str = ""


def probe(path: Path, runner: Runner) -> Probe:
    """Streams und Länge. Browser-Aufnahmen haben oft keine Länge im Kopf: dann einmal ohne Dekodieren durchlesen."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=120)
        data = json.loads(r.stdout or "{}")
    except (subprocess.SubprocessError, OSError, ValueError) as e:
        return Probe([], None, False, error=f"nicht lesbar ({e})")
    streams = data.get("streams") or []
    if r.returncode != 0 or not streams:
        lines = r.stderr.strip().splitlines()
        return Probe([], None, False, error="kein lesbares Video" + (f": {lines[-1].split(': ', 1)[-1]}" if lines else ""))
    fmt = data.get("format") or {}
    ours = any(k.upper() == TAG for k in (fmt.get("tags") or {}))
    has_video = any(s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic") for s in streams)
    duration = num(fmt.get("duration"))
    if has_video and not duration and not ours:
        last: list = []
        runner.run(["-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "null", "-"],
                   lambda info: last.append(num(info.get("out_time_us")) or 0))
        duration = (max(last) / 1e6) if last and max(last) > 0 else None
    return Probe(streams, duration, has_video, ours)


def ffmpeg_encoders() -> str:
    try:
        return subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def ffmpeg_version() -> str:
    try:
        first = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, timeout=30).stdout.splitlines()
        return first[0] if first else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ----------------------------------------------------------------------------------------------- der Ablauf

class Converter:
    """Sucht, prüft und wandelt in einem eigenen Thread um. Die Anzeige liest den Stand unter `lock`."""

    def __init__(self, root: Path, out_root: Optional[Path], mode: str, exts: set, hidden: bool, settings: Settings,
                 only: tuple = ()):
        self.root, self.out_root, self.mode, self.exts, self.hidden, self.settings = root, out_root, mode, exts, hidden, settings
        self.only = tuple(only)
        self.lock = threading.Lock()
        self.runner = Runner()
        self.phase = "Suchen"
        self.jobs: list = []
        self.probed = 0
        self.current: Optional[Job] = None
        self.events: list = []                            # (Uhrzeit, Ton, Text)
        self.fps: deque = deque(maxlen=1200)              # ein Wert je ffmpeg-Meldung (alle 0,5 s)
        self.speed_hist: deque = deque(maxlen=1200)
        self.cpu: deque = deque(maxlen=1200)
        self.speed: Optional[float] = None
        self.enc_wall = 0.0                               # Sekunden reine Kodierzeit
        self.enc_started: Optional[float] = None
        self.started = time.monotonic()
        self.finished_at: Optional[float] = None
        self.aborted = False
        self.width = 110                                  # Terminalbreite; die Anzeige meldet sie beim Zeichnen
        self._cpu_last: Optional[tuple] = None
        self._cpu_smooth: Optional[float] = None
        self._samples = 0                                 # Fortschrittsmeldungen der aktuellen Datei
        self.thread = threading.Thread(target=self._work, daemon=True)

    # -- Steuerung
    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        with self.lock:
            self.aborted = self.phase != "Fertig"
        self.runner.stop()

    def busy(self) -> bool:
        return self.thread.is_alive()

    def wait(self, timeout: Optional[float] = None) -> None:
        self.thread.join(timeout)

    def log(self, tone: str, text: str) -> None:
        with self.lock:
            self.events.append((time.strftime("%H:%M:%S"), tone, text))

    # -- Arbeit
    def _work(self) -> None:
        try:
            self._scan()
            with self.lock:
                self.phase = "Umwandeln"
            for job in self.jobs:
                if self.runner.stopped:
                    break
                if job.status == WAIT:
                    self._convert(job)
        except Exception as e:                            # noqa: BLE001 - sichtbar machen statt still zu sterben
            self.log("red", f"Unerwarteter Fehler: {e}")
        finally:
            with self.lock:
                self.current = None
                self.phase = "Fertig"
                self.finished_at = time.monotonic()
            if not self.runner.stopped:
                self.log("accent", "Fertig")

    def _scan(self) -> None:
        self.log("blue", f"Suche in {self.root}")
        files = select(find_videos(self.root, self.exts, self.out_root if self.mode == "spiegel" else None, self.hidden,
                                   self.mode), self.root, self.only)
        targets = plan_targets(files, self.root, self.mode, self.out_root or self.root, self.settings.ext)
        with self.lock:
            for f, out in targets:
                try:
                    job = Job(f, str(f.relative_to(self.root)), out or f, f.stat().st_size)
                    if out is None:
                        job.status = OWN
                    elif out.exists():
                        job.status, job.new_size = EXISTS, out.stat().st_size
                except OSError as e:
                    self.events.append((time.strftime("%H:%M:%S"), "red", f"nicht lesbar: {f} ({e.strerror or e})"))
                    continue
                self.jobs.append(job)
        self.log("blue", f"{len(self.jobs)} Datei(en) gefunden")
        for job in self.jobs:
            if self.runner.stopped:
                return
            if job.status == WAIT:
                self._check(job)
            with self.lock:
                self.probed += 1

    def _check(self, job: Job) -> None:
        info = probe(job.src, self.runner)
        if info.error:
            self._fail(job, info.error)
            return
        if info.ours:
            with self.lock:
                job.status = OWN
            return
        if not info.has_video:
            with self.lock:
                job.status = NOVIDEO
            self.log("plain", f"übersprungen, keine Videospur: {job.rel}")
            return
        p = plan(info.streams, self.settings, __version__)
        if p.error:
            self._fail(job, p.error)
            return
        with self.lock:
            job.duration, job.streams = info.duration, info.streams

    def _convert(self, job: Job) -> None:
        p = plan(job.streams, self.settings, __version__)
        tmp = temp_for(job.out)
        try:
            job.out.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self._fail(job, f"Zielordner: {e.strerror or e}")
            return
        with self.lock:
            self.current, job.status, job.fraction, job.position = job, RUN, 0.0 if job.duration else None, 0.0
            self.enc_started = time.monotonic()
            self._samples = 0
        code, err = self.runner.run(["-loglevel", "error", "-y", *p.pre, "-i", str(job.src), *p.args, str(tmp)],
                                    lambda info: self._progress(job, info))
        took = time.monotonic() - (self.enc_started or time.monotonic())
        with self.lock:
            self.enc_started = None
            self.enc_wall += took
            job.took = took
        if self.runner.stopped or code != 0:
            tmp.unlink(missing_ok=True)
            if self.runner.stopped:
                with self.lock:
                    job.status, job.fraction = STOP, None
                self.log("amber", f"abgebrochen, halbfertige Datei gelöscht: {job.rel}")
            else:
                self._fail(job, err.strip().splitlines()[-1] if err.strip() else f"ffmpeg Exit-Code {code}")
            return
        try:
            os.replace(tmp, job.out)
            st = job.src.stat()
            os.utime(job.out, (st.st_atime, st.st_mtime))   # Änderungsdatum des Originals übernehmen
            new = job.out.stat().st_size
        except OSError as e:
            tmp.unlink(missing_ok=True)
            self._fail(job, f"Ablegen fehlgeschlagen: {e.strerror or e}")
            return
        bigger = p.reencode and new >= job.size           # beim reinen Umpacken bleibt die Größe ohnehin gleich
        with self.lock:
            job.new_size, job.fraction, job.position = new, 1.0, job.duration or job.position
            job.status = BIGGER if bigger else DONE
        if self.settings.compare and p.reencode and not self.runner.stopped:
            self._compare(job)
            with self.lock:
                job.status = BIGGER if bigger else DONE
        text, _ = delta(job.size, new)
        self.log("amber" if bigger else "accent",
                 f"{job.rel}: {size_str(job.size)} → {size_str(new)} ({text})"
                 + (f", SSIM {job.ssim:.4f}" if job.ssim is not None else "")
                 + (f"; {', '.join(p.notes)}" if p.notes else "")
                 + ("  – größer als das Original, das Original ist hier die bessere Wahl" if bigger else ""))

    def _compare(self, job: Job) -> None:
        with self.lock:
            job.status, job.fraction, job.position = CHECK, 0.0 if job.duration else None, 0.0
        graph = (f"[0:v:0]setpts=PTS-STARTPTS,format=yuv420p10le[a];"
                 f"[1:v:0]setpts=PTS-STARTPTS,{EVEN},format=yuv420p10le[b];[a][b]ssim")
        code, err = self.runner.run(["-loglevel", "info", "-i", str(job.out), "-i", str(job.src), "-lavfi", graph,
                                     "-f", "null", "-"], lambda info: self._progress(job, info, count=False))
        found = re.findall(r"All:([0-9.]+)", err)
        with self.lock:
            job.ssim = float(found[-1]) if code == 0 and found else None
            job.fraction = 1.0

    def _progress(self, job: Job, info: dict, count: bool = True) -> None:
        us = num(info.get("out_time_us"))
        fps, speed = num(info.get("fps")), num(info.get("speed"))
        with self.lock:
            if us is not None and us >= 0:
                job.position = us / 1e6
                if job.duration:
                    job.fraction = min(1.0, job.position / job.duration)
            if count:
                # die ersten Sekunden einer Datei sind verzerrt (der Encoder füllt erst seinen Vorlauf): nicht zeichnen
                self._samples += 1
                warm = self._samples > 4
                self.fps.append(fps if warm else None)
                self.speed_hist.append(speed if warm else None)
                self.cpu.append(self._cpu_percent())
                if speed is not None and warm:
                    self.speed = speed

    def _cpu_percent(self) -> Optional[float]:
        """CPU-Last des ganzen Rechners seit dem letzten Aufruf, aus /proc/stat (nur Linux)."""
        try:
            with open("/proc/stat") as f:
                parts = [float(x) for x in f.readline().split()[1:]]
        except (OSError, ValueError):
            return None
        idle, total = parts[3] + (parts[4] if len(parts) > 4 else 0), sum(parts)
        last, self._cpu_last = self._cpu_last, (idle, total)
        if not last or total <= last[1]:
            return None
        now = max(0.0, min(100.0, 100 * (1 - (idle - last[0]) / (total - last[1]))))
        self._cpu_smooth = now if self._cpu_smooth is None else 0.7 * self._cpu_smooth + 0.3 * now   # ruhigere Kurve
        return self._cpu_smooth

    def _fail(self, job: Job, message: str) -> None:
        with self.lock:
            job.status, job.message, job.fraction = FAIL, message, None
        self.log("red", f"{job.rel}: {message}")

    # -- Zahlen für Anzeige und Zusammenfassung (unter self.lock aufrufen)
    def totals(self) -> dict:
        todo = [j for j in self.jobs if j.status not in SKIPPED]
        done = [j for j in self.jobs if j.status in (DONE, BIGGER)]
        media_total = sum(j.duration or 0 for j in todo)
        media_done = sum(j.duration or j.position for j in todo if j.status in (DONE, BIGGER, FAIL, STOP))
        if self.current is not None and self.current.status == RUN:
            media_done += self.current.position
        wall = self.enc_wall + (time.monotonic() - self.enc_started if self.enc_started else 0)
        rate = media_done / wall if wall > 5 and media_done > 0 else None
        eta = (media_total - media_done) / rate if rate and self.phase == "Umwandeln" else None
        return dict(todo=todo, done=done, media_total=media_total, media_done=media_done, eta=eta, rate=rate,
                    old=sum(j.size for j in done), new=sum(j.new_size or 0 for j in done),
                    fails=sum(j.status == FAIL for j in self.jobs),
                    skipped=sum(j.status in SKIPPED for j in self.jobs),
                    finished=sum(j.status in (DONE, BIGGER, FAIL) for j in self.jobs))

    def target_text(self) -> str:
        if self.mode == "spiegel":
            return str(self.out_root)
        return "neben den Originalen" if self.mode == "daneben" else f"Unterordner {SUBDIR}/"

    def summary(self) -> str:
        with self.lock:
            t = self.totals()
            fails = [j for j in self.jobs if j.status == FAIL]
            bigger = [j for j in self.jobs if j.status == BIGGER]
            elapsed = (self.finished_at or time.monotonic()) - self.started
        lines = [("Abgebrochen. " if self.aborted else "Fertig. ")
                 + f"{len(t['done'])} umgewandelt, {t['skipped']} übersprungen, {len(fails)} Fehler, Dauer {dur_str(elapsed)}."]
        if t["old"]:
            lines.append(f"Größe: {size_str(t['old'])} → {size_str(t['new'])} ({delta(t['old'], t['new'])[0]})")
        lines.append(f"Ablage: {self.target_text()}")
        for j in bigger:
            lines.append(f"  größer als das Original (besser das Original behalten): {j.rel}")
        for j in fails:
            lines.append(f"  Fehler: {j.rel}: {j.message}")
        return "\n".join(lines)
