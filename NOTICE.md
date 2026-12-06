# Credits, Herkunft und Lizenzen

Nice Media Converter steht unter der MIT-Lizenz (siehe [LICENSE](LICENSE)). Diese Datei nennt, worauf er aufbaut.

## FFmpeg

Die eigentliche Arbeit macht [FFmpeg](https://ffmpeg.org): Nice Media Converter ruft `ffmpeg` und `ffprobe` als
eigenständige Programme auf. FFmpeg ist nicht Teil dieses Repos und wird nicht mitgeliefert; es wird vom Betriebssystem
installiert. FFmpeg steht unter der LGPL 2.1 oder später, Builds mit GPL-Komponenten (z. B. x264, x265) unter der GPL 2
oder später. Die über FFmpeg genutzten Encoder SVT-AV1, libaom, x265, x264, libvpx, libopus und der AAC-Encoder von
FFmpeg stehen unter ihren eigenen Lizenzen. FFmpeg ist eine Marke von Fabrice Bellard, dem Gründer des FFmpeg-Projekts.

Für H.264 und HEVC gibt es Patentpools. Ob für die eigene Nutzung Lizenzen nötig sind, hängt von Land und Zweck ab;
Nice Media Converter liefert keine Encoder mit. AV1, VP9 und Opus sind lizenzgebührenfrei.

## Terminal-Design: Strata

Die Anzeige hat das Design des Terminal-Monitors von [Strata](https://github.com/Niko1221/Strata)
(MIT-Lizenz, Copyright (c) 2026 Niko1221 and the Strata contributors). Teile des Codes in `nice_media_converter/ui/`
stammen daraus und wurden angepasst (vom Strata-Server gelöst, eigenes Datenmodell, deutsche Texte):

| Datei | Ursprung in Strata (Stand Commit `870aedd`) |
| --- | --- |
| `ui/render.py` (Kopfzeile, Statuszeile, Kacheln, Balken und Tabelle) | `terminal/strata_cli/overview.py` |
| `ui/widgets.py` (Sparkline, Balken, Kachel) | `terminal/strata_cli/overview.py` |
| `ui/nav.py` (Ansichten-Leiste) | `terminal/strata_cli/nav.py` |
| `ui/app.py` (interaktive Shell, Tasten, Themes, Filter) | `terminal/strata_cli/monitor.py` |
| `ui/theme.py` (Farben, Glyphen) | `terminal/strata_cli/overview.py`, `terminal/strata_cli/monitor.py` |

Diese Dateien tragen einen Hinweis im Kopf; die Lizenz von Strata liegt unter `nice_media_converter/ui/LICENSE-STRATA`
und wird mit dem Paket ausgeliefert. `ui/model.py` und `ui/chart.py` stammen nicht aus Strata.

## Menü-Stil: OpenClaw

Der Assistent (`nmc` ohne Ordner) folgt dem Vorbild des Onboardings von [OpenClaw](https://github.com/openclaw/openclaw),
das mit [@clack/prompts](https://github.com/bombshell-dev/clack) gebaut ist: Schnellstart oder eigene Einstellungen,
Hinweisboxen, Auswahllisten mit Empfehlung, Zusammenfassung am Ende. Übernommen sind Ablauf und Aussehen; der Code in
`prompts.py` und `wizard.py` ist eigener, es wurde kein Code von OpenClaw oder @clack/prompts kopiert.

## Rich und Textual

[Rich](https://github.com/Textualize/rich) und [Textual](https://github.com/Textualize/textual) (MIT, Textualize)
zeichnen die Anzeige. Sie werden als Pakete von PyPI installiert und sind nicht in diesem Repo enthalten.
