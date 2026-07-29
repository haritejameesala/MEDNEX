import streamlit as st


def render_patient_form() -> dict | None:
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
        return {
            "owner_user_id": owner_user_id,
            "linked_user_id": linked_user_id or None,
            "full_name": full_name,
            "date_of_birth": str(date_of_birth),
            "gender": gender,
            "blood_group": blood_group,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
        }
    return None
