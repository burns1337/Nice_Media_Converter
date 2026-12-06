"""Was in welchen Container passt und welche ffmpeg-Argumente daraus folgen. Reine Regeln, ohne ffmpeg aufzurufen."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

CONTAINERS = ("mkv", "mp4", "webm")
VIDEO_CODECS = ("av1", "hevc", "vp9", "h264", "copy")
AUDIO_MODES = ("auto", "kopieren", "opus", "aac")

# Encoder je Codec, der erste vorhandene wird genommen
ENCODERS = {"av1": ("libsvtav1", "libaom-av1"), "hevc": ("libx265",), "vp9": ("libvpx-vp9",), "h264": ("libx264",)}
# Standardwerte je Encoder: (CRF, Preset bzw. cpu-used). Ziel: kaum sichtbarer Verlust bei deutlich kleineren Dateien.
DEFAULTS = {"libsvtav1": (28, "5"), "libaom-av1": (28, "6"), "libx265": (22, "slow"), "libvpx-vp9": (31, "3"),
            "libx264": (18, "slow")}
LABELS = {"av1": "AV1", "hevc": "HEVC", "vp9": "VP9", "h264": "H.264", "copy": "Video kopiert"}

# Welche Videocodecs ein Container aufnimmt (None: alle)
VIDEO_IN = {"mkv": None, "mp4": {"h264", "hevc", "av1", "vp9", "mpeg4"}, "webm": {"vp8", "vp9", "av1"}}
# Tonformate, die bei --ton auto unverändert übernommen werden (None: alle außer unkomprimiertem PCM)
AUDIO_KEEP = {"mkv": None, "mp4": {"aac", "mp3", "ac3", "eac3", "alac"}, "webm": {"opus", "vorbis"}}
# Tonformate, die ein Container überhaupt sinnvoll aufnimmt (für --ton kopieren; Vorbis in MP4 spielen viele Player nicht)
AUDIO_HOLD = {"mkv": None, "mp4": {"aac", "mp3", "ac3", "eac3", "alac", "opus", "flac"}, "webm": {"opus", "vorbis"}}
TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}
SUB_TARGET = {"mp4": "mov_text", "webm": "webvtt"}   # mkv nimmt jedes Untertitelformat

EVEN = "crop=trunc(iw/2)*2:trunc(ih/2)*2:0:0"           # 4:2:0 braucht gerade Breite/Höhe: sonst 1 Pixel Rand weg
OPUS_LAYOUTS = "aformat=channel_layouts=7.1|5.1|stereo|mono"   # libopus nimmt z. B. 5.1(side) nur so an
TAG = "NICE_MEDIA_CONVERTER"                           # Metadaten-Eintrag, an dem eigene Ausgaben erkannt werden


def check(container: str, video: str, audio: str) -> str:
    """Fehlermeldung, wenn die Kombination nicht geht, sonst ""."""
    if container == "webm" and video in ("hevc", "h264"):
        return f"WebM nimmt nur AV1 und VP9 auf, kein {LABELS[video]}. Nimm --format mkv oder mp4."
    if container == "webm" and audio == "aac":
        return "WebM nimmt keinen AAC-Ton auf. Nimm --ton opus oder auto."
    return ""


@dataclass
class Settings:
    container: str = "mkv"
    video: str = "av1"
    encoder: str = "libsvtav1"   # leer bei video == "copy"
    crf: int = 28
    preset: str = "5"
    audio: str = "auto"
    compare: bool = False
    opus: bool = True            # libopus vorhanden
    hw: str = ""                 # Grafikkarte (/dev/dri/renderD128) statt Prozessor; der Encoder ist dann z. B. av1_vaapi

    @property
    def ext(self) -> str:
        return "." + self.container

    @property
    def label(self) -> str:
        if self.video == "copy":
            return f"{self.container.upper()} · Video kopiert"
        if self.hw:
            from .gpu import quality
            q = quality(self.video, self.crf)
            return f"{self.container.upper()} · {LABELS[self.video]} · Grafikkarte · {'QP' if q <= 51 else 'Q'} {q}"
        return f"{self.container.upper()} · {LABELS[self.video]} · CRF {self.crf} · Preset {self.preset}"


def settings_for(container: str, video: str, encoders: str, crf: Optional[int] = None, preset: Optional[str] = None,
                 audio: str = "auto", compare: bool = False, hw: str = "") -> Settings:
    """Settings mit dem ersten vorhandenen Encoder. `encoders` ist die Ausgabe von `ffmpeg -encoders`.
    Wirft ValueError mit einer verständlichen Meldung."""
    problem = check(container, video, audio)
    if problem:
        raise ValueError(problem)
    has = lambda name: f" {name} " in encoders   # noqa: E731
    opus = has("libopus")
    if not opus and (container == "webm" or audio == "opus"):
        raise ValueError("Dein ffmpeg hat keinen Opus-Encoder (libopus), WebM und --ton opus brauchen ihn.")
    if video == "copy":
        return Settings(container, video, "", 0, "", audio, False, opus)
    if hw:
        from .gpu import VAAPI
        if not has(VAAPI.get(video, "-")):
            raise ValueError(f"Dein ffmpeg hat keinen Grafikkarten-Encoder für {LABELS[video]} ({VAAPI.get(video, '-')}).")
        d_crf = DEFAULTS[ENCODERS[video][0]][0]
        return Settings(container, video, VAAPI[video], d_crf if crf is None else crf, "", audio, compare, opus, hw)
    for enc in ENCODERS[video]:
        if has(enc):
            d_crf, d_preset = DEFAULTS[enc]
            return Settings(container, video, enc, d_crf if crf is None else crf, preset or d_preset, audio, compare, opus)
    raise ValueError(f"Dein ffmpeg hat keinen {LABELS[video]}-Encoder ({', '.join(ENCODERS[video])}).")


def video_args(s: Settings, n: int) -> list[str]:
    """Argumente für den n-ten Videostream der Ausgabe."""
    v = f":v:{n}"
    crf, preset = str(s.crf), s.preset
    if s.hw:
        from .gpu import video_args as gpu_args
        args = gpu_args(s.video, s.crf, n, EVEN)
        if s.video == "hevc" and s.container == "mp4":
            args += [f"-tag{v}", "hvc1"]
        return args
    if s.encoder == "libsvtav1":
        args = [f"-c{v}", "libsvtav1", f"-preset{v}", preset, f"-crf{v}", crf, f"-pix_fmt{v}", "yuv420p10le"]
    elif s.encoder == "libaom-av1":
        args = [f"-c{v}", "libaom-av1", f"-crf{v}", crf, f"-b{v}", "0", f"-cpu-used{v}", preset, f"-row-mt{v}", "1",
                f"-pix_fmt{v}", "yuv420p10le"]
    elif s.encoder == "libx265":
        args = [f"-c{v}", "libx265", f"-preset{v}", preset, f"-crf{v}", crf, f"-pix_fmt{v}", "yuv420p10le",
                f"-x265-params{v}", "log-level=error"]
        if s.container == "mp4":
            args += [f"-tag{v}", "hvc1"]                # so spielen es auch Apple-Geräte ab
    elif s.encoder == "libvpx-vp9":
        args = [f"-c{v}", "libvpx-vp9", f"-crf{v}", crf, f"-b{v}", "0", f"-deadline{v}", "good", f"-cpu-used{v}", preset,
                f"-row-mt{v}", "1", f"-pix_fmt{v}", "yuv420p"]
    elif s.encoder == "libx264":
        args = [f"-c{v}", "libx264", f"-preset{v}", preset, f"-crf{v}", crf, f"-pix_fmt{v}", "yuv420p"]
    else:
        raise ValueError(f"unbekannter Encoder {s.encoder}")
    return args + [f"-filter{v}", EVEN]


def audio_target(codec: str, s: Settings) -> Optional[str]:
    """None: Ton unverändert kopieren; sonst der Encoder ("libopus" oder "aac").

    auto: übernehmen, was im Container überall abspielbar ist, sonst Opus (MKV, WebM) bzw. AAC (MP4); PCM wird immer kodiert.
    kopieren: übernehmen, was der Container aufnimmt (z. B. Opus in MP4). opus / aac: alles in dieses Format."""
    best = "aac" if s.container == "mp4" or not s.opus else "libopus"
    if s.audio == "opus":
        return None if codec == "opus" else "libopus"
    if s.audio == "aac":
        return None if codec == "aac" else "aac"
    if s.audio == "kopieren":
        hold = AUDIO_HOLD[s.container]
        return None if hold is None or codec in hold else best
    keep = AUDIO_KEEP[s.container]
    if codec.startswith("pcm_"):
        return best                                     # unkomprimierter Ton: lohnt sich immer
    return None if keep is None or codec in keep else best


@dataclass
class Plan:
    args: list[str] = field(default_factory=list)   # Ausgabe-Optionen, nach "-i quelle"
    pre: list[str] = field(default_factory=list)    # globale Optionen vor "-i" (z. B. die Grafikkarte öffnen)
    notes: list[str] = field(default_factory=list)  # was umgewandelt oder weggelassen wird
    error: str = ""                                 # geht nicht, mit Grund
    reencode: bool = False                          # Video wird neu kodiert (dann lohnt der SSIM-Vergleich)


def plan(streams: Sequence[dict], s: Settings, version: str = "") -> Plan:
    """Die ffmpeg-Ausgabeoptionen für eine Datei aus ihren Streams (ffprobe -show_streams)."""
    p = Plan()
    nv = na = ns = 0
    attachments = False
    name = s.container.upper()
    for st in streams:
        kind, codec = st.get("codec_type"), str(st.get("codec_name") or "?")
        src = ["-map", f"0:{st.get('index')}"]
        if kind == "video":
            if (st.get("disposition") or {}).get("attached_pic"):
                if s.container == "mkv":
                    p.args += src + [f"-c:v:{nv}", "copy"]
                    nv += 1
                else:
                    p.notes.append(f"Coverbild weggelassen (passt nicht in {name})")
                continue
            if s.video == "copy":
                allowed = VIDEO_IN[s.container]
                if allowed is not None and codec not in allowed:
                    p.error = (f"{codec.upper()}-Video passt nicht unverändert in {name}: "
                               f"in MKV umpacken (-f mkv) oder umwandeln (z. B. -c av1)")
                    return p
                p.args += src + [f"-c:v:{nv}", "copy"]
            else:
                p.args += src + video_args(s, nv)
                p.reencode = True
            nv += 1
        elif kind == "audio":
            target = audio_target(codec, s)
            p.args += src
            if target is None:
                p.args += [f"-c:a:{na}", "copy"]
            else:
                ch = int(st.get("channels") or 2)
                if target == "libopus":
                    p.args += [f"-c:a:{na}", "libopus", f"-b:a:{na}", f"{min(64 * ch, 512)}k", f"-filter:a:{na}", OPUS_LAYOUTS]
                else:
                    p.args += [f"-c:a:{na}", "aac", f"-b:a:{na}", f"{min(96 * ch, 640)}k"]
                p.notes.append(f"Ton {codec} → {'Opus' if target == 'libopus' else 'AAC'}")
            na += 1
        elif kind == "subtitle":
            if s.container == "mkv":
                p.args += src + [f"-c:s:{ns}", "copy"]
            elif codec in TEXT_SUBS:
                target = SUB_TARGET[s.container]
                p.args += src + [f"-c:s:{ns}", "copy" if codec == target else target]
                if codec != target:
                    p.notes.append(f"Untertitel {codec} → {target}")
            else:
                p.notes.append(f"Bild-Untertitel {codec} weggelassen (passt nicht in {name})")
                continue
            ns += 1
        elif kind == "attachment" and s.container == "mkv":
            p.args += src                               # z. B. Schriften für ASS-Untertitel
            attachments = True
    if nv == 0:
        p.error = "keine Videospur"
        return p
    if attachments:
        p.args += ["-c:t", "copy"]
    if p.reencode and s.hw:
        from .gpu import global_args
        p.pre = global_args(s.hw)
    p.args += ["-map_metadata", "0", "-map_chapters", "0", "-metadata", f"{TAG}={version or '1'}"]
    if s.container == "mp4":
        p.args += ["-movflags", "+faststart+use_metadata_tags"]
    return p
