import streamlit as st


def init_app_state() -> None:
    if "app_state" not in st.session_state:
        st.session_state.app_state = {
            "role": "patient",
            "user": None,
            "selected_patient_id": None,
            "selected_visit_id": None,
            "api_error": None,
        }


def get_app_state() -> dict:
    init_app_state()
    return st.session_state.app_state


def get_role() -> str:
    return get_app_state().get("role", "patient")


def set_role(role: str) -> None:
    state = get_app_state()
    state["role"] = role
    st.session_state.app_state = state
