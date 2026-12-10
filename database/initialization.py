from database.connection import Base, engine
from database import models  # noqa: F401

def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)

def list_table_names() -> list[str]:
    return sorted(Base.metadata.tables.keys())
