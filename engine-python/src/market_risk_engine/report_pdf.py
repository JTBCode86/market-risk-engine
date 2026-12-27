"""Relatorio de risco em PDF (A4), com as tabelas resumidas e o grafico dos stress tests."""

from __future__ import annotations

from datetime import date
from html import escape
from io import BytesIO

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)
from reportlab.platypus import Table as PdfTable

from market_risk_engine.report_content import DISCLAIMER, Cell, Kind, RiskReport, Table
from market_risk_engine.report_logo import NAME, brand

_INK, _SECONDARY = colors.HexColor("#191919"), colors.HexColor("#666666")
_GRID, _AXIS = colors.HexColor("#e7e7e7"), colors.HexColor("#c2c2c2")
_GAIN, _LOSS = colors.HexColor("#257de0"), colors.HexColor("#ec4647")
_MARGIN = 16 * mm
_WIDTH = A4[0] - 2 * _MARGIN
# textos e datas a esquerda; numeros a direita, para comparar as casas
_LEFT = {"text", "date"}
_WEIGHTS = {"text": 1.5, "date": 1.2}

_BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12, textColor=_INK)
_NOTE = ParagraphStyle("note", _BODY, fontSize=8, leading=10.5, textColor=_SECONDARY)
_TITLE = ParagraphStyle("title", _BODY, fontName="Helvetica-Bold", fontSize=18, leading=23)
_HEADING = ParagraphStyle(
    "heading", _BODY, fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=14
)
_CELL = ParagraphStyle("cell", _BODY, fontSize=8, leading=10)
_CELL_RIGHT = ParagraphStyle("cell_right", _CELL, alignment=TA_RIGHT)
_HEAD = ParagraphStyle("head", _CELL, fontName="Helvetica-Bold", textColor=_SECONDARY)
_HEAD_RIGHT = ParagraphStyle("head_right", _HEAD, alignment=TA_RIGHT)


def render_pdf(report: RiskReport) -> bytes:
    story = [
        brand(),
        Spacer(0, 10),
        Paragraph("Relatório de risco de mercado", _TITLE),
        Paragraph(f"Data-base: {report.as_of:%d/%m/%Y}", _NOTE),
        Spacer(0, 8),
        _grid(
            [
                [Paragraph(escape(label), _CELL), Paragraph(format_cell(value, kind), _CELL_RIGHT)]
                for label, value, kind in report.headline
            ],
            [_WIDTH * 0.4, _WIDTH * 0.2],
        ),
        Spacer(0, 6),
        *(Paragraph(escape(notice), _BODY) for notice in report.notices),
    ]
    for table in report.tables:
        story += _section(table)
    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=_MARGIN,
        bottomMargin=_MARGIN,
        title="Relatório de risco de mercado",
        author=NAME,
        lang="pt-BR",
    ).build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()


def format_cell(value: Cell, kind: Kind) -> str:
    """Texto no padrao brasileiro: 1.234,56."""
    if value is None:
        return "-"
    if isinstance(value, str):
        return escape(value)
    if isinstance(value, date):
        return f"{value:%d/%m/%Y}"
    if kind == "integer":
        return f"{value:d}"
    if kind in ("percent", "points"):
        value *= 100
    # numeros pequenos, como um p-valor de 0,0031, precisam de mais casas
    digits = 4 if kind == "number" and 0 < abs(value) < 0.1 else 2
    text = f"{value:,.{digits}f}"
    # sem "-0,00"
    if not text.strip("-0.,"):
        text = text.lstrip("-")
    text = text.translate(str.maketrans(",.", ".,"))
    return f"{text}%" if kind == "percent" else text


def _section(table: Table) -> list:
    rows = table.rows if table.summary_rows is None else table.summary_rows
    shown = [i for i, column in enumerate(table.columns) if not column.detail]
    note = " ".join(text for text in (table.note, table.summary_note) if text)
    # leva o titulo para a pagina seguinte se so ele couber nesta
    parts = [CondPageBreak(45 * mm), Paragraph(table.title, _HEADING)]
    if note:
        parts.append(Paragraph(escape(note), _NOTE))
    parts.append(Spacer(0, 5))
    if not rows:
        return parts
    if table.chart:
        label, value = table.chart
        parts += [_bars([(str(row[label]), float(row[value])) for row in rows]), Spacer(0, 6)]
    columns = [table.columns[i] for i in shown]
    head = [Paragraph(c.label, _HEAD if c.kind in _LEFT else _HEAD_RIGHT) for c in columns]
    body = [
        [
            Paragraph(format_cell(row[i], c.kind), _CELL if c.kind in _LEFT else _CELL_RIGHT)
            for i, c in zip(shown, columns, strict=True)
        ]
        for row in rows
    ]
    weights = [_WEIGHTS.get(c.kind, 1) for c in columns]
    parts.append(_grid([head, *body], [_WIDTH * w / sum(weights) for w in weights], header=1))
    return parts


def _grid(rows: list[list], widths: list[float], header: int = 0) -> PdfTable:
    table = PdfTable(rows, colWidths=widths, repeatRows=header, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, _GRID),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style.append(("LINEBELOW", (0, 0), (-1, 0), 1, _AXIS))
        style.append(("VALIGN", (0, 0), (-1, 0), "BOTTOM"))
    table.setStyle(TableStyle(style))
    return table


def _bars(items: list[tuple[str, float]]) -> Drawing:
    """Barras de ganho (azul) e perda (vermelho) a partir do zero, com o valor na ponta."""
    band, thick, labels, values = 17, 10, 120, 62
    drawing = Drawing(_WIDTH, band * len(items) + 4)
    low, high = min(0.0, *(v for _, v in items)), max(0.0, *(v for _, v in items))
    # so reserva espaco para valores do lado em que ha barras
    left = labels + (values if low < 0 else 0)
    right = _WIDTH - (values if high > 0 else 4)
    scale = (right - left) / ((high - low) or 1.0)
    zero = left - low * scale
    for i, (name, value) in enumerate(items):
        y = drawing.height - (i + 1) * band + (band - thick) / 2
        drawing.add(_text(0, y + 2, _fit(name, labels - 6), _INK, "start"))
        length = abs(value) * scale
        start = zero if value >= 0 else zero - length
        color = _GAIN if value >= 0 else _LOSS
        drawing.add(Rect(start, y, length, thick, fillColor=color, strokeColor=None))
        tip, anchor = (zero + length + 4, "start") if value >= 0 else (start - 4, "end")
        drawing.add(_text(tip, y + 2, format_cell(value, "money"), _INK, anchor))
    drawing.add(Line(zero, 0, zero, drawing.height, strokeColor=_AXIS, strokeWidth=0.8))
    return drawing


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


class _NumberedCanvas(Canvas):
    """Escreve o rodape no fim, quando o total de paginas ja e conhecido."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages: list[dict] = []

    def showPage(self) -> None:
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        for number, page in enumerate(self._pages, start=1):
            self.__dict__.update(page)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(_SECONDARY)
            self.drawString(_MARGIN, 9 * mm, DISCLAIMER)
            self.drawRightString(
                A4[0] - _MARGIN, 9 * mm, f"Página {number} de {len(self._pages)}"
            )
            super().showPage()
        super().save()
