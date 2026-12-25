import json
import os
from datetime import date

import pytest
from fastapi.testclient import TestClient

from market_risk_engine import api
from market_risk_engine.index_data import IndexSourceError, StuckAnswerError
from market_risk_engine.indicators import IndicatorProvider

DAY = date(2026, 12, 25)
NAMES = ["selic_target", "selic", "ipca_12m", "usd", "eur"]


class FakeIndicators:
    """Respostas no formato do SGS, da PTAX e do IBGE, com valores ficticios."""

    def __init__(self, **failures):
        self.failures, self.urls = failures, []

    def __call__(self, url):
        self.urls.append(url)
        # o SGS nem sempre devolve as datas em ordem
        sgs = [{"data": "24/12/2026", "valor": "5.5"}, {"data": "23/12/2026", "valor": "5.4"}]
        if "ibge" in url:
            name, body = "ipca_12m", [{"resultados": [{"series": [{"serie": {"202611": "4.82"}}]}]}]
        elif "PTAX" in url:
            row = {"cotacaoVenda": 6.1, "dataHoraCotacao": "2026-12-24 11:08:38.123437"}
            name, body = "eur", {"value": [row]}
        else:
            code = url.split("sgs.")[1].split("/")[0]
            name, body = {"432": "selic_target", "1178": "selic", "1": "usd"}[code], sgs
        failure = self.failures.get(name)
        if isinstance(failure, Exception):
            raise failure
        return json.dumps(body if failure is None else failure).encode()


def test_reads_every_source_in_order(tmp_path):
    fetch = FakeIndicators()
    found = IndicatorProvider(tmp_path, fetch).get(DAY)
    assert [item.name for item in found.indicators] == NAMES and found.missing == []
    last = {item.name: (item.history[-1].day, item.history[-1].value) for item in found.indicators}
    assert last["usd"] == (date(2026, 12, 24), 5.5)
    assert last["eur"] == (date(2026, 12, 24), 6.1)
    assert last["ipca_12m"] == (date(2026, 11, 1), 4.82)
    # a meta da Selic vem com datas futuras: o pedido vai so ate hoje
    (selic,) = (url for url in fetch.urls if "sgs.432/" in url)
    assert "dataInicial=24/12/2025&dataFinal=25/12/2026" in selic
    (euro,) = (url for url in fetch.urls if "PTAX" in url)
    assert "'12-24-2025'" in euro and "'12-25-2026'" in euro


@pytest.mark.parametrize(
    "failure", [IndexSourceError("fora do ar"), [], [{"data": "x"}], [{"valor": "1"}]]
)
def test_one_failure_does_not_hide_the_others(tmp_path, failure):
    found = IndicatorProvider(tmp_path, FakeIndicators(usd=failure)).get(DAY)
    assert found.missing == ["usd"]
    assert [item.name for item in found.indicators] == [n for n in NAMES if n != "usd"]


def test_a_stuck_answer_is_asked_with_another_start(tmp_path):
    fetch, stuck = FakeIndicators(), "sgs.1/dados?formato=json&dataInicial=24/12/2025"

    def answer(url):
        if stuck in url:
            raise StuckAnswerError("304")
        return fetch(url)

    assert IndicatorProvider(tmp_path, answer).get(DAY).missing == []
    assert any("sgs.1/dados?formato=json&dataInicial=23/12/2025" in url for url in fetch.urls)


def test_stored_values_survive_a_failure(tmp_path):
    fetch = FakeIndicators()
    provider = IndicatorProvider(tmp_path, fetch)
    first = provider.get(DAY)
    assert provider.get(DAY) == first and len(fetch.urls) == len(NAMES)
    for path in tmp_path.glob("indicator_*.json"):
        os.utime(path, (0, 0))
    fetch.failures = dict.fromkeys(NAMES, IndexSourceError("fora do ar"))
    assert provider.get(DAY) == first and len(fetch.urls) == 2 * len(NAMES)


def test_route_answers_or_explains(tmp_path):
    client = TestClient(api.app)
    fetch = FakeIndicators(eur=IndexSourceError("fora do ar"))
    provider = api.app.dependency_overrides
    provider[api.get_indicator_provider] = lambda: IndicatorProvider(tmp_path / "a", fetch)
    try:
        body = client.get("/market/indicators").json()
        assert body["missing"] == ["eur"]
        assert body["indicators"][3]["history"][-1] == {"day": "2026-12-24", "value": 5.5}
        down = FakeIndicators(**dict.fromkeys(NAMES, IndexSourceError("fora do ar")))
        provider[api.get_indicator_provider] = lambda: IndicatorProvider(tmp_path / "b", down)
        answer = client.get("/market/indicators")
        assert (answer.status_code, answer.json()["detail"]) == (502, "fora do ar")
    finally:
        provider.clear()
