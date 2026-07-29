import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from components.tables.data_table import render_dataframe
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("My Visits", "See your upcoming and recent visits")

client = ApiClient()

try:
    patients = client.list_patients() or []
    visits = client.list_visits() or []
except ApiClientError as exc:
    st.error(f"Unable to load your visits: {exc}")
    st.stop()

patient_id = st.session_state.get("selected_patient_id") or None
if patient_id is None and patients:
    patient_id = patients[0].get("id")

if patient_id is None:
    st.info("No patient profile is available yet.")
    st.stop()

patient_visits = [
    {
        "visit_type": visit.get("visit_type", "-"),
        "visit_date": visit.get("visit_date", "-"),
        "reason": visit.get("reason", "-"),
        "notes": visit.get("notes", "-"),
    }
    for visit in visits
    if str(visit.get("patient_id")) == str(patient_id)
]
render_dataframe(patient_visits)
