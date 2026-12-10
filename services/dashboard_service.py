from sqlalchemy import func, select
from sqlalchemy.orm import Session
from database.models import MigrationProject, UploadedFile, AuditLog

def get_dashboard_summary(session: Session) -> dict:
    return {
        "migration_count": session.scalar(select(func.count()).select_from(MigrationProject)) or 0,
        "uploaded_file_count": session.scalar(select(func.count()).select_from(UploadedFile)) or 0,
        "audit_event_count": session.scalar(select(func.count()).select_from(AuditLog)) or 0,
    }

def get_recent_migrations(session: Session, limit: int = 10):
    return session.scalars(
        select(MigrationProject).order_by(MigrationProject.created_at.desc()).limit(limit)
    ).all()
