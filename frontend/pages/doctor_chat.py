import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("AI Chat", "Use the existing AI chat endpoint to converse with the patient context")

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

if "doctor_chat_history" not in st.session_state:
    st.session_state.doctor_chat_history = []

for message in st.session_state.doctor_chat_history:
    with st.chat_message(message["role"]):
        st.write(message["content"])

prompt = st.chat_input("Ask about the patient context")
if prompt:
    st.session_state.doctor_chat_history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    try:
        result = client.chat_with_patient(str(selected_patient_id), str(st.session_state.get("user", {}).get("id", "demo-user")), prompt)
        response_text = result.get("response", str(result)) if isinstance(result, dict) else str(result)
    except ApiClientError as exc:
        response_text = f"Chat request failed: {exc}"

    st.session_state.doctor_chat_history.append({"role": "assistant", "content": response_text})
    with st.chat_message("assistant"):
        st.write(response_text)
