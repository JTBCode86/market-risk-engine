"""Relatorio em PDF (A4), com as tabelas resumidas e os graficos."""

from __future__ import annotations

from datetime import date
from html import escape
from io import BytesIO

from reportlab.graphics.shapes import Drawing
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)
from reportlab.platypus import Table as PdfTable

from market_risk_engine import report_charts
from market_risk_engine.report_charts import AXIS, GRID, INK, SECONDARY
from market_risk_engine.report_logo import NAME, brand
from market_risk_engine.report_model import DISCLAIMER, Cell, Kind, Report, Table

_MARGIN = 16 * mm
_WIDTH = A4[0] - 2 * _MARGIN
# textos e datas a esquerda; numeros a direita, para comparar as casas
_LEFT = {"text", "date", "month"}
_WEIGHTS = {"text": 1.5, "date": 1.2}

_BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12, textColor=INK)
_NOTE = ParagraphStyle("note", _BODY, fontSize=8, leading=10.5, textColor=SECONDARY)
_TITLE = ParagraphStyle("title", _BODY, fontName="Helvetica-Bold", fontSize=18, leading=23)
_HEADING = ParagraphStyle(
    "heading", _BODY, fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=14
)
_PART = ParagraphStyle("part", _TITLE, fontSize=15, leading=19)
_CELL = ParagraphStyle("cell", _BODY, fontSize=8, leading=10)
_CELL_RIGHT = ParagraphStyle("cell_right", _CELL, alignment=TA_RIGHT)
_HEAD = ParagraphStyle("head", _CELL, fontName="Helvetica-Bold", textColor=SECONDARY)
_HEAD_RIGHT = ParagraphStyle("head_right", _HEAD, alignment=TA_RIGHT)


def render_pdf(report: Report) -> bytes:
    story = [
        brand(),
        Spacer(0, 10),
        Paragraph(report.title, _TITLE),
        Paragraph(f"Data-base: {report.as_of:%d/%m/%Y}", _NOTE),
        Spacer(0, 8),
        _grid(
            [
                [Paragraph(escape(label), _CELL), Paragraph(format_cell(value, kind), _CELL_RIGHT)]
                for section in report.sections
                for label, value, kind in section.headline
            ],
            [_WIDTH * 0.4, _WIDTH * 0.2],
        ),
        Spacer(0, 6),
        *(Paragraph(escape(notice), _BODY) for notice in report.notices),
    ]
    several = len(report.sections) > 1
    for number, section in enumerate(report.sections):
        if several:
            # a primeira parte continua na pagina do resumo
            story += [PageBreak() if number else Spacer(0, 18), Paragraph(section.title, _PART)]
        for table in section.tables:
            story += _table(table)
    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=_MARGIN,
        bottomMargin=_MARGIN,
        title=report.title,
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
        if kind == "month":
            return f"{value:%m/%Y}"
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


def _table(table: Table) -> list:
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
        parts += [_chart(table), Spacer(0, 6)]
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
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, GRID),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style.append(("LINEBELOW", (0, 0), (-1, 0), 1, AXIS))
        style.append(("VALIGN", (0, 0), (-1, 0), "BOTTOM"))
    table.setStyle(TableStyle(style))
    return table


def _chart(table: Table) -> Drawing:
    chart = table.chart
    labels = [row[chart.label] for row in table.rows]
    series = [
        (table.columns[i].label.removesuffix(" (R$)"), [float(row[i]) for row in table.rows])
        for i in chart.values
    ]
    if chart.kind == "bars":
        items = list(zip(map(str, labels), series[0][1], strict=True))
        return report_charts.bars(items, _WIDTH, lambda value: format_cell(value, "money"))
    draw = report_charts.lines if chart.kind == "lines" else report_charts.months
    return draw(labels, series, _WIDTH)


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
            self.setFillColor(SECONDARY)
            self.drawString(_MARGIN, 9 * mm, DISCLAIMER)
            self.drawRightString(
                A4[0] - _MARGIN, 9 * mm, f"Página {number} de {len(self._pages)}"
            )
            super().showPage()
        super().save()
