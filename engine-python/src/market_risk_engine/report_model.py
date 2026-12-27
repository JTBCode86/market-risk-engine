"""As pecas de um relatorio: tabelas com o tipo de cada coluna, iguais para PDF e Excel."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

Kind = Literal["text", "money", "number", "integer", "percent", "points", "date", "month"]
"""`percent` e `points` recebem decimal: 0.02 vira 2,00% ou 2,00 pontos percentuais."""
Cell = str | float | int | date | None
Headline = list[tuple[str, Cell, Kind]]

DISCLAIMER = "Uso educacional. Não é recomendação de investimento."


@dataclass(frozen=True)
class Column:
    label: str
    kind: Kind = "text"
    detail: bool = False
    """So no Excel, para a tabela caber na pagina do PDF."""


@dataclass(frozen=True)
class Chart:
    """Grafico do PDF, feito com todas as linhas da tabela, inclusive as que so o Excel mostra."""

    kind: Literal["bars", "lines", "months"]
    """Ganhos e perdas por nome, evolucao por dia ou barras empilhadas por mes."""
    label: int
    """Coluna do nome, do dia ou do mes."""
    values: tuple[int, ...]
    """Colunas dos valores em R$; `bars` usa uma so."""


@dataclass(frozen=True)
class Table:
    name: str
    """Nome curto: vira a aba do Excel."""
    title: str
    columns: Sequence[Column]
    rows: list[tuple[Cell, ...]]
    note: str = ""
    summary_rows: list[tuple[Cell, ...]] | None = None
    """Linhas do PDF, quando a tabela inteira e grande demais para ler em papel."""
    summary_note: str = ""
    chart: Chart | None = None


@dataclass(frozen=True)
class Section:
    title: str
    headline: Headline
    tables: list[Table]
    as_of: date | None = None
    """Ultimo dia com precos; vazio se a parte nao depende deles."""


@dataclass(frozen=True)
class Report:
    title: str
    file_name: str
    """Sem a data nem a extensao."""
    as_of: date
    notices: list[str]
    sections: list[Section]


def not_calculated(name: str, title: str, reason: object) -> Section:
    """Ocupa o lugar de uma parte que faltou, com o motivo."""
    return Section(title, [], [Table(name, title, [], [], note=f"Não calculado: {reason}.")])
