import streamlit as st

from components.layout.page_shell import render_portal_page
from components.role_shell import render_sidebar
from services.api_client import ApiClient, ApiClientError

render_sidebar()
render_portal_page("AI Assistant", "Ask questions about your care journey and receive AI support")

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

if "patient_chat_history" not in st.session_state:
    st.session_state.patient_chat_history = []

for message in st.session_state.patient_chat_history:
    with st.chat_message(message["role"]):
        st.write(message["content"])

prompt = st.chat_input("Ask about your care")
if prompt:
    st.session_state.patient_chat_history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    try:
        result = client.chat_with_patient(str(patient_id), str(st.session_state.get("user", {}).get("id", "demo-user")), prompt)
        response_text = result.get("response", str(result)) if isinstance(result, dict) else str(result)
    except ApiClientError as exc:
        response_text = f"Assistant is unavailable right now: {exc}"

    st.session_state.patient_chat_history.append({"role": "assistant", "content": response_text})
    with st.chat_message("assistant"):
        st.write(response_text)
