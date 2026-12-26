"""Mantem as fontes publicas em cache, para que o usuario nao espere pelos downloads.

Os precos da EODHD ficam de fora: cada ticker gasta uma das consultas diarias do usuario.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

from market_risk_engine.curve_data import default_cache_dir
from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.indicators import IndicatorProvider
from market_risk_engine.market_index import MarketIndexProvider
from market_risk_engine.stress import LOOKBACK_DAYS
from market_risk_engine.treasury_curves import TreasuryCurveProvider

# so confere as datas; o download acontece quando o cache vence
CHECK_SECONDS = 600

_log = logging.getLogger(__name__)


def preload(
    curves: TreasuryCurveProvider,
    indexes: IndexProvider,
    cvm: CvmPriceProvider,
    indicators: IndicatorProvider,
    market_index: MarketIndexProvider,
    day: date,
) -> None:
    """Atualiza o que estiver vencido; a falha de uma fonte nao impede as outras."""

    def attempt(load: Callable[[], object]) -> object:
        try:
            return load()
        except Exception as exc:  # noqa: BLE001 - um erro aqui encerraria a pre-carga
            _log.warning("pre-carga: %s", exc)
            return None

    found = attempt(lambda: curves.get_curves(day))
    # os indices sao pedidos na data das curvas, que pode ser anterior a `day`
    ref_date = found.ref_date if found else day
    attempt(lambda: indexes.ntnb_vna(ref_date))
    attempt(lambda: indexes.lft_vna(ref_date))
    attempt(lambda: cvm.get_prices(ref_date))
    attempt(lambda: indicators.get(datetime.now(UTC).date()))
    # por ultimo: na primeira vez leva alguns minutos
    attempt(lambda: market_index.refresh(day - timedelta(days=LOOKBACK_DAYS), day))


@contextmanager
def background_preload() -> Iterator[None]:
    """Roda `preload` agora e a cada `CHECK_SECONDS`, em outra thread."""
    stop = threading.Event()

    def run() -> None:
        folder = default_cache_dir()
        providers = (
            TreasuryCurveProvider,
            IndexProvider,
            CvmPriceProvider,
            IndicatorProvider,
            MarketIndexProvider,
        )
        sources = [provider(folder) for provider in providers]
        while not stop.is_set():
            preload(*sources, datetime.now(UTC).date() - timedelta(days=1))
            stop.wait(CHECK_SECONDS)

    threading.Thread(target=run, name="preload", daemon=True).start()
    try:
        yield
    finally:
        stop.set()
