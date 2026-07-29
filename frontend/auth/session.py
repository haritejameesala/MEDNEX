from __future__ import annotations

import streamlit as st

from state.session_state import get_app_state, init_app_state
from services.api_client import ApiClient, ApiClientError


class AuthSession:
    def __init__(self) -> None:
        self.client = ApiClient()

    def login(self, email: str, password: str) -> dict:
        try:
            result = self.client.auth_login(email, password)
            state = get_app_state()
            state["user"] = {"email": email, **result}
            st.session_state.app_state = state
            return result
        except ApiClientError as exc:
            raise ValueError(str(exc)) from exc

    def load_profile(self) -> dict | None:
        try:
            result = self.client.auth_me()
            state = get_app_state()
            state["user"] = result
            st.session_state.app_state = state
            return result
        except ApiClientError:
            return None
