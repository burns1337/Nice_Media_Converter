"""Fragen im Terminal im Stil von @clack/prompts (wie das Onboarding von OpenClaw), nur mit der Standardbibliothek.

    ┌  Nice Media Converter
    │
    ◆  Welcher Ordner?
    │  ● Laufwerk USB-STICK  /run/media/…/USB-STICK
    │  ○ Videos  ~/Videos
    └

Pfeiltasten (oder j/k) wählen, Leertaste hakt an, Enter bestätigt, Esc oder Strg+C bricht ab. Ohne Terminal werden
dieselben Fragen nummeriert gestellt.
"""

from __future__ import annotations

import glob
import os
import shutil
import sys
import threading
from dataclasses import dataclass
from typing import Callable, Iterator, Optional, Sequence

BAR, START, END = "│", "┌", "└"
ACTIVE, DONE, CANCEL, WARN = "◆", "◇", "■", "▲"
ON, OFF, CHECKED, UNCHECKED = "●", "○", "◼", "◻"
SPIN = "◒◐◓◑"
WINDOW = 10                                    # so viele Einträge einer langen Liste sind auf einmal zu sehen


class Cancelled(Exception):
    """Der Nutzer hat mit Esc oder Strg+C abgebrochen."""


@dataclass
class Option:
    value: object
    label: str
    hint: str = ""


class Style:
    def __init__(self, color: bool):
        self.color = color

    def _c(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color and text else text

    def accent(self, t: str) -> str:            # Mint, die Akzentfarbe von Strata
        return self._c("38;2;52;211;153", t)

    def bold(self, t: str) -> str:
        return self._c("1", t)

    def dim(self, t: str) -> str:
        return self._c("2", t)

    def warn(self, t: str) -> str:
        return self._c("33", t)

    def red(self, t: str) -> str:
        return self._c("31", t)


def _keys_from_tty() -> Iterator[str]:
    """Tasten einzeln lesen (Raw-Modus), Pfeiltasten als "up"/"down"/"left"/"right"."""
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        new = termios.tcgetattr(fd)
        new[3] &= ~termios.ISIG                    # Strg+C als Taste lesen, nicht als Signal
        termios.tcsetattr(fd, termios.TCSADRAIN, new)
        while True:
            ch = os.read(fd, 1).decode(errors="ignore")
            if ch == "\x1b":
                import select
                if select.select([fd], [], [], 0.05)[0]:
                    seq = os.read(fd, 2).decode(errors="ignore")
                    yield {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "OA": "up", "OB": "down"}.get(seq, "")
                    continue
                yield "esc"
            elif ch in ("\r", "\n"):
                yield "enter"
            elif ch == " ":
                yield "space"
            elif ch == "\x03":
                yield "ctrl-c"
            elif ch:
                yield ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _complete_paths(text: str, state: int) -> Optional[str]:
    matches = sorted(glob.glob(os.path.expanduser(text) + "*"))
    matches = [m + "/" if os.path.isdir(m) else m for m in matches]
    if text.startswith("~"):
        home = os.path.expanduser("~")
        matches = ["~" + m[len(home):] for m in matches]
    return matches[state] if state < len(matches) else None


class Prompter:
    """Stellt Fragen. Für Tests lassen sich Tasten (`keys`) und Texteingaben (`answers`) vorgeben."""

    def __init__(self, out=None, keys: Optional[Iterator[str]] = None, answers: Optional[Iterator[str]] = None,
                 color: Optional[bool] = None, interactive: Optional[bool] = None):
        self.out = out or sys.stdout
        tty_ok = self.out.isatty() and sys.stdin.isatty() if hasattr(self.out, "isatty") else False
        self.interactive = (tty_ok or keys is not None) if interactive is None else interactive
        self.style = Style((tty_ok and not os.environ.get("NO_COLOR")) if color is None else color)
        self._keys = keys                          # vorgegebene Tasten (Tests)
        self._tty = None                           # Tastatur im Rohmodus, nur während einer Frage
        self._answers = answers
        self._drawn = 0

    # -- Ausgabe
    def _width(self) -> int:
        return max(40, shutil.get_terminal_size((100, 30)).columns)

    def _fit(self, line: str, visible: int) -> str:
        """Zeilen nicht umbrechen lassen, sonst stimmt das Neuzeichnen nicht. Kürzt sichtbare Zeichen, nie Farbcodes."""
        width = self._width() - 1
        if visible <= width:
            return line
        out, seen, i = [], 0, 0
        while i < len(line) and seen < width - 1:
            if line[i] == "\x1b":
                end = line.find("m", i)
                end = len(line) - 1 if end < 0 else end
                out.append(line[i:end + 1])
                i = end + 1
                continue
            out.append(line[i])
            seen += 1
            i += 1
        return "".join(out) + ("\x1b[0m" if self.style.color else "") + "…"

    def _write(self, text: str) -> None:
        self.out.write(text)
        self.out.flush()

    def _bar(self) -> str:
        return self.style.dim(BAR)

    def line(self, text: str = "") -> None:
        self._write(f"{self._bar()}  {text}\n" if text else f"{self._bar()}\n")

    def _draw(self, lines: Sequence[tuple]) -> None:
        """Den Block einer Frage (neu) zeichnen. lines: (Text mit Farben, sichtbare Länge)."""
        if self._drawn:
            self._write(f"\x1b[{self._drawn}F\x1b[J")
        self._write("".join(self._fit(t, n) + "\n" for t, n in lines))
        self._drawn = len(lines)

    def _settle(self, message: str, answer: str, symbol: str = DONE) -> None:
        """Beantwortete Frage: kurz und gedimmt stehen lassen."""
        mark = self.style.accent(symbol) if symbol == DONE else self.style.red(symbol)
        self._draw([(f"{mark}  {message}", 3 + len(message)), (f"{self._bar()}  {self.style.dim(answer)}", 3 + len(answer)),
                    (self._bar(), 1)])
        self._drawn = 0

    # -- Rahmen
    def intro(self, title: str) -> None:
        self._write(f"{self.style.dim(START)}  {self.style.accent(self.style.bold(f' {title} '))}\n{self._bar()}\n")

    def outro(self, text: str) -> None:
        self._write(f"{self.style.dim(END)}  {text}\n\n")

    def note(self, text: str, title: str = "") -> None:
        """Eine umrahmte Notiz wie die Hinweisboxen von OpenClaw."""
        rows = text.splitlines() or [""]
        inner = min(max([len(title) + 2] + [len(r) for r in rows]) + 2, self._width() - 6)
        rows = [r if len(r) <= inner - 2 else r[: inner - 3] + "…" for r in rows]
        top = f"{self.style.accent(DONE)}  {self.style.bold(title)} " + self.style.dim("─" * max(1, inner - len(title) - 1) + "╮")
        body = [f"{self._bar()}  {r}{' ' * (inner - 2 - len(r))}  {self.style.dim(BAR)}" for r in [""] + rows + [""]]
        self._write("\n".join([top, *body, self.style.dim("├" + "─" * (inner + 2) + "╯")]) + "\n" + self._bar() + "\n")

    def info(self, text: str) -> None:
        self._write(f"{self.style.accent(DONE)}  {text}\n{self._bar()}\n")

    def warn(self, text: str) -> None:
        self._write(f"{self.style.warn(WARN)}  {text}\n{self._bar()}\n")

    def cancel(self, text: str = "Abgebrochen.") -> None:
        self._write(f"{self.style.red(END)}  {self.style.red(text)}\n\n")

    # -- Tasten
    def _key(self) -> str:
        source = self._keys
        if source is None:
            if self._tty is None:
                self._tty = _keys_from_tty()
            source = self._tty
        try:
            key = next(source)
        except StopIteration:
            raise Cancelled() from None
        if key in ("esc", "ctrl-c"):
            raise Cancelled()
        return key

    def _release(self) -> None:
        """Die Tastatur wieder normal schalten (nach jeder Auswahlfrage)."""
        if self._tty is not None:
            self._tty.close()
            self._tty = None

    def _ask_line(self, prompt: str) -> str:
        if self._answers is not None:
            try:
                value = next(self._answers)
            except StopIteration:
                raise Cancelled() from None
            self._write(prompt + value + "\n")
            return value
        try:
            return input(prompt)
        except (EOFError, KeyboardInterrupt):
            raise Cancelled() from None

    # -- Fragen
    def select(self, message: str, options: Sequence[Option], initial: object = None):
        if not options:
            raise ValueError("keine Optionen")
        index = next((i for i, o in enumerate(options) if o.value == initial), 0)
        if not self.interactive:
            return options[self._numbered(message, options, [index])[0]].value
        self._write("\x1b[?25l")
        try:
            while True:
                self._draw(self._list(message, options, index, None))
                key = self._key()
                if key in ("up", "k", "left"):
                    index = (index - 1) % len(options)
                elif key in ("down", "j", "right"):
                    index = (index + 1) % len(options)
                elif key == "enter":
                    break
        except Cancelled:
            self._settle(message, "abgebrochen", CANCEL)
            raise
        finally:
            self._release()
            self._write("\x1b[?25h")
        self._settle(message, options[index].label)
        return options[index].value

    def multiselect(self, message: str, options: Sequence[Option], initial: Sequence = (), required: bool = True) -> list:
        chosen = {i for i, o in enumerate(options) if o.value in initial}
        if not self.interactive:
            picked = self._numbered(message, options, sorted(chosen), multiple=True)
            return [options[i].value for i in picked]
        index, error = 0, ""
        self._write("\x1b[?25l")
        try:
            while True:
                lines = self._list(message, options, index, chosen)
                hint = error or "Leertaste: an/aus · a: alle · Enter: weiter"
                lines.insert(-1, (f"{self._bar()}  {self.style.warn(hint) if error else self.style.dim(hint)}", 3 + len(hint)))
                self._draw(lines)
                key = self._key()
                error = ""
                if key in ("up", "k"):
                    index = (index - 1) % len(options)
                elif key in ("down", "j"):
                    index = (index + 1) % len(options)
                elif key == "space":
                    chosen ^= {index}
                elif key == "a":
                    chosen = set() if len(chosen) == len(options) else set(range(len(options)))
                elif key == "enter":
                    if required and not chosen:
                        error = "Bitte mindestens eins auswählen (Leertaste)"
                        continue
                    break
        except Cancelled:
            self._settle(message, "abgebrochen", CANCEL)
            raise
        finally:
            self._release()
            self._write("\x1b[?25h")
        picked = [options[i] for i in sorted(chosen)]
        summary = ", ".join(o.label for o in picked)
        self._settle(message, summary if len(picked) <= 4 else f"{len(picked)} ausgewählt")
        return [o.value for o in picked]

    def confirm(self, message: str, initial: bool = True) -> bool:
        value = initial
        if not self.interactive:
            answer = self._ask_line(f"{message} [{'J/n' if initial else 'j/N'}] ").strip().lower()
            return initial if not answer else answer in ("j", "ja", "y", "yes")
        self._write("\x1b[?25l")
        try:
            while True:
                yes = f"{self.style.accent(ON)} Ja" if value else f"{self.style.dim(OFF + ' Ja')}"
                no = f"{self.style.accent(ON)} Nein" if not value else f"{self.style.dim(OFF + ' Nein')}"
                self._draw([(f"{self.style.accent(ACTIVE)}  {message}", 3 + len(message)),
                            (f"{self.style.accent(BAR)}  {yes} / {no}", 16), (self.style.accent(END), 1)])
                key = self._key()
                if key in ("left", "right", "up", "down", "h", "l", "k", "j", "space"):
                    value = not value
                elif key in ("y", "J"):
                    value = True
                elif key == "n":
                    value = False
                elif key == "enter":
                    break
        except Cancelled:
            self._settle(message, "abgebrochen", CANCEL)
            raise
        finally:
            self._release()
            self._write("\x1b[?25h")
        self._settle(message, "Ja" if value else "Nein")
        return value

    def text(self, message: str, default: str = "", validate: Callable[[str], str] = lambda v: "",
             paths: bool = False) -> str:
        """Eine Zeile Text; `validate` gibt eine Fehlermeldung oder "" zurück. Mit paths=True ergänzt Tab Pfade."""
        while True:
            self._write(f"{self.style.accent(ACTIVE)}  {message}" + (f"  {self.style.dim('(Tab ergänzt)')}" if paths else "") + "\n")
            value = self._edit(f"{self.style.accent(BAR)}  ", default, paths).strip() or default
            problem = validate(value)
            if self.interactive:
                self._write("\x1b[2F\x1b[J")
            if not problem:
                break
            self.warn(problem)
            default = value
        self._drawn = 0
        self._settle(message, value)
        return value

    def _edit(self, prompt: str, default: str, paths: bool) -> str:
        if self._answers is not None or not self.interactive:
            return self._ask_line(prompt)
        try:
            import readline
        except ImportError:
            return self._ask_line(prompt)
        import re
        prompt = re.sub(r"(\x1b\[[0-9;]*m)", "\x01\\1\x02", prompt)   # Farbcodes für readline als unsichtbar markieren
        readline.set_startup_hook(lambda: readline.insert_text(default))
        if paths:
            readline.set_completer_delims("\t\n")
            readline.set_completer(_complete_paths)
            readline.parse_and_bind("tab: complete")
        try:
            return self._ask_line(prompt)
        finally:
            readline.set_startup_hook(None)
            readline.set_completer(None)

    def spinner(self, message: str) -> "Spinner":
        return Spinner(self, message)

    # -- Hilfen
    def _list(self, message: str, options: Sequence[Option], index: int, chosen: Optional[set]) -> list:
        st = self.style
        lines = [(f"{st.accent(ACTIVE)}  {message}", 3 + len(message))]
        start = max(0, min(index - WINDOW // 2, len(options) - WINDOW))
        shown = range(start, min(len(options), start + WINDOW))
        if start > 0:
            lines.append((f"{st.accent(BAR)}  {st.dim('…')}", 4))
        for i in shown:
            o = options[i]
            here = i == index
            if chosen is None:
                mark = st.accent(ON) if here else st.dim(OFF)
            else:
                mark = st.accent(CHECKED) if i in chosen else (st.accent(UNCHECKED) if here else st.dim(UNCHECKED))
            label = o.label if here else (st.dim(o.label) if chosen is None else o.label)
            hint = f"  {st.dim(o.hint)}" if o.hint and (here or chosen is not None) else ""
            visible = 5 + len(o.label) + (2 + len(o.hint) if hint else 0)
            lines.append((f"{st.accent(BAR)}  {mark} {label}{hint}", visible))
        if shown.stop < len(options):
            lines.append((f"{st.accent(BAR)}  {st.dim(f'… noch {len(options) - shown.stop}')}", 12))
        lines.append((st.accent(END), 1))
        return lines

    def _numbered(self, message: str, options: Sequence[Option], preset: list, multiple: bool = False) -> list:
        self._write(f"{message}\n")
        for i, o in enumerate(options, 1):
            self._write(f"  {i}) {o.label}" + (f"  ({o.hint})" if o.hint else "") + "\n")
        hint = ",".join(str(i + 1) for i in preset)
        while True:
            raw = self._ask_line(f"{'Nummern, mit Komma' if multiple else 'Nummer'} [{hint}]: ").strip() or hint
            try:
                picked = [int(x) - 1 for x in raw.replace(" ", "").split(",") if x]
            except ValueError:
                picked = []
            if picked and all(0 <= i < len(options) for i in picked) and (multiple or len(picked) == 1):
                return picked
            self._write("Bitte eine gültige Nummer eingeben.\n")


class Spinner:
    """Drehendes Zeichen während einer längeren Arbeit; endet als beantwortete Zeile."""

    def __init__(self, p: Prompter, message: str):
        self.p, self.message = p, message
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def __enter__(self) -> "Spinner":
        if self.p.interactive and self.p._keys is None and self.p._answers is None:
            self.p._write("\x1b[?25l")
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def _spin(self) -> None:
        i = 0
        while not self._stop.wait(0.1):
            self.p._write(f"\r\x1b[K{self.p.style.accent(SPIN[i % 4])}  {self.message}")
            i += 1

    def update(self, message: str) -> None:
        self.message = message

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
            self.p._write("\r\x1b[K\x1b[?25h")
        if exc[0] is None:
            self.p.info(self.message)
