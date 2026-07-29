import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from components.tables.data_table import render_dataframe
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Patient Search", "Locate patients quickly and open their profile for review")

client = ApiClient()

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load patients: {exc}")
    st.stop()

search_term = st.text_input("Search by patient name or ID")
filtered_patients = []
if search_term:
    needle = search_term.lower()
    filtered_patients = [
        patient
        for patient in patients
        if needle in str(patient.get("full_name", "")).lower() or needle in str(patient.get("id", "")).lower()
    ]
else:
    filtered_patients = patients

if filtered_patients:
    records = [
        {
            "full_name": patient.get("full_name", "-"),
            "gender": patient.get("gender", "-"),
            "blood_group": patient.get("blood_group", "-"),
            "owner_user_id": patient.get("owner_user_id", "-"),
            "id": patient.get("id", "-"),
        }
        for patient in filtered_patients
    ]
    render_dataframe(records)

    for patient in filtered_patients:
        patient_id = patient.get("id")
        if st.button(f"Open profile · {patient.get('full_name', 'Patient')}", key=f"open_profile_{patient_id}"):
            st.session_state.selected_patient_id = patient_id
            st.switch_page("pages/doctor_patient_profile.py")
else:
    st.info("No patients matched the active search term.")
