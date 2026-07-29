import streamlit as st

from components.cards.metric_card import metric_card
from components.layout.page_shell import render_portal_page
from components.tables.data_table import render_dataframe
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Patient Management", "Create and review patient records through the FastAPI patient endpoints")

client = ApiClient()

if "patient_refresh" not in st.session_state:
    st.session_state.patient_refresh = False

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load patients: {exc}")
    st.stop()

st.subheader("Create Patient")
with st.form("register_patient"):
    owner_user_id = st.text_input("Owner User ID")
    linked_user_id = st.text_input("Linked User ID (optional)")
    full_name = st.text_input("Full name")
    date_of_birth = st.date_input("Date of birth")
    gender = st.selectbox("Gender", ["male", "female", "other"])
    blood_group = st.selectbox("Blood group", ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"])
    height_cm = st.number_input("Height (cm)", min_value=0.0, max_value=250.0, step=0.1)
    weight_kg = st.number_input("Weight (kg)", min_value=0.0, max_value=300.0, step=0.1)
    submitted = st.form_submit_button("Register Patient")

if submitted:
    try:
        payload = {
            "owner_user_id": owner_user_id,
            "linked_user_id": linked_user_id or None,
            "full_name": full_name,
            "date_of_birth": str(date_of_birth),
            "gender": gender,
            "blood_group": blood_group,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
        }
        client.create_patient(payload)
        st.success("Patient record created successfully")
        st.session_state.patient_refresh = True
        st.rerun()
    except ApiClientError as exc:
        st.error(f"Patient registration failed: {exc}")

col1, col2 = st.columns(2)
with col1:
    metric_card("Registered Patients", str(len(patients)))
with col2:
    metric_card("Active Records", str(len(patients)))

st.subheader("Patient Records")
render_dataframe([
    {
        "full_name": patient.get("full_name", "-"),
        "gender": patient.get("gender", "-"),
        "blood_group": patient.get("blood_group", "-"),
        "owner_user_id": patient.get("owner_user_id", "-"),
        "created_at": patient.get("created_at", "-"),
    }
    for patient in patients
])
