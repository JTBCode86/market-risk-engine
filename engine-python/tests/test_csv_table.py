from datetime import date
from io import StringIO
from pathlib import Path

import pytest

from market_risk_engine.csv_table import AmbiguousNumberError, read_table
from market_risk_engine.market_data import CsvPriceProvider
from market_risk_engine.portfolio import Portfolio, PortfolioValidationError

EXAMPLE = Path(__file__).parents[2] / "examples/carteira_demo.csv"
HEADER = "asset_type;ticker;quantity;price;maturity\n"


def portfolio(text):
    return Portfolio.from_csv(StringIO(text))


def test_the_example_saved_by_excel_is_the_same_portfolio():
    common = EXAMPLE.read_text(encoding="utf-8")
    text = common.replace(",", ";").replace(".", ",")
    # o Excel tambem troca o formato das datas ao salvar
    for iso, local in {"2031-01-01": "01/01/2031", "2028-06-16": "16/06/2028"}.items():
        assert iso in text
        text = text.replace(iso, local)
    assert portfolio(text) == portfolio(common)


@pytest.mark.parametrize(
    ("written", "value"),
    [
        ("40,5", 40.5), ("1234,56", 1234.56), ("1.234,56", 1234.56), ("1.234.567", 1234567),
        ("1.234.567,8", 1234567.8), ("40.5", 40.5), ("0.015", 0.015), ("1234", 1234),
        (" 1,234 ", 1.234), ("12.5000", 12.5),
    ],
)  # fmt: skip
def test_numbers(written, value):
    (position,) = portfolio(HEADER + f"ACAO;DEMO3;-{written.strip()};{written};\n").positions
    assert (position.quantity, position.price) == (-value, value)


def test_a_number_with_two_readings_is_refused():
    with pytest.raises(PortfolioValidationError) as error:
        portfolio(HEADER + "ACAO;DEMO3;1.000;40;\nACAO;DEMO4;10;-1.234;\n")
    assert error.value.errors == [
        "linha 2 [quantity]: 1.000 pode ser 1000 ou 1,000; escreva de um desses jeitos",
        "linha 3 [price]: -1.234 pode ser -1234 ou -1,234; escreva de um desses jeitos",
    ]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("ACAO;DEMO3;1,2,3;40;", r"linha 2 \[quantity\]: deve ser um numero"),
        ("ACAO;DEMO3;1.23,4;40;", r"linha 2 \[quantity\]: deve ser um numero"),
        ("RENDA_FIXA;LTN;1;40;31/02/2031", r"linha 2 \[maturity\]: deve ser uma data"),
        ("RENDA_FIXA;LTN;1;40;01/02/31", r"linha 2 \[maturity\]: deve ser uma data"),
    ],
)
def test_what_is_not_recognized_is_pointed_out(row, message):
    with pytest.raises(PortfolioValidationError, match=message):
        portfolio(HEADER + row + "\n")


def test_empty_rows_and_columns_left_by_excel_are_ignored():
    text = "asset_type;ticker;quantity;price;;\nACAO;DEMO3;10;40;;\n;;;;;\nACAO;DEMO4;x;40;;\n"
    with pytest.raises(PortfolioValidationError, match=r"^linha 4 \[quantity\]: [^;]*$"):
        portfolio(text)
    assert len(portfolio(text.replace(";x;", ";1;")).positions) == 2


def test_only_number_and_date_columns_change():
    table = read_table(StringIO("a; b ;d\n1.234;1,5;02/01/2031\n"), ["d"], lambda name: name == "b")
    assert table.to_dict("records") == [{"a": "1.234", "b": "1.5", "d": "2031-01-02"}]


def test_the_comma_format_keeps_its_rules():
    text = "asset_type,ticker,quantity,price\nACAO,DEMO3,1.234,40\n"
    assert portfolio(text).positions[0].quantity == 1.234
    with pytest.raises(PortfolioValidationError, match="deve ser uma data"):
        portfolio(
            "asset_type,ticker,quantity,price,maturity\nRENDA_FIXA,LTN,1,40,01/02/2031\n"
        )


def test_prices_from_excel():
    text = "date;PETR4;VALE3;NOVA3;\n02/01/2026;30,5;1.060,25;;\n05/01/2026;31;;;\n;;;;\n"
    provider = CsvPriceProvider(StringIO(text))
    # sem nenhum preco, o ticker continua sendo do arquivo, e nao vai para a EODHD
    assert provider.tickers == {"PETR4", "VALE3", "NOVA3"}
    prices = provider.get_prices(
        ["PETR4", "VALE3"], date(2026, 1, 1), date(2026, 1, 31)
    )
    assert [day.date() for day in prices.index] == [date(2026, 1, 2), date(2026, 1, 5)]
    assert prices["PETR4"].tolist() == [30.5, 31]
    assert prices["VALE3"].iloc[0] == 1060.25 and prices["VALE3"].isna().iloc[1]
    with pytest.raises(ValueError, match="1.060 pode ser 1060 ou 1,060"):
        CsvPriceProvider(StringIO(text.replace("1.060,25", "1.060")))
    with pytest.raises(ValueError, match="CSV de precos invalido"):
        CsvPriceProvider(StringIO(text.replace("30,5", "abc")))


def test_the_ambiguous_error_lists_every_cell():
    with pytest.raises(AmbiguousNumberError) as error:
        read_table(StringIO("d;x\n1;1.234\n2;5.678\n"), ["d"], lambda name: name == "x")
    assert len(error.value.cells) == 2
