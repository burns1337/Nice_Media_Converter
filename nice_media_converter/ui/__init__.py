"""Die Statusanzeige im Design des Terminal-Monitors von Strata (https://github.com/Niko1221/Strata, MIT).

Braucht `rich` (Zeichnen) und `textual` (interaktive Shell). Fehlen sie, arbeitet Nice Media Converter im Textmodus.
"""

from .model import Chart, Dashboard, Gauge, Meter, Phase, Series, Spark, TableSection, Tile
from .render import render

__all__ = ["Chart", "Dashboard", "Gauge", "Meter", "Phase", "Series", "Spark", "TableSection", "Tile", "render"]
