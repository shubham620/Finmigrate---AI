import streamlit as st
import pandas as pd

from core.data_importer import FIELD_SCHEMAS, read_uploaded_file, suggest_mapping
from database.connection import SessionLocal
from database.models import MigrationProject, UploadedFile, ImportedRecord
from services.import_service import create_project, import_dataframe

def render():
    st.header("Data Upload & Import")
    st.caption("Create a migration workspace, inspect a source file, map its fields, and import records.")

    with SessionLocal() as session:
        projects = session.query(MigrationProject).order_by(MigrationProject.created_at.desc()).all()
        project_options = {f"{p.name} · {p.migration_id}": p.id for p in projects}

    with st.expander("＋ Create a migration project", expanded=not bool(project_options)):
        with st.form("create_project_form"):
            project_name = st.text_input("Project name", placeholder="Example: FY2026 Finance Migration")
            create_clicked = st.form_submit_button("Create project", type="primary")
        if create_clicked:
            try:
                with SessionLocal() as session:
                    project = create_project(session, project_name)
                    st.success(f"Created {project.name} ({project.migration_id})")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    if not project_options:
        st.info("Create a migration project to start importing files.")
        return

    selected_label = st.selectbox("Select migration project", list(project_options.keys()))
    project_id = project_options[selected_label]
    dataset_type = st.selectbox(
        "Dataset type",
        list(FIELD_SCHEMAS.keys()),
        format_func=lambda x: {
            "customers": "Customers", "vendors": "Vendors",
            "chart_of_accounts": "Chart of Accounts", "journal_entries": "Journal Entries",
            "trial_balance": "Trial Balance", "general_ledger": "General Ledger",
        }[x],
    )
    uploaded_file = st.file_uploader("Choose a CSV or Excel (.xlsx) file", type=["csv", "xlsx"])
    if uploaded_file is None:
        st.write("Supported formats: CSV and XLSX · Maximum size: 10 MB")
    else:
        content = uploaded_file.getvalue()
        try:
            df = read_uploaded_file(uploaded_file.name, content)
        except ValueError as exc:
            st.error(str(exc))
            return

        a, b, c = st.columns(3)
        a.metric("Rows detected", f"{len(df):,}")
        b.metric("Columns detected", len(df.columns))
        c.metric("File size", f"{len(content) / 1024:.1f} KB")

        st.subheader("1. Source data preview")
        st.dataframe(df.head(20), use_container_width=True)
        st.caption(f"Showing first {min(20, len(df))} of {len(df)} rows.")

        st.subheader("2. Review field mapping")
        st.write("Suggestions are based on column names. Confirm or change every mapping before importing.")
        suggestions = suggest_mapping(list(df.columns), dataset_type)
        mapping = {}
        schema = FIELD_SCHEMAS[dataset_type]
        cols = st.columns(2)
        for i, target in enumerate(schema):
            with cols[i % 2]:
                options = ["(not mapped)"] + list(df.columns)
                suggested = suggestions.get(target, "(not mapped)")
                default_index = options.index(suggested) if suggested in options else 0
                mapping[target] = st.selectbox(
                    f"{target}", options, index=default_index, key=f"map_{dataset_type}_{target}"
                )

        required = {
            "customers": ["customer_id", "customer_name"],
            "vendors": ["vendor_id", "vendor_name"],
            "chart_of_accounts": ["legacy_code", "legacy_name"],
            "journal_entries": ["transaction_id", "transaction_date", "legacy_account_code", "debit", "credit"],
            "trial_balance": ["account_code", "account_name", "debit", "credit"],
            "general_ledger": ["transaction_id", "transaction_date", "account_code", "debit", "credit"],
        }[dataset_type]
        missing_required = [field for field in required if mapping.get(field) == "(not mapped)"]
        if missing_required:
            st.warning("Required fields not mapped: " + ", ".join(missing_required))

        st.subheader("3. Import")
        st.caption("The original file is preserved. Imported source rows are stored with both original and mapped values.")
        if st.button("Import records", type="primary", disabled=bool(missing_required)):
            try:
                with SessionLocal() as session:
                    project = session.get(MigrationProject, project_id)
                    source_rows, normalized_rows = import_dataframe(
                        session, project, uploaded_file.name, dataset_type, df, mapping, content
                    )
                st.success(
                    f"Import completed: {source_rows:,} source rows stored; "
                    f"{normalized_rows:,} normalized {dataset_type.replace('_', ' ')} records created."
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Import failed. No partial import was retained. Details: {exc}")

    st.divider()
    st.subheader("Import history")
    with SessionLocal() as session:
        history = session.query(UploadedFile).filter_by(project_id=project_id).order_by(UploadedFile.uploaded_at.desc()).all()
        if history:
            st.dataframe([{
                "File": item.original_filename,
                "Dataset": item.dataset_type.replace("_", " ").title(),
                "Rows": item.row_count,
                "Status": item.import_status,
                "Uploaded": str(item.uploaded_at),
            } for item in history], use_container_width=True)
        else:
            st.write("No files imported into this project yet.")
