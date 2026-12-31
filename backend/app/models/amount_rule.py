from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, UniqueConstraint

from app.core.database import Base


class AmountRule(Base):
    """A name and category for one standing instruction, told apart from the others by its amount."""
    __tablename__ = "amount_rules"
    __table_args__ = (UniqueConstraint("issuer", "card_last4", "bank_text", "amount_paise"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    issuer = Column(String(64), nullable=False)
    card_last4 = Column(String(8), nullable=False, default="")
    bank_text = Column(String(256), nullable=False)
    amount_paise = Column(Integer, nullable=False)
    name = Column(String(80), nullable=True)
    category = Column(String(64), nullable=True)  # None: the name only
    created_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)
