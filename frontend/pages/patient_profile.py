import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Profile", "View your personal and clinical profile details")

client = ApiClient()

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load your profile: {exc}")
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
    metric_card("Gender", patient.get("gender", "-"))
with col3:
    metric_card("Blood Group", patient.get("blood_group", "-"))

st.subheader("Profile Information")
st.json({
    "id": patient.get("id"),
    "owner_user_id": patient.get("owner_user_id"),
    "linked_user_id": patient.get("linked_user_id"),
    "date_of_birth": patient.get("date_of_birth"),
    "height_cm": patient.get("height_cm"),
    "weight_kg": patient.get("weight_kg"),
    "created_at": patient.get("created_at"),
})
