"""Safe CSV/XLSX reading and column mapping helpers."""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import pandas as pd

ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

FIELD_SCHEMAS = {
    "customers": ["customer_id", "customer_name", "email", "phone"],
    "vendors": ["vendor_id", "vendor_name", "email", "phone"],
    "chart_of_accounts": ["legacy_code", "legacy_name", "erp_code", "erp_name"],
    "journal_entries": ["transaction_id", "line_number", "transaction_date",
                        "legacy_account_code", "description", "debit", "credit"],
    "trial_balance": ["account_code", "account_name", "debit", "credit"],
    "general_ledger": ["transaction_id", "transaction_date", "account_code",
                       "description", "debit", "credit"],
}

ALIASES = {
    "customer_id": ["customer id", "cust id", "cust_id", "customer code", "client id"],
    "customer_name": ["customer name", "cust name", "cust_name", "client name", "name"],
    "vendor_id": ["vendor id", "vendor code", "supplier id", "supplier code"],
    "vendor_name": ["vendor name", "supplier name", "name"],
    "email": ["email address", "e mail", "email"],
    "phone": ["phone number", "mobile", "telephone", "phone"],
    "legacy_code": ["legacy code", "old account code", "account code", "account number"],
    "legacy_name": ["legacy name", "old account name", "account name", "account description"],
    "erp_code": ["erp code", "new account code", "target account code"],
    "erp_name": ["erp name", "new account name", "target account name"],
    "transaction_id": ["transaction id", "txn id", "journal id", "document number", "reference"],
    "line_number": ["line number", "line no", "item"],
    "transaction_date": ["transaction date", "date", "posting date", "document date"],
    "legacy_account_code": ["legacy account code", "account code", "account", "gl code"],
    "account_code": ["account code", "account", "gl code", "legacy account code"],
    "account_name": ["account name", "account description", "gl name"],
    "description": ["description", "narration", "details", "particulars"],
    "debit": ["debit", "debit amount", "dr"],
    "credit": ["credit", "credit amount", "cr"],
}

def _clean_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).strip().lower()).strip()

def read_uploaded_file(filename: str, content: bytes) -> pd.DataFrame:
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported file type. Upload a CSV or XLSX file.")
    if not content:
        raise ValueError("The uploaded file is empty.")
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise ValueError("File is larger than the 10 MB upload limit.")
    try:
        if suffix == ".csv":
            try:
                df = pd.read_csv(io.BytesIO(content))
            except UnicodeDecodeError:
                df = pd.read_csv(io.BytesIO(content), encoding="latin-1")
        else:
            df = pd.read_excel(io.BytesIO(content), engine="openpyxl")
    except Exception as exc:
        raise ValueError(f"Could not read this file: {exc}") from exc
    if df.empty:
        raise ValueError("The file contains no data rows.")
    if len(df.columns) == 0:
        raise ValueError("The file does not contain any columns.")
    df.columns = [str(c).strip() for c in df.columns]
    if len(set(df.columns)) != len(df.columns):
        raise ValueError("The file contains duplicate column headings. Rename them and upload again.")
    return df

def suggest_mapping(columns: list[str], dataset_type: str) -> dict[str, str]:
    schema = FIELD_SCHEMAS.get(dataset_type, [])
    normalized = {_clean_header(c): c for c in columns}
    result = {}
    for field in schema:
        candidates = [_clean_header(field)] + [_clean_header(a) for a in ALIASES.get(field, [])]
        match = next((normalized[c] for c in candidates if c in normalized), None)
        result[field] = match or "(not mapped)"
    return result
