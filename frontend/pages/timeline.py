import streamlit as st

from components.role_shell import render_role_shell, render_sidebar

render_sidebar()
render_role_shell("Patient Timeline", "Review the longitudinal care story for a patient")

st.caption("This page is intended for reviewing a patient’s medical history in chronological order.")

patient_id = st.text_input("Patient ID")

if st.button("Load Timeline"):
    st.info("Timeline request prepared for the existing backend timeline endpoint.")
    st.code({"patient_id": patient_id})
