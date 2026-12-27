import io
import zipfile
from datetime import date
from urllib.error import HTTPError

import pytest

from market_risk_engine.cvm_data import CvmSourceError
from market_risk_engine.fund_income import FundIncomeProvider, parse_income

COLUMNS = (
    "Data_Referencia;Versao;Total_Numero_Cotistas;Cotas_Emitidas;Valor_Patrimonial_Cotas;"
    "Percentual_Dividend_Yield_Mes;Percentual_Amortizacao_Cotas_Mes;"
    "Percentual_Rentabilidade_Patrimonial_Mes"
)
CNPJ = "11.111.111/0001-11"


def row(month, nav=100.0, income=0.01, returned=0.0, growth=0.001, **other):
    values = {
        "fund": CNPJ, "version": 1, "holders": 10, "units": 1000, "code": "AAAA",
    } | other  # fmt: skip
    return values | {
        "month": month, "nav": nav, "income": income, "returned": returned, "growth": growth,
    }  # fmt: skip


def archive(rows, year=2026, column="CNPJ_Fundo_Classe"):
    values = [f"{column};{COLUMNS}"]
    names = [f"{column};Data_Referencia;Versao;{column.replace('CNPJ', 'Nome')};Codigo_ISIN"]
    for r in rows:
        key = f"{r['fund']};{r['month']};{r['version']}"
        numbers = ("holders", "units", "nav", "income", "returned", "growth")
        values.append(";".join([key, *(str(r[n]) for n in numbers)]))
        code = f"BR{r['code']}CTF004" if r["code"] else ""
        names.append(f"{key};Fundo São {r['code']};{code}")
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as file:
        for kind, lines in (("complemento", values), ("geral", names)):
            text = "\n".join(lines).encode("latin-1")
            file.writestr(f"inf_mensal_fii_{kind}_{year}.csv", text)
    return content.getvalue()


def months(tmp_path, rows, first=2, last=3, ticker="AAAA11"):
    provider = FundIncomeProvider(tmp_path, lambda year: archive(rows) if year == 2026 else None)
    return provider.get_income([ticker], date(2026, first, 1), date(2026, last, 1))[ticker].months


def test_the_percentage_applies_to_the_previous_month_value(tmp_path):
    rows = [
        row("2026-01-01", 160.0),
        row("2026-02-01", 165.0, income=0.006875),
        row("2026-03-01", 150.0, income=0.01, returned=0.1),
    ]
    february, march = months(tmp_path, rows)
    assert (february.month, february.income) == (date(2026, 2, 1), pytest.approx(1.10))
    assert (march.income, march.amortization) == pytest.approx((1.65, 16.5))


def test_the_last_version_of_a_report_counts(tmp_path):
    rows = [
        row("2026-01-01"),
        row("2026-02-01", income=0.02, version=2),
        row("2026-02-01", income=0.05, version=1),
    ]
    assert months(tmp_path, rows, last=2)[0].income == pytest.approx(2)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"income": ""}, "missing"),
        ({"income": 0, "growth": 0}, "missing"),
        ({"income": -0.001}, "negative"),
        ({"returned": -0.1}, "negative"),
        ({"income": 0.94}, "too_high"),
        ({"returned": 2.5}, "too_high"),
        ({"income": 0.01, "returned": 0.01}, "repeated"),
        ({"nav": 40}, "bad_unit_value"),
        ({"nav": 0}, "bad_unit_value"),
        ({"nav": 10, "units": 10_000}, "unit_changed"),
    ],
)
def test_values_that_make_no_sense_are_left_out(tmp_path, change, problem):
    (found,) = months(tmp_path, [row("2026-01-01"), row("2026-02-01", **change)], last=2)
    assert (found.problem, found.income, found.amortization) == (problem, 0, 0)


def test_months_without_a_report_are_missing(tmp_path):
    found = months(tmp_path, [row("2026-01-01"), row("2026-02-01"), row("2026-04-01")], 1, 4)
    # janeiro nao tem o valor do mes anterior; abril tambem nao, porque falta marco
    problems = ["bad_unit_value", None, "missing", "bad_unit_value"]
    assert [m.problem for m in found] == problems


def test_a_large_return_of_capital_is_not_an_error(tmp_path):
    rows = [row("2026-01-01"), row("2026-02-01", nav=3, income=0, returned=0.97)]
    assert months(tmp_path, rows, last=2)[0].amortization == pytest.approx(97)


@pytest.mark.parametrize(("units", "nav", "each"), [(10_000, 10.0, 0.1), (100, 1000.0, 10.0)])
def test_older_months_follow_the_number_of_units_of_today(tmp_path, units, nav, each):
    # 1 cota virou 10, ou 10 viraram 1: o mesmo dinheiro, dividido pelas cotas de hoje
    rows = [row("2026-01-01"), row("2026-02-01")]
    rows += [row(f"2026-0{m}-01", nav, units=units) for m in (3, 4)]
    found = months(tmp_path, rows, 2, 4)
    assert [m.problem for m in found] == [None, "unit_changed", None]
    assert (found[0].income, found[2].income) == pytest.approx((each, each))


def test_the_fund_with_more_holders_owns_a_repeated_code(tmp_path):
    other = {"fund": "22.222.222/0001-22", "holders": 5000, "income": 0.02}
    rows = [row(f"2026-0{m}-01") for m in (1, 2)]
    rows += [row("2026-01-01", **other), row("2026-02-01", **other | {"code": ""})]
    # sem o codigo em fevereiro, o fundo continua sendo reconhecido pelo CNPJ
    assert months(tmp_path, rows, last=2)[0].income == pytest.approx(2)


def test_unknown_tickers_are_left_out_without_downloading_for_nothing(tmp_path):
    calls = []

    def fetch(year):
        calls.append(year)
        return archive([row("2026-01-01"), row("2026-02-01")])

    provider = FundIncomeProvider(tmp_path, fetch)
    period = date(2026, 2, 1), date(2026, 2, 1)
    assert provider.get_income(["CDB X", "PETR4"], *period) == {} and not calls
    found = provider.get_income(["AAAA11", "BBBB11"], *period)
    assert list(found) == ["AAAA11"] and found["AAAA11"].name == "Fundo São AAAA"
    provider.get_income(["AAAA11"], *period)
    assert calls == [2026]


def test_old_files_use_another_column_name(tmp_path):
    files = {
        2025: archive([row("2025-12-01", 200.0)], 2025, "CNPJ_Fundo"),
        2026: archive([row("2026-01-01")]),
    }
    january = date(2026, 1, 1)
    provider = FundIncomeProvider(tmp_path, files.get)
    # o rendimento de janeiro usa a cota de dezembro, do outro arquivo
    (found,) = provider.get_income(["AAAA11"], january, january)["AAAA11"].months
    assert found.problem == "bad_unit_value"
    files[2025] = archive([row("2025-12-01", 120.0)], 2025, "CNPJ_Fundo")
    provider = FundIncomeProvider(tmp_path / "outro", files.get)
    (found,) = provider.get_income(["AAAA11"], january, january)["AAAA11"].months
    assert found.income == pytest.approx(1.2)


def test_a_year_not_published_yet_is_not_an_error(tmp_path):
    calls = []

    def fetch(year):
        calls.append(year)
        return archive([row("2026-11-01"), row("2026-12-01")]) if year == 2026 else None

    provider = FundIncomeProvider(tmp_path, fetch)
    for _ in range(2):
        found = provider.get_income(["AAAA11"], date(2026, 12, 1), date(2027, 1, 1))["AAAA11"]
        assert [m.problem for m in found.months] == [None, "missing"]
    assert calls == [2026, 2027]
    with pytest.raises(CvmSourceError, match="nao tem informes"):
        provider.get_income(["AAAA11"], date(2027, 2, 1), date(2027, 3, 1))


@pytest.mark.parametrize("content", [b"nao e zip", archive([row("2026-01-01")], year=2020)])
def test_unexpected_files_are_explained(content):
    with pytest.raises(CvmSourceError, match="informe inesperado"):
        parse_income(content, 2026)


def test_a_file_without_a_known_column_or_code_is_explained():
    with pytest.raises(CvmSourceError, match="informe inesperado"):
        parse_income(archive([row("2026-01-01")], column="CNPJ_Outro"), 2026)
    with pytest.raises(CvmSourceError, match="sem os codigos"):
        parse_income(archive([row("2026-01-01", code="")]), 2026)


@pytest.mark.parametrize("status", [404, 500, None])
def test_download_failures(monkeypatch, tmp_path, status):
    def fail(url, timeout):
        raise HTTPError(url, status, "x", None, None) if status else OSError("sem rede")

    monkeypatch.setattr("market_risk_engine.fund_income.urlopen", fail)
    message = "nao tem informes" if status == 404 else "falha ao baixar os informes"
    with pytest.raises(CvmSourceError, match=message):
        FundIncomeProvider(tmp_path).get_income(["AAAA11"], date(2026, 2, 1), date(2026, 2, 1))
