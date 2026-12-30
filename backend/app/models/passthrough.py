from datetime import datetime
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Integer, String
from app.core.database import Base


class PassItem(Base):
    """Money paid out that is expected back: from a bank entry, or typed in for an older one."""
    __tablename__ = "pass_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    txn_id = Column(Integer, ForeignKey("transactions.id"), nullable=True, index=True)
    amount_paise = Column(BigInteger, nullable=False)
    note = Column(String(256), nullable=True)
    paid_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)
    closed_at_utc = Column(DateTime, nullable=True)  # written off


class PassReturn(Base):
    """Part of one receipt that brought back part of one item."""
    __tablename__ = "pass_returns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    item_id = Column(Integer, ForeignKey("pass_items.id"), nullable=False, index=True)
    txn_id = Column(Integer, ForeignKey("transactions.id"), nullable=False, index=True)
    amount_paise = Column(BigInteger, nullable=False)
