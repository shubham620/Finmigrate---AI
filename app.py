import streamlit as st
from config.settings import APP_NAME, APP_VERSION
from database.initialization import initialize_database
from database.connection import SessionLocal
from components.sidebar import render_sidebar
from services.dashboard_service import get_dashboard_summary, get_recent_migrations
from ui_pages.data_upload import render as render_data_upload
from ui_pages.data_cleaning import render as render_data_cleaning

st.set_page_config(page_title=APP_NAME, page_icon="💼", layout="wide")
initialize_database()

page = render_sidebar()
st.title(APP_NAME)
st.caption(f"Intelligent ERP Financial Data Migration & Validation Platform · v{APP_VERSION}")

if page == "Dashboard":
    with SessionLocal() as session:
        summary = get_dashboard_summary(session)
        migrations = get_recent_migrations(session)

    st.subheader("Workspace overview")
    c1, c2, c3 = st.columns(3)
    c1.metric("Migration projects", summary["migration_count"])
    c2.metric("Files uploaded", summary["uploaded_file_count"])
    c3.metric("Audit events", summary["audit_event_count"])

    st.info(
        "The workspace is initialized. No financial metrics are shown until real "
        "sample or user-provided datasets have been imported and processed."
    )
    st.subheader("Recent migration projects")
    if migrations:
        st.dataframe(
            [{"Migration ID": m.migration_id, "Name": m.name, "Status": m.status,
              "Created": str(m.created_at)} for m in migrations],
            use_container_width=True,
        )
    else:
        st.write("No migration projects yet. Open Data Upload to create your first migration project.")

elif page == "Data Upload":
    render_data_upload()

elif page == "Data Cleaning":
    render_data_cleaning()

else:
    st.subheader(page)
    st.info("This module will be implemented in a later milestone.")
