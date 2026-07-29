import streamlit as st

from components.role_shell import render_role_shell, render_sidebar

render_sidebar()
render_role_shell("Report Explanation", "Turn uploaded reports into a concise clinical explanation")

st.caption("This page uses the existing AI report explanation endpoint.")

patient_id = st.text_input("Patient ID")
report_type = st.selectbox("Report type", ["lab", "prescription", "blood", "discharge"])
document_id = st.text_input("Document ID (optional)")

if st.button("Explain Report"):
    st.info("Report explanation request prepared for the backend AI service.")
    st.code({
        "patient_id": patient_id,
        "report_type": report_type,
        "document_id": document_id or None,
    })
