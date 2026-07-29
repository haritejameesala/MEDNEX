import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.tables.data_table import render_dataframe
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Doctor Management", "Maintain doctor records and assignments through the existing FastAPI doctor endpoints")

client = ApiClient()

try:
    doctors = client.list_doctors() or []
    hospitals = client.list_hospitals() or []
except ApiClientError as exc:
    st.error(f"Unable to load doctor data: {exc}")
    st.stop()

hospital_options = [(hospital.get("name", "Unknown"), hospital.get("id")) for hospital in hospitals]
selected_hospital_name = st.selectbox("Hospital", options=[name for name, _ in hospital_options], key="doctor_hospital")
selected_hospital_id = {name: pid for name, pid in hospital_options}.get(selected_hospital_name)

st.subheader("Create Doctor")
with st.form("create_doctor"):
    name = st.text_input("Doctor name")
    specialization = st.text_input("Specialization")
    phone = st.text_input("Phone")
    submitted = st.form_submit_button("Create Doctor")

if submitted:
    try:
        payload = {
            "hospital_id": selected_hospital_id,
            "name": name,
            "specialization": specialization,
            "phone": phone,
        }
        client.create_doctor(payload)
        st.success("Doctor created successfully")
        st.rerun()
    except ApiClientError as exc:
        st.error(f"Doctor creation failed: {exc}")

col1, col2 = st.columns(2)
with col1:
    metric_card("Doctors", str(len(doctors)))
with col2:
    metric_card("Hospitals", str(len(hospitals)))

st.subheader("Doctor Directory")
render_dataframe([
    {
        "name": doctor.get("name", "-"),
        "specialization": doctor.get("specialization", "-"),
        "phone": doctor.get("phone", "-"),
        "hospital_id": doctor.get("hospital_id", "-"),
        "created_at": doctor.get("created_at", "-"),
    }
    for doctor in doctors
])
