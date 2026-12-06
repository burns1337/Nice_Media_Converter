import pytest

from nice_media_converter.formats import Settings, audio_target, check, plan, settings_for

ALL = " libsvtav1 libaom-av1 libx265 libvpx-vp9 libx264 libopus aac "


def v(index=0, codec="vp9", **extra):
    return {"index": index, "codec_type": "video", "codec_name": codec, **extra}


def a(index=1, codec="opus", channels=2):
    return {"index": index, "codec_type": "audio", "codec_name": codec, "channels": channels}


def s(index, codec):
    return {"index": index, "codec_type": "subtitle", "codec_name": codec}


def opts(args, key):
    """Der Wert hinter einer Option, z. B. opts(args, "-c:a:0")."""
    return args[args.index(key) + 1] if key in args else None


def test_settings_pick_first_available_encoder_and_defaults():
    st = settings_for("mkv", "av1", ALL)
    assert (st.encoder, st.crf, st.preset) == ("libsvtav1", 28, "5")
    st = settings_for("mkv", "av1", " libaom-av1 libopus aac ")
    assert st.encoder == "libaom-av1"
    st = settings_for("mp4", "hevc", ALL, crf=20, preset="medium")
    assert (st.encoder, st.crf, st.preset, st.label) == ("libx265", 20, "medium", "MP4 · HEVC · CRF 20 · Preset medium")


def test_settings_explain_what_is_missing():
    with pytest.raises(ValueError, match="H.264-Encoder"):
        settings_for("mp4", "h264", " libsvtav1 aac ")
    with pytest.raises(ValueError, match="libopus"):
        settings_for("webm", "av1", " libsvtav1 aac ")


@pytest.mark.parametrize("container,video,audio,ok", [
    ("webm", "hevc", "auto", False), ("webm", "h264", "auto", False), ("webm", "av1", "aac", False),
    ("webm", "vp9", "opus", True), ("mp4", "h264", "aac", True), ("mkv", "hevc", "opus", True)])
def test_container_combinations(container, video, audio, ok):
    assert (check(container, video, audio) == "") is ok


def test_mkv_reencodes_video_and_keeps_everything_else():
    st = settings_for("mkv", "av1", ALL)
    p = plan([v(), a(), s(2, "ass"), {"index": 3, "codec_type": "attachment", "codec_name": "ttf"}], st, "9")
    assert p.error == "" and p.reencode
    assert opts(p.args, "-c:v:0") == "libsvtav1" and opts(p.args, "-pix_fmt:v:0") == "yuv420p10le"
    assert opts(p.args, "-filter:v:0").startswith("crop=")
    assert opts(p.args, "-c:a:0") == "copy" and opts(p.args, "-c:s:0") == "copy" and opts(p.args, "-c:t") == "copy"
    assert "NICE_MEDIA_CONVERTER=9" in p.args and p.notes == []


def test_mp4_converts_audio_and_text_subtitles_and_drops_bitmap_subtitles():
    st = settings_for("mp4", "hevc", ALL)
    p = plan([v(), a(codec="vorbis"), s(2, "subrip"), s(3, "hdmv_pgs_subtitle")], st)
    assert opts(p.args, "-tag:v:0") == "hvc1"
    assert opts(p.args, "-c:a:0") == "aac" and opts(p.args, "-b:a:0") == "192k"
    assert opts(p.args, "-c:s:0") == "mov_text" and "-c:s:1" not in p.args
    assert "0:3" not in p.args
    assert any("weggelassen" in n for n in p.notes)
    assert opts(p.args, "-movflags") == "+faststart+use_metadata_tags"


def test_webm_uses_opus_and_webvtt():
    st = settings_for("webm", "vp9", ALL)
    p = plan([v(codec="h264"), a(codec="aac", channels=6), s(2, "subrip")], st)
    assert opts(p.args, "-c:v:0") == "libvpx-vp9" and opts(p.args, "-b:v:0") == "0"
    assert opts(p.args, "-c:a:0") == "libopus" and opts(p.args, "-b:a:0") == "384k"
    assert "aformat" in opts(p.args, "-filter:a:0")          # 5.1(side) geht sonst nicht durch libopus
    assert opts(p.args, "-c:s:0") == "webvtt"


def test_cover_art_is_kept_in_mkv_only():
    cover = v(index=2, codec="mjpeg", disposition={"attached_pic": 1})
    mkv = plan([v(), a(), cover], settings_for("mkv", "av1", ALL))
    assert opts(mkv.args, "-c:v:1") == "copy" and "-filter:v:1" not in mkv.args
    mp4 = plan([v(), a(), cover], settings_for("mp4", "av1", ALL))
    assert "0:2" not in mp4.args and any("Coverbild" in n for n in mp4.notes)


def test_copy_mode_refuses_codecs_the_container_cannot_hold():
    st = settings_for("mp4", "copy", ALL, audio="kopieren")
    assert "VP8" in plan([v(codec="vp8"), a()], st).error
    p = plan([v(codec="vp9"), a()], st)
    assert p.error == "" and not p.reencode and opts(p.args, "-c:v:0") == "copy" and opts(p.args, "-c:a:0") == "copy"


def test_no_video_is_an_error():
    assert plan([a()], settings_for("mkv", "av1", ALL)).error == "keine Videospur"


@pytest.mark.parametrize("container,mode,codec,expected", [
    ("mkv", "auto", "aac", None), ("mkv", "auto", "pcm_s16le", "libopus"), ("mp4", "auto", "opus", "aac"),
    ("mp4", "auto", "aac", None), ("mp4", "kopieren", "opus", None), ("mp4", "kopieren", "vorbis", "aac"),
    ("webm", "auto", "vorbis", None), ("webm", "auto", "mp3", "libopus"), ("mkv", "opus", "opus", None),
    ("mkv", "aac", "opus", "aac")])
def test_audio_rules(container, mode, codec, expected):
    assert audio_target(codec, Settings(container=container, audio=mode)) == expected


def test_without_libopus_mkv_falls_back_to_aac():
    assert audio_target("pcm_s16le", Settings(container="mkv", opus=False)) == "aac"
