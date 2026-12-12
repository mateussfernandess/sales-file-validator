"""Mini UI para upload e validação. Rode com: streamlit run app/streamlit_app.py"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from sales_validator import RulesError, Validator, load_rules, load_rules_dict
from sales_validator.reports import write_html, write_json, write_xlsx

DEFAULT_RULES = Path(__file__).resolve().parents[1] / "rules" / "vendas_exemplo.yaml"

st.set_page_config(page_title="Sales File Validator", page_icon="✅", layout="wide")
st.title("✅ Sales File Validator")
st.caption("Valide arquivos de vendas (CSV/XLSX) com regras declaradas em YAML.")

with st.sidebar:
    st.header("Regras")
    rules_upload = st.file_uploader("Arquivo de regras (.yaml)", type=["yaml", "yml"])
    try:
        ruleset = (load_rules_dict(yaml.safe_load(rules_upload.getvalue()))
                   if rules_upload else load_rules(DEFAULT_RULES))
    except (RulesError, yaml.YAMLError, TypeError) as exc:
        st.error(f"Regras inválidas: {exc}")
        st.stop()
    st.success(f"Regras: **{ruleset.name}** ({len(ruleset.columns)} colunas, "
               f"{len(ruleset.rules)} regras de conjunto)")
    today = st.date_input("Data de referência (datas futuras)")

data_upload = st.file_uploader("Arquivo de vendas", type=["csv", "xlsx"])
if not data_upload:
    st.info("Envie um arquivo. Para gerar um de teste: "
            "`sales-generate -n 500 -e 0.05 -o vendas.csv`")
    st.stop()

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / data_upload.name
    src.write_bytes(data_upload.getvalue())
    try:
        result = Validator(ruleset, today=today).validate_file(src)
    except (ValueError, OSError) as exc:
        st.error(f"Falha ao ler o arquivo: {exc}")
        st.stop()
    reports = {}
    for ext, writer in (("html", write_html), ("xlsx", write_xlsx), ("json", write_json)):
        reports[ext] = writer(result, Path(tmp) / f"{src.stem}_validacao.{ext}").read_bytes()

s = result.summary()
(st.success if s["passed"] else st.error)("APROVADO" if s["passed"] else "REPROVADO")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Linhas", s["rows"])
c2.metric("Erros", s["errors"])
c3.metric("Linhas com erro", s["rows_with_errors"])
c4.metric("Avisos", s["warnings"])

if result.issues:
    st.subheader("Problemas por regra")
    st.bar_chart(pd.DataFrame(s["by_rule"]).set_index("rule")["count"])
    st.subheader("Problemas")
    sev = st.multiselect("Severidade", ["error", "warning"], default=["error", "warning"])
    issues = pd.DataFrame([i.to_dict() for i in result.issues])
    st.dataframe(issues[issues["severity"].isin(sev)], width="stretch", hide_index=True)

st.subheader("Baixar relatórios")
d1, d2, d3 = st.columns(3)
d1.download_button("HTML", reports["html"], f"{src.stem}_validacao.html", "text/html")
d2.download_button("XLSX marcado", reports["xlsx"], f"{src.stem}_validacao.xlsx")
d3.download_button("JSON", reports["json"], f"{src.stem}_validacao.json", "application/json")
