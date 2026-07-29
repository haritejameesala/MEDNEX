import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("Document Management", "Upload clinical documents through the existing FastAPI document endpoint")

client = ApiClient()

if "document_uploads" not in st.session_state:
    st.session_state.document_uploads = []

try:
    patients = client.list_patients() or []
except ApiClientError as exc:
    st.error(f"Unable to load patients: {exc}")
    st.stop()

patient_options = [(patient.get("full_name", "Unknown"), patient.get("id")) for patient in patients]
patient_ids = {name: pid for name, pid in patient_options}
selected_patient_name = st.selectbox("Patient", options=[name for name, _ in patient_options])
patient_id = patient_ids[selected_patient_name]

uploaded_by_user_id = st.text_input("Uploaded by user ID")
visit_id = st.text_input("Visit ID (optional)")
document_type = st.selectbox("Document type", ["lab", "prescription", "discharge", "imaging", "other"])
uploaded_file = st.file_uploader("Choose a document", type=["pdf", "png", "jpg", "jpeg", "tiff", "bmp"])

if st.button("Upload Report") and uploaded_file is not None:
    try:
        result = client.upload_document(
            patient_id=str(patient_id),
            uploaded_by_user_id=uploaded_by_user_id,
            document_type=document_type,
            file_bytes=uploaded_file.getvalue(),
            filename=uploaded_file.name,
            visit_id=visit_id or None,
        )
        st.session_state.document_uploads.append({
            "filename": uploaded_file.name,
            "patient_id": str(patient_id),
            "document_type": document_type,
            "status": result.get("processing_status", "uploaded"),
        })
        st.success("Document uploaded successfully")
    except ApiClientError as exc:
        st.error(f"Document upload failed: {exc}")

if st.session_state.document_uploads:
    st.subheader("Recent Uploads")
    st.dataframe(st.session_state.document_uploads, use_container_width=True, hide_index=True)
else:
    st.info("Use the form above to submit a new document through the existing backend upload endpoint.")
