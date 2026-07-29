import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from components.tables.data_table import render_dataframe
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Patient Dashboard", "Access your care timeline, visits, and documents in one place")

client = ApiClient()

try:
    patients = client.list_patients() or []
    visits = client.list_visits() or []
except ApiClientError as exc:
    st.error(f"Unable to load your healthcare data: {exc}")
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

col1, col2, col3 = st.columns(3)
with col1:
    metric_card("Name", patient.get("full_name", "-"))
with col2:
    metric_card("Blood Group", patient.get("blood_group", "-"))
with col3:
    metric_card("Visits", str(len([visit for visit in visits if str(visit.get("patient_id")) == str(patient_id)])))

st.subheader("Your Next Visits")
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
render_dataframe(patient_visits[:5])

st.divider()
col_a, col_b, col_c, col_d = st.columns(4)
with col_a:
    st.page_link("pages/patient_reports.py", label="🧪 My Reports")
with col_b:
    st.page_link("pages/patient_visits.py", label="🗓️ My Visits")
with col_c:
    st.page_link("pages/patient_chat.py", label="💬 AI Assistant")
with col_d:
    st.page_link("pages/patient_profile.py", label="🧑 Profile")
