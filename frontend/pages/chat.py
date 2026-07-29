import streamlit as st

from components.role_shell import render_role_shell, render_sidebar

render_sidebar()
render_role_shell("AI Medical Assistant", "Support clinicians and patients with secure, evidence-based guidance")

st.caption("This chat experience is designed around the existing backend AI chat endpoint.")

patient_id = st.text_input("Patient ID")
user_id = st.text_input("User ID")
prompt = st.text_area("Ask the assistant about the selected patient")

if st.button("Send to AI Assistant"):
    st.info("Chat request prepared for the backend chat endpoint.")
    st.code({
        "patient_id": patient_id,
        "user_id": user_id,
        "question": prompt,
    })
