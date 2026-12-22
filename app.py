"""Streamlit front end. Run: streamlit run app.py"""

import pandas as pd
import streamlit as st

from ask_warehouse.agent import ask
from ask_warehouse.build import build_warehouse
from ask_warehouse.paths import DEFAULT_DB
from ask_warehouse.planner import EXAMPLE_QUESTIONS, UnsupportedQuestion

st.set_page_config(page_title="Ask-Your-Warehouse", layout="wide")
st.title("Ask-Your-Warehouse")
st.write(
    "Ask a question in English. The answer comes from governed metrics "
    "in the semantic layer, and the SQL it ran is shown under the result."
)

if not DEFAULT_DB.exists():
    with st.spinner("Building the sample warehouse..."):
        build_warehouse(DEFAULT_DB)

if "question" not in st.session_state:
    st.session_state.question = "Revenue by category"

st.write("Try one:")
columns = st.columns(3)
for index, example in enumerate(EXAMPLE_QUESTIONS[:6]):
    if columns[index % 3].button(example):
        st.session_state.question = example

question = st.text_input("Your question", key="question")

if question:
    try:
        answer = ask(question, DEFAULT_DB)
    except UnsupportedQuestion as error:
        st.warning(str(error))
    else:
        st.subheader(answer.summary)
        frame = pd.DataFrame(answer.rows, columns=answer.columns)
        if len(frame.columns) == 2 and len(frame) > 1:
            chart_data = frame.set_index(frame.columns[0])
            if answer.dimension_label == "Month":
                st.line_chart(chart_data)
            else:
                st.bar_chart(chart_data)
        st.dataframe(frame, width="stretch")
        st.write("SQL it ran:")
        st.code(answer.sql, language="sql")
        st.caption(
            f"Source: {', '.join(answer.source_tables)} | "
            f"{answer.metric_label}: {answer.metric_description}"
        )
