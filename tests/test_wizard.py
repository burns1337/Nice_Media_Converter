"""Der Assistent mit vorgegebenen Tasten: er muss die passende Kommandozeile ergeben."""

import io
from pathlib import Path

import pytest

from nice_media_converter import gpu, wizard
from nice_media_converter.cli import build_parser
from nice_media_converter.prompts import Prompter


@pytest.fixture
def videos(tmp_path, monkeypatch):
    root = tmp_path / "Urlaub"
    for rel in ["Woche 1/a.webm", "Woche 1/b.webm", "Woche 2/c.mkv", "Bonus/d.mp4", "lose.webm", ".cache/x.webm"]:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 1000)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setattr(wizard, "locations", lambda cwd=None: [("Testordner", root, str(root))])
    monkeypatch.setattr(gpu, "devices", lambda: [])
    return root


def drive(keys, answers=None):
    out = io.StringIO()
    p = Prompter(out=out, keys=iter(keys), answers=iter(answers or []), color=False, interactive=True)
    return wizard.run(p, banner=False), out.getvalue()


def test_scan_skips_hidden_and_counts_types(videos):
    files = wizard.scan(videos)
    assert sorted(r for r, _, _ in files) == ["Bonus/d.mp4", "Woche 1/a.webm", "Woche 1/b.webm", "Woche 2/c.mkv", "lose.webm"]
    assert "5 Videos" in wizard.overview(files)


def test_quickstart_needs_three_keys(videos):
    argv, out = drive(["enter", "enter", "enter"])        # Schnellstart, erster Ordner, starten
    assert argv == [str(videos)]
    assert "Zusammenfassung" in out and "4 (WEBM, MKV)" in out
    assert wizard.load_last() == argv
    build_parser().parse_args(argv)                       # ist eine gültige Kommandozeile


def test_custom_folders_purpose_and_placement(videos):
    keys = ["down", "enter",                 # Eigene Einstellungen
            "enter",                         # Ordner
            "a", "enter",                    # Typen: alle (webm, mkv, mp4)
            "down", "enter",                 # Nach Ordnern auswählen
            "down", "space", "enter",        # alle außer dem zweiten (Woche 1) abhaken → "", Bonus, Woche 2 bleiben
            "down", "enter",                 # Läuft überall
            "down", "down", "enter",         # Neben die Originale
            "enter",                         # kein SSIM
            "enter"]                         # starten
    argv, out = drive(keys)
    args = build_parser().parse_args(argv)
    assert args.endungen == "webm,mkv,mp4" and args.profil == "kompatibel" and args.ablage == "daneben"
    assert "Bonus/*" in args.nur and "Woche 2/*" in args.nur and "lose.webm" in args.nur
    assert not any(n.startswith("Woche 1") for n in args.nur)


def test_custom_target_elsewhere(videos, tmp_path):
    keys = ["down", "enter", "enter", "enter", "enter", "enter", "down", "enter", "enter", "enter"]
    argv, _ = drive(keys, answers=[str(tmp_path / "anderswo")])
    args = build_parser().parse_args(argv)
    assert Path(args.ziel) == tmp_path / "anderswo" and args.ablage == "spiegel"


def test_offers_gpu_when_it_works(videos, monkeypatch):
    dev = gpu.Device("/dev/dri/renderD128", "AMD", "Navi 31 [Radeon RX 7900 XT/7900 XTX]")
    monkeypatch.setattr(gpu, "devices", lambda: [dev])
    monkeypatch.setattr(gpu, "best", lambda codec: dev)
    keys = ["down", "enter", "enter", "enter", "enter", "enter", "down", "enter", "enter", "enter", "enter"]
    argv, out = drive(keys)
    assert "--gpu" in argv and "7900 XTX" in out


def test_last_run_is_offered_first(videos):
    wizard.save_last([str(videos), "-p", "apple"])
    argv, out = drive(["enter", "enter"])                 # "Wie letztes Mal", starten
    assert argv == [str(videos), "-p", "apple"] and "Wie letztes Mal" in out


def test_cancel_changes_nothing(videos):
    argv, out = drive(["down", "esc"])
    assert argv is None and "nichts verändert" in out


def test_command_is_shell_quoted():
    assert wizard.command(["/run/media/nutzer/USB-STICK/Mein Urlaub", "--nur", "Woche 1/*"]) == \
        "nmc '/run/media/nutzer/USB-STICK/Mein Urlaub' --nur 'Woche 1/*'"
