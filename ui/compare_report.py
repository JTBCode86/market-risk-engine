"""Tabelas da tela Comparar: o que muda da carteira de base para a atual."""

from collections import defaultdict
from datetime import date

import pandas as pd
from pandas.io.formats.style import Styler

from formatting import CLASSES, brl, number, percent
from portfolio import COLUMNS, FORMATS

# nomes de um VaR que sobe e de um que desce
EFFECTS = ("Mais risco", "Menos risco")
SAME = "Sem diferença"
KEY = ("asset_type", "ticker", "maturity")
# o valor so repete o que mudou na quantidade ou no preco
COMPARED = [name for name in COLUMNS if name not in ("asset_type", "ticker", "market_value")]


def signed(change: float) -> str:
    return ("+" if change > 0 else "") + brl(change)


def difference(base: float, current: float) -> str:
    """A diferenca em R$ e, se a base nao for zero, em %."""
    change = current - base
    if abs(change) < 0.005:
        return SAME
    if abs(base) < 0.005:
        return signed(change)
    share = change / abs(base)
    return f"{signed(change)} ({'+' if share > 0 else ''}{percent(share)})"


def share_difference(base: float, current: float) -> str:
    change = round((current - base) * 100, 2)
    return f"{'+' if change > 0 else ''}{number(change)} p.p." if change else SAME


def summary_table(rows: list[tuple[str, float, float]], base_name: str) -> pd.DataFrame:
    return pd.DataFrame(
        [(name, brl(base), brl(now), difference(base, now)) for name, base, now in rows],
        columns=["Medida", base_name, "Carteira atual", "Diferença"],
    )


def class_changes(base: list[dict], current: list[dict]) -> pd.DataFrame:
    """VaR de cada classe nas duas carteiras, da que mais aumentou para a que mais caiu."""
    before, now = ({item["asset_class"]: item["amount"] for item in x} for x in (base, current))
    table = pd.DataFrame({"base": before, "atual": now}).fillna(0.0)
    table["diferenca"] = table["atual"] - table["base"]
    table["classe"] = table.index.map(CLASSES)
    table["efeito"] = [EFFECTS[change < 0] for change in table["diferenca"]]
    table["texto"] = [difference(b, a) for b, a in zip(table["base"], table["atual"], strict=True)]
    return table.sort_values("diferenca", ascending=False, ignore_index=True)


def class_view(table: pd.DataFrame, base_name: str) -> Styler:
    columns = {"classe": "Classe", "base": base_name, "atual": "Carteira atual", "texto": "Diferença"}
    view = table[list(columns)].rename(columns=columns)
    return view.style.format({base_name: brl, "Carteira atual": brl})


def position_changes(base: list[dict], current: list[dict]) -> pd.DataFrame:
    """Posicoes incluidas, retiradas e alteradas; as iguais ficam de fora."""
    left, added = _without_equal(base, current)
    pairs = []
    # primeiro o mesmo papel com o mesmo vencimento; depois, so o mesmo papel
    for key in (KEY, KEY[:2]):
        found, left, added = _match(left, added, key)
        pairs += found
    rows = [("Alterada", new, _changes(old, new)) for old, new in pairs]
    rows += [("Incluída", item, _size(item)) for item in added]
    rows += [("Retirada", item, _size(item)) for item in left]
    return pd.DataFrame(
        [(kind, CLASSES[item["asset_type"]], item["ticker"], text) for kind, item, text in rows],
        columns=["Mudança", "Classe", "Ativo", "Detalhe"],
    )


def _without_equal(base: list[dict], current: list[dict]) -> tuple[list[dict], list[dict]]:
    left, added = list(base), []
    for item in current:
        if item in left:
            left.remove(item)
        else:
            added.append(item)
    return left, added


def _match(base: list[dict], current: list[dict], key: tuple[str, ...]) -> tuple[list, list, list]:
    """Pares com a mesma chave, na ordem em que aparecem, e o que sobra de cada lado."""
    waiting = defaultdict(list)
    for item in base:
        waiting[tuple(item[name] for name in key)].append(item)
    pairs, added = [], []
    for item in current:
        same = waiting[tuple(item[name] for name in key)]
        if same:
            pairs.append((same.pop(0), item))
        else:
            added.append(item)
    return pairs, [item for items in waiting.values() for item in items], added


def _changes(old: dict, new: dict) -> str:
    return "; ".join(
        f"{COLUMNS[name]}: {_text(name, old[name])} → {_text(name, new[name])}"
        for name in COMPARED
        if old[name] != new[name]
    )


def _size(item: dict) -> str:
    return f"{_text('quantity', item['quantity'])} × {brl(item['price'])} = {brl(item['market_value'])}"


def _text(name: str, value) -> str:
    if value is None:
        return "vazio"
    if name == "maturity":
        value = date.fromisoformat(value)
    return FORMATS.get(COLUMNS[name], str)(value)
