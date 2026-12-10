from __future__ import annotations

import json
import re
from collections import Counter
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import (
    AuditLog,
    CleanedRecord,
    CleaningCorrection,
    CleaningIssue,
    CleaningJob,
    ImportedRecord,
    MigrationProject,
    UploadedFile,
)

EMAIL_PATTERN = re.compile(r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9.-]+\.[A-Z]{2,}$", re.IGNORECASE)
NUMERIC_COLUMN_PATTERN = re.compile(
    r"\b(amount|limit|balance|debit|credit|price|value|total|quantity|rate|percent)\b",
    re.IGNORECASE,
)
FINANCIAL_COLUMN_PATTERN = re.compile(
    r"\b(amount|limit|balance|debit|credit|price|value|total)\b",
    re.IGNORECASE,
)
NAME_COLUMN_PATTERN = re.compile(
    r"\b(name|city|state|country)\b",
    re.IGNORECASE,
)


def _is_missing(value: Any) -> bool:
    return value is None or pd.isna(value) or (isinstance(value, str) and not value.strip())


def _display_value(value: Any) -> str | None:
    return None if _is_missing(value) else str(value)


def _normalized_column(column: str) -> str:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", column)
    return re.sub(r"[_-]+", " ", spaced).strip()


def _numeric_value(value: Any) -> Decimal | None:
    if _is_missing(value):
        return None
    text = str(value).replace(",", "").replace("₹", "").replace("$", "").strip()
    try:
        number = Decimal(text)
        return number if number.is_finite() else None
    except InvalidOperation:
        return None


def load_dataset(session: Session, uploaded_file_id: int) -> tuple[UploadedFile, MigrationProject, list[ImportedRecord], pd.DataFrame]:
    uploaded = session.get(UploadedFile, uploaded_file_id)
    if uploaded is None:
        raise ValueError("The selected imported dataset no longer exists.")
    project = session.get(MigrationProject, uploaded.project_id)
    if project is None:
        raise ValueError("The migration project for this dataset no longer exists.")
    records = session.scalars(
        select(ImportedRecord)
        .where(ImportedRecord.uploaded_file_id == uploaded_file_id)
        .order_by(ImportedRecord.source_row_number)
    ).all()
    rows: list[dict[str, Any]] = []
    columns: list[str] = []
    for record in records:
        payload = json.loads(record.payload_json)
        source = payload.get("source", payload.get("mapped", {}))
        if not isinstance(source, dict):
            raise ValueError(f"Imported row {record.source_row_number} has an invalid source payload.")
        for column in source:
            if column not in columns:
                columns.append(column)
        rows.append(source)
    return uploaded, project, records, pd.DataFrame(rows, columns=columns)


def detect_issues(
    df: pd.DataFrame,
    records: list[ImportedRecord],
    *,
    validate_phones: bool = True,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    def add(row_index: int, issue_type: str, column: str | None, value: Any, message: str, severity: str = "warning") -> None:
        findings.append({
            "row_index": row_index,
            "record_id": records[row_index].id,
            "source_row_number": records[row_index].source_row_number,
            "issue_type": issue_type,
            "column_name": column,
            "original_value": _display_value(value),
            "message": message,
            "severity": severity,
        })

    for column in df.columns:
        normalized = _normalized_column(str(column))
        for row_index, value in enumerate(df[column].tolist()):
            if _is_missing(value):
                add(row_index, "missing_value", str(column), value, f"{column} is missing.")
                continue
            if isinstance(value, str):
                if value != value.strip():
                    add(row_index, "whitespace", str(column), value, f"{column} has leading or trailing whitespace.")
                if "email" in normalized.lower() and not EMAIL_PATTERN.fullmatch(value.strip()):
                    add(row_index, "invalid_email", str(column), value, "Email address does not match a valid address format.")
                if validate_phones and any(
                    term in normalized.lower() for term in ("phone", "mobile", "telephone")
                ):
                    digits = re.sub(r"\D", "", value)
                    allowed_characters = re.fullmatch(r"[+\d\s()./-]+", value)
                    if not allowed_characters or not 7 <= len(digits) <= 15:
                        add(row_index, "invalid_phone", str(column), value, "Phone number must contain 7 to 15 digits.")
                if NAME_COLUMN_PATTERN.search(normalized) and value.strip() != value.strip().title():
                    add(row_index, "inconsistent_capitalization", str(column), value, f"{column} is not consistently title-cased.")

            if NUMERIC_COLUMN_PATTERN.search(normalized):
                numeric_value = _numeric_value(value)
                if numeric_value is None:
                    add(row_index, "invalid_numeric", str(column), value, f"{column} is not a valid number.",
                        "high" if FINANCIAL_COLUMN_PATTERN.search(normalized) else "warning")
                elif re.search(r"\bcredit limit\b", normalized, re.IGNORECASE) and numeric_value < 0:
                    add(row_index, "negative_credit_limit", str(column), value,
                        "Credit limit is negative; review the source value.", "high")

    if not df.empty:
        duplicates = df.duplicated(keep="first")
        for row_index, is_duplicate in enumerate(duplicates.tolist()):
            if is_duplicate:
                add(row_index, "duplicate_record", None, None,
                    "This row duplicates an earlier imported record; no row was removed.", "warning")
    return findings


def summarize_quality(df: pd.DataFrame, findings: list[dict[str, Any]]) -> dict[str, int | float]:
    counts = Counter(item["issue_type"] for item in findings)
    affected_records = len({item["record_id"] for item in findings})
    total_records = len(df)
    score = round(100 * (total_records - affected_records) / total_records, 1) if total_records else 0.0
    return {
        "total_records": total_records,
        "total_issues": len(findings),
        "missing_values": counts["missing_value"],
        "duplicate_records": counts["duplicate_record"],
        "invalid_emails": counts["invalid_email"],
        "invalid_phones": counts["invalid_phone"],
        "financial_anomalies": counts["negative_credit_limit"] + sum(
            1 for item in findings
            if item["issue_type"] == "invalid_numeric"
            and item["column_name"]
            and FINANCIAL_COLUMN_PATTERN.search(_normalized_column(item["column_name"]))
        ),
        "quality_score": score,
    }


def propose_corrections(
    df: pd.DataFrame,
    records: list[ImportedRecord],
    *,
    trim_whitespace: bool = True,
    standardize_capitalization: bool = True,
    normalize_emails: bool = True,
    missing_strategy: str = "Leave unchanged",
    missing_value: str = "",
) -> list[dict[str, Any]]:
    if missing_strategy not in {"Leave unchanged", "Use provided value", "Use most frequent value"}:
        raise ValueError("Select a supported missing-value strategy.")
    corrections: list[dict[str, Any]] = []
    for column in df.columns:
        normalized = _normalized_column(str(column))
        for row_index, value in enumerate(df[column].tolist()):
            original = _display_value(value)
            proposed: str | None = None
            issue_type: str | None = None
            if _is_missing(value) and missing_strategy != "Leave unchanged":
                if missing_strategy == "Use provided value":
                    proposed = missing_value
                else:
                    mode = df[column].dropna()
                    mode = mode[mode.astype(str).str.strip() != ""].mode()
                    if not mode.empty:
                        proposed = str(mode.iloc[0])
                issue_type = "fill_missing" if proposed is not None else None
            elif isinstance(value, str):
                is_email = "email" in normalized.lower()
                if normalize_emails and is_email and value != value.strip().lower():
                    proposed = value.strip().lower()
                    issue_type = "normalize_email"
                elif NAME_COLUMN_PATTERN.search(normalized) and (
                    (standardize_capitalization and value.strip() != value.strip().title())
                    or (trim_whitespace and value != value.strip())
                ):
                    if standardize_capitalization and trim_whitespace:
                        proposed = value.strip().title()
                        issue_type = "standardize_text"
                    elif trim_whitespace and value != value.strip():
                        proposed = value.strip()
                        issue_type = "trim_whitespace"
                    else:
                        proposed = value.title()
                        issue_type = "standardize_capitalization"
                elif trim_whitespace and value != value.strip():
                    proposed = value.strip()
                    issue_type = "trim_whitespace"
            if issue_type is not None:
                corrections.append({
                    "correction_key": f"{records[row_index].id}:{column}:{issue_type}",
                    "record_id": records[row_index].id,
                    "row_index": row_index,
                    "source_row_number": records[row_index].source_row_number,
                    "column_name": str(column),
                    "issue_type": issue_type,
                    "original_value": original,
                    "proposed_value": proposed,
                })
    return corrections


def apply_cleaning(
    session: Session,
    uploaded_file_id: int,
    approved_correction_keys: set[str],
    *,
    trim_whitespace: bool,
    standardize_capitalization: bool,
    normalize_emails: bool,
    missing_strategy: str,
    missing_value: str,
    validate_phones: bool = True,
) -> CleaningJob:
    uploaded, project, records, df = load_dataset(session, uploaded_file_id)
    if not records:
        raise ValueError("The selected dataset contains no imported records.")
    if session.scalar(select(CleaningJob.id).where(CleaningJob.uploaded_file_id == uploaded_file_id)):
        raise ValueError("This dataset has already been cleaned. Review its cleaning history or export the saved result.")

    findings = detect_issues(df, records, validate_phones=validate_phones)
    proposals = propose_corrections(
        df,
        records,
        trim_whitespace=trim_whitespace,
        standardize_capitalization=standardize_capitalization,
        normalize_emails=normalize_emails,
        missing_strategy=missing_strategy,
        missing_value=missing_value,
    )
    job = CleaningJob(
        project_id=project.id,
        uploaded_file_id=uploaded.id,
        status="completed",
        total_records=len(records),
        total_issues=len(findings),
    )
    session.add(job)
    session.flush()

    issue_by_record_key: dict[tuple[int, str, str | None], CleaningIssue] = {}
    for finding in findings:
        issue = CleaningIssue(
            job_id=job.id,
            imported_record_id=finding["record_id"],
            issue_type=finding["issue_type"],
            column_name=finding["column_name"],
            original_value=finding["original_value"],
            message=finding["message"],
            severity=finding["severity"],
        )
        session.add(issue)
        issue_by_record_key[(finding["record_id"], finding["issue_type"], finding["column_name"])] = issue
    session.flush()

    cleaned_by_record: dict[int, dict[str, Any]] = {}
    for record in records:
        source_payload = json.loads(record.payload_json)
        source = deepcopy(source_payload.get("source", source_payload.get("mapped", {})))
        cleaned_by_record[record.id] = source

    approved_count = 0
    for proposal in proposals:
        is_approved = proposal["correction_key"] in approved_correction_keys
        source_issue_type = {
            "fill_missing": "missing_value",
            "trim_whitespace": "whitespace",
            "standardize_capitalization": "inconsistent_capitalization",
            "standardize_text": "inconsistent_capitalization",
        }.get(proposal["issue_type"], proposal["issue_type"])
        issue = issue_by_record_key.get(
            (proposal["record_id"], source_issue_type, proposal["column_name"])
        )
        session.add(CleaningCorrection(
            job_id=job.id,
            imported_record_id=proposal["record_id"],
            issue_id=issue.id if issue else None,
            column_name=proposal["column_name"],
            issue_type=proposal["issue_type"],
            original_value=proposal["original_value"],
            proposed_value=proposal["proposed_value"],
            decision="approved" if is_approved else "rejected",
            applied=is_approved,
        ))
        if is_approved:
            cleaned_by_record[proposal["record_id"]][proposal["column_name"]] = proposal["proposed_value"]
            approved_count += 1

    for record in records:
        session.add(CleanedRecord(
            job_id=job.id,
            imported_record_id=record.id,
            source_row_number=record.source_row_number,
            payload_json=json.dumps(cleaned_by_record[record.id], ensure_ascii=False),
        ))
    session.add(AuditLog(
        project_id=project.id,
        action="DATA_CLEANING_APPLIED",
        details=(
            f"Cleaning job {job.id} applied to dataset {uploaded.id} "
            f"({uploaded.original_filename}); {len(findings)} issues recorded and "
            f"{approved_count} approved corrections applied."
        ),
    ))
    session.commit()
    session.refresh(job)
    return job


def load_cleaned_dataframe(session: Session, job_id: int) -> pd.DataFrame:
    job = session.get(CleaningJob, job_id)
    if job is None:
        raise ValueError("The requested cleaning job no longer exists.")
    rows = session.scalars(
        select(CleanedRecord)
        .where(CleanedRecord.job_id == job_id)
        .order_by(CleanedRecord.source_row_number)
    ).all()
    return pd.DataFrame([json.loads(row.payload_json) for row in rows])
