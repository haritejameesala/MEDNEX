import streamlit as st

st.set_page_config(page_title="Upload", page_icon="📤")
st.title("Upload Documents")

uploaded_files = st.file_uploader(
    "Upload PDF, image, or X-ray files",
    type=["pdf", "png", "jpg", "jpeg", "tiff", "bmp"],
    accept_multiple_files=True,
)

if uploaded_files:
    for uploaded_file in uploaded_files:
        st.write(f"- {uploaded_file.name}")
        if uploaded_file.type.startswith("image") or uploaded_file.name.lower().endswith((".png", ".jpg", ".jpeg", ".tiff", ".bmp")):
            st.info("Processing status: Image detected")
        elif uploaded_file.type == "application/pdf" or uploaded_file.name.lower().endswith(".pdf"):
            st.info("Processing status: PDF detected")
        else:
            st.info("Processing status: File received")

        st.progress(0.5)
        st.caption("Queued for OCR and analysis")
else:
    st.info("No files selected yet")
