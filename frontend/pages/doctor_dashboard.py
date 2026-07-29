import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from components.tables.data_table import render_dataframe
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Doctor Dashboard", "Review patient activity and care coordination tasks for the active clinical day")

client = ApiClient()

try:
    patients = client.list_patients() or []
    visits = client.list_visits() or []
    doctors = client.list_doctors() or []
except ApiClientError as exc:
    st.error(f"Unable to load clinical data: {exc}")
    st.stop()

col1, col2, col3 = st.columns(3)
with col1:
    metric_card("Patients", str(len(patients)))
with col2:
    metric_card("Visits", str(len(visits)))
with col3:
    metric_card("Doctors", str(len(doctors)))

st.subheader("Care Queue")
render_dataframe([
    {
        "patient_id": visit.get("patient_id", "-"),
        "visit_type": visit.get("visit_type", "-"),
        "doctor_id": visit.get("doctor_id", "-"),
        "visit_date": visit.get("visit_date", "-"),
        "reason": visit.get("reason", "-"),
    }
    for visit in visits[:8]
])

st.divider()
col_a, col_b, col_c, col_d = st.columns(4)
with col_a:
    st.page_link("pages/doctor_patients.py", label="🔎 Search Patients")
with col_b:
    st.page_link("pages/doctor_visits.py", label="🗓️ Manage Visits")
with col_c:
    st.page_link("pages/doctor_reports.py", label="🧪 Review Reports")
with col_d:
    st.page_link("pages/doctor_xray.py", label="🩻 X-ray Analysis")
