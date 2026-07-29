import streamlit as st


def render_text_input(label: str, key: str, *, value: str = "") -> str:
    return st.text_input(label, value=value, key=key)


def render_select(label: str, options: list[str], key: str, *, index: int = 0) -> str:
    return st.selectbox(label, options, index=index, key=key)


def render_date_input(label: str, key: str) -> str:
    return st.date_input(label, key=key)


def render_number_input(label: str, key: str, *, min_value: float = 0.0, max_value: float = 1000.0) -> float:
    return st.number_input(label, min_value=min_value, max_value=max_value, key=key)
