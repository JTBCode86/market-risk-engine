"""Compara precos e variacoes da renda fixa com os precos oficiais do Tesouro Direto.

Fonte: Tesouro Transparente, licenca ODbL. As curvas vem das mesmas taxas: a comparacao de
variacoes mede so o erro de montar a curva. Resultados comentados em docs/VALIDACAO_FASE2.md.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.request import urlopen

import numpy as np

from market_risk_engine.bonds import Bond, BondType, price_from_curves, price_from_rate
from market_risk_engine.curve_data import default_cache_dir
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.treasury_curves import TESOURO_URL, TreasuryCurveProvider

KINDS = {
    "Tesouro Prefixado": BondType.LTN,
    "Tesouro Prefixado com Juros Semestrais": BondType.NTN_F,
    "Tesouro IPCA+": BondType.NTN_B_PRINCIPAL,
    "Tesouro IPCA+ com Juros Semestrais": BondType.NTN_B,
    "Tesouro Selic": BondType.LFT,
}


def main() -> None:
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=365)
    official = load_official(start, end)
    history = TreasuryCurveProvider(default_cache_dir()).get_history(start, end)
    compare_prices(official, IndexProvider(default_cache_dir()))
    for horizon in (1, 10):
        compare_changes(official, {c.ref_date: c for c in history}, horizon)


def load_official(start: date, end: date) -> dict[Bond, dict[date, tuple[float, float]]]:
    """Taxa de venda e PU base por titulo e data."""
    with urlopen(TESOURO_URL, timeout=60) as response:
        rows = csv.DictReader(response.read().decode("latin-1").splitlines(), delimiter=";")
    result: dict[Bond, dict[date, tuple[float, float]]] = defaultdict(dict)
    for row in rows:
        day, kind = _date(row["Data Base"]), KINDS.get(row["Tipo Titulo"])
        maturity, price = _date(row["Data Vencimento"]), _number(row["PU Base Manha"])
        if kind and start <= day <= end and maturity > day and price > 0:
            result[Bond(kind, maturity)][day] = _number(row["Taxa Venda Manha"]) / 100, price
    return result


def compare_prices(official, indexes: IndexProvider) -> None:
    """Preco pela taxa oficial contra o preco oficial, em todos os titulos e datas."""
    print("Preco pela taxa oficial: diferenca absoluta em % (mediana, maxima, n)")
    vna_cache: dict[tuple[bool, date], float] = {}
    errors = defaultdict(list)
    for bond, days in official.items():
        for day, (rate, price) in days.items():
            vna = None
            if bond.kind not in (BondType.LTN, BondType.NTN_F):
                key = bond.kind is BondType.LFT, day
                if key not in vna_cache:
                    vna_cache[key] = (indexes.lft_vna if key[0] else indexes.ntnb_vna)(day)
                vna = vna_cache[key]
            error = abs(price_from_rate(bond, day, rate, vna) / price - 1) * 100
            errors[bond.kind.value].append(error)
    for kind, values in sorted(errors.items()):
        print(f"  {kind:16} {np.median(values):.4f} {max(values):.4f} {len(values)}")


def compare_changes(official, curves, horizon: int) -> None:
    """Variacao em `horizon` pregoes pelas curvas contra a do preco oficial, sem dias de juros."""
    print(f"Variacao em {horizon} dia(s), em %: correlacao | desvio e perda 95% (curvas, oficial)")
    for bond, days in sorted(official.items(), key=lambda x: (x[0].kind.value, x[0].maturity)):
        common = sorted(days.keys() & curves.keys())
        if bond.kind is BondType.LFT or len(common) < 200:
            continue
        try:
            values = {d: price_from_curves(bond, curves[d], vna=1.0) for d in common}
        except ValueError:  # titulo novo, mais longo que a curva comum ao periodo
            print(f"  {bond.kind.value:16} {bond.maturity} fora da curva")
            continue
        model, real = [], []
        for before, after in zip(common, common[horizon:], strict=False):
            if len(bond.cash_flows(before)) == len(bond.cash_flows(after)):
                model.append(values[after] / values[before] - 1)
                real.append(days[after][1] / days[before][1] - 1)
        m, r = np.array(model) * 100, np.array(real) * 100
        print(
            f"  {bond.kind.value:16} {bond.maturity} {np.corrcoef(m, r)[0, 1]:.2f} | "
            f"{m.std(ddof=1):.2f} {r.std(ddof=1):.2f} | "
            f"{np.quantile(-m, 0.95):.2f} {np.quantile(-r, 0.95):.2f}"
        )


def _date(text: str) -> date:
    return datetime.strptime(text, "%d/%m/%Y").date()


def _number(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


if __name__ == "__main__":
    main()
