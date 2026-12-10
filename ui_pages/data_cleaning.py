from __future__ import annotations

from io import BytesIO

import pandas as pd
import streamlit as st
from sqlalchemy import select

from database.connection import SessionLocal
from database.models import CleaningCorrection, CleaningIssue, CleaningJob, MigrationProject, UploadedFile
from services.cleaning_service import (
    apply_cleaning,
    detect_issues,
    load_cleaned_dataframe,
    load_dataset,
    propose_corrections,
    summarize_quality,
)


def _render_saved_job(session, job: CleaningJob) -> None:
    cleaned = load_cleaned_dataframe(session, job.id)
    corrections = session.scalars(
        select(CleaningCorrection).where(CleaningCorrection.job_id == job.id).order_by(CleaningCorrection.id)
    ).all()
    issues = session.scalars(
        select(CleaningIssue).where(CleaningIssue.job_id == job.id).order_by(CleaningIssue.id)
    ).all()
    affected_records = len({issue.imported_record_id for issue in issues})
    score = round(100 * (job.total_records - affected_records) / job.total_records, 1) if job.total_records else 0
    st.success(f"Cleaning job {job.id} is saved. Original imported records remain unchanged.")
    metrics = st.columns(4)
    metrics[0].metric("Records analyzed", job.total_records)
    metrics[1].metric("Issues detected", job.total_issues)
    metrics[2].metric("Quality score", f"{score}%")
    metrics[3].metric("Financial anomalies", sum(
        issue.issue_type in {"negative_credit_limit", "invalid_numeric"}
        and (issue.issue_type != "invalid_numeric" or "limit" in (issue.column_name or "").lower()
             or any(token in (issue.column_name or "").lower() for token in ("amount", "balance", "debit", "credit", "price", "value", "total")))
        for issue in issues
    ))
    st.caption(
        f"Migration ID: {job.project.migration_id} · Dataset ID: {job.uploaded_file_id} · "
        f"Applied corrections: {sum(item.applied for item in corrections)} · "
        f"Recorded issues: {len(issues)}"
    )
    st.subheader("Cleaning history")
    if corrections:
        st.dataframe([{
            "Row": correction.imported_record.source_row_number,
            "Column": correction.column_name,
            "Issue": correction.issue_type.replace("_", " ").title(),
            "Original": correction.original_value,
            "Proposed": correction.proposed_value,
            "Decision": correction.decision.title(),
            "Applied": correction.applied,
        } for correction in corrections], use_container_width=True)
    elif issues:
        st.caption("No correction candidates were produced; detected issues are available below.")
    if issues:
        with st.expander("Recorded data quality issues"):
            st.dataframe([{
                "Row": issue.imported_record.source_row_number,
                "Column": issue.column_name or "—",
                "Issue": issue.issue_type.replace("_", " ").title(),
                "Value": issue.original_value,
                "Details": issue.message,
                "Severity": issue.severity.title(),
            } for issue in issues], use_container_width=True)
    st.subheader("Cleaned data")
    st.dataframe(cleaned, use_container_width=True)
    csv_bytes = cleaned.to_csv(index=False).encode("utf-8-sig")
    excel_buffer = BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        cleaned.to_excel(writer, index=False, sheet_name="Cleaned Data")
    c1, c2 = st.columns(2)
    c1.download_button("Download cleaned CSV", csv_bytes, "cleaned_data.csv", "text/csv")
    c2.download_button(
        "Download cleaned Excel",
        excel_buffer.getvalue(),
        "cleaned_data.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def render() -> None:
    st.header("Data Cleaning")
    st.caption("Profile imported rows, review proposed corrections, and save a separate cleaned copy.")
    with SessionLocal() as session:
        projects = session.scalars(select(MigrationProject).order_by(MigrationProject.created_at.desc())).all()
        project_options = {
            f"{project.name} · {project.migration_id}": project.id
            for project in projects
            if session.scalar(select(UploadedFile.id).where(UploadedFile.project_id == project.id).limit(1))
        }
        if not project_options:
            st.info("No imported datasets found. Import a file from Data Upload before starting a cleaning job.")
            return

        selected_project_label = st.selectbox("Migration project", list(project_options))
        project_id = project_options[selected_project_label]
        uploads = session.scalars(
            select(UploadedFile)
            .where(UploadedFile.project_id == project_id, UploadedFile.import_status == "imported")
            .order_by(UploadedFile.uploaded_at.desc())
        ).all()
        if not uploads:
            st.info("This project has no successfully imported datasets.")
            return
        upload_labels = {
            f"{item.original_filename} · {item.dataset_type.replace('_', ' ').title()} · "
            f"{item.row_count} rows · Dataset {item.id}": item.id
            for item in uploads
        }
        selected_upload_label = st.selectbox("Imported dataset", list(upload_labels))
        uploaded_file_id = upload_labels[selected_upload_label]
        _, _, records, original = load_dataset(session, uploaded_file_id)
        existing_job = session.scalar(
            select(CleaningJob).where(CleaningJob.uploaded_file_id == uploaded_file_id)
        )
        if existing_job:
            _render_saved_job(session, existing_job)
            return
        if not records:
            st.warning("The selected imported dataset has no source records.")
            return

        validate_phones = st.checkbox("Validate phone number formats", value=True)
        findings = detect_issues(original, records, validate_phones=validate_phones)
        summary = summarize_quality(original, findings)
        st.subheader("Data quality dashboard")
        metric_columns = st.columns(4)
        metric_columns[0].metric("Records analyzed", summary["total_records"])
        metric_columns[1].metric("Issues detected", summary["total_issues"])
        metric_columns[2].metric("Quality score", f'{summary["quality_score"]}%')
        metric_columns[3].metric("Financial anomalies", summary["financial_anomalies"])
        details_columns = st.columns(4)
        details_columns[0].metric("Missing values", summary["missing_values"])
        details_columns[1].metric("Duplicate records", summary["duplicate_records"])
        details_columns[2].metric("Invalid emails", summary["invalid_emails"])
        details_columns[3].metric("Invalid phone numbers", summary["invalid_phones"])
        issue_counts = pd.Series(
            [item["issue_type"].replace("_", " ").title() for item in findings],
            dtype="string",
        ).value_counts().rename_axis("Issue").to_frame("Count")
        if not issue_counts.empty:
            st.bar_chart(issue_counts)
        st.caption("Quality score = percentage of analyzed records with no detected issues.")

        st.subheader("Original data")
        st.dataframe(original, use_container_width=True)
        st.subheader("Detected issues")
        if findings:
            st.dataframe([{
                "Row": item["source_row_number"],
                "Column": item["column_name"] or "—",
                "Issue": item["issue_type"].replace("_", " ").title(),
                "Value": item["original_value"],
                "Details": item["message"],
                "Severity": item["severity"].title(),
            } for item in findings], use_container_width=True)
        else:
            st.success("No data quality issues were detected.")

        st.subheader("Cleaning options")
        col1, col2, col3 = st.columns(3)
        trim_whitespace = col1.checkbox("Remove leading/trailing spaces", value=True)
        standardize_capitalization = col2.checkbox("Standardize text capitalization", value=True)
        normalize_emails = col3.checkbox("Normalize email addresses to lowercase", value=True)
        missing_strategy = st.selectbox(
            "Missing-value strategy",
            ["Leave unchanged", "Use provided value", "Use most frequent value"],
        )
        missing_value = ""
        if missing_strategy == "Use provided value":
            missing_value = st.text_input("Replacement value (approved cell by cell)")

        proposals = propose_corrections(
            original,
            records,
            trim_whitespace=trim_whitespace,
            standardize_capitalization=standardize_capitalization,
            normalize_emails=normalize_emails,
            missing_strategy=missing_strategy,
            missing_value=missing_value,
        )
        st.subheader("Proposed corrections")
        if proposals:
            proposal_table = pd.DataFrame([{
                "Correction ID": item["correction_key"],
                "Row": item["source_row_number"],
                "Column": item["column_name"],
                "Operation": item["issue_type"].replace("_", " ").title(),
                "Original": item["original_value"],
                "Proposed": item["proposed_value"],
                "Approve": False,
            } for item in proposals])
            reviewed = st.data_editor(
                proposal_table,
                hide_index=True,
                use_container_width=True,
                disabled=["Correction ID", "Row", "Column", "Operation", "Original", "Proposed"],
                column_config={"Correction ID": None, "Approve": st.column_config.CheckboxColumn("Approve")},
                key=(
                    f"cleaning_review_{uploaded_file_id}_{int(trim_whitespace)}_"
                    f"{int(standardize_capitalization)}_{int(normalize_emails)}_"
                    f"{missing_strategy}_{missing_value}"
                ),
            )
            accepted_keys = set(reviewed.loc[reviewed["Approve"], "Correction ID"].tolist())
        else:
            st.info("No safe automatic correction candidates are available with the selected options.")
            accepted_keys = set()

        preview = original.copy(deep=True)
        for item in proposals:
            if item["correction_key"] in accepted_keys:
                preview.at[item["row_index"], item["column_name"]] = item["proposed_value"]
        st.subheader("Cleaned data preview")
        st.dataframe(preview, use_container_width=True)
        st.warning(
            "Financial anomalies are only flagged. No financial value is changed or any record deleted "
            "without an explicitly approved cell-level correction."
        )
        if st.button("Apply Cleaning", type="primary"):
            try:
                job = apply_cleaning(
                    session,
                    uploaded_file_id,
                    accepted_keys,
                    trim_whitespace=trim_whitespace,
                    standardize_capitalization=standardize_capitalization,
                    normalize_emails=normalize_emails,
                    missing_strategy=missing_strategy,
                    missing_value=missing_value,
                    validate_phones=validate_phones,
                )
                st.success(f"Cleaning job {job.id} saved. Original imported records were preserved.")
                st.rerun()
            except Exception as exc:
                session.rollback()
                st.error(f"Cleaning could not be applied: {exc}")

