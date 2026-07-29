import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Downloads", "Access export-ready summaries for your care information")

client = ApiClient()

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load your data: {exc}")
    st.stop()

patient_id = st.session_state.get("selected_patient_id") or None
if patient_id is None and patients:
    patient_id = patients[0].get("id")

if patient_id is None:
    st.info("No patient profile is available yet.")
    st.stop()

patient = next((item for item in patients if str(item.get("id")) == str(patient_id)), None)
if patient is None:
    st.error("Your patient profile could not be found.")
    st.stop()

summary = {
    "patient_name": patient.get("full_name", "-"),
    "gender": patient.get("gender", "-"),
    "blood_group": patient.get("blood_group", "-"),
    "created_at": patient.get("created_at", "-"),
}

st.download_button(
    label="Download profile summary",
    data=str(summary),
    file_name="patient_profile_summary.txt",
    mime="text/plain",
)
