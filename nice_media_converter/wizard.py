"""Der Einstieg: ein geführter Assistent wie das Onboarding von OpenClaw (Schnellstart oder eigene Einstellungen).

Er fragt nur, was nötig ist, und ergibt am Ende eine ganz normale Kommandozeile für `nmc`. Die zeigt er an, damit man
denselben Lauf später direkt starten kann, und merkt sie sich für "Wie letztes Mal".
"""

from __future__ import annotations

import getpass
import json
import os
import shlex
import shutil
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

from . import __version__
from .core import SUBDIR, TEMP, size_str
from .prompts import Cancelled, Option, Prompter

VIDEO_EXTS = ("webm", "mkv", "mp4", "mov", "m4v", "avi", "wmv", "flv", "mpg", "mpeg", "ts", "m2ts", "3gp")
DEFAULT_EXTS = ("webm", "mkv")
BANNER = r"""
 _  _ _          __  __        _ _          ___                     _
| \| (_)__ ___  |  \/  |___ __| (_)__ _    / __|___ _ ___ _____ _ _| |_ ___ _ _
| .` | / _/ -_) | |\/| / -_) _` | / _` |  | (__/ _ \ ' \ V / -_) '_|  _/ -_) '_|
|_|\_|_\__\___| |_|  |_\___\__,_|_\__,_|   \___\___/_||_\_/\___|_|  \__\___|_|
"""

PURPOSES = [
    ("klein", "Kleinste Dateien (empfohlen)", "AV1 in MKV, kaum sichtbarer Verlust"),
    ("kompatibel", "Läuft überall", "MP4 mit H.264: Fernseher, alte Handys, Windows"),
    ("apple", "Für Apple-Geräte", "MP4 mit HEVC: iPhone, Mac, Apple TV"),
    ("web", "Für Browser und Webseiten", "WebM mit AV1 und Opus"),
    ("beste", "Beste Qualität", "AV1 mit mehr Bits, langsamer"),
    ("schnell", "Schneller fertig", "AV1, etwas größere Dateien"),
    ("umpacken", "Nur in MP4 umpacken", "ohne neu zu kodieren: verlustfrei, nicht kleiner"),
]
CODEC_OF = {"klein": "av1", "beste": "av1", "schnell": "av1", "kompatibel": "h264", "apple": "hevc", "web": "av1",
            "umpacken": "copy"}


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / "nice-media-converter"


def load_last() -> Optional[list]:
    try:
        data = json.loads((config_dir() / "letzter-lauf.json").read_text())
        return data["argv"] if isinstance(data.get("argv"), list) else None
    except (OSError, ValueError, KeyError):
        return None


def save_last(argv: list) -> None:
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        (config_dir() / "letzter-lauf.json").write_text(json.dumps(
            {"argv": argv, "zeit": time.strftime("%Y-%m-%d %H:%M"), "version": __version__}, ensure_ascii=False, indent=2))
    except OSError:
        pass


def command(argv: list) -> str:
    return "nmc " + " ".join(shlex.quote(a) for a in argv)


def pretty(path: Path) -> str:
    text, home = str(path), os.path.expanduser("~")
    return "~" + text[len(home):] if text == home or text.startswith(home + "/") else text


# ----------------------------------------------------------------------------------------------- Orte und Suche

def _xdg_dir(name: str, fallback: str) -> Path:
    home = Path.home()
    try:
        for line in (home / ".config/user-dirs.dirs").read_text().splitlines():
            if line.startswith(f"XDG_{name}_DIR="):
                return Path(line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home)))
    except OSError:
        pass
    return home / fallback


def locations(cwd: Optional[Path] = None) -> list:
    """(Bezeichnung, Pfad, Hinweis) für die Ordnerwahl: eingesteckte Laufwerke zuerst, dann Videos, Downloads, hier."""
    found, seen = [], set()
    user = getpass.getuser()

    def add(label: str, path: Path, hint: str = "") -> None:
        try:
            real = path.resolve()
        except OSError:
            return
        if real.is_dir() and real not in seen:
            seen.add(real)
            found.append((label, real, hint or pretty(real)))

    for base in (Path("/run/media") / user, Path("/media") / user, Path("/media"), Path("/mnt")):
        try:
            drives = sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            continue
        for drive in drives:
            try:
                free = shutil.disk_usage(drive).free
                hint = f"{pretty(drive)} · {size_str(free)} frei"
            except OSError:
                hint = pretty(drive)
            add(f"Laufwerk {drive.name}", drive, hint)
    add("Videos", _xdg_dir("VIDEOS", "Videos"))
    add("Downloads", _xdg_dir("DOWNLOAD", "Downloads"))
    here = (cwd or Path.cwd())
    if here != Path.home():
        add("Aktueller Ordner", here)
    return found


def scan(root: Path, on_progress: Callable[[int], None] = lambda n: None) -> list:
    """(relativer Pfad, Endung, Größe) aller Videos darunter; versteckte, Spiegel- und komprimiert-Ordner bleiben außen vor."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted((d for d in dirnames if not d.startswith(".") and d != SUBDIR and not d.endswith("_komprimiert")),
                             key=str.casefold)
        for f in sorted(filenames, key=str.casefold):
            ext = f.rsplit(".", 1)[-1].lower() if "." in f else ""
            if ext in VIDEO_EXTS and TEMP not in f and not f.startswith("."):
                p = Path(dirpath) / f
                try:
                    found.append((p.relative_to(root).as_posix(), ext, p.stat().st_size))
                except OSError:
                    continue
                if len(found) % 50 == 0:
                    on_progress(len(found))
    return found


def overview(files: list) -> str:
    by_ext = Counter(e for _, e, _ in files)
    size = sum(s for _, _, s in files)
    folders = Counter(r.split("/", 1)[0] if "/" in r else "" for r, _, _ in files)
    lines = [f"{len(files)} Videos, zusammen {size_str(size)}",
             "Typen:  " + ", ".join(f"{e.upper()} {n}" for e, n in by_ext.most_common())]
    subs = [(f or "(direkt im Ordner)", n) for f, n in folders.most_common(4)]
    lines.append("Ordner: " + ", ".join(f"{f} ({n})" for f, n in subs) + (" …" if len(folders) > 4 else ""))
    return "\n".join(lines)


# ----------------------------------------------------------------------------------------------- der Ablauf

def ask_source(p: Prompter) -> Path:
    places = locations()
    options = [Option(path, label, hint) for label, path, hint in places] + [Option(None, "Anderer Ordner …", "Pfad eingeben")]
    choice = p.select("Welcher Ordner? Unterordner werden mit durchsucht.", options, initial=options[0].value)
    if choice is not None:
        return choice

    def check(value: str) -> str:
        return "" if Path(value).expanduser().is_dir() else "Diesen Ordner gibt es nicht."
    return Path(p.text("Pfad zum Ordner", default=str(Path.cwd()) + "/", validate=check, paths=True)).expanduser().resolve()


def run(p: Prompter, banner: bool = True) -> Optional[list]:
    """Führt durch die Einstellungen. Ergebnis: die Argumente für `nmc` (ohne "nmc"), oder None bei Abbruch."""
    try:
        return _run(p, banner)
    except Cancelled:
        p.cancel("Abgebrochen. Es wurde nichts verändert.")
        return None


def _run(p: Prompter, banner: bool) -> Optional[list]:
    if banner and p.interactive:
        p._write(p.style.accent(BANNER) + "\n")
    p.intro(f"Nice Media Converter {__version__}")
    p.note("Ich mache deine Videos kleiner, ohne dass man es sieht.\n"
           "Die Originale fasse ich nie an: Die Ergebnisse kommen in einen eigenen Ordner.\n"
           "Abbrechen ist jederzeit möglich, fertige Dateien bleiben erhalten.", "Hallo")

    last = load_last()
    lanes = []
    if last:
        lanes.append(Option("last", "Wie letztes Mal", command(last)))
    lanes += [Option("quick", "Schnellstart (empfohlen)", "Ordner wählen, fertig: kleinste Dateien, Originale bleiben"),
              Option("custom", "Eigene Einstellungen", "Dateien, Format, Grafikkarte, Ablage selbst wählen")]
    lane = p.select("Wie möchtest du starten?", lanes, initial="last" if last else "quick")
    if lane == "last":
        return _finish(p, last, None)

    root = ask_source(p)
    while True:
        with p.spinner(f"Suche Videos in {pretty(root)} …") as sp:
            files = scan(root, lambda n: sp.update(f"Suche Videos in {pretty(root)} … {n} gefunden"))
            sp.update(f"{len(files)} Videos gefunden" if files else "Keine Videos gefunden")
        if files:
            break
        p.warn(f"In {pretty(root)} liegen keine Videos ({', '.join(VIDEO_EXTS[:6])} …).")
        root = ask_source(p)
    p.note(overview(files), "Gefunden")

    found_exts = [e for e in VIDEO_EXTS if any(x == e for _, x, _ in files)]
    argv = [str(root)]
    if lane == "quick":
        exts = [e for e in found_exts if e in DEFAULT_EXTS] or found_exts
        if set(exts) != set(DEFAULT_EXTS):
            argv += ["-e", ",".join(exts)]
        files = [f for f in files if f[1] in exts]
        return _finish(p, argv, (root, files, exts, None, "klein", "spiegel", None, None))

    # Dateitypen
    if len(found_exts) > 1:
        counts = Counter(e for _, e, _ in files)
        preset = [e for e in found_exts if e in DEFAULT_EXTS] or found_exts
        exts = p.multiselect("Welche Dateitypen?", [Option(e, e.upper(), f"{counts[e]} Dateien") for e in found_exts],
                             initial=preset)
    else:
        exts = found_exts
    if set(exts) != set(DEFAULT_EXTS):
        argv += ["-e", ",".join(exts)]
    files = [f for f in files if f[1] in exts]

    # Auswahl
    patterns = _pick_files(p, files)
    for pat in patterns:
        argv += ["--nur", pat]
    chosen = [f for f in files if not patterns or any(_hit(f[0], pat) for pat in patterns)]

    # Zweck
    purpose = p.select("Wofür sind die Videos?", [Option(k, label, hint) for k, label, hint in PURPOSES], initial="klein")
    if purpose != "klein":
        argv += ["-p", purpose]

    # Gerät
    gpu_dev = None
    codec = CODEC_OF[purpose]
    if codec != "copy":
        from . import gpu
        with p.spinner("Prüfe die Grafikkarte …") as sp:
            devs = gpu.devices()
            gpu_dev = gpu.best(codec) if devs else None
            sp.update(f"Grafikkarte: {gpu_dev.label}" if gpu_dev else
                      ("Grafikkarte gefunden, kann diesen Codec aber nicht kodieren" if devs else "Keine Grafikkarte für Videos gefunden"))
        if gpu_dev:
            use = p.select("Womit umwandeln?", [
                Option(False, "Prozessor (empfohlen)", "kleinste Dateien, dauert länger"),
                Option(True, f"Grafikkarte: {gpu_dev.label}", "oft 5-10× schneller, Dateien 20-50 % größer")], initial=False)
            if use:
                argv += ["--gpu"]
            else:
                gpu_dev = None

    # Ablage
    mirror = root.parent / f"{root.name}_komprimiert"
    place = p.select("Wohin mit den Ergebnissen?", [
        Option("spiegel", "Eigener Ordner (empfohlen)", f"{pretty(mirror)}, gleiche Unterordner"),
        Option("anders", "Eigener Ordner woanders", "z. B. auf einer anderen Platte"),
        Option("daneben", "Neben die Originale", "clip.mkv neben clip.webm"),
        Option("unterordner", "Unterordner je Ordner", f"…/{SUBDIR}/clip.mkv")], initial="spiegel")
    target = None
    if place == "anders":
        def ok(value: str) -> str:
            path = Path(value).expanduser().resolve()
            return "Das ist der Quellordner selbst." if path == root else ""
        target = Path(p.text("Zielordner", default=str(mirror), validate=ok, paths=True)).expanduser().resolve()
        argv += ["-z", str(target)]
        place = "spiegel"
    elif place != "spiegel":
        argv += ["--ablage", place]

    compare = False
    if codec != "copy":
        compare = p.confirm("Nach jeder Datei die Bildqualität messen (SSIM)? Kostet etwas Zeit.", initial=False)
        if compare:
            argv += ["--vergleich"]
    return _finish(p, argv, (root, chosen, exts, patterns, purpose, place, target, gpu_dev))


def _hit(rel: str, pat: str) -> bool:
    from .core import matches
    return matches(rel, [pat])


def _pick_files(p: Prompter, files: list) -> list:
    """Muster für --nur, oder [] für alle."""
    folders = Counter(r.split("/", 1)[0] if "/" in r else "" for r, _, _ in files)
    options = [Option("alle", f"Alle {len(files)} Videos (empfohlen)", size_str(sum(s for _, _, s in files)))]
    if len(folders) > 1:
        options.append(Option("ordner", "Nach Ordnern auswählen", f"{len(folders)} Ordner"))
    options.append(Option("dateien", "Einzelne Dateien auswählen", "Liste mit Leertaste abhaken"))
    how = p.select("Welche Videos?", options, initial="alle")
    if how == "alle":
        return []
    if how == "ordner":
        sizes = Counter()
        for r, _, s in files:
            sizes[r.split("/", 1)[0] if "/" in r else ""] += s
        opts = [Option(f, f or "(direkt im Ordner)", f"{n} Videos · {size_str(sizes[f])}") for f, n in sorted(folders.items(), key=lambda x: (x[0] == "", x[0].casefold()))]
        picked = p.multiselect("Welche Ordner?", opts, initial=[o.value for o in opts])
        if len(picked) == len(opts):
            return []
        pats = [f"{f}/*" for f in picked if f]
        if "" in picked:
            pats += [r for r, _, _ in files if "/" not in r]
        return pats
    opts = [Option(r, r, size_str(s)) for r, _, s in files]
    picked = p.multiselect("Welche Dateien?", opts, initial=[])
    return [] if len(picked) == len(opts) else picked


def _finish(p: Prompter, argv: list, ctx) -> Optional[list]:
    if ctx is not None:
        root, files, exts, patterns, purpose, place, target, gpu_dev = ctx
        label, what = next((lbl, hint) for k, lbl, hint in PURPOSES if k == purpose)
        dest = {"spiegel": pretty(target or root.parent / f"{root.name}_komprimiert"),
                "daneben": "neben den Originalen", "unterordner": f"Unterordner {SUBDIR}/"}[place]
        size = sum(s for _, _, s in files)
        lines = [f"Quelle   {pretty(root)}",
                 f"Videos   {len(files)} ({', '.join(e.upper() for e in exts)}), {size_str(size)}",
                 f"Format   {what.split(':')[0]} ({label.replace(' (empfohlen)', '').lower()})",
                 f"Gerät    {gpu_dev.label if gpu_dev else 'Prozessor'}",
                 f"Ablage   {dest}"]
        p.note("\n".join(lines), "Zusammenfassung")
    p.note(command(argv), "Dasselbe beim nächsten Mal direkt")
    if not p.confirm("Jetzt starten?", initial=True):
        p.outro("Alles klar, nichts gestartet. Der Befehl oben startet denselben Lauf.")
        return None
    save_last(argv)
    p.outro("Los geht's. Die Live-Anzeige öffnet sich gleich: 1-4 wechselt die Ansicht, q beendet.")
    return argv
