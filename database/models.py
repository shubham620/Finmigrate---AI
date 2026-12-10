from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    DateTime, ForeignKey, Integer, String, Text, Boolean, Numeric,
    UniqueConstraint, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database.connection import Base

def utc_now():
    return datetime.now(timezone.utc)

class MigrationProject(Base):
    __tablename__ = "migration_projects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    migration_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="Demo migration")
    status: Mapped[str] = mapped_column(String(30), default="created", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    uploaded_files: Mapped[list["UploadedFile"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    imported_records: Mapped[list["ImportedRecord"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    customers: Mapped[list["Customer"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    vendors: Mapped[list["Vendor"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    accounts: Mapped[list["ChartOfAccount"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    journal_entries: Mapped[list["JournalEntry"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    validation_results: Mapped[list["ValidationResult"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    mapping_history: Mapped[list["MappingHistory"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    reconciliation_results: Mapped[list["ReconciliationResult"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    cleaning_jobs: Mapped[list["CleaningJob"]] = relationship(back_populates="project", cascade="all, delete-orphan")

class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_type: Mapped[str] = mapped_column(String(30))
    dataset_type: Mapped[str] = mapped_column(String(40), default="unknown")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    import_status: Mapped[str] = mapped_column(String(30), default="uploaded")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    project: Mapped["MigrationProject"] = relationship(back_populates="uploaded_files")
    imported_records: Mapped[list["ImportedRecord"]] = relationship(back_populates="uploaded_file", cascade="all, delete-orphan")
    cleaning_job: Mapped["CleaningJob | None"] = relationship(back_populates="uploaded_file", cascade="all, delete-orphan", uselist=False)

class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("project_id", "customer_id", name="uq_customer_project_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    customer_id: Mapped[str] = mapped_column(String(80))
    customer_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    project: Mapped["MigrationProject"] = relationship(back_populates="customers")

class Vendor(Base):
    __tablename__ = "vendors"
    __table_args__ = (UniqueConstraint("project_id", "vendor_id", name="uq_vendor_project_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    vendor_id: Mapped[str] = mapped_column(String(80))
    vendor_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    project: Mapped["MigrationProject"] = relationship(back_populates="vendors")

class ChartOfAccount(Base):
    __tablename__ = "chart_of_accounts"
    __table_args__ = (UniqueConstraint("project_id", "legacy_code", name="uq_account_project_legacy"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    legacy_code: Mapped[str] = mapped_column(String(80))
    legacy_name: Mapped[str] = mapped_column(String(200))
    erp_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    erp_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    mapping_status: Mapped[str] = mapped_column(String(30), default="unmapped")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    project: Mapped["MigrationProject"] = relationship(back_populates="accounts")

class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (UniqueConstraint("project_id", "transaction_id", "line_number", name="uq_journal_project_tx_line"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    transaction_id: Mapped[str] = mapped_column(String(100), index=True)
    line_number: Mapped[int] = mapped_column(Integer, default=1)
    transaction_date: Mapped[str] = mapped_column(String(30))
    legacy_account_code: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    project: Mapped["MigrationProject"] = relationship(back_populates="journal_entries")

class ValidationResult(Base):
    __tablename__ = "validation_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    record_type: Mapped[str] = mapped_column(String(50))
    record_reference: Mapped[str] = mapped_column(String(120))
    rule_code: Mapped[str] = mapped_column(String(80))
    severity: Mapped[str] = mapped_column(String(20), index=True)
    message: Mapped[str] = mapped_column(Text)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    project: Mapped["MigrationProject"] = relationship(back_populates="validation_results")

class MappingHistory(Base):
    __tablename__ = "mapping_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    legacy_code: Mapped[str] = mapped_column(String(80))
    previous_erp_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    new_erp_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    project: Mapped["MigrationProject"] = relationship(back_populates="mapping_history")

class ReconciliationResult(Base):
    __tablename__ = "reconciliation_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    comparison_type: Mapped[str] = mapped_column(String(50))
    legacy_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    erp_total: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    difference: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    project: Mapped["MigrationProject"] = relationship(back_populates="reconciliation_results")

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("migration_projects.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(100))
    details: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(80), default="local-user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    project: Mapped[MigrationProject | None] = relationship(back_populates="audit_logs")


class ImportedRecord(Base):
    __tablename__ = "imported_records"
    __table_args__ = (UniqueConstraint("project_id", "dataset_type", "source_row_number",
                                       name="uq_imported_row_per_project_dataset"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    uploaded_file_id: Mapped[int] = mapped_column(ForeignKey("uploaded_files.id"), index=True)
    dataset_type: Mapped[str] = mapped_column(String(40), index=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text)
    project: Mapped["MigrationProject"] = relationship(back_populates="imported_records")
    uploaded_file: Mapped["UploadedFile"] = relationship(back_populates="imported_records")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    cleaning_issues: Mapped[list["CleaningIssue"]] = relationship(back_populates="imported_record")
    cleaning_corrections: Mapped[list["CleaningCorrection"]] = relationship(back_populates="imported_record")
    cleaned_records: Mapped[list["CleanedRecord"]] = relationship(back_populates="imported_record")


class CleaningJob(Base):
    __tablename__ = "cleaning_jobs"
    __table_args__ = (UniqueConstraint("uploaded_file_id", name="uq_cleaning_job_uploaded_file"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("migration_projects.id"), index=True)
    uploaded_file_id: Mapped[int] = mapped_column(ForeignKey("uploaded_files.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    total_records: Mapped[int] = mapped_column(Integer, default=0)
    total_issues: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    project: Mapped["MigrationProject"] = relationship(back_populates="cleaning_jobs")
    uploaded_file: Mapped["UploadedFile"] = relationship(back_populates="cleaning_job")
    issues: Mapped[list["CleaningIssue"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    corrections: Mapped[list["CleaningCorrection"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    cleaned_records: Mapped[list["CleanedRecord"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class CleaningIssue(Base):
    __tablename__ = "cleaning_issues"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("cleaning_jobs.id"), index=True)
    imported_record_id: Mapped[int] = mapped_column(ForeignKey("imported_records.id"), index=True)
    issue_type: Mapped[str] = mapped_column(String(60), index=True)
    column_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20), default="warning")
    job: Mapped["CleaningJob"] = relationship(back_populates="issues")
    imported_record: Mapped["ImportedRecord"] = relationship(back_populates="cleaning_issues")
    corrections: Mapped[list["CleaningCorrection"]] = relationship(back_populates="issue")


class CleaningCorrection(Base):
    __tablename__ = "cleaning_corrections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("cleaning_jobs.id"), index=True)
    imported_record_id: Mapped[int] = mapped_column(ForeignKey("imported_records.id"), index=True)
    issue_id: Mapped[int | None] = mapped_column(ForeignKey("cleaning_issues.id"), nullable=True)
    column_name: Mapped[str] = mapped_column(String(255))
    issue_type: Mapped[str] = mapped_column(String(60))
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision: Mapped[str] = mapped_column(String(20))
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    job: Mapped["CleaningJob"] = relationship(back_populates="corrections")
    imported_record: Mapped["ImportedRecord"] = relationship(back_populates="cleaning_corrections")
    issue: Mapped["CleaningIssue | None"] = relationship(back_populates="corrections")


class CleanedRecord(Base):
    __tablename__ = "cleaned_records"
    __table_args__ = (UniqueConstraint("job_id", "imported_record_id", name="uq_cleaned_record_job_imported"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("cleaning_jobs.id"), index=True)
    imported_record_id: Mapped[int] = mapped_column(ForeignKey("imported_records.id"), index=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text)
    job: Mapped["CleaningJob"] = relationship(back_populates="cleaned_records")
    imported_record: Mapped["ImportedRecord"] = relationship(back_populates="cleaned_records")
