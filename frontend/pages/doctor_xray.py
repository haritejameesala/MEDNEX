import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("X-ray Analysis", "Upload a chest x-ray for AI-assisted analysis")

client = ApiClient()

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load patients: {exc}")
    st.stop()

patient_options = [(patient.get("full_name", "Unknown"), patient.get("id")) for patient in patients]
patient_map = {name: pid for name, pid in patient_options}
selected_patient_name = st.selectbox("Patient", options=[name for name, _ in patient_options])
selected_patient_id = patient_map[selected_patient_name]

document_id = st.text_input("Document ID")
uploaded_file = st.file_uploader("Upload X-ray image", type=["png", "jpg", "jpeg", "gif", "bmp", "tiff"])

if st.button("Analyze X-ray") and uploaded_file is not None:
    try:
        result = client.analyze_xray(str(selected_patient_id), document_id, uploaded_file.getvalue(), uploaded_file.name)
        st.subheader("Analysis Result")
        st.json(result)
    except ApiClientError as exc:
        st.error(f"X-ray analysis failed: {exc}")
