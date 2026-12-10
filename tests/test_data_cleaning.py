import json
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from core.data_importer import read_uploaded_file
from database.connection import Base
from database.models import (
    AuditLog,
    CleanedRecord,
    CleaningCorrection,
    CleaningIssue,
    CleaningJob,
    ImportedRecord,
    MigrationProject,
)
from services.cleaning_service import (
    apply_cleaning,
    detect_issues,
    load_cleaned_dataframe,
    load_dataset,
    propose_corrections,
    summarize_quality,
)
from services.import_service import import_dataframe


@pytest.fixture
def session_and_upload_dir(tmp_path, monkeypatch):
    import services.import_service as import_module

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, future=True)
    session = session_factory()
    monkeypatch.setattr(import_module, "UPLOAD_DIR", tmp_path)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _import_sample(session):
    sample_path = Path(__file__).parents[1] / "data" / "uploads" / "FM-8124310CDD_af9a2c46_FinMigrate_Sample_Customers.csv"
    content = sample_path.read_bytes()
    df = read_uploaded_file(sample_path.name, content)
    project = MigrationProject(migration_id="FM-CLEANTEST", name="Cleaning test")
    session.add(project)
    session.commit()
    rows, _ = import_dataframe(
        session,
        project,
        sample_path.name,
        "customers",
        df,
        {column: column for column in df.columns if column in {"customer_id", "customer_name", "email", "phone"}},
        content,
    )
    assert rows == 15
    uploaded_file_id = session.scalar(
        select(ImportedRecord.uploaded_file_id).where(ImportedRecord.project_id == project.id).limit(1)
    )
    return uploaded_file_id


def test_sample_dataset_quality_and_cleaning_preserve_originals(session_and_upload_dir):
    session = session_and_upload_dir
    uploaded_file_id = _import_sample(session)
    uploaded, project, original_records, original_df = load_dataset(session, uploaded_file_id)
    original_payloads = [record.payload_json for record in original_records]

    findings = detect_issues(original_df, original_records)
    summary = summarize_quality(original_df, findings)
    issue_types = {item["issue_type"] for item in findings}
    assert summary["total_records"] == 15
    assert summary["missing_values"] >= 2
    assert summary["invalid_emails"] == 1
    assert summary["invalid_phones"] == 1
    assert summary["duplicate_records"] == 0
    assert summary["financial_anomalies"] == 1
    assert "negative_credit_limit" in issue_types
    assert "inconsistent_capitalization" not in issue_types

    job = apply_cleaning(
        session,
        uploaded_file_id,
        set(),
        trim_whitespace=True,
        standardize_capitalization=True,
        normalize_emails=True,
        missing_strategy="Leave unchanged",
        missing_value="",
    )
    assert job.project_id == project.id
    assert job.uploaded_file_id == uploaded.id
    assert len(load_cleaned_dataframe(session, job.id)) == 15
    assert [record.payload_json for record in original_records] == original_payloads
    assert len(session.scalars(select(CleanedRecord).where(CleanedRecord.job_id == job.id)).all()) == 15
    assert len(session.scalars(select(CleaningIssue).where(CleaningIssue.job_id == job.id)).all()) == len(findings)
    assert session.scalar(select(AuditLog).where(AuditLog.action == "DATA_CLEANING_APPLIED")) is not None
    with pytest.raises(ValueError, match="already been cleaned"):
        apply_cleaning(
            session,
            uploaded_file_id,
            set(),
            trim_whitespace=True,
            standardize_capitalization=True,
            normalize_emails=True,
            missing_strategy="Leave unchanged",
            missing_value="",
        )


def test_only_individually_approved_corrections_are_applied(session_and_upload_dir):
    session = session_and_upload_dir
    project = MigrationProject(migration_id="FM-CORRECTTEST", name="Correction test")
    session.add(project)
    session.commit()
    from database.models import UploadedFile

    uploaded = UploadedFile(
        project_id=project.id,
        original_filename="review.csv",
        file_type="csv",
        dataset_type="customers",
        row_count=1,
        import_status="imported",
    )
    session.add(uploaded)
    session.flush()
    record = ImportedRecord(
        project_id=project.id,
        uploaded_file_id=uploaded.id,
        dataset_type="customers",
        source_row_number=2,
        payload_json=json.dumps({
            "source": {
                "customer_name": "  jane DOE  ",
                "email": "JANE@EXAMPLE.COM",
                "credit_limit": "-25",
                "address": None,
            },
            "mapped": {},
        }),
    )
    session.add(record)
    session.commit()
    _, _, records, original = load_dataset(session, uploaded.id)
    proposals = propose_corrections(
        original,
        records,
        missing_strategy="Use provided value",
        missing_value="User supplied",
    )
    approved = {
        next(item["correction_key"] for item in proposals if item["issue_type"] == "fill_missing")
    }

    job = apply_cleaning(
        session,
        uploaded.id,
        approved,
        trim_whitespace=True,
        standardize_capitalization=True,
        normalize_emails=True,
        missing_strategy="Use provided value",
        missing_value="User supplied",
    )
    cleaned = load_cleaned_dataframe(session, job.id)
    assert cleaned.loc[0, "customer_name"] == "  jane DOE  "
    assert cleaned.loc[0, "email"] == "JANE@EXAMPLE.COM"
    assert cleaned.loc[0, "address"] == "User supplied"
    assert cleaned.loc[0, "credit_limit"] == "-25"
    assert len(proposals) == 3
    correction_records = session.scalars(
        select(CleaningCorrection).where(CleaningCorrection.job_id == job.id)
    ).all()
    assert len(correction_records) == len(proposals)
    assert sum(correction.applied for correction in correction_records) == 1
    assert session.scalar(select(ImportedRecord).where(ImportedRecord.id == record.id)).payload_json == record.payload_json


def test_duplicate_and_invalid_numeric_values_are_flagged():
    rows = [
        ImportedRecord(id=1, source_row_number=2),
        ImportedRecord(id=2, source_row_number=3),
        ImportedRecord(id=3, source_row_number=4),
    ]
    df = pd.DataFrame({
        "credit_limit": ["10.00", "10.00", "not-a-number"],
        "phone": ["1234567890", "1234567890", "1234567890"],
    })
    findings = detect_issues(df, rows)
    assert sum(item["issue_type"] == "duplicate_record" for item in findings) == 1
    assert sum(item["issue_type"] == "invalid_numeric" for item in findings) == 1
    assert summarize_quality(df, findings)["financial_anomalies"] == 1
