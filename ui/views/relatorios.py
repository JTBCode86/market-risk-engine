"""Relatorios em PDF e Excel, guardados no S3 pela API Java."""

from functools import partial

import pandas as pd
import streamlit as st

from calculation import header, needs_portfolio
from client import ApiError, api, download
from formatting import number
from monitoring import TIMEZONE

FORMATS = {"pdf": "PDF", "excel": "Excel"}
ICONS = {"pdf": ":material/picture_as_pdf:", "excel": ":material/table_view:"}
EXTENSIONS = {"pdf": "pdf", "excel": "xlsx"}
UNAVAILABLE = 503


def show_generate() -> None:
    current = needs_portfolio()
    if current is None:
        return
    with st.container(border=True):
        st.markdown(f"##### Novo relatório: {current['name'] or 'carteira sem nome'}")
        format_ = st.segmented_control(
            "Formato", list(FORMATS), default="pdf", required=True, format_func=FORMATS.get
        )
        st.caption("O PDF traz um resumo para leitura; o Excel, todos os casos, uma aba por assunto.")
        if not st.button("Gerar relatório", type="primary", icon=":material/note_add:"):
            return
    payload = current["payload"] | {"portfolio": current["name"], "format": format_}
    with st.spinner("Gerando. A primeira vez do dia pode levar mais de um minuto."):
        try:
            api("POST", "reports", timeout=150, json=payload)
        except ApiError as e:
            st.error(str(e))
            return
    done("Relatório pronto. Ele é o primeiro da lista.")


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
        text.markdown(f":violet[{ICONS[format_]}] {FORMATS[format_]}")
        # sem markdown: o nome e livre
        text.text(report["portfolio"])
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
                try:
                    api("DELETE", f"reports/{id_}")
                except ApiError as e:
                    st.error(str(e))
                else:
                    done("Relatório apagado.")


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
            "Os relatórios ficam no S3 simulado pelo LocalStack, que não está no ar. Se você usa "
            "as imagens prontas, ligue-o com `docker compose -f docker-compose.release.yml "
            "--profile s3 up -d` e espere cerca de um minuto."
        )
    else:
        st.error(str(error))
    st.button("Tentar de novo")
else:
    show_generate()
    show_reports(stored)
