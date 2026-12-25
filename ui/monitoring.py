"""Tabelas e graficos do consumo dos limites, a partir dos itens devolvidos pela API."""

import altair as alt
import pandas as pd

TIMEZONE = "America/Sao_Paulo"
STATUSES = {"OK": "✓ Dentro", "WARNING": "▲ Atenção", "BREACHED": "✕ Estourado"}
STATUS_COLORS = {"OK": "#0aac23", "WARNING": "#fbb315", "BREACHED": "#dc3c3d"}
SCOPES = {
    "PORTFOLIO": "Carteira",
    "ACAO": "Ações",
    "FII": "FIIs",
    "OPCAO": "Opções",
    "CRI": "CRI",
    "CRA": "CRA",
    "DEBENTURE": "Debêntures",
    "RENDA_FIXA": "Renda fixa",
}
METHODS = {"historical": "histórico", "parametric": "paramétrico", "monte_carlo": "Monte Carlo"}
# acima disso a barra para de crescer, para um limite estourado nao esmagar os outros
MAX_BAR = 1.5
VAR_COLOR, LIMIT_COLOR = "#338ced", "#808080"


def brl(value: float) -> str:
    return "R$ " + _swap(f"{value:,.2f}")


def percent(value: float) -> str:
    return _swap(f"{value * 100:,.1f}") + "%"


def _swap(number: str) -> str:
    return number.translate(str.maketrans(",.", ".,"))


def usage_table(items: list[dict]) -> pd.DataFrame:
    """Uma linha por limite, do maior para o menor consumo."""
    table = pd.DataFrame(items)
    table["limite"] = [_name(item) for item in items]
    table["consumo"] = table["usage"].map(percent)
    table["situacao"] = table["status"].map(STATUSES)
    table["var"] = table["var_amount"].map(brl)
    table["maximo"] = table["limit_amount"].map(brl)
    return table.sort_values("usage", ascending=False, ignore_index=True)


def _name(item: dict) -> str:
    days = item["horizon_days"]
    return (
        f"{SCOPES[item['scope']]}, {METHODS[item['method']]}, "
        f"{item['confidence'] * 100:.0f}%, {days} {'dia' if days == 1 else 'dias'}"
    )


def history_table(items: list[dict]) -> pd.DataFrame:
    """Uma linha por limite e calculo, no horario de Brasilia."""
    table = usage_table(items)
    table["quando"] = pd.to_datetime(table["checked_at"], utc=True, format="ISO8601")
    # o grafico mostra a hora como veio; sem o fuso, o navegador nao converte de novo
    table["quando"] = table["quando"].dt.tz_convert(TIMEZONE).dt.tz_localize(None)
    return table.sort_values("quando", ignore_index=True, kind="stable")


def latest(items: list[dict]) -> list[dict]:
    """Os itens do ultimo calculo; a API devolve do mais antigo para o mais recente."""
    return [item for item in items if item["checked_at"] == items[-1]["checked_at"]]


def usage_chart(table: pd.DataFrame) -> alt.LayerChart:
    """Barra de consumo de cada limite; a linha marca 100%."""
    data = table.assign(
        barra=table["usage"].clip(upper=MAX_BAR), rotulo=table["consumo"] + "  " + table["situacao"]
    )
    y = alt.Y("limite:N", sort=None, title=None, axis=alt.Axis(labelLimit=320, ticks=False))
    x = alt.X(
        "barra:Q",
        title="Consumo do limite",
        scale=alt.Scale(domain=[0, MAX_BAR * 1.35]),
        axis=alt.Axis(values=[0, 0.5, 1], format="%"),
    )
    base = alt.Chart(data).encode(y=y, x=x, tooltip=_tooltip())
    bars = base.mark_bar(height=18, cornerRadiusEnd=4).encode(
        color=alt.Color(
            "status:N",
            scale=alt.Scale(domain=list(STATUS_COLORS), range=list(STATUS_COLORS.values())),
            legend=None,
        )
    )
    # em coluna, a direita das barras, para nenhum texto cair sobre a linha de 100%
    labels = base.mark_text(align="left", dx=8, color=LIMIT_COLOR, size=13).encode(
        text="rotulo:N", x=alt.datum(MAX_BAR)
    )
    full = alt.Chart(pd.DataFrame({"x": [1]})).mark_rule(color=LIMIT_COLOR, size=2).encode(x="x:Q")
    return (bars + full + labels).properties(height=alt.Step(38))


def history_chart(table: pd.DataFrame) -> alt.LayerChart:
    """VaR e limite, em R$, a cada calculo de um unico limite."""
    x = alt.X("quando:T", title=None, axis=alt.Axis(format="%d/%m %H:%M", labelAngle=0, tickCount=6))
    thousands = "replace(format(datum.value, ',.0f'), /,/g, '.')"
    y = alt.Y("valor:Q", title="R$", scale=alt.Scale(zero=True), axis=alt.Axis(labelExpr=thousands))
    color = alt.Color(
        "serie:N",
        title=None,
        scale=alt.Scale(domain=["VaR", "Limite"], range=[VAR_COLOR, LIMIT_COLOR]),
        legend=alt.Legend(orient="top"),
    )
    base = alt.Chart(table).encode(x=x, tooltip=[_when(), *_tooltip()])
    var = base.transform_calculate(serie="'VaR'", valor="datum.var_amount")
    limit = base.transform_calculate(serie="'Limite'", valor="datum.limit_amount")
    return (
        # o limite vale ate o calculo seguinte: muda em degrau
        limit.mark_line(interpolate="step-after", strokeDash=[6, 4], size=2).encode(y=y, color=color)
        + limit.mark_point(filled=True, size=20).encode(y=y, color=color)
        + var.mark_line(size=2).encode(y=y, color=color)
        + var.mark_point(filled=True, size=70).encode(y=y, color=color)
    )


def _when() -> alt.Tooltip:
    return alt.Tooltip("quando:T", title="Quando", format="%d/%m/%Y %H:%M")


def _tooltip() -> list[alt.Tooltip]:
    fields = {"limite": "Limite", "var": "VaR", "maximo": "Máximo"}
    fields |= {"consumo": "Consumo", "situacao": "Situação"}
    return [alt.Tooltip(f"{field}:N", title=title) for field, title in fields.items()]
