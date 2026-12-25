from datetime import date

import pytest

from market_risk_engine.business_days import business_days


@pytest.mark.parametrize(
    "holiday",
    [
        date(2024, 2, 12),  # carnaval
        date(2024, 2, 13),
        date(2024, 3, 29),  # sexta-feira santa
        date(2024, 5, 30),  # Corpus Christi
        date(2025, 3, 4),
        date(2025, 4, 18),
        date(2026, 6, 4),
        date(2026, 9, 7),
        date(2026, 12, 25),
        date(2024, 11, 20),
    ],
)
def test_holidays_are_not_business_days(holiday):
    assert business_days(holiday, date.fromordinal(holiday.toordinal() + 1)) == 0


def test_start_is_included_and_end_is_not():
    # quarta 23/12 a segunda 28/12: conta 23 e 24; 25 e feriado
    assert business_days(date(2026, 12, 23), date(2026, 12, 28)) == 2
    assert business_days(date(2026, 12, 23), date(2026, 12, 23)) == 0


@pytest.mark.parametrize(("year", "expected"), [(2024, 253), (2025, 252), (2026, 249)])
def test_business_days_in_a_year(year, expected):
    assert business_days(date(year, 1, 1), date(year + 1, 1, 1)) == expected


def test_nov_20_only_counts_after_the_law():
    year = date(2025, 1, 1), date(2026, 1, 1)
    assert business_days(*year, as_of=date(2023, 12, 22)) == 253
    assert business_days(*year, as_of=date(2023, 12, 26)) == 252
    # a lei nao muda os anos anteriores
    day = date(2023, 11, 20)
    assert business_days(day, date(2023, 11, 21), as_of=date(2026, 1, 2)) == 1


def test_dates_outside_calendar_are_rejected():
    with pytest.raises(ValueError, match="fora do calendario"):
        business_days(date(1999, 12, 31), date(2001, 1, 1))
