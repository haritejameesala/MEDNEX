import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Reports", "Review structured report insights for the selected patient")

client = ApiClient()

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load patients: {exc}")
    st.stop()

patient_options = [(patient.get("full_name", "Unknown"), patient.get("id")) for patient in patients]
patient_map = {name: pid for name, pid in patient_options}
selected_patient_name = st.selectbox("Patient", options=[name for name, _ in patient_options])
selected_patient_id = patient_map[selected_patient_name]

report_type = st.selectbox("Report type", ["lab", "prescription", "blood", "discharge"])
if st.button("Generate Report Summary"):
    try:
        result = client.explain_report(str(selected_patient_id), report_type)
        st.subheader("Report Output")
        if isinstance(result, dict):
            st.json(result)
        else:
            st.write(result)
    except ApiClientError as exc:
        st.error(f"Report generation failed: {exc}")
