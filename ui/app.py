import os

import requests
import streamlit as st

API_URL = os.getenv("ENGINE_URL", "http://localhost:8000")

st.set_page_config(page_title="Market Risk Engine", layout="wide")
st.title("Market Risk Engine")
st.caption("Risco de mercado e tesouraria")

uploaded = st.file_uploader("Carteira (CSV)", type="csv")
if uploaded is not None:
    csv_text = uploaded.getvalue().decode("utf-8")
    resp = requests.post(f"{API_URL}/portfolio/validate", json={"csv": csv_text}, timeout=30)
    if resp.ok:
        data = resp.json()
        st.success(f"{data['positions']} posicoes validas")
        st.metric("Valor de mercado (R$)", f"{data['market_value']:,.2f}")
    else:
        st.error("Carteira invalida")
        st.write(resp.json().get("detail"))
