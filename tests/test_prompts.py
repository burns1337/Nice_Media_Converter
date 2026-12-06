import io
import re

import pytest

from nice_media_converter.prompts import Cancelled, Option, Prompter

OPTS = [Option("a", "Erste", "eins"), Option("b", "Zweite", "zwei"), Option("c", "Dritte")]


def make(keys=(), answers=None):
    out = io.StringIO()
    return Prompter(out=out, keys=iter(keys), answers=iter(answers) if answers is not None else None, color=False,
                    interactive=True), out


def plain(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)


def test_select_with_arrows_and_initial():
    p, out = make(["down", "down", "up", "enter"])
    assert p.select("Welche?", OPTS, initial="a") == "b"
    text = plain(out.getvalue())
    assert "◆  Welche?" in text and "◇  Welche?" in text and "│  Zweite" in text


def test_select_wraps_around():
    p, _ = make(["up", "enter"])
    assert p.select("Welche?", OPTS) == "c"


def test_multiselect_space_all_and_required():
    p, out = make(["enter", "space", "down", "space", "enter"])
    assert p.multiselect("Welche?", OPTS) == ["a", "b"]
    assert "mindestens eins" in plain(out.getvalue())
    p, _ = make(["a", "enter"])
    assert p.multiselect("Welche?", OPTS) == ["a", "b", "c"]
    p, _ = make(["a", "enter"])
    assert p.multiselect("Welche?", OPTS, initial=["a", "b", "c"], required=False) == []


def test_confirm():
    p, _ = make(["enter"])
    assert p.confirm("Ok?") is True
    p, _ = make(["right", "enter"])
    assert p.confirm("Ok?") is False
    p, _ = make(["n", "enter"])
    assert p.confirm("Ok?", initial=True) is False


def test_cancel_with_escape():
    p, out = make(["down", "esc"])
    with pytest.raises(Cancelled):
        p.select("Welche?", OPTS)
    assert "abgebrochen" in plain(out.getvalue())


def test_text_validates_and_uses_default():
    p, out = make(answers=["falsch", "/tmp/x"])
    value = p.text("Pfad", default="/tmp", validate=lambda v: "" if v.startswith("/") else "Bitte absolut")
    assert value == "/tmp/x"
    assert "Bitte absolut" in plain(out.getvalue())
    p, _ = make(answers=[""])
    assert p.text("Pfad", default="/tmp") == "/tmp"


def test_long_lines_are_cut_by_visible_width(monkeypatch):
    monkeypatch.setattr("shutil.get_terminal_size", lambda fallback=None: __import__("os").terminal_size((50, 20)))
    out = io.StringIO()
    p = Prompter(out=out, keys=iter(["enter"]), color=True, interactive=True)
    p.select("Frage", [Option(1, "Sehr langer Eintrag " * 5, "mit noch längerem Hinweis " * 3)])
    for line in plain(out.getvalue()).splitlines():
        assert len(line) <= 50


def test_numbered_fallback_without_terminal():
    out = io.StringIO()
    p = Prompter(out=out, answers=iter(["2", "", "1,3", "n"]), color=False, interactive=False)
    assert p.select("Welche?", OPTS) == "b"
    assert p.select("Welche?", OPTS, initial="c") == "c"
    assert p.multiselect("Welche?", OPTS) == ["a", "c"]
    assert p.confirm("Ok?") is False


def test_note_box_is_closed():
    p, out = make()
    p.note("Zeile eins\nzwei", "Titel")
    lines = plain(out.getvalue()).splitlines()
    assert lines[0].startswith("◇  Titel") and lines[0].endswith("╮")
    widths = {len(l) for l in lines[1:-2]}
    assert len(widths) == 1 and lines[-2].endswith("╯")
