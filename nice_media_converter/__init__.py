"""Nice Media Converter: Videos ordnerweise verlustarm komprimieren und umwandeln (MKV, MP4, WebM; AV1, HEVC, VP9, H.264),
mit einer Live-Anzeige im Design des Strata-Monitors.

Der Kern (Suchen, Prüfen, ffmpeg steuern) braucht nur die Standardbibliothek und das Programm ffmpeg. Die Anzeige braucht
`rich` und `textual`; ohne sie läuft das Programm im Textmodus.
"""

__version__ = "0.2.0"

CREDITS = """\
Nice Media Converter {version}

Kodierung   FFmpeg (https://ffmpeg.org), wird als eigenes Programm aufgerufen, nicht mitgeliefert.
            LGPL 2.1+ bzw. GPL 2+, je nach Build. Darüber laufen die Encoder SVT-AV1, libaom,
            x265, x264, libvpx und libopus sowie der AAC-Encoder von FFmpeg, unter ihren eigenen Lizenzen.
Terminal-Design
            Strata (https://github.com/Niko1221/Strata), MIT, (c) 2026 Niko1221 and the Strata contributors:
            Kopfzeile, Statuszeile, Kacheln, Balken und Tabellen stammen aus seinem Terminal-Monitor.
Menü-Stil   OpenClaw (https://github.com/openclaw/openclaw): Vorbild für den Assistenten, Ablauf und
            Aussehen der Fragen wie in dessen Onboarding (dort mit @clack/prompts). Kein Code übernommen.
Zeichnen    Rich und Textual (https://github.com/Textualize), MIT, als Abhängigkeiten installiert.
"""
