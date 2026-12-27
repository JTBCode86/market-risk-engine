"""Relatorios em PDF e Excel: a API Java gera um por vez, em segundo plano, e guarda no S3."""

from functools import partial

import pandas as pd
import streamlit as st

from calculation import header, needs_portfolio
from client import ApiError, api, download
from formatting import number
from monitoring import TIMEZONE
from period_forms import income_period, wealth_options

PARTS = {"risk": "Risco", "wealth": "Patrimônio", "income": "Renda dos FIIs"}
FORMATS = {"pdf": "PDF", "excel": "Excel"}
ICONS = {"pdf": ":material/picture_as_pdf:", "excel": ":material/table_view:"}
EXTENSIONS = {"pdf": "pdf", "excel": "xlsx"}
UNAVAILABLE = 503
WAITING = ("QUEUED", "RUNNING")


def show_generate() -> None:
    current = needs_portfolio()
    if current is None:
        return
    with st.container(border=True):
        st.markdown(f"##### Novo relatório: {current['name'] or 'carteira sem nome'}")
        parts = st.pills(
            "O que incluir",
            list(PARTS),
            selection_mode="multi",
            default=["risk"],
            format_func=PARTS.get,
        )
        options = part_options(current, parts)
        format_ = st.segmented_control(
            "Formato", list(FORMATS), default="pdf", required=True, format_func=FORMATS.get
        )
        st.caption("O PDF traz um resumo para leitura; o Excel, todos os casos, uma aba por assunto.")
        if not st.button("Gerar relatório", type="primary", icon=":material/note_add:"):
            return
        if not parts:
            st.error("Escolha pelo menos uma parte para o relatório.")
            return
        if "csv_adjusted" in options and options["csv_adjusted"] is None:
            # sem isso, o arquivo sairia sem o patrimonio
            st.error("Diga se os preços que você enviou já são ajustados por proventos.")
            return
    payload = current["payload"] | options
    payload |= {"parts": ",".join(parts), "portfolio": current["name"], "format": format_}
    try:
        api("POST", "reports", json=payload)
    except ApiError as e:
        st.error(str(e))
        return
    done("Relatório pedido. Você pode sair desta tela enquanto ele é gerado.")


def part_options(current: dict, parts: list[str]) -> dict:
    """As escolhas de cada parte, com os nomes que o relatorio usa."""
    options = {}
    if "wealth" in parts:
        st.markdown("**Patrimônio**")
        options = wealth_options(current)
        options["wealth_months"] = options.pop("months")
    if "income" in parts:
        st.markdown("**Renda dos FIIs**")
        options["income_months"] = income_period()
    if len(parts) > 1:
        st.caption(
            "Sai tudo em um arquivo. Se uma parte não puder ser calculada, ele traz o motivo no "
            "lugar dela."
        )
    return options


@st.fragment(run_every="3s")
def show_waiting(shown: list[str]) -> None:
    """Os que estao a caminho, atualizados sozinhos; quando um termina, a tela toda recarrega."""
    try:
        reports = {report["id"]: report for report in api("GET", "reports")}
    except ApiError as e:
        st.warning(f"Não foi possível atualizar a situação. {e}")
        return
    waiting = [report for report in reports.values() if report["status"] in WAITING]
    if [report["id"] for report in waiting] != shown:
        if any(reports.get(id_, {}).get("status") == "READY" for id_ in shown):
            st.session_state["report_message"] = "Relatório pronto."
        st.rerun()
    st.subheader("Em andamento")
    for report in waiting:
        with st.container(border=True):
            text, remove = st.columns([5, 1], vertical_alignment="center")
            show_title(text, report)
            if report["error"]:
                text.caption("A última tentativa falhou, e outra será feita em alguns segundos:")
                text.text(report["error"])
            elif report["status"] == "RUNNING":
                text.caption(
                    ":material/hourglass_top: Gerando. A primeira vez do dia pode levar mais de um "
                    "minuto."
                )
            else:
                text.caption(":material/schedule: Na fila")
            if remove.button("Cancelar", key=f"cancel-{report['id']}", width="stretch"):
                change("DELETE", f"reports/{report['id']}", "Pedido cancelado.")


def show_failed(reports: list[dict]) -> None:
    st.subheader("Não gerados")
    for report in reports:
        with st.container(border=True):
            text, retry, remove = st.columns([4, 1, 1], vertical_alignment="center")
            show_title(text, report)
            text.caption(":material/error: Motivo:")
            text.text(report["error"])
            if retry.button("Repetir", key=f"retry-{report['id']}", width="stretch"):
                change("POST", f"reports/{report['id']}/retry", "Relatório pedido de novo.")
            if remove.button("Descartar", key=f"discard-{report['id']}", width="stretch"):
                change("DELETE", f"reports/{report['id']}", "Pedido descartado.")


def show_title(column, report: dict) -> None:
    column.markdown(f":violet[{ICONS[report['format']]}] {FORMATS[report['format']]}")
    # sem markdown: o nome e livre
    column.text(report["portfolio"])


def show_reports(reports: list[dict]) -> None:
    st.subheader("Relatórios guardados")
    st.caption(
        "Ficam no S3 simulado e **somem quando o LocalStack para ou reinicia**, por exemplo ao "
        "desligar o computador. Baixe os que quiser manter."
    )
    if not reports:
        st.info("Nenhum relatório guardado ainda.")
    for report in reports:
        show_report(report)


def show_report(report: dict) -> None:
    id_, format_ = report["id"], report["format"]
    created = pd.Timestamp(report["created_at"]).tz_convert(TIMEZONE)
    with st.container(border=True):
        text, get, remove = st.columns([4, 1, 1], vertical_alignment="center")
        show_title(text, report)
        text.caption(f"{created:%d/%m/%Y às %H:%M}, {number(report['size'] / 1024, 0)} KB")
        get.download_button(
            "Baixar",
            # o arquivo so vem do S3 no clique
            partial(download, f"reports/{id_}/file"),
            file_name=f"{report['portfolio']}.{EXTENSIONS[format_]}",
            icon=":material/download:",
            key=f"get-{id_}",
            on_click="ignore",
            width="stretch",
        )
        with remove.popover("Apagar", width="stretch"):
            st.write("Apagar este relatório? Não dá para desfazer.")
            if st.button("Sim, apagar", key=f"delete-{id_}"):
                change("DELETE", f"reports/{id_}", "Relatório apagado.")


def change(method: str, path: str, message: str) -> None:
    try:
        api(method, path)
    except ApiError as e:
        st.error(str(e))
    else:
        done(message)


def done(message: str) -> None:
    st.session_state["report_message"] = message
    st.rerun()


header("Relatórios", "O resultado completo da carteira em um arquivo, para guardar ou imprimir.")
message = st.session_state.pop("report_message", None)
if message:
    st.success(message)
try:
    stored = api("GET", "reports")
except ApiError as error:
    if error.status == UNAVAILABLE:
        st.warning(
            "Os relatórios usam o S3 e o SQS simulados pelo LocalStack, que não está no ar. Se você usa "
            "as imagens prontas, ligue-o com `docker compose -f docker-compose.release.yml "
            "--profile s3 up -d` e espere cerca de um minuto."
        )
    else:
        st.error(str(error))
    st.button("Tentar de novo")
else:
    show_generate()
    on_the_way = [report["id"] for report in stored if report["status"] in WAITING]
    if on_the_way:
        show_waiting(on_the_way)
    failed = [report for report in stored if report["status"] == "FAILED"]
    if failed:
        show_failed(failed)
    show_reports([report for report in stored if report["status"] == "READY"])
