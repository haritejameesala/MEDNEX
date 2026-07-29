import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from components.tables.data_table import render_dataframe
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Visits", "Create and review visits for the patient care workflow")

client = ApiClient()

try:
    patients = client.list_patients() or []
    doctors = client.list_doctors() or []
    visits = client.list_visits() or []
except ApiClientError as exc:
    st.error(f"Unable to load visit data: {exc}")
    st.stop()

patient_options = [(patient.get("full_name", "Unknown"), patient.get("id")) for patient in patients]
doctor_options = [(doctor.get("name", "Unknown"), doctor.get("id")) for doctor in doctors]
patient_map = {name: pid for name, pid in patient_options}
doctor_map = {name: did for name, did in doctor_options}

st.subheader("Create Visit")
with st.form("doctor_create_visit"):
    selected_patient_name = st.selectbox("Patient", options=[name for name, _ in patient_options])
    selected_doctor_name = st.selectbox("Doctor", options=[name for name, _ in doctor_options])
    visit_type = st.selectbox("Visit type", ["consultation", "follow-up", "emergency", "procedure", "other"])
    visit_date = st.date_input("Visit date")
    reason = st.text_input("Reason")
    notes = st.text_area("Notes")
    submitted = st.form_submit_button("Create Visit")

if submitted:
    try:
        client.create_visit(
            {
                "patient_id": patient_map[selected_patient_name],
                "doctor_id": doctor_map[selected_doctor_name],
                "hospital_id": None,
                "visit_type": visit_type,
                "visit_date": str(visit_date),
                "reason": reason,
                "notes": notes,
            }
        )
        st.success("Visit created successfully")
        st.rerun()
    except ApiClientError as exc:
        st.error(f"Visit creation failed: {exc}")

col1, col2 = st.columns(2)
with col1:
    metric_card("Planned Visits", str(len(visits)))
with col2:
    metric_card("Patients", str(len(patients)))

st.subheader("Visit Schedule")
render_dataframe([
    {
        "visit_type": visit.get("visit_type", "-"),
        "patient_id": visit.get("patient_id", "-"),
        "doctor_id": visit.get("doctor_id", "-"),
        "visit_date": visit.get("visit_date", "-"),
        "reason": visit.get("reason", "-"),
    }
    for visit in visits
])
