import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("My Reports", "Review your latest medical reports and insights")

client = ApiClient()

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load your reports: {exc}")
    st.stop()

patient_id = st.session_state.get("selected_patient_id") or None
if patient_id is None and patients:
    patient_id = patients[0].get("id")

if patient_id is None:
    st.info("No patient profile is available yet.")
    st.stop()

report_type = st.selectbox("Report type", ["lab", "prescription", "blood", "discharge"])
if st.button("Generate Insights"):
    try:
        result = client.explain_report(str(patient_id), report_type)
        st.subheader("Report Insights")
        st.json(result)
    except ApiClientError as exc:
        st.error(f"Unable to generate report insights: {exc}")
