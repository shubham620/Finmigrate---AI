from sqlalchemy.orm import Session
from database.models import AuditLog

def log_action(session: Session, action: str, details: str = "", project_id: int | None = None) -> None:
    session.add(AuditLog(project_id=project_id, action=action, details=details))
    session.commit()
