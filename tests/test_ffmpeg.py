"""Echte Läufe mit ffmpeg an kleinen Testvideos. Ohne ffmpeg werden sie übersprungen."""

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from nice_media_converter import core
from nice_media_converter.cli import main
from nice_media_converter.core import Converter, ffmpeg_encoders
from nice_media_converter.formats import settings_for

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg fehlt")
FAST = {"libsvtav1": "12", "libaom-av1": "8", "libx265": "ultrafast", "libx264": "ultrafast", "libvpx-vp9": "8"}


def make(path: Path, *args: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, str(path)], check=True)
    return path


def streams(path: Path) -> list:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,codec_type,width,height",
                          "-of", "json", str(path)], capture_output=True, text=True).stdout
    return [(s["codec_type"], s["codec_name"]) for s in json.loads(out)["streams"]]


@pytest.fixture(scope="module")
def source(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("quelle") / "Videos"
    srt = root.parent / "s.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHallo\n")
    lavfi = ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=2", "-f", "lavfi", "-i", "sine=duration=2"]
    make(root / "Kurs 1/clip.webm", *lavfi, "-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus")
    make(root / "Kurs 2/Woche A/mit untertitel.mkv", *lavfi, "-i", str(srt), "-map", "0", "-map", "1", "-map", "2",
         "-c:v", "libx264", "-c:a", "aac", "-c:s", "srt")
    make(root / "ungerade.webm", "-f", "lavfi", "-i", "testsrc2=size=322x242:rate=25:duration=1,crop=321:241:0:0,format=yuv444p",
         "-c:v", "libvpx-vp9", "-deadline", "realtime")
    make(root / "browser.webm", *lavfi, "-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus", "-f", "webm")
    (root / "kaputt.webm").write_bytes(b"\x00" * 5000)
    return root


def run(root: Path, out: Path, container: str, video: str, mode: str = "spiegel", compare: bool = False) -> Converter:
    enc = ffmpeg_encoders()
    st = settings_for(container, video, enc, audio="auto", compare=compare)
    st.preset = FAST.get(st.encoder, st.preset)
    c = Converter(root, out, mode, {"webm", "mkv"}, False, st)
    c.start()
    c.wait(300)
    return c


def by_name(c: Converter) -> dict:
    return {j.rel: j for j in c.jobs}


@pytest.mark.parametrize("container,video,expect_video,expect_audio,expect_subs", [
    ("mkv", "av1", "av1", {"opus", "aac"}, "subrip"),
    ("mp4", "av1", "av1", {"aac"}, "mov_text"),
    ("mp4", "hevc", "hevc", {"aac"}, "mov_text"),
    ("webm", "vp9", "vp9", {"opus"}, "webvtt")])
def test_convert_mirror(source, tmp_path, container, video, expect_video, expect_audio, expect_subs):
    if not any(f" {e} " in ffmpeg_encoders() for e in {"av1": ["libsvtav1", "libaom-av1"], "hevc": ["libx265"],
                                                         "vp9": ["libvpx-vp9"]}[video]):
        pytest.skip(f"kein {video}-Encoder")
    out = tmp_path / "out"
    c = run(source, out, container, video)
    jobs = by_name(c)
    assert jobs["kaputt.webm"].status == core.FAIL
    sub = out / f"Kurs 2/Woche A/mit untertitel.{container}"
    assert sub.exists() and jobs["Kurs 2/Woche A/mit untertitel.mkv"].status in (core.DONE, core.BIGGER)
    kinds = streams(sub)
    assert ("video", expect_video) in kinds and ("subtitle", expect_subs) in kinds
    assert {codec for kind, codec in kinds if kind == "audio"} <= expect_audio
    assert (out / f"Kurs 1/clip.{container}").exists() and (out / f"browser.{container}").exists()
    assert not list(out.rglob("*.unfertig.*"))
    assert core.is_ours(sub)
    # Änderungsdatum des Originals übernommen
    assert abs(sub.stat().st_mtime - (source / "Kurs 2/Woche A/mit untertitel.mkv").stat().st_mtime) < 1


def test_odd_size_browser_recording_and_compare(source, tmp_path):
    c = run(source, tmp_path / "out", "mkv", "av1", compare=True)
    jobs = by_name(c)
    assert jobs["ungerade.webm"].status in (core.DONE, core.BIGGER)
    w, h = [int(x) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                             "stream=width,height", "-of", "csv=p=0", str(tmp_path / "out/ungerade.mkv")],
                                            capture_output=True, text=True).stdout.strip().split(",")]
    assert (w, h) == (320, 240)
    assert jobs["browser.webm"].duration and abs(jobs["browser.webm"].duration - 2) < 0.5   # Länge trotz fehlendem Kopf
    assert all(j.ssim and j.ssim > 0.9 for j in jobs.values() if j.status in (core.DONE, core.BIGGER))


def test_second_run_skips_everything(source, tmp_path):
    out = tmp_path / "out"
    run(source, out, "mkv", "av1")
    again = run(source, out, "mkv", "av1")
    assert {j.status for j in again.jobs} <= {core.EXISTS, core.FAIL}


def test_side_by_side_twice_does_not_reencode_own_outputs(source, tmp_path):
    root = tmp_path / "Videos"
    shutil.copytree(source, root)
    run(root, None, "mkv", "av1", mode="daneben")
    assert (root / "Kurs 1/clip.mkv").exists()
    assert (root / "Kurs 2/Woche A/mit untertitel.komprimiert.mkv").exists()
    again = run(root, None, "mkv", "av1", mode="daneben")
    statuses = {j.rel: j.status for j in again.jobs}
    assert statuses["Kurs 1/clip.mkv"] == core.OWN and statuses["Kurs 1/clip.webm"] == core.EXISTS
    assert core.RUN not in statuses.values() and core.DONE not in statuses.values()


def test_stop_deletes_the_unfinished_file(tmp_path):
    long = make(tmp_path / "Videos/lang.webm", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=20",
                "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8")
    st = settings_for("mkv", "av1", ffmpeg_encoders(), preset="4")
    c = Converter(long.parent, tmp_path / "out", "spiegel", {"webm"}, False, st)
    c.start()
    for _ in range(200):
        if c.current is not None and c.current.position > 0:
            break
        time.sleep(0.1)
    c.stop()
    c.wait(30)
    assert c.aborted and by_name(c)["lang.webm"].status == core.STOP
    assert not list((tmp_path / "out").rglob("*.mkv"))


def test_command_line_end_to_end(source, tmp_path, capsys):
    code = main([str(source), "-z", str(tmp_path / "out"), "-p", "kompatibel", "--preset", "ultrafast", "-y",
                 "--anzeige", "text", "--keine-meldung"])
    out = capsys.readouterr().out
    assert code == 1                                   # die kaputte Datei
    assert "Fehler: kaputt.webm" in out and "umgewandelt" in out
    assert ("video", "h264") in streams(tmp_path / "out/Kurs 1/clip.mp4")
