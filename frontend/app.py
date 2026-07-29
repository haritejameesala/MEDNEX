import streamlit as st

from components.role_shell import render_sidebar

st.set_page_config(page_title="HealthOS", page_icon="🏥")
st.title("HealthOS")
st.caption("AI-powered hospital operations workspace")

st.info("Choose a role to enter the workflow that matches the job at hand.")

col1, col2, col3 = st.columns(3)
with col1:
    if st.button("Admin Workspace"):
        st.session_state.role = "admin"
        st.switch_page("pages/dashboard.py")
with col2:
    if st.button("Doctor Workspace"):
        st.session_state.role = "doctor"
        st.switch_page("pages/dashboard.py")
with col3:
    if st.button("Patient Workspace"):
        st.session_state.role = "patient"
        st.switch_page("pages/dashboard.py")

render_sidebar()
