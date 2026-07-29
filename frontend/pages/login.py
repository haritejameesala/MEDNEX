import streamlit as st

from auth.session import AuthSession
from components.layout.shell import render_page_header

render_page_header("Welcome to HealthOS", "Sign in to access the hospital workspace")

if "auth_session" not in st.session_state:
    st.session_state.auth_session = AuthSession()

with st.form("login_form"):
    email = st.text_input("Email")
    password = st.text_input("Password", type="password")
    submitted = st.form_submit_button("Sign In")

if submitted:
    if email and password:
        try:
            st.session_state.auth_session.login(email, password)
            st.success("Signed in successfully")
            st.switch_page("pages/dashboard.py")
        except ValueError as exc:
            st.error(str(exc))
    else:
        st.warning("Please enter email and password")
