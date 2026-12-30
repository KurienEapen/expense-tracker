from datetime import datetime
from sqlalchemy import Text, Boolean, Column, Integer, BigInteger, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.core.database import Base


class Person(Base):
    __tablename__ = "people"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=False)
    kind = Column(String(16), nullable=False, default="person", server_default="person")  # person | business
    guessed = Column(Boolean, nullable=False, default=False, server_default="0")  # saved by the app, not chosen
    default_category = Column(String(64), nullable=True)  # businesses only; for new payments
    created_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)
    aliases = relationship("PersonAlias", cascade="all, delete-orphan", lazy="selectin")
    entries = relationship("BalanceEntry", cascade="all, delete-orphan", lazy="selectin",
                           order_by="BalanceEntry.happened_at_utc, BalanceEntry.id")


class PersonAlias(Base):
    """Another name the same person shows up under, confirmed by the user. Stored lower case."""
    __tablename__ = "person_aliases"

    id = Column(Integer, primary_key=True, autoincrement=True)
    person_id = Column(Integer, ForeignKey("people.id"), nullable=False, index=True)
    alias = Column(String(128), nullable=False, unique=True)


class BalanceEntry(Base):
    """
    One change to what a person and the user owe each other.
    Positive: they owe the user more. Negative: the user owes them more, or they paid.
    """
    __tablename__ = "balance_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    person_id = Column(Integer, ForeignKey("people.id"), nullable=False, index=True)
    kind = Column(String(16), nullable=False)  # share | friend_paid | payment | cash | settle
    amount_paise = Column(BigInteger, nullable=False)
    txn_id = Column(Integer, ForeignKey("transactions.id"), nullable=True, index=True)
    prev_category = Column(String(64), nullable=True)  # restored when a payment link is undone
    note = Column(String(256), nullable=True)
    happened_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)


class MergeLog(Base):
    """What one merge moved, so it can be put back. One batch is everything merged in one go."""
    __tablename__ = "merge_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch = Column(String(32), nullable=False, index=True)
    keep_id = Column(Integer, nullable=False)
    removed_name = Column(String(128), nullable=False)
    data = Column(Text, nullable=False)  # JSON: the removed record and the rows that moved
    created_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)
