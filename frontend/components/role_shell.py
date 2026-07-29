import streamlit as st

from state.session_state import get_role, set_role


def render_role_shell(title: str, subtitle: str) -> None:
    st.set_page_config(page_title=title, page_icon="🏥")
    st.title(title)
    st.caption(subtitle)
    st.divider()


def render_sidebar() -> None:
    with st.sidebar:
        st.markdown("## HealthOS")
        st.caption("Hospital operations workspace")

        role = get_role()
        if role == "admin":
            st.page_link("pages/dashboard.py", label="🧭 Operations Dashboard")
            st.page_link("pages/doctors.py", label="🧑‍⚕️ Doctor Management")
            st.page_link("pages/patients.py", label="🧑‍⚕️ Patient Management")
            st.page_link("pages/visits.py", label="🗓️ Visit Management")
            st.page_link("pages/documents.py", label="📄 Document Management")
            st.page_link("pages/reports.py", label="🧪 Report Review")
            st.page_link("pages/chat.py", label="💬 AI Assistant")
            st.page_link("pages/xray.py", label="🩻 X-ray Review")
            st.page_link("pages/timeline.py", label="🗓️ Patient Timeline")
        elif role == "doctor":
            st.page_link("pages/dashboard.py", label="🧭 Daily Patient View")
            st.page_link("pages/patients.py", label="🧑‍⚕️ Patient Records")
            st.page_link("pages/visits.py", label="🗓️ Visit Coordination")
            st.page_link("pages/documents.py", label="📄 Upload Reports")
            st.page_link("pages/reports.py", label="🧪 Explain Report")
            st.page_link("pages/chat.py", label="💬 AI Clinical Assistant")
            st.page_link("pages/xray.py", label="🩻 X-ray Support")
        else:
            st.page_link("pages/dashboard.py", label="🏠 My Dashboard")
            st.page_link("pages/documents.py", label="📄 My Documents")
            st.page_link("pages/reports.py", label="🧪 Report Insights")
            st.page_link("pages/chat.py", label="💬 AI Support")

        st.divider()
        st.button("Switch to Admin", on_click=lambda: set_role("admin"))
        st.button("Switch to Doctor", on_click=lambda: set_role("doctor"))
        st.button("Switch to Patient", on_click=lambda: set_role("patient"))
