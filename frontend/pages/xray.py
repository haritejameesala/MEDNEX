import streamlit as st

from components.role_shell import render_role_shell, render_sidebar

render_sidebar()
render_role_shell("X-ray Review", "Support rapid radiology triage with AI-assisted findings")

st.caption("This workflow is designed around the existing backend X-ray analysis endpoint.")

patient_id = st.text_input("Patient ID")
document_id = st.text_input("Document ID")
uploaded_file = st.file_uploader("Upload X-ray image", type=["png", "jpg", "jpeg", "tiff", "bmp"])

if st.button("Analyze X-ray") and uploaded_file is not None:
    st.info("X-ray analysis request prepared for the backend imaging service.")
    st.code({
        "patient_id": patient_id,
        "document_id": document_id,
        "filename": uploaded_file.name,
    })
