"""Grafikkarten über VAAPI (Linux: AMD mit Mesa, Intel). Nur Standardbibliothek.

VAAPI ist die Schnittstelle, über die ffmpeg unter Linux die Video-Einheit von AMD- (z. B. RX 7900 XTX: H.264, HEVC, AV1)
und Intel-Karten nutzt. Ob ein Encoder wirklich läuft, hängt von Treiber und ffmpeg-Build ab; deshalb wird jeder vor der
Nutzung mit einem Probe-Encode von einem Bruchteil einer Sekunde geprüft.
"""

from __future__ import annotations

import functools
import glob
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional

VENDORS = {"0x1002": "AMD", "0x8086": "Intel", "0x10de": "NVIDIA"}
VAAPI = {"av1": "av1_vaapi", "hevc": "hevc_vaapi", "h264": "h264_vaapi", "vp9": "vp9_vaapi"}
TEN_BIT = {"av1", "hevc"}                 # diese Codecs kodiert die Karte in 10 Bit (p010), H.264/VP9 in 8 Bit


@dataclass(frozen=True)
class Device:
    path: str                             # /dev/dri/renderD128
    vendor: str                           # AMD, Intel, NVIDIA oder ""
    name: str                             # z. B. "Navi 31 [Radeon RX 7900 XT/7900 XTX]" oder "AMD-Grafikkarte"

    @property
    def label(self) -> str:
        return self.name or (f"{self.vendor}-Grafikkarte" if self.vendor else "Grafikkarte")


def _read(path: str) -> str:
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def _pci_name(sys_device: str) -> str:
    """Name aus lspci, wenn vorhanden (pciutils); sonst leer."""
    slot = os.path.basename(os.path.realpath(sys_device))
    if not shutil.which("lspci") or ":" not in slot:
        return ""
    try:
        out = subprocess.run(["lspci", "-mm", "-s", slot], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    parts = [p.strip('"') for p in out.strip().split('" "')]
    return parts[2] if len(parts) > 2 else ""


def devices() -> list:
    """Alle Render-Knoten (/dev/dri/renderD*), die ffmpeg über VAAPI ansprechen kann."""
    found = []
    for node in sorted(glob.glob("/dev/dri/renderD*")):
        sys_device = f"/sys/class/drm/{os.path.basename(node)}/device"
        vendor = VENDORS.get(_read(f"{sys_device}/vendor"), "")
        if vendor == "NVIDIA":                # NVIDIA kodiert über NVENC, nicht über VAAPI
            continue
        found.append(Device(node, vendor, _pci_name(sys_device)))
    return found


@functools.lru_cache(maxsize=None)
def works(device: str, codec: str) -> tuple:
    """(läuft, Grund): kodiert die Karte diesen Codec wirklich? Ein Probe-Encode von 0,4 s Testbild."""
    encoder = VAAPI.get(codec)
    if not encoder:
        return False, "kein Grafikkarten-Encoder für diesen Codec"
    fmt = "p010" if codec in TEN_BIT else "nv12"
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-init_hw_device", f"vaapi=nmc:{device}",
           "-filter_hw_device", "nmc", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=0.4",
           "-vf", f"format={fmt},hwupload", "-c:v", encoder, "-rc_mode", "CQP", "-global_quality", "30", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    if r.returncode == 0:
        return True, ""
    last = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"Exit-Code {r.returncode}"
    return False, last


def best(codec: str) -> Optional[Device]:
    """Die erste Karte, die den Codec kodieren kann."""
    for dev in devices():
        if works(dev.path, codec)[0]:
            return dev
    return None


def quality(codec: str, crf: int) -> int:
    """Gleiche Quantisierung wie die CRF-Stufe der Software-Encoder: AV1/VP9 0-255, HEVC/H.264 0-51.

    Die Karte erreicht damit etwa dieselbe Bildqualität, braucht aber mehr Bits als ein langsamer Software-Encoder.
    """
    return max(1, min(255, crf * 4)) if codec in ("av1", "vp9") else max(1, min(51, crf))


def video_args(codec: str, crf: int, n: int, crop: str) -> list:
    """Argumente für den n-ten Videostream der Ausgabe: Bild auf die Karte laden und dort kodieren."""
    v = f":v:{n}"
    fmt = "p010" if codec in TEN_BIT else "nv12"
    return [f"-c{v}", VAAPI[codec], f"-rc_mode{v}", "CQP", f"-global_quality{v}", str(quality(codec, crf)),
            f"-filter{v}", f"{crop},format={fmt},hwupload"]


def global_args(device: str) -> list:
    """Vor -i: die Karte öffnen und den Filtern zuweisen."""
    return ["-init_hw_device", f"vaapi=nmc:{device}", "-filter_hw_device", "nmc"]


def hint(codec: str, reason: str) -> str:
    """Was der Nutzer tun kann, wenn die Karte nicht kodiert."""
    tips = []
    if not glob.glob("/dev/dri/renderD*"):
        tips.append("keine Grafikkarte unter /dev/dri gefunden")
    elif codec in ("h264", "hevc"):
        tips.append("Fedora liefert Mesa ohne H.264/HEVC-Encoder: sudo dnf swap mesa-va-drivers mesa-va-drivers-freeworld "
                    "(RPM Fusion)")
    tips.append("prüfen mit: vainfo (Paket libva-utils) und nmc --pruefen")
    return f"{reason}. " + "; ".join(tips)
