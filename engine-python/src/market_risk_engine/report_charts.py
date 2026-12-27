"""Graficos do relatorio em PDF, desenhados com formas simples."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date

import numpy as np
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

INK, SECONDARY = colors.HexColor("#191919"), colors.HexColor("#666666")
GRID, AXIS = colors.HexColor("#e7e7e7"), colors.HexColor("#c2c2c2")
_GAIN, _LOSS = colors.HexColor("#257de0"), colors.HexColor("#ec4647")
# as mesmas cores das telas; o tracejado separa as linhas tambem na impressao sem cor
_SERIES = [
    (_GAIN, None),
    (colors.HexColor("#ee9a24"), [6, 3]),
    (colors.HexColor("#9a9a9a"), [2, 2]),
]
_HEIGHT, _TOP, _BOTTOM, _LEFT = 190, 22, 16, 56


def bars(items: list[tuple[str, float]], width: float, text: Callable[[float], str]) -> Drawing:
    """Barras de ganho (azul) e perda (vermelho) a partir do zero, com o valor na ponta."""
    band, thick, labels, values = 17, 10, 120, 62
    drawing = Drawing(width, band * len(items) + 4)
    low, high = min(0.0, *(v for _, v in items)), max(0.0, *(v for _, v in items))
    # so reserva espaco para valores do lado em que ha barras
    left = labels + (values if low < 0 else 0)
    right = width - (values if high > 0 else 4)
    scale = (right - left) / ((high - low) or 1.0)
    zero = left - low * scale
    for i, (name, value) in enumerate(items):
        y = drawing.height - (i + 1) * band + (band - thick) / 2
        drawing.add(_text(0, y + 2, _fit(name, labels - 6), INK, "start"))
        length = abs(value) * scale
        start = zero if value >= 0 else zero - length
        color = _GAIN if value >= 0 else _LOSS
        drawing.add(Rect(start, y, length, thick, fillColor=color, strokeColor=None))
        tip, anchor = (zero + length + 4, "start") if value >= 0 else (start - 4, "end")
        drawing.add(_text(tip, y + 2, text(value), INK, anchor))
    drawing.add(Line(zero, 0, zero, drawing.height, strokeColor=AXIS, strokeWidth=0.8))
    return drawing


def lines(days: Sequence[date], series: list[tuple[str, list[float]]], width: float) -> Drawing:
    """Uma linha por serie, com o tempo no eixo de baixo."""
    everything = [v for _, values in series for v in values]
    drawing, height = _axes(min(everything), max(everything), width)
    first, total = days[0].toordinal(), max(days[-1].toordinal() - days[0].toordinal(), 1)
    xs = [_LEFT + (width - _LEFT) * (d.toordinal() - first) / total for d in days]
    last_label = float("-inf")
    for i, (x, day) in enumerate(zip(xs, days, strict=True)):
        starts = i > 0 and (day.year, day.month) != (days[i - 1].year, days[i - 1].month)
        if starts and x - last_label >= width / 7 and x <= width - 16:
            drawing.add(_text(x, 3, f"{day:%m/%Y}", SECONDARY, "middle"))
            last_label = x
    # a primeira serie por cima
    for (_, values), (color, dash) in reversed(list(zip(series, _SERIES, strict=False))):
        points = [p for x, v in zip(xs, values, strict=True) for p in (x, height(v))]
        if len(xs) > 1:
            drawing.add(
                PolyLine(points, strokeColor=color, strokeWidth=1.4, strokeDashArray=dash)
            )
    _legend(drawing, [name for name, _ in series], dashed=True)
    return drawing


def months(when: Sequence[date], series: list[tuple[str, list[float]]], width: float) -> Drawing:
    """Uma barra por mes, com as series empilhadas a partir do zero."""
    columns = list(zip(*(values for _, values in series), strict=True))
    drawing, height = _axes(
        min(0.0, *(sum(v for v in column if v < 0) for column in columns)),
        max(0.0, *(sum(v for v in column if v > 0) for column in columns)),
        width,
    )
    band = (width - _LEFT) / len(when)
    thick = min(band * 0.7, 28)
    every = int(np.ceil(42 / band))
    for i, (month, column) in enumerate(zip(when, columns, strict=True)):
        middle = _LEFT + (i + 0.5) * band
        if i % every == 0:
            drawing.add(_text(middle, 3, f"{month:%m/%Y}", SECONDARY, "middle"))
        # ganhos sobem e devolucoes de posicoes vendidas descem
        ends = {True: 0.0, False: 0.0}
        for value, (color, _) in zip(column, _SERIES, strict=False):
            start = ends[value >= 0]
            ends[value >= 0] = start + value
            low, high = sorted((height(start), height(start + value)))
            if high > low:
                drawing.add(
                    Rect(
                        middle - thick / 2, low, thick, high - low,
                        fillColor=color, strokeColor=colors.white, strokeWidth=0.5,
                    )
                )  # fmt: skip
    if len(series) > 1:
        _legend(drawing, [name for name, _ in series], dashed=False)
    return drawing


def _axes(low: float, high: float, width: float) -> tuple[Drawing, Callable[[float], float]]:
    """O fundo com as linhas de valor, e a funcao que leva um valor em R$ a altura dele."""
    drawing = Drawing(width, _HEIGHT)
    step = _step(high - low or abs(high) or 1.0)
    bottom, top = np.floor(low / step), np.ceil(high / step)
    top = max(top, bottom + 1)
    scale = (_HEIGHT - _TOP - _BOTTOM) / ((top - bottom) * step)

    def height(value: float) -> float:
        return _BOTTOM + (value - bottom * step) * scale

    digits = max(0, -int(np.floor(np.log10(step))))
    for i in range(int(bottom), int(top) + 1):
        y = height(i * step)
        color = AXIS if i in (0, int(bottom)) else GRID
        drawing.add(Line(_LEFT, y, width, y, strokeColor=color, strokeWidth=0.6))
        label = f"{i * step:,.{digits}f}".translate(str.maketrans(",.", ".,"))
        drawing.add(_text(_LEFT - 5, y - 2.8, label, SECONDARY, "end"))
    return drawing, height


def _step(span: float) -> float:
    """Distancia redonda entre as linhas (1, 2 ou 5), para ter umas cinco delas."""
    power = 10.0 ** np.floor(np.log10(span / 5))
    return float(next(n * power for n in (1, 2, 5, 10) if n * power >= span / 5 * 0.999))


def _legend(drawing: Drawing, names: list[str], dashed: bool) -> None:
    x, y = _LEFT, _HEIGHT - 9
    for name, (color, dash) in zip(names, _SERIES, strict=False):
        if dashed:
            drawing.add(
                Line(
                    x, y + 2.8, x + 18, y + 2.8,
                    strokeColor=color, strokeWidth=1.6, strokeDashArray=dash,
                )
            )  # fmt: skip
        else:
            drawing.add(Rect(x + 8, y - 0.5, 8, 8, fillColor=color, strokeColor=None))
        drawing.add(_text(x + 22, y, name, INK, "start"))
        x += 22 + stringWidth(name, "Helvetica", 8) + 16


def _text(x: float, y: float, text: str, color: colors.Color, anchor: str) -> String:
    return String(
        x, y, text, fontName="Helvetica", fontSize=8, fillColor=color, textAnchor=anchor
    )


def _fit(text: str, width: float) -> str:
    if stringWidth(text, "Helvetica", 8) <= width:
        return text
    while text and stringWidth(text + "...", "Helvetica", 8) > width:
        text = text[:-1]
    return text + "..."
