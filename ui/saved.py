"""Carteiras salvas pela API Java: escolher no painel lateral, salvar e apagar na tela Carteira.

Na sessao: `opened` (carteira aberta sem upload: `id`, `name` e `payload`; a de exemplo nao tem id),
`saved_ids` (id de cada nome salvo) e as mensagens para a proxima execucao.
"""

import streamlit as st

from client import ApiError, api

CONFLICT = 409


def choose_saved() -> None:
    """Lista no painel lateral; some enquanto nao ha carteira salva."""
    error = st.session_state.pop("open_error", None)
    if error:
        st.error(error)
    try:
        saved = {item["id"]: item["name"] for item in api("GET", "portfolios", timeout=5)}
    except ApiError:
        saved = {}
        st.caption("As carteiras salvas estão fora do ar.")
    st.session_state["saved_ids"] = {name: id_ for id_, name in saved.items()}
    if not saved:
        return
    # quem manda e a carteira aberta: um upload ou um erro ao abrir desfaz a escolha
    current = opened_id()
    st.session_state["saved_choice"] = current if current in saved else None
    st.selectbox(
        "Carteiras salvas",
        list(saved),
        index=None,
        format_func=saved.get,
        placeholder="Escolha para abrir",
        key="saved_choice",
        on_change=open_chosen,
    )


def open_chosen() -> None:
    id_ = st.session_state["saved_choice"]
    if id_ is None:
        close()
        return
    try:
        show_opened(api("GET", f"portfolios/{id_}"))
    except ApiError as e:
        st.session_state["open_error"] = str(e)


def show_opened(record: dict) -> None:
    files = ("csv", "prices_csv", "dividends_csv")
    payload = {key: record[key] for key in files if record[key] is not None}
    drop_opened()
    st.session_state["opened"] = {"id": record["id"], "name": record["name"], "payload": payload}
    st.session_state["name"] = record["name"]
    # campos novos descartam os arquivos enviados antes
    for key in ("upload", "prices_upload", "dividends_upload"):
        st.session_state[key] = st.session_state.get(key, 0) + 1


def close() -> None:
    """Fecha a carteira aberta; o nome dela nao pode passar para a proxima."""
    if opened_id() is not None:
        st.session_state["name"] = ""
    drop_opened()


def drop_opened() -> None:
    """A edicao na tela e da carteira que sai, e vai junto."""
    for key in ("opened", "editing", "edited"):
        st.session_state.pop(key, None)


def opened_id() -> int | None:
    return st.session_state.get("opened", {}).get("id")


def show_message() -> None:
    message = st.session_state.pop("saved_message", None)
    if message:
        kind, text = message
        (st.success if kind == "ok" else st.error)(text)


def show_storage(current: dict) -> None:
    """Salvar, alterar e apagar a carteira que esta na tela."""
    name = current["name"]
    id_ = opened_id()
    same_name = st.session_state.get("saved_ids", {}).get(name)
    with st.container(border=True):
        if id_ is not None:
            show_saved(st.session_state["opened"], current)
        elif not name:
            st.markdown(":material/save: Para salvar esta carteira, dê um nome a ela no painel lateral.")
        elif same_name is not None:
            st.markdown(f":material/save: Já existe uma carteira salva com o nome **{name}**.")
            with st.popover("Substituir"):
                st.write("Trocar a carteira salva por esta? Não dá para desfazer.")
                st.button("Sim, substituir", on_click=save, args=(same_name,))
        else:
            st.markdown(":material/save: Salve para abrir de novo sem enviar o arquivo.")
            st.button("Salvar carteira", type="primary", on_click=save)


def show_saved(opened: dict, current: dict) -> None:
    renamed = current["name"] != opened["name"]
    changed = current["payload"] != opened["payload"]
    names = {"prices_csv": "preços", "dividends_csv": "proventos"}
    files = [name for key, name in names.items() if key in opened["payload"]]
    extras = f", com o arquivo de {' e o de '.join(files)}" if files else ""
    st.markdown(f":material/bookmark: Carteira salva: **{opened['name']}**{extras}.")
    if renamed:
        st.caption("O histórico dos limites continua com o nome antigo.")
    with st.container(horizontal=True):
        if (renamed or changed) and current["name"]:
            st.button("Salvar alterações", type="primary", on_click=save, args=(opened["id"],))
        if renamed and current["name"]:
            st.button("Salvar como nova", on_click=save)
        with st.popover("Apagar"):
            st.write("Apagar esta carteira? Não dá para desfazer. O histórico dos limites continua.")
            st.button("Sim, apagar", on_click=delete, args=(opened["id"],))


def save(id_: int | None = None) -> None:
    current = st.session_state["portfolio_file"]
    body = current["payload"] | {"name": current["name"]}
    try:
        if id_ is None:
            record = api("POST", "portfolios", json=body)
        else:
            record = api("PUT", f"portfolios/{id_}", json=body)
    except ApiError as e:
        repeated = "Já existe outra carteira salva com este nome."
        st.session_state["saved_message"] = "error", repeated if e.status == CONFLICT else str(e)
        return
    show_opened(record)
    st.session_state["saved_message"] = "ok", "Carteira salva."


def delete(id_: int) -> None:
    try:
        api("DELETE", f"portfolios/{id_}")
    except ApiError as e:
        st.session_state["saved_message"] = "error", str(e)
        return
    close()
    st.session_state["saved_message"] = "ok", "Carteira apagada."
