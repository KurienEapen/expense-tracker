from datetime import datetime
from sqlalchemy import Column, DateTime, Integer, Text
from app.core.database import Base


class StatementImport(Base):
    """
    One confirmed statement import, kept so it can be undone. Its rows are the raw messages
    whose device_id is "import-<id>".
    """
    __tablename__ = "statement_imports"
    # An id is never given out twice, so an old Undo can't remove a later import
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True, autoincrement=True)
    # JSON: what the import changed beyond its own rows, so Undo can put it back
    data = Column(Text, nullable=False, default="{}")
    created_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)
