"""Calendario de dias uteis do mercado brasileiro (feriados nacionais)."""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import numpy as np

_FIRST_YEAR, _LAST_YEAR = 2000, 2100
_FIXED = ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25))
# dias em relacao a Pascoa: carnaval (segunda e terca), sexta-feira santa e Corpus Christi
_EASTER_OFFSETS = (-48, -47, -2, 60)
# a lei que tornou 20/11 feriado nacional foi publicada nesta data; antes, os precos o ignoravam
_NOV_20_LAW = date(2023, 12, 22)


def business_days(start: date, end: date, as_of: date | None = None) -> int:
    """Dias uteis de `start` (inclusive) a `end` (exclusive).

    `as_of` e a data do calculo (padrao: `start`): so contam os feriados ja conhecidos nela.
    """
    for day in (start, end):
        if not _FIRST_YEAR <= day.year <= _LAST_YEAR:
            raise ValueError(f"data fora do calendario ({_FIRST_YEAR}-{_LAST_YEAR}): {day}")
    calendar = _calendar((as_of or start) > _NOV_20_LAW)
    return int(np.busday_count(start, end, busdaycal=calendar))


@lru_cache(maxsize=2)
def _calendar(with_nov_20: bool) -> np.busdaycalendar:
    holidays = []
    for year in range(_FIRST_YEAR, _LAST_YEAR + 1):
        holidays += [date(year, month, day) for month, day in _FIXED]
        holidays += [_easter(year) + timedelta(days=offset) for offset in _EASTER_OFFSETS]
        if with_nov_20 and year >= 2024:
            holidays.append(date(year, 11, 20))
    return np.busdaycalendar(holidays=holidays)


def _easter(year: int) -> date:
    """Domingo de Pascoa pelo algoritmo gregoriano anonimo (Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    j = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * j) // 451
    month, day = divmod(h + j - 7 * m + 114, 31)
    return date(year, month, day + 1)
