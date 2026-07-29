import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.tables.data_table import render_dataframe
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Hospital Operations Dashboard", "Monitor operational activity across patients, doctors, visits, and document workflows")

client = ApiClient()

try:
    patients = client.list_patients() or []
    doctors = client.list_doctors() or []
    visits = client.list_visits() or []
except ApiClientError as exc:
    st.error(f"Unable to reach the FastAPI backend: {exc}")
    st.stop()

col1, col2, col3 = st.columns(3)
with col1:
    metric_card("Patients", str(len(patients)))
with col2:
    metric_card("Doctors", str(len(doctors)))
with col3:
    metric_card("Visits", str(len(visits)))

st.subheader("Recent Visits")
render_dataframe([
    {
        "visit_type": visit.get("visit_type", "-"),
        "patient_id": visit.get("patient_id", "-"),
        "doctor_id": visit.get("doctor_id", "-"),
        "visit_date": visit.get("visit_date", "-"),
        "reason": visit.get("reason", "-"),
    }
    for visit in visits[:10]
])
