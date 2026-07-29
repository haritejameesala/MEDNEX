import streamlit as st


def render_dataframe(data: list[dict], *, key: str | None = None) -> None:
    if not data:
        st.info("No records available.")
        return
    st.dataframe(data, use_container_width=True, hide_index=True, key=key)
