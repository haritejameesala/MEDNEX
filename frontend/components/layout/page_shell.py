import streamlit as st

from state.session_state import get_role


def render_portal_page(title: str, subtitle: str) -> None:
    st.set_page_config(page_title=title, page_icon="🏥")
    st.title(title)
    st.caption(subtitle)
    st.divider()
    role = get_role()
    if role not in {"admin", "doctor"}:
        st.info("This workspace is intended for administrative or clinical use.")
