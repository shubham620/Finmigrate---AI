from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

import pandas as pd
from sqlalchemy.orm import Session

from config.settings import UPLOAD_DIR
from core.audit_logger import log_action
from database.models import (
    MigrationProject, UploadedFile, ImportedRecord, Customer, Vendor,
    ChartOfAccount, JournalEntry,
)

def _text(value):
    if pd.isna(value):
        return None
    return str(value).strip()

def _decimal(value):
    if value is None or (isinstance(value, float) and pd.isna(value)) or str(value).strip() == "":
        return Decimal("0.00")
    cleaned = str(value).replace(",", "").replace("₹", "").strip()
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric amount: {value}") from exc

def create_project(session: Session, name: str) -> MigrationProject:
    name = name.strip()
    if not name:
        raise ValueError("Enter a project name.")
    project = MigrationProject(migration_id=f"FM-{uuid4().hex[:10].upper()}", name=name)
    session.add(project)
    session.commit()
    session.refresh(project)
    log_action(session, "PROJECT_CREATED", f"Created project: {name}", project.id)
    return project

def import_dataframe(
    session: Session, project: MigrationProject, filename: str,
    dataset_type: str, df: pd.DataFrame, mapping: dict[str, str], content: bytes,
) -> tuple[int, int]:
    """Persist original file, mapped source rows, and supported normalized entities."""
    safe_name = f"{project.migration_id}_{uuid4().hex[:8]}_{Path(filename).name}"
    stored_path = UPLOAD_DIR / safe_name
    stored_path.write_bytes(content)

    uploaded = UploadedFile(
        project_id=project.id,
        original_filename=Path(filename).name,
        stored_path=str(stored_path),
        file_type=Path(filename).suffix.lower().lstrip("."),
        dataset_type=dataset_type,
        row_count=len(df),
        import_status="processing",
    )
    session.add(uploaded)
    session.flush()

    rows_saved = 0
    entity_saved = 0
    # Keep raw rows even when business keys repeat; duplicate detection belongs to validation.
    seen_customer_ids = set()
    seen_vendor_ids = set()
    seen_legacy_codes = set()
    seen_journal_keys = set()
    try:
        for row_number, (_, row) in enumerate(df.iterrows(), start=2):
            mapped = {}
            for target, source in mapping.items():
                if source and source != "(not mapped)" and source in df.columns:
                    mapped[target] = _text(row[source])
            # Keep the full original row plus selected standardized fields for traceability.
            payload = {
                "source": {str(k): (None if pd.isna(v) else str(v)) for k, v in row.to_dict().items()},
                "mapped": mapped,
            }
            session.add(ImportedRecord(
                project_id=project.id, uploaded_file_id=uploaded.id,
                dataset_type=dataset_type, source_row_number=row_number,
                payload_json=json.dumps(payload, ensure_ascii=False),
            ))
            rows_saved += 1

            if dataset_type == "customers" and mapped.get("customer_id") and mapped.get("customer_name"):
                if mapped["customer_id"] in seen_customer_ids:
                    continue
                seen_customer_ids.add(mapped["customer_id"])
                session.add(Customer(
                    project_id=project.id, customer_id=mapped["customer_id"],
                    customer_name=mapped["customer_name"], email=mapped.get("email"),
                    phone=mapped.get("phone"),
                ))
                entity_saved += 1
            elif dataset_type == "vendors" and mapped.get("vendor_id") and mapped.get("vendor_name"):
                if mapped["vendor_id"] in seen_vendor_ids:
                    continue
                seen_vendor_ids.add(mapped["vendor_id"])
                session.add(Vendor(
                    project_id=project.id, vendor_id=mapped["vendor_id"],
                    vendor_name=mapped["vendor_name"], email=mapped.get("email"),
                    phone=mapped.get("phone"),
                ))
                entity_saved += 1
            elif dataset_type == "chart_of_accounts" and mapped.get("legacy_code") and mapped.get("legacy_name"):
                if mapped["legacy_code"] in seen_legacy_codes:
                    continue
                seen_legacy_codes.add(mapped["legacy_code"])
                session.add(ChartOfAccount(
                    project_id=project.id, legacy_code=mapped["legacy_code"],
                    legacy_name=mapped["legacy_name"], erp_code=mapped.get("erp_code"),
                    erp_name=mapped.get("erp_name"),
                    mapping_status="mapped" if mapped.get("erp_code") else "unmapped",
                    approved=False,
                ))
                entity_saved += 1
            elif dataset_type == "journal_entries":
                if mapped.get("transaction_id") and mapped.get("transaction_date") and mapped.get("legacy_account_code"):
                    journal_key = (mapped["transaction_id"], int(float(mapped.get("line_number") or 1)))
                    if journal_key in seen_journal_keys:
                        continue
                    seen_journal_keys.add(journal_key)
                    session.add(JournalEntry(
                        project_id=project.id,
                        transaction_id=mapped["transaction_id"],
                        line_number=int(float(mapped.get("line_number") or 1)),
                        transaction_date=mapped["transaction_date"],
                        legacy_account_code=mapped["legacy_account_code"],
                        description=mapped.get("description"),
                        debit=_decimal(mapped.get("debit")),
                        credit=_decimal(mapped.get("credit")),
                    ))
                    entity_saved += 1

        uploaded.import_status = "imported"
        session.commit()
        log_action(
            session, "FILE_IMPORTED",
            f"{filename}: {rows_saved} source rows stored; {entity_saved} normalized records created ({dataset_type}).",
            project.id,
        )
        return rows_saved, entity_saved
    except Exception:
        session.rollback()
        try:
            stored_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
