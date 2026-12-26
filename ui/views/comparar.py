import streamlit as st

from calculation import choose_case, header, needs_portfolio
from charts import value_bars
from client import ApiError, api
from compare_report import (
    EFFECTS,
    SAME,
    class_changes,
    class_view,
    difference,
    position_changes,
    share_difference,
    summary_table,
)
from formatting import number, percent
from saved import opened_id
from var_report import pick

BEFORE = "before"


def bases(current: dict) -> dict:
    """Com o que a carteira atual pode ser comparada: a versao sem a edicao e as outras salvas."""
    found = {BEFORE: "Antes da edição"} if current.get("original") else {}
    saved = st.session_state.get("saved_ids", {})
    return found | {id_: f"{name} (salva)" for name, id_ in saved.items() if id_ != opened_id()}


def base_payload(choice, current: dict) -> dict:
    if choice == BEFORE:
        return current["payload"] | {"csv": current["original"]}
    record = api("GET", f"portfolios/{choice}")
    return {key: record[key] for key in ("csv", "prices_csv") if record[key] is not None}


def compare(choice, current: dict) -> dict:
    """Calcula as duas carteiras; sem o nome delas, nada vai para o historico dos limites."""
    payload = base_payload(choice, current)
    summary = api("POST", "portfolio/validate", json={"csv": payload["csv"]})
    base = api("POST", "portfolio/var", timeout=150, json=payload)
    report = st.session_state.get("report") or api(
        "POST", "portfolio/var", timeout=150, json=current["payload"]
    )
    return {"choice": choice, "summary": summary, "base": base, "report": report}


def show(result: dict, current: dict, base_name: str) -> None:
    base, report = result["base"], result["report"]
    method, confidence, days = choose_case()
    (before,) = pick(base["results"], confidence, days, method)
    (now,) = pick(report["results"], confidence, days, method)

    value, var, share = st.columns(3)
    metric(value, "Valor de mercado (R$)", base["market_value"], report["market_value"])
    metric(var, "VaR (R$)", before["amount"], now["amount"], "inverse")
    change = share_difference(before["pct"], now["pct"])
    show_metric(share, "VaR (% da exposição)", percent(now["pct"], 2), change, "inverse")
    st.caption(f"Os números são da carteira atual. A diferença é em relação a: {base_name}.")
    if (base["start"], base["end"]) != (report["start"], report["end"]):
        st.warning(
            "As duas carteiras não usam os mesmos dias de dados. Parte da diferença pode vir disso."
        )
    rows = [
        ("Valor de mercado", base["market_value"], report["market_value"]),
        ("Exposição", base["gross_exposure"], report["gross_exposure"]),
        ("VaR", before["amount"], now["amount"]),
        ("CVaR", before["cvar"], now["cvar"]),
    ]
    st.dataframe(summary_table(rows, base_name), hide_index=True, width="stretch")

    st.subheader("Diferença do VaR por classe")
    table = class_changes(
        pick(base["by_class"], confidence, days, method),
        pick(report["by_class"], confidence, days, method),
    )
    moved = table[table["texto"] != SAME]
    if moved.empty:
        st.info("O VaR de nenhuma classe mudou.")
    else:
        chart = value_bars(moved, "classe", "diferenca", "texto", "Classe", EFFECTS)
        st.altair_chart(chart, width="stretch")
        st.caption(
            "Cada classe como se fosse a carteira inteira. A soma das diferenças não é a do VaR "
            "total, porque as classes não perdem todas no mesmo dia."
        )
    st.dataframe(class_view(table, base_name), hide_index=True, width="stretch")

    st.subheader("O que mudou nas posições")
    changes = position_changes(result["summary"]["items"], current["summary"]["items"])
    if changes.empty:
        st.info("As posições são iguais.")
    else:
        st.dataframe(changes, hide_index=True, width="stretch")


def metric(column, label: str, base: float, now: float, color: str = "off") -> None:
    show_metric(column, label, number(now), difference(base, now), color)


def show_metric(column, label: str, value: str, change: str, color: str) -> None:
    same = change == SAME
    column.metric(
        label,
        value,
        change,
        delta_color="off" if same else color,
        delta_arrow="off" if same else "auto",
        border=True,
    )


header("Comparar", "O que muda no risco de uma carteira para outra.")
current = needs_portfolio()
if current:
    options = bases(current)
    if options:
        choice = st.selectbox("Comparar a carteira atual com", list(options), format_func=options.get)
        if st.button("Comparar", type="primary"):
            st.session_state.pop("comparison", None)
            with st.spinner("Calculando as duas. A primeira vez do dia pode levar alguns minutos."):
                try:
                    st.session_state["comparison"] = compare(choice, current)
                except ApiError as e:
                    st.error(str(e))
        result = st.session_state.get("comparison")
        if result and result["choice"] == choice:
            show(result, current, options[choice])
    else:
        st.info(
            "Falta uma carteira para comparar. Na tela **Carteira**, edite as posições para comparar "
            "o antes e o depois, ou salve esta carteira e abra outra."
        )
