import streamlit as st


def render_clinical_panel(title: str, body: str) -> None:
    with st.container():
        st.subheader(title)
        st.write(body)
        st.divider()
