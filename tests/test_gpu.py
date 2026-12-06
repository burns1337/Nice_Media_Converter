from nice_media_converter import gpu
from nice_media_converter.core import matches
from nice_media_converter.formats import plan, settings_for

ALL = " libsvtav1 libx265 libx264 libvpx-vp9 libopus aac av1_vaapi hevc_vaapi h264_vaapi vp9_vaapi "


def opts(args, key):
    return args[args.index(key) + 1] if key in args else None


def test_quality_keeps_the_quantizer_of_the_crf():
    assert gpu.quality("av1", 28) == 112 and gpu.quality("hevc", 22) == 22 and gpu.quality("h264", 99) == 51


def test_plan_uploads_to_the_card_and_opens_it_before_the_input():
    st = settings_for("mkv", "av1", ALL, hw="/dev/dri/renderD128")
    assert st.encoder == "av1_vaapi" and "Grafikkarte" in st.label and "Q 112" in st.label
    p = plan([{"index": 0, "codec_type": "video", "codec_name": "vp9"},
              {"index": 1, "codec_type": "audio", "codec_name": "opus", "channels": 2}], st)
    assert p.pre == ["-init_hw_device", "vaapi=nmc:/dev/dri/renderD128", "-filter_hw_device", "nmc"]
    assert opts(p.args, "-c:v:0") == "av1_vaapi" and opts(p.args, "-rc_mode:v:0") == "CQP"
    assert opts(p.args, "-filter:v:0").endswith("format=p010,hwupload")


def test_hevc_on_the_card_in_mp4_gets_the_apple_tag_and_h264_stays_8_bit():
    hevc = plan([{"index": 0, "codec_type": "video", "codec_name": "vp9"}], settings_for("mp4", "hevc", ALL, hw="/dev/x"))
    assert opts(hevc.args, "-tag:v:0") == "hvc1"
    h264 = plan([{"index": 0, "codec_type": "video", "codec_name": "vp9"}], settings_for("mp4", "h264", ALL, hw="/dev/x"))
    assert "format=nv12" in opts(h264.args, "-filter:v:0")


def test_copy_never_opens_the_card():
    p = plan([{"index": 0, "codec_type": "video", "codec_name": "vp9"}], settings_for("mkv", "copy", ALL, hw="/dev/x"))
    assert p.pre == []


def test_missing_gpu_encoder_is_explained():
    import pytest
    with pytest.raises(ValueError, match="Grafikkarten-Encoder"):
        settings_for("mkv", "av1", " libsvtav1 libopus aac ", hw="/dev/x")


def test_fedora_hint_for_h264():
    assert "freeworld" in gpu.hint("h264", "Fehler") or "keine Grafikkarte" in gpu.hint("h264", "Fehler")


def test_patterns_for_only():
    assert matches("Woche 1/a.webm", ["Woche 1/*"]) and matches("Woche 1/Tag 2/b.webm", ["Woche 1/*"])
    assert matches("Woche 1/a.webm", ["Woche 1"]) and matches("lose.webm", ["lose.webm"])
    assert not matches("Woche 10/a.webm", ["Woche 1/*"]) and not matches("Woche 2/a.webm", ["Woche 1"])
    assert matches("x/clip.webm", ["*.webm"])
