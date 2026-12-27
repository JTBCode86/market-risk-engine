from datetime import date

import pandas as pd
import pytest

from market_risk_engine.dividends import Dividend, demo_dividends, parse_dividends, reinvested

HEADER = "ticker,type,record_date,payment_date,amount\n"
COMMON = HEADER + "ABCD3,DIVIDENDO,2026-04-20,2026-05-10,0.85\nABCD3,jcp,2026-08-14,,0.32\n"
EXCEL = (
    "Ticker;Type;Record_date;Payment_date;Amount;\n"
    "ABCD3;DIVIDENDO;20/04/2026;10/05/2026;0,85;\nABCD3;JCP;14/08/2026;;0,32;\n;;;;;\n"
)
EXPECTED = [
    Dividend("ABCD3", "DIVIDENDO", date(2026, 4, 20), date(2026, 5, 10), 0.85),
    Dividend("ABCD3", "JCP", date(2026, 8, 14), None, 0.32),
]
DAYS = pd.DatetimeIndex(["2026-04-16", "2026-04-17", "2026-04-20", "2026-04-22"])


@pytest.mark.parametrize("text", [COMMON, EXCEL])
def test_reads_the_common_format_and_the_one_from_excel(text):
    assert parse_dividends(text) == EXPECTED


def test_the_month_is_the_one_of_the_payment():
    assert [item.month for item in EXPECTED] == [date(2026, 5, 1), date(2026, 8, 1)]


def test_payment_date_column_is_optional():
    text = "ticker,type,record_date,amount\nABCD3,JCP,2026-08-14,0.32\n"
    assert parse_dividends(text) == EXPECTED[1:]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (",JCP,2026-08-14,,1", "linha 2: falta o ticker"),
        ("A,BONUS,2026-08-14,,1", "linha 2: type: use DIVIDENDO ou JCP"),
        ("A,JCP,,,1", "falta record_date"),
        ("A,JCP,14/08/2026,,1", "record_date: use AAAA-MM-DD"),
        ("A,JCP,2026-08-14,2026-02-30,1", "payment_date: use"),
        ("A,JCP,2026-08-14,2026-08-13,1", "payment_date vem antes"),
        ("A,JCP,2026-08-14,,0", "maior que zero"),
        ("A,JCP,2026-08-14,,inf", "maior que zero"),
        ("A,JCP,2026-08-14,,x", "maior que zero"),
        ("A,JCP,2026-08-14,,1\nA,JCP,2026-08-14,,1", "linha 3: igual a linha 2"),
        ("A,JCP,,,1\nA,X,2026-08-14,,1", "linha 2: falta .*; linha 3: type"),
        ("", "sem nenhuma linha"),
    ],
)
def test_bad_rows_are_explained(row, message):
    with pytest.raises(ValueError, match=message):
        parse_dividends(HEADER + row + "\n")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (" ", "vazio ou mal formado"),
        ("ticker,amount\nA,1\n", "faltam as colunas type, record_date"),
        (EXCEL.replace("0,85", "1.234"), "1.234 pode ser"),
    ],
)
def test_bad_files_are_explained(text, message):
    with pytest.raises(ValueError, match=message):
        parse_dividends(text)


def _paid(day, amount=1.0):
    return Dividend("A", "JCP", date.fromisoformat(day), None, amount)


def test_a_dividend_makes_up_for_the_drop_on_the_next_trading_day():
    # o preco cai R$ 1 no pregao seguinte a data com: quem reinveste nao perde nada
    price = pd.Series([10.0, 10.0, 10.0, 9.0], index=DAYS)
    value, count = reinvested(price, [_paid("2026-04-20")])
    assert list(value) == pytest.approx([10, 10, 10, 10]) and count == 1
    # a data com pode cair em um dia sem pregao, e dois proventos no mesmo dia se somam
    value, count = reinvested(price, [_paid("2026-04-21", 0.4), _paid("2026-04-20", 0.6)])
    assert list(value) == pytest.approx([10, 10, 10, 10]) and count == 2


def test_dividends_outside_the_prices_do_not_count():
    price = pd.Series([10.0, 11.0, 12.0, 13.0], index=DAYS)
    value, count = reinvested(price, [_paid("2026-04-15"), _paid("2026-04-22")])
    assert list(value) == list(price) and count == 0
    # comprou no fechamento do primeiro dia, que e a data com: recebe
    assert reinvested(price, [_paid("2026-04-16")])[1] == 1


def test_a_dividend_above_the_price_is_a_typo():
    price = pd.Series([10.0, 10.0, 10.0, 9.0], index=DAYS)
    with pytest.raises(ValueError, match="A: os proventos com queda em 22/04/2026"):
        reinvested(price, [_paid("2026-04-20", 85)])


def test_demo_dividends_do_not_depend_on_the_period():
    year = demo_dividends("DEMO3", date(2026, 1, 1), date(2026, 12, 1))
    assert [d.month.month for d in year] == [3, 6, 9, 12] and {d.kind for d in year} == {
        "DIVIDENDO", "JCP",
    }  # fmt: skip
    assert demo_dividends("DEMO3", date(2026, 5, 1), date(2026, 7, 1)) == year[1:2]
    assert demo_dividends("DEMO4", date(2026, 1, 1), date(2026, 12, 1)) != year
