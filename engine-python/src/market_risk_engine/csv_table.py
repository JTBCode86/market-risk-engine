"""Le os CSVs do usuario: o comum, com virgulas, e o do Excel em portugues.

O do Excel usa ponto e virgula entre as colunas, virgula nos decimais e datas DD/MM/AAAA.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection
from io import StringIO
from typing import TextIO

import pandas as pd

CSV_FORMAT = (
    "Use virgula entre as colunas e ponto nos decimais, ou o formato do Excel em portugues: "
    "ponto e virgula entre as colunas e virgula nos decimais"
)
_DECIMAL_COMMA = re.compile(r"[+-]?(\d+|\d{1,3}(\.\d{3})+),\d+")
_THOUSANDS = re.compile(r"[+-]?\d{1,3}(\.\d{3}){2,}")
# 0.015 nao entra: nenhum milhar comeca com zero
_AMBIGUOUS = re.compile(r"[+-]?[1-9]\d{0,2}\.\d{3}")
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


class AmbiguousNumberError(ValueError):
    """Ha numeros como 1.234, que podem ser 1234 ou 1,234."""

    def __init__(self, cells: list[str]):
        super().__init__("; ".join(cells))
        self.cells = cells


def read_table(
    source: TextIO, date_columns: Collection[str], is_number: Callable[[str], bool]
) -> pd.DataFrame:
    """A tabela, com os nomes das colunas sem espacos nas pontas.

    Recebe o texto ja aberto, e nunca um caminho: o conteudo vem do usuario.

    No formato do Excel, numeros e datas saem como texto no formato comum (1234.5 e 2031-01-02).
    O que nao for reconhecido fica como veio, para quem chamou apontar o erro.
    """
    text = source.read()
    header = next((line for line in text.splitlines() if line.strip()), "")
    if ";" not in header or "," in header:
        return pd.read_csv(StringIO(text)).rename(columns=lambda name: str(name).strip())

    table = pd.read_csv(StringIO(text), sep=";", dtype=str)
    # o Excel deixa colunas sem nome no fim
    table = table.loc[:, [not str(name).startswith("Unnamed: ") for name in table.columns]]
    table = table.rename(columns=lambda name: str(name).strip())
    ambiguous = []
    for name in table.columns:
        key = name.lower()
        if key in date_columns:
            table[name] = table[name].map(_date, na_action="ignore")
        elif is_number(key):
            for line, value in enumerate(table[name], start=2):
                if isinstance(value, str) and _AMBIGUOUS.fullmatch(value.strip()):
                    plain = value.strip()
                    ambiguous.append(
                        f"linha {line} [{name}]: {plain} pode ser {plain.replace('.', '')} ou "
                        f"{plain.replace('.', ',')}; escreva de um desses jeitos"
                    )
            table[name] = table[name].map(_number, na_action="ignore")
    if ambiguous:
        raise AmbiguousNumberError(ambiguous)
    return table


def _number(value: str) -> str:
    value = value.strip()
    if _DECIMAL_COMMA.fullmatch(value) or _THOUSANDS.fullmatch(value):
        return value.replace(".", "").replace(",", ".")
    return value


def _date(value: str) -> str:
    parts = _DATE.fullmatch(value.strip())
    if parts is None:
        return value.strip()
    day, month, year = parts.groups()
    return f"{year}-{month:0>2}-{day:0>2}"
