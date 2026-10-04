from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime
from app.core.database import Base

class CustomCategory(Base):
    __tablename__ = "custom_categories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(64), unique=True, index=True, nullable=False)
    created_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)
