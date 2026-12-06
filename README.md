# Nice Media Converter

Videos ordnerweise **verlustarm komprimieren und umwandeln**: alle WebM- und MKV-Dateien eines Ordners samt Unterordnern,
nach MKV, MP4 oder WebM, mit AV1, HEVC, VP9 oder H.264. Dazu eine Live-Anzeige im Design des
Terminal-Monitors von [Strata](https://github.com/Niko1221/Strata) mit
Fortschritt, Status, Tempo und Ersparnis. Die Kodierung übernimmt [FFmpeg](https://ffmpeg.org).

<p align="center">
  <img src="docs/uebersicht.png" width="860" alt="Übersicht: Ablauf mit Gesamtfortschritt und Restzeit, Kacheln für Datei, Tempo, Ersparnis und Restzeit, Balken für Gesamt, Datei, Neu/Alt und freien Platz, daneben die Dateiliste">
</p>

- **Die Originale bleiben unberührt.** Die Ergebnisse landen standardmäßig in einem Spiegel-Ordner mit derselben Ordnerstruktur.
- **Kaum sichtbarer Verlust:** Video wird neu kodiert (Standard: AV1 in 10 Bit). Ton und Untertitel werden 1:1 übernommen,
  soweit der Container sie aufnimmt, sonst passend umgewandelt.
- **Unterbrechen ist kein Problem:** Fertiges wird beim nächsten Lauf übersprungen, ein Abbruch löscht nur die halbfertige Datei.
- **Eigenständig:** Außer FFmpeg braucht es nur `rich` und `textual` von PyPI. Ohne die beiden läuft es im Textmodus.

## Installation

FFmpeg muss installiert sein:

```bash
sudo apt install ffmpeg
```

```bash
sudo dnf install ffmpeg-free
```

Am einfachsten mit [pipx](https://pipx.pypa.io): Das Programm bekommt eine eigene Umgebung und den Befehl `nmc`.

```bash
pipx install git+https://github.com/Willroy994/Nice_Media_Converter
```

Oder aus dem geklonten Repo in einer eigenen Umgebung:

```bash
git clone https://github.com/Willroy994/Nice_Media_Converter && cd Nice_Media_Converter
```

```bash
python3 -m venv .venv && .venv/bin/pip install -e . && .venv/bin/nmc --pruefen
```

`nmc --pruefen` zeigt, ob FFmpeg und die Encoder da sind.

## Einstieg: der Assistent

Einfach `nmc` ohne weitere Angaben starten. Ein Assistent nach dem Vorbild des Onboardings von
[OpenClaw](https://github.com/openclaw/openclaw) führt durch alles:

```bash
nmc
```

1. **Wie möchtest du starten?** `Schnellstart (empfohlen)`, `Eigene Einstellungen` oder `Wie letztes Mal`.
2. **Welcher Ordner?** Eingesteckte Laufwerke (z. B. `Laufwerk USB-STICK`) stehen oben, dazu Videos, Downloads und
   „Anderer Ordner …“ mit Tab-Ergänzung für Pfade. Danach zeigt er, was er gefunden hat: Anzahl, Größe, Typen, Ordner.
3. Beim **Schnellstart** war's das schon. Mit **eigenen Einstellungen** folgen: Dateitypen, welche Videos (alle, nach
   Ordnern oder einzeln abhaken), wofür (kleinste Dateien, läuft überall, Apple, Web, …), Prozessor oder Grafikkarte,
   wohin mit den Ergebnissen und ob die Bildqualität gemessen werden soll.
4. Eine **Zusammenfassung** mit dem Befehl, der genau diesen Lauf wieder startet, dann **Jetzt starten?**

<p align="center">
  <img src="docs/assistent.png" width="640" alt="Der Assistent: gewählter Ordner, gefundene Videos, Auswahl nach Ordnern, Zweck, Ablage, Zusammenfassung und der Befehl für das nächste Mal">
</p>

Pfeiltasten wählen, Leertaste hakt an (`a` alle), Enter bestätigt, Esc bricht ab, ohne etwas zu verändern. `nmc -a`
startet den Assistenten ausdrücklich. Ohne Terminal (z. B. in Skripten) zeigt `nmc` stattdessen eine kurze Hilfe.

## Direkt per Befehl

Erst ansehen, welche Datei wohin käme (es wird nichts umgewandelt):

```bash
nmc /run/media/$USER/USB-STICK/Urlaub -l
```

Dann umwandeln. Vor dem Start zeigt `nmc` Quelle, Ziel, Format, Menge und freien Platz und fragt einmal nach:

```bash
nmc /run/media/$USER/USB-STICK/Urlaub
```

```
/run/media/…/USB-STICK/Urlaub/Tag 1/Strand.webm
/run/media/…/USB-STICK/Urlaub_komprimiert/Tag 1/Strand.mkv
```

Ohne Argumente zeigt `nmc` eine kurze Hilfe mit Beispielen, `nmc -h` alle Optionen.

## Profile

Ein Profil setzt Format, Codec und Qualität auf einmal; einzelne Optionen wie `-f`, `-c` oder `--crf` gehen trotzdem vor.

| Profil | Ergebnis | Wofür |
| --- | --- | --- |
| `klein` (Standard) | MKV, AV1, CRF 28, Ton übernommen | kleinste Dateien, kaum sichtbarer Verlust |
| `beste` | MKV, AV1, CRF 22, Preset 4 | noch weniger Verlust, größer und langsamer |
| `schnell` | MKV, AV1, CRF 30, Preset 8 | deutlich schneller, etwas größer |
| `kompatibel` | MP4, H.264, AAC | läuft auf praktisch jedem Gerät |
| `apple` | MP4, HEVC (`hvc1`), AAC | iPhone, Mac, Apple TV, viele Fernseher |
| `web` | WebM, AV1, Opus | Browser und Webseiten |
| `turbo` | MKV, AV1 auf der Grafikkarte | viel schneller, Dateien größer (siehe unten) |
| `umpacken` | MP4, Video und Ton unverändert | nur den Container wechseln: verlustfrei, aber nicht kleiner |

```bash
nmc ~/Videos -p kompatibel
```

```bash
nmc ~/Videos -f mp4 -c av1
```

## Formate

| `-f` | Video (`-c`) | Ton bei `--ton auto` | Untertitel |
| --- | --- | --- | --- |
| `mkv` | `av1` `hevc` `vp9` `h264` `copy` | alles übernommen, unkomprimiertes PCM → Opus | alle übernommen |
| `mp4` | `av1` `hevc` `vp9` `h264` `copy` | AAC, MP3, AC-3, E-AC-3, ALAC übernommen, sonst → AAC | Text → `mov_text`, Bild-Untertitel entfallen |
| `webm` | `av1` `vp9` `copy` | Opus, Vorbis übernommen, sonst → Opus | Text → WebVTT, Bild-Untertitel entfallen |

| Codec | Encoder | Standard | Hinweis |
| --- | --- | --- | --- |
| `av1` | SVT-AV1 (sonst libaom) | CRF 28, Preset 5, 10 Bit | kleinste Dateien; neuere Geräte |
| `hevc` | x265 | CRF 22, slow, 10 Bit | in MP4 mit `hvc1` für Apple |
| `vp9` | libvpx | CRF 31, cpu-used 3, 8 Bit | gut für WebM |
| `h264` | x264 | CRF 18, slow, 8 Bit | läuft überall, größer |
| `copy` | – | – | nicht neu kodieren, nur umpacken |

`--crf` steuert die Qualität (kleiner = besser und größer), `--preset` das Tempo. `--ton` wählt den Ton:
`auto` (Standard), `kopieren` (möglichst unverändert, z. B. Opus in MP4), `opus` oder `aac`.
Weitere Endungen nimmt `-e` auf, z. B. `-e webm,mkv,mp4,mov`.

## Ablage

| `--ablage` | Ergebnis |
| --- | --- |
| `spiegel` (Standard) | `<quelle>_komprimiert/` neben der Quelle, gleiche Unterordner; mit `-z ORDNER` an einen anderen Ort |
| `daneben` | `clip.mkv` neben `clip.webm`; würde das eine Quelle überschreiben, heißt es `clip.komprimiert.mkv` |
| `unterordner` | `<ordner>/komprimiert/clip.mkv` in jedem Ordner |

Jede Ausgabe trägt einen Metadaten-Eintrag `NICE_MEDIA_CONVERTER`. So erkennt `nmc` bei `--ablage daneben` seine
eigenen Ergebnisse wieder und wandelt sie nicht noch einmal um. Versteckte Ordner wie `.cache` werden ausgelassen,
außer mit `--versteckte`.

## Anzeige

Im Terminal startet die interaktive Anzeige mit vier Ansichten:

| Taste | Wirkung |
| --- | --- |
| `1` Übersicht | Ablauf mit Gesamtfortschritt und Restzeit, Kacheln für Datei, Tempo (fps, Echtzeit-Faktor), Ersparnis und Restzeit, Balken, Dateiliste |
| `2` Dateien | alle Dateien mit Länge, alter und neuer Größe, Ersparnis, SSIM, Fortschritt und Kodierzeit |
| `3` Tempo | Verlaufsdiagramme für Bilder pro Sekunde, Echtzeit-Faktor und CPU-Last; Tempo je fertiger Datei |
| `4` Protokoll | fertige Dateien, Umwandlungen von Ton und Untertiteln, Warnungen, Fehler |
| `←` `→` | Ansicht wechseln |
| `/` | Liste filtern (Enter übernimmt, Esc löscht) |
| `Leertaste` | Anzeige einfrieren, die Arbeit läuft weiter |
| `t` | Theme: terminal → dark → light |
| `q` | beenden; solange noch gearbeitet wird, fragt `q` einmal nach |

<p align="center">
  <img src="docs/tempo.png" width="860" alt="Tempo-Ansicht: Verlaufsdiagramme für Bilder pro Sekunde, Echtzeit-Faktor und CPU-Last, darunter die fertigen Dateien mit Tempo">
</p>

Nach dem Ende bleibt das letzte Bild mit einer Zusammenfassung im Terminal stehen. Ist `notify-send` da, meldet sich
`nmc` auch auf dem Desktop (abschalten mit `--keine-meldung`).

`--anzeige live` zeigt dieselbe Anzeige ohne Tasten (das passiert auch, wenn `textual` fehlt), `--anzeige text` nur
Textzeilen, z. B. für Logs oder `nohup`. Ohne Terminal wird automatisch der Textmodus genommen.

## Grafikkarte

Mit `--gpu` (oder Profil `turbo`, oder im Assistenten „Womit umwandeln?“) kodiert die Video-Einheit der Grafikkarte statt
des Prozessors. Unter Linux geht das über **VAAPI**: AMD-Karten mit dem Mesa-Treiber, z. B. die **Radeon RX 7900 XTX**
(H.264, HEVC und AV1, auch in 10 Bit), und Intel-Grafik. NVIDIA (NVENC) wird noch nicht unterstützt.

```bash
nmc ~/Videos --gpu
```

```bash
nmc ~/Videos -p apple --gpu
```

`nmc` prüft jede Karte vorher mit einem Probe-Encode von einem Bruchteil einer Sekunde und nimmt sie nur, wenn er klappt.
`nmc --pruefen` zeigt, welche Codecs deine Karte kann. Die Qualitätsstufe entspricht der von `--crf` (gleiche
Quantisierung), die Bildqualität ist also ähnlich.

Was man wissen sollte:

- **Tempo:** Die Karte schafft bei 1080p meist mehrere hundert Bilder pro Sekunde, oft 5- bis 10-mal schneller als
  SVT-AV1 mit Preset 5 auf dem Prozessor. Das Dekodieren der Quelle läuft weiter auf dem Prozessor.
- **Größe:** Hardware-Encoder sind auf Tempo gebaut und lassen aufwendige Suchen weg. Bei gleicher Qualität werden die
  Dateien typischerweise 20–50 % größer als mit dem Prozessor. Wer vor allem Platz sparen will, nimmt den Prozessor.
- **Fedora:** Die Mesa-Pakete von Fedora enthalten keine H.264-/HEVC-Encoder (Patente). AV1 geht trotzdem; für H.264 und
  HEVC hilft `sudo dnf swap mesa-va-drivers mesa-va-drivers-freeworld` aus RPM Fusion. Prüfen mit `vainfo` (Paket
  `libva-utils`) und `nmc --pruefen`.
- Läuft auf der Karte etwas nicht wie erwartet: einfach ohne `--gpu` starten, dann arbeitet der Prozessor.

## Schneller umwandeln, zum Beispiel nach MP4

Der Container MP4 selbst kostet keine Zeit; das Tempo bestimmen Codec und Encoder-Einstellung. Von schnell zu langsam:

| Weg | Tempo | Folge |
| --- | --- | --- |
| `-p umpacken` | sekundenschnell | nur möglich, wenn Video und Ton in MP4 passen (VP9, AV1, H.264, HEVC); wird nicht kleiner |
| `--gpu` | sehr schnell | Dateien 20–50 % größer bei gleicher Qualität |
| `-c h264 --preset fast` (oder `veryfast`) | schnell | läuft überall, aber Dateien deutlich größer als AV1 |
| `--preset 8` bis `10` (AV1) | 2- bis 4-mal schneller als Preset 5 | etwa 5–15 % größer bei gleicher Qualität |
| `--crf` höher, z. B. 32 | etwas schneller | kleiner, aber sichtbar weniger Qualität |
| Standard (AV1, Preset 5) | langsam | kleinste Dateien |

Faustregel: Tempo kostet entweder Speicherplatz (schnellere Einstellung, Grafikkarte, H.264) oder Qualität (höhere CRF).
Mit `--vergleich` lässt sich nachmessen, was eine Einstellung bei deinen Videos tatsächlich bewirkt.

## Qualität prüfen

`--vergleich` misst nach jeder Datei die SSIM gegen das Original (1,000 = identisch; ab etwa 0,99 sieht man in der Regel
keinen Unterschied). Wird ein Ergebnis größer als das Original, markiert `nmc` es: Dann ist das Original die bessere Wahl,
etwa bei Videos, die schon effizient komprimiert sind.

## Optionen

| Option | Wirkung |
| --- | --- |
| `-p`, `--profil` | Voreinstellung, siehe oben |
| `-f`, `--format` | `mkv`, `mp4`, `webm` |
| `-c`, `--codec` | `av1`, `hevc`, `vp9`, `h264`, `copy` |
| `--crf`, `--preset` | Qualität und Tempo des Encoders |
| `--ton` | `auto`, `kopieren`, `opus`, `aac` |
| `--ablage`, `-z`, `--ziel` | wohin die Ergebnisse kommen |
| `-e`, `--endungen` | welche Dateien (Standard `webm,mkv`) |
| `--versteckte` | auch versteckte Ordner und Dateien |
| `--nur MUSTER` | nur passende Dateien oder Ordner, mehrfach möglich: `--nur "Woche 1/*"` |
| `--gpu`, `--gpu-geraet` | auf der Grafikkarte kodieren (VAAPI), wahlweise eine bestimmte Karte |
| `-a`, `--assistent` | den Assistenten starten (passiert auch bei `nmc` ohne Ordner) |
| `-l`, `--liste` | nur anzeigen, was passieren würde |
| `-y`, `--ja` | ohne Rückfrage starten |
| `--vergleich` | SSIM gegen das Original messen |
| `--anzeige` | `auto`, `interaktiv`, `live`, `text` |
| `--theme`, `--glyphs`, `--color` | Darstellung; `NO_COLOR` und `NMC_GLYPHS` werden beachtet |
| `--pruefen` | FFmpeg, Encoder, Grafikkarte und Anzeige prüfen |
| `--credits` | Credits und Lizenzen |

Exit-Code: `0` alles gut, `1` mindestens ein Fehler oder Abbruch, `2` falsche Eingabe.

## Entwicklung

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/pytest
```

Die Tests mit echten Videos (`tests/test_ffmpeg.py`) laufen nur, wenn FFmpeg installiert ist.

Aufbau: `formats.py` (Regeln: was passt in welchen Container, welche FFmpeg-Argumente), `core.py` (Suchen, Prüfen, FFmpeg
steuern; nur Standardbibliothek), `gpu.py` (Grafikkarte über VAAPI), `prompts.py` und `wizard.py` (der Assistent,
nur Standardbibliothek), `dashboard.py` (die Ansichten), `cli.py` (Befehl `nmc`), `ui/` (die Anzeige, Teile aus Strata).

## Credits

- **[FFmpeg](https://ffmpeg.org)** macht die eigentliche Arbeit: Nice Media Converter ruft `ffmpeg` und `ffprobe` als
  eigene Programme auf. FFmpeg wird nicht mitgeliefert und steht unter LGPL 2.1+ bzw. GPL 2+, je nach Build. Darüber laufen
  die Encoder [SVT-AV1](https://gitlab.com/AOMediaCodec/SVT-AV1), [libaom](https://aomedia.googlesource.com/aom/),
  [x265](https://www.videolan.org/developers/x265.html), [x264](https://www.videolan.org/developers/x264.html),
  [libvpx](https://chromium.googlesource.com/webm/libvpx) und [Opus](https://opus-codec.org) sowie der AAC-Encoder von
  FFmpeg, jeweils unter ihren eigenen Lizenzen.
- **Terminal-Design: [Strata](https://github.com/Niko1221/Strata)** (MIT, © 2026 Niko1221 and the Strata contributors):
  Kopfzeile, Statuszeile mit Fortschrittsbalken, Kacheln mit Sparklines, Balken und Tabellen stammen aus dem
  Terminal-Monitor von Strata; Teile des Codes sind in `nice_media_converter/ui` übernommen, siehe [NOTICE.md](NOTICE.md).
- **Menü-Stil: [OpenClaw](https://github.com/openclaw/openclaw)**: Der Assistent folgt dem Vorbild seines Onboardings
  (gebaut mit [@clack/prompts](https://github.com/bombshell-dev/clack)). Übernommen sind Ablauf und Aussehen, kein Code.
- **[Rich](https://github.com/Textualize/rich)** und **[Textual](https://github.com/Textualize/textual)** (MIT): Zeichnen
  und interaktive Shell, als Abhängigkeiten installiert.

`nmc --credits` zeigt dasselbe im Terminal.

Entstehung: Nice Media Converter ist mit Claude Code von Anthropic entstanden: Code, Tests und Doku wurden gemeinsam mit Claude geschrieben, Idee, Anforderungen und Prüfung kamen von mir.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Herkunft übernommener Teile und Hinweise zu Lizenzen und Patenten: [NOTICE.md](NOTICE.md).
