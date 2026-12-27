"""Relatorio em Excel: uma aba de resumo e uma por tabela, com numeros de verdade."""

from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell import Cell as ExcelCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from market_risk_engine.report_model import Cell, Kind, Report, Table

_FORMATS: dict[Kind, str] = {
    "text": "@",
    "money": "#,##0.00",
    "number": "#,##0.00##",
    "integer": "0",
    "percent": "0.00%",
    "points": "0.00",
    "date": "dd/mm/yyyy",
    "month": "mm/yyyy",
}
_TITLE = Font(bold=True, size=14)
_HEADER, _HEADER_FILL = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0E3D7E")
_WRAP = Alignment(wrap_text=True, vertical="top")
_HEADER_ROW = 4


def render_excel(report: Report) -> bytes:
    book = Workbook()
    summary = book.active
    summary.title = "Resumo"
    summary["A1"], summary["A1"].font = report.title, _TITLE
    summary["A2"] = f"Data-base: {report.as_of:%d/%m/%Y}"
    row = 4
    for section in report.sections:
        for label, value, kind in section.headline:
            _write(summary.cell(row, 1), label, "text")
            _write(summary.cell(row, 2), value, kind)
            row += 1
    for notice in report.notices:
        row += 1
        _write(summary.cell(row, 1), notice, "text")
        summary.cell(row, 1).alignment = _WRAP
    summary.column_dimensions["A"].width, summary.column_dimensions["B"].width = 60, 18

    for section in report.sections:
        for table in section.tables:
            _table(book.create_sheet(table.name), table)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _table(sheet: Worksheet, table: Table) -> None:
    sheet["A1"], sheet["A1"].font = table.title, _TITLE
    _write(sheet["A2"], table.note, "text")
    widths = [len(c.label) for c in table.columns]
    for number, column in enumerate(table.columns, start=1):
        cell = sheet.cell(_HEADER_ROW, number, column.label)
        cell.font, cell.fill = _HEADER, _HEADER_FILL
    for line, values in enumerate(table.rows, start=_HEADER_ROW + 1):
        for number, (column, value) in enumerate(zip(table.columns, values, strict=True), start=1):
            _write(sheet.cell(line, number), value, column.kind)
            size = len(str(value)) if column.kind == "text" else 12
            widths[number - 1] = max(widths[number - 1], size)
    for number, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(number)].width = min(width + 3, 60)
    sheet.freeze_panes = sheet.cell(_HEADER_ROW + 1, 1)
    if table.rows:
        last = get_column_letter(len(table.columns))
        sheet.auto_filter.ref = f"A{_HEADER_ROW}:{last}{_HEADER_ROW + len(table.rows)}"


def _write(cell: ExcelCell, value: Cell, kind: Kind) -> None:
    if value is None:
        return
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        # um nome vindo da carteira que comece com "=" nao pode virar formula
        cell.data_type = "s"
        return
    cell.value = value * 100 if kind == "points" else value
    cell.number_format = _FORMATS[kind]
