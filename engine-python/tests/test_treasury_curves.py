import os
from datetime import date
from http.client import IncompleteRead, RemoteDisconnected
from io import BytesIO
from urllib.error import HTTPError, URLError

import pandas as pd
import pytest

from market_risk_engine.bonds import Bond, BondType, price_from_curves, price_from_rate
from market_risk_engine.curve_data import CurveSourceError
from market_risk_engine.shocks import historical_scenarios
from market_risk_engine.treasury_curves import (
    TESOURO_URL,
    BondQuote,
    TreasuryCurveProvider,
    _download,
    build_curves,
    parse_treasury_file,
)

LTN, NTN_F, NTN_B, PRINCIPAL = (
    BondType.LTN,
    BondType.NTN_F,
    BondType.NTN_B,
    BondType.NTN_B_PRINCIPAL,
)
NAMES = {
    LTN: "Tesouro Prefixado",
    NTN_F: "Tesouro Prefixado com Juros Semestrais",
    PRINCIPAL: "Tesouro IPCA+",
    NTN_B: "Tesouro IPCA+ com Juros Semestrais",
}
HEADER = (
    "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;"
    "PU Compra Manha;PU Venda Manha;PU Base Manha\n"
)
MON, TUE, WED = (date(2026, 12, d) for d in (21, 22, 23))
# taxas ficticias
QUOTES = {
    Bond(LTN, date(2028, 1, 1)): 0.13,
    Bond(LTN, date(2030, 1, 1)): 0.135,
    Bond(NTN_F, date(2030, 1, 1)): 0.20,
    Bond(NTN_F, date(2033, 1, 1)): 0.14,
    Bond(NTN_F, date(2037, 1, 1)): 0.142,
    Bond(PRINCIPAL, date(2029, 5, 15)): 0.07,
    Bond(NTN_B, date(2035, 5, 15)): 0.075,
}


def _row(day, bond, rate, base="900,5"):
    value = f"{rate * 100:.2f}".replace(".", ",")
    low = f"{rate * 100 - 0.12:.2f}".replace(".", ",")
    return f"{NAMES[bond.kind]};{bond.maturity:%d/%m/%Y};{day:%d/%m/%Y};{low};{value};1;1;{base}\n"


def _file(days):
    rows = [_row(day, bond, rate) for day, quotes in days.items() for bond, rate in quotes.items()]
    return (HEADER + "".join(rows)).encode("latin-1")


class Fetch:
    def __init__(self, days):
        self.content, self.calls = _file(days), 0

    def __call__(self):
        self.calls += 1
        if isinstance(self.content, Exception):
            raise self.content
        return self.content


def test_curves_reproduce_the_quoted_bonds():
    curves = build_curves(WED, QUOTES)
    assert curves.ref_date == WED
    assert curves.di.rates == curves.pre.rates
    # sem cupom, a taxa da curva e a do proprio titulo
    assert curves.pre.rates[:2] == pytest.approx((0.13, 0.135))
    assert curves.ipca.rates[0] == pytest.approx(0.07)
    for bond, rate in QUOTES.items():
        if rate == 0.20:
            continue  # mesmo vencimento da LTN, que tem prioridade
        expected = price_from_rate(bond, WED, rate, vna=1.0)
        assert price_from_curves(bond, curves, vna=1.0) == pytest.approx(expected, rel=1e-9)


def test_file_uses_sell_rate_and_ignores_bonds_without_price():
    bond = Bond(LTN, date(2028, 1, 1))
    text = HEADER + _row(WED, bond, 0.1345) + _row(WED, Bond(LTN, date(2029, 1, 1)), 0, base="0,0")
    text += "Tesouro Selic;01/03/2029;23/12/2026;0,06;0,07;1;1;20.544,17\n".replace(".", "")
    table = parse_treasury_file(text.encode("latin-1"))
    assert table.to_dict("records") == [
        {"day": "2026-12-23", "kind": "LFT", "maturity": "2029-03-01", "rate": 0.0007}
        | {"bid": 1.0, "ask": 1.0},
        {"day": "2026-12-23", "kind": "LTN", "maturity": "2028-01-01", "rate": 0.1345}
        | {"bid": 1.0, "ask": 1.0},
    ]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<html>manutencao</html>",
        HEADER.encode(),
        _file({WED: QUOTES}).replace(b"01/01/2028", b"2028-01-01"),
        _file({WED: QUOTES}).replace(b"13,50", b"x"),
    ],
    ids=["vazio", "html", "sem-linhas", "data", "taxa"],
)
def test_unexpected_file_is_rejected_and_not_cached(tmp_path, content):
    with pytest.raises(CurveSourceError):
        TreasuryCurveProvider(tmp_path, lambda: content).get_curves(WED)
    assert list(tmp_path.iterdir()) == []


def test_uses_the_last_day_with_rates(tmp_path):
    provider = TreasuryCurveProvider(tmp_path, Fetch({MON: QUOTES, WED: QUOTES}))
    assert provider.get_curves(date(2026, 12, 27)).ref_date == WED
    assert provider.get_curves(TUE).ref_date == MON
    for day in (date(2027, 1, 5), date(2026, 12, 20)):
        with pytest.raises(CurveSourceError, match="nao tem taxas"):
            provider.get_curves(day)


def test_day_without_one_of_the_curves_is_skipped(tmp_path):
    only_pre = {b: r for b, r in QUOTES.items() if b.kind in (LTN, NTN_F)}
    provider = TreasuryCurveProvider(tmp_path, Fetch({MON: QUOTES, TUE: only_pre, WED: QUOTES}))
    assert [c.ref_date for c in provider.get_history(MON, WED)] == [MON, WED]


def test_new_bond_does_not_look_like_a_rate_change(tmp_path):
    # as taxas nao mudam; um titulo estreia fora da curva e outro vence
    new, old = Bond(LTN, date(2029, 1, 1)), Bond(LTN, date(2027, 7, 1))
    days = {MON: QUOTES | {old: 0.10}, TUE: QUOTES, WED: QUOTES | {new: 0.15}}
    provider = TreasuryCurveProvider(tmp_path, Fetch(days))
    history = provider.get_history(MON, WED)
    base = provider.get_curves(WED)
    assert len(base.pre.rates) == len(history[-1].pre.rates) + 1
    flat = {b: r for b, r in QUOTES.items() if b.kind in (LTN, PRINCIPAL)}
    provider = TreasuryCurveProvider(
        tmp_path / "b", Fetch({MON: flat | {old: 0.10}, TUE: flat, WED: flat | {new: 0.15}})
    )
    base = provider.get_curves(WED)
    for shocked in historical_scenarios(provider.get_history(MON, WED), base):
        # sobra so a passagem de um dia na interpolacao
        assert shocked.pre.rates == pytest.approx(base.pre.rates, abs=2e-5)


def test_bond_close_to_maturity_is_left_out(tmp_path):
    quotes = QUOTES | {Bond(LTN, date(2027, 1, 1)): 0.4}
    curves = TreasuryCurveProvider(tmp_path, Fetch({WED: quotes})).get_curves(WED)
    assert curves == build_curves(WED, QUOTES)


def test_cache_is_reused_refreshed_and_survives_failures(tmp_path):
    fetch = Fetch({WED: QUOTES})
    provider = TreasuryCurveProvider(tmp_path, fetch)
    first = provider.get_curves(WED)
    assert provider.get_curves(WED) == first
    assert provider.get_curves(date(2026, 12, 24)) == first
    assert fetch.calls == 1
    (cached,) = tmp_path.iterdir()
    os.utime(cached, (0, 0))
    # o dia pedido ja esta guardado: nao baixa de novo
    assert provider.get_curves(WED) == first and fetch.calls == 1
    assert provider.get_curves(date(2026, 12, 24)) == first and fetch.calls == 2
    os.utime(cached, (0, 0))
    fetch.content = CurveSourceError("fora do ar")
    assert provider.get_curves(date(2026, 12, 24)) == first and fetch.calls == 3


def _priced(day, bond, bid, ask):
    return _row(day, bond, 0.13).replace(";1;1;", f";{ask};{bid};".replace(".", ","))


def test_quotes_are_the_last_comparable_prices_of_each_bond(tmp_path):
    ltn, coupon = Bond(LTN, date(2028, 1, 1)), Bond(NTN_F, date(2030, 1, 1))
    text = HEADER + _priced(MON, ltn, 870.5, 872.5) + _priced(WED, ltn, 877.58, 879.41)
    # na vespera dos juros, a compra sai sem o cupom
    text += _priced(TUE, coupon, 941.35, 945.48) + _priced(WED, coupon, 924.64, 880.45)
    text += "Tesouro Selic;01/03/2029;23/12/2026;0,06;0,07;20569,72;20544,17;20544,17\n"
    provider = TreasuryCurveProvider(tmp_path, lambda: text.encode("latin-1"))
    assert provider.get_quotes(date(2026, 12, 24)) == {
        ltn: BondQuote(WED, 877.58, 879.41),
        coupon: BondQuote(TUE, 941.35, 945.48),
        Bond(BondType.LFT, date(2029, 3, 1)): BondQuote(WED, 20544.17, 20569.72),
    }
    assert provider.get_quotes(MON) == {ltn: BondQuote(MON, 870.5, 872.5)}
    assert provider.get_quotes(date(2027, 1, 10)) == {}


def test_a_file_from_an_older_version_is_replaced_or_still_gives_the_curves(tmp_path, monkeypatch):
    monkeypatch.setattr("market_risk_engine.cache.RETRY_WITH_CACHE", 0)
    fetch = Fetch({WED: QUOTES})
    provider = TreasuryCurveProvider(tmp_path, fetch)
    expected = provider.get_curves(WED)
    (path,) = tmp_path.iterdir()
    old = pd.read_csv(path).drop(columns=["bid", "ask"])
    old.to_csv(path, index=False)
    content, fetch.content = fetch.content, CurveSourceError("fora do ar")
    assert provider.get_curves(WED) == expected and provider.get_quotes(WED) == {}
    fetch.content = content
    assert len(provider.get_quotes(WED)) == len(QUOTES)
    assert provider.get_curves(WED) == expected


@pytest.fixture
def site(monkeypatch):
    """O site do Tesouro com um relogio falso: cada resposta leva `seconds`."""

    class Site:
        def __init__(self):
            self.answers, self.seconds, self.now, self.timeouts = [], 1, 0.0, []

        def urlopen(self, url, timeout):
            assert "tesourotransparente.gov.br" in url
            self.timeouts.append(timeout)
            self.now += self.seconds
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return BytesIO(answer)

        def monotonic(self):
            return self.now

        def sleep(self, seconds):
            self.now += seconds

    fake = Site()
    monkeypatch.setattr("market_risk_engine.treasury_curves.urlopen", fake.urlopen)
    monkeypatch.setattr("market_risk_engine.treasury_curves.time", fake)
    return fake


DROPPED = RemoteDisconnected("caiu")


@pytest.mark.parametrize(
    "error", [DROPPED, URLError(ConnectionRefusedError("recusada")), IncompleteRead(b"meio")]
)
def test_a_dropped_connection_is_tried_again(site, error):
    site.answers = [error, error, b"arquivo"]
    assert _download() == b"arquivo"
    # as tentativas dividem um unico prazo de 90 segundos
    assert site.timeouts == [90, 87, 81]


@pytest.mark.parametrize(
    ("answers", "seconds", "tries"),
    [
        ([DROPPED] * 3, 1, 3),
        # caiu tarde: outra tentativa passaria do prazo de quem espera o calculo
        ([DROPPED], 44, 1),
        ([URLError("sem rede")], 1, 1),
        ([TimeoutError("lento")], 1, 1),
        ([URLError(TimeoutError("lento"))], 1, 1),
        ([HTTPError(TESOURO_URL, 503, "fora do ar", None, None)], 1, 1),
    ],
)
def test_network_failure_is_reported(tmp_path, site, answers, seconds, tries):
    site.answers, site.seconds = list(answers), seconds
    with pytest.raises(CurveSourceError, match="falha ao baixar"):
        TreasuryCurveProvider(tmp_path).get_curves(WED)
    assert len(site.timeouts) == tries
