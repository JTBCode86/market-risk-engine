"""Logotipo no alto do relatorio em PDF: o mesmo desenho de `ui/images/logo.svg`.

Desenhado aqui porque o motor nao tem acesso aos arquivos da interface, e o reportlab nao le SVG.
"""

from __future__ import annotations

from reportlab.graphics.shapes import Drawing, Group, Polygon, Rect, String
from reportlab.lib import colors

NAME = "Market Risk Engine"
VIOLET, WHITE, ORANGE = "#6d3df5", "#ffffff", "#ff9d4d"
# lado do desenho original
_SIDE = 64
# pares x,y com o y para baixo, como no SVG
TAIL = (
    "8,50 8.00,48.32 8.59,48.07 9.18,47.80 9.77,47.49 10.36,47.15 10.95,46.77 11.54,46.35 "
    "12.12,45.89 12.71,45.39 13.30,44.84 13.89,44.25 14.48,43.60 15.07,42.91 15.66,42.17 "
    "16.25,41.38 16.84,40.53 17.43,39.64 18.02,38.70 18.61,37.71 19.20,36.67 19.79,35.60 "
    "20.38,34.49 20.96,33.34 21.55,32.17 22.14,30.97 22.73,29.76 23.32,28.54 23.91,27.31 "
    "24.50,26.09 24.5,50"
)
BELL = (
    "27,50 27.00,21.17 28.07,19.30 29.14,17.65 30.21,16.27 31.29,15.18 32.36,14.44 33.43,14.05 "
    "34.50,14.04 35.57,14.40 36.64,15.12 37.71,16.18 38.79,17.55 39.86,19.19 40.93,21.04 "
    "42.00,23.07 43.07,25.21 44.14,27.42 45.21,29.65 46.29,31.84 47.36,33.97 48.43,36.00 "
    "49.50,37.89 50.57,39.64 51.64,41.23 52.71,42.65 53.79,43.90 54.86,44.99 55.93,45.93 "
    "57.00,46.73 57,50"
)


def brand(size: float = 24) -> Drawing:
    """O simbolo com o nome do sistema ao lado."""
    violet = colors.HexColor(VIOLET)
    # no reportlab o y cresce para cima
    symbol = Group(
        Rect(0, 0, _SIDE, _SIDE, rx=15, ry=15, fillColor=violet, strokeColor=None),
        _shape(TAIL, ORANGE),
        _shape(BELL, WHITE),
        transform=(size / _SIDE, 0, 0, size / _SIDE, 0, 0),
    )
    font = size * 0.58
    name = String(
        size * 1.35, (size - font * 0.7) / 2, NAME,
        fontName="Helvetica-Bold", fontSize=font, fillColor=violet,
    )  # fmt: skip
    return Drawing(size * 10, size, symbol, name)


def _shape(points: str, color: str) -> Polygon:
    flat = []
    for pair in points.split():
        x, y = pair.split(",")
        flat += [float(x), _SIDE - float(y)]
    return Polygon(flat, fillColor=colors.HexColor(color), strokeColor=None)
