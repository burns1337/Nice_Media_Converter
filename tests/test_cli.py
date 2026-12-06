import shutil

import pytest

from nice_media_converter import __version__
from nice_media_converter.cli import PROFILES, build_parser, main

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")


def test_no_arguments_shows_short_help(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "Aufruf: nmc ORDNER" in out and "Profile" in out and "kompatibel" in out


def test_credits_name_ffmpeg_strata_and_openclaw(capsys):
    assert main(["--credits"]) == 0
    out = capsys.readouterr().out
    assert "FFmpeg" in out and "Strata" in out and "OpenClaw" in out and __version__ in out


def test_help_lists_profiles_and_credits(capsys):
    with pytest.raises(SystemExit):
        main(["-h"])
    out = capsys.readouterr().out
    assert all(name in out for name in PROFILES) and "FFmpeg" in out


def test_every_profile_is_a_valid_combination():
    from nice_media_converter.formats import check
    for name, p in PROFILES.items():
        assert check(p["format"], p["codec"], p.get("ton", "auto")) == "", name


def test_missing_folder_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as e:
        main([str(tmp_path / "gibt-es-nicht")])
    assert e.value.code == 2


def test_target_only_with_mirror(tmp_path):
    with pytest.raises(SystemExit) as e:
        main([str(tmp_path), "--ablage", "daneben", "-z", str(tmp_path / "x")])
    assert e.value.code == 2


@needs_ffmpeg
def test_impossible_combination_is_explained(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main([str(tmp_path), "-f", "webm", "-c", "h264"])
    assert e.value.code == 2 and "WebM nimmt nur AV1 und VP9" in capsys.readouterr().err


@needs_ffmpeg
def test_list_shows_mirror_targets(tmp_path, capsys):
    src = tmp_path / "Videos" / "Kurs"
    src.mkdir(parents=True)
    (src / "clip.webm").write_bytes(b"x")
    assert main([str(tmp_path / "Videos"), "-l", "-f", "mp4"]) == 0
    out = capsys.readouterr().out
    assert "Videos_komprimiert/Kurs/clip.mp4" in out and "1 neu" in out


@needs_ffmpeg
def test_nothing_to_do(tmp_path, capsys):
    assert main([str(tmp_path), "-y"]) == 0
    assert "Keine Dateien" in capsys.readouterr().out


def test_parser_short_options():
    a = build_parser().parse_args(["ordner", "-p", "apple", "-f", "mp4", "-c", "hevc", "-z", "/x", "-l", "-y", "-e", "webm"])
    assert (a.profil, a.format, a.codec, str(a.ziel), a.liste, a.ja, a.endungen) == ("apple", "mp4", "hevc", "/x", True, True, "webm")
