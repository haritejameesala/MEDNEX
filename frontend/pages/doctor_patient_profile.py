import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from components.tables.data_table import render_dataframe
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Patient Profile", "Review patient identity details and associated visits")

client = ApiClient()

try:
    patients = client.list_patients() or []
    visits = client.list_visits() or []
except ApiClientError as exc:
    st.error(f"Unable to load patient details: {exc}")
    st.stop()

selected_patient_id = st.session_state.get("selected_patient_id")
if selected_patient_id is None:
    options = [(patient.get("full_name", "Unknown"), patient.get("id")) for patient in patients]
    if not options:
        st.info("No patients available.")
        st.stop()
    selected_name = st.selectbox("Choose patient", options=[name for name, _ in options])
    selected_patient_id = next(pid for name, pid in options if name == selected_name)

patient = next((item for item in patients if str(item.get("id")) == str(selected_patient_id)), None)
if patient is None:
    st.error("Selected patient could not be found.")
    st.stop()

st.session_state.selected_patient_id = selected_patient_id

col1, col2, col3 = st.columns(3)
with col1:
    metric_card("Patient", patient.get("full_name", "-"))
with col2:
    metric_card("Gender", patient.get("gender", "-"))
with col3:
    metric_card("Blood Group", patient.get("blood_group", "-"))

st.subheader("Patient Details")
st.json({
    "id": patient.get("id"),
    "owner_user_id": patient.get("owner_user_id"),
    "linked_user_id": patient.get("linked_user_id"),
    "date_of_birth": patient.get("date_of_birth"),
    "height_cm": patient.get("height_cm"),
    "weight_kg": patient.get("weight_kg"),
    "created_at": patient.get("created_at"),
})

patient_visits = [
    {
        "visit_type": visit.get("visit_type", "-"),
        "visit_date": visit.get("visit_date", "-"),
        "doctor_id": visit.get("doctor_id", "-"),
        "reason": visit.get("reason", "-"),
        "notes": visit.get("notes", "-"),
    }
    for visit in visits
    if str(visit.get("patient_id")) == str(selected_patient_id)
]

st.subheader("Recent Visits")
render_dataframe(patient_visits)
