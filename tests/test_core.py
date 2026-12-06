from pathlib import Path

import pytest

from nice_media_converter import core
from nice_media_converter.core import delta, dur_str, eta_str, find_videos, plan_targets, short, size_str, target_for


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / "Videos"
    for rel in ["a.webm", "B.WEBM", "Kurs/Woche 1/c.mkv", "Kurs/d.mp4", ".cache/e.webm", "Kurs/komprimiert/f.webm",
                "Kurs/g.unfertig.mkv", "Kurs/h.komprimiert.mkv", ".versteckt.webm"]:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    return root


def rels(root, files):
    return [str(f.relative_to(root)) for f in files]


def test_find_walks_subfolders_and_skips_hidden_temp_and_own_names(tree):
    assert rels(tree, find_videos(tree, {"webm", "mkv"}, None, False, "spiegel")) == [
        "a.webm", "B.WEBM", "Kurs/komprimiert/f.webm", "Kurs/Woche 1/c.mkv"]
    assert "Kurs/komprimiert/f.webm" not in rels(tree, find_videos(tree, {"webm"}, None, False, "unterordner"))
    hidden = rels(tree, find_videos(tree, {"webm"}, None, True, "spiegel"))
    assert ".cache/e.webm" in hidden and ".versteckt.webm" in hidden


def test_find_skips_the_mirror_folder_inside_the_source(tree):
    assert rels(tree, find_videos(tree, {"webm"}, tree / "Kurs", False, "spiegel")) == ["a.webm", "B.WEBM"]


def test_targets_mirror_the_folder_structure(tree):
    out = tree.parent / "Videos_komprimiert"
    src = tree / "Kurs/Woche 1/c.mkv"
    assert target_for(src, tree, "spiegel", out, ".mp4", set()) == out / "Kurs/Woche 1/c.mp4"
    assert target_for(src, tree, "unterordner", out, ".mkv", set()) == tree / "Kurs/Woche 1/komprimiert/c.mkv"


def test_side_by_side_never_overwrites_a_source(tree):
    src = tree / "Kurs/Woche 1/c.mkv"
    assert target_for(src, tree, "daneben", tree, ".mkv", set()) == tree / "Kurs/Woche 1/c.komprimiert.mkv"
    a, other = tree / "a.webm", tree / "a.mkv"
    sources = frozenset([a, other])
    assert target_for(a, tree, "daneben", tree, ".mkv", set(), sources) == tree / "a.komprimiert.mkv"
    # eine frühere Ausgabe unter dem Namen ist kein Hindernis: sie wird als "vorhanden" erkannt
    assert target_for(a, tree, "daneben", tree, ".mkv", set(), sources, lambda p: p == other) == other


def test_targets_are_unique(tree):
    taken: set = set()
    first = target_for(tree / "x.webm", tree, "spiegel", tree.parent / "o", ".mkv", taken)
    second = target_for(tree / "x.mkv", tree, "spiegel", tree.parent / "o", ".mkv", taken)
    assert first != second and second.name == "x.mkv.mkv"


def test_plan_targets_marks_own_outputs(tree, monkeypatch):
    own = tree / "a.mkv"
    own.write_bytes(b"x")
    monkeypatch.setattr(core, "is_ours", lambda p: p == own)
    files = find_videos(tree, {"webm", "mkv"}, None, False, "daneben")
    result = dict(plan_targets(files, tree, "daneben", tree, ".mkv"))
    assert result[own] is None and result[tree / "a.webm"] == own


def test_formatting():
    assert size_str(None) == "–" and size_str(512) == "512 B" and size_str(1536) == "1.5 KB"
    assert size_str(250 * 1024 ** 2) == "250 MB" and size_str(3 * 1024 ** 3) == "3.0 GB"
    assert dur_str(65) == "1:05" and dur_str(3725) == "1:02:05" and dur_str(None) == "–"
    assert eta_str(30) == "< 1 min" and eta_str(600) == "10 min" and eta_str(7500) == "2 h 05 min"
    assert delta(100, 60) == ("−40 %", "accent") and delta(100, 120)[1] == "amber" and delta(100, None)[0] == "–"
    assert short("abcdefghij", 6) == "ab…hij" and short("kurz", 10) == "kurz"
