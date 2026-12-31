from datetime import datetime
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String
from app.core.database import Base


class PotAccount(Base):
    """
    An account that only collects money for one shared payment, such as a loan EMI
    that several people pay into. The user's own transfer into it is their expense.

    Or, with kind "set_aside", one that holds money put by for a purpose (services/set_aside.py).
    """
    __tablename__ = "pot_accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    issuer = Column(String(32), nullable=False)
    card_last4 = Column(String(4), nullable=False)
    category = Column(String(64), nullable=False, default="Loans")
    kind = Column(String(16), nullable=False, default="shared")  # shared | set_aside
    monthly_paise = Column(BigInteger, nullable=True)  # the regular transfer into a set-aside account
    balance_paise = Column(BigInteger, nullable=True)  # what the bank showed at that moment, if given
    balance_at_utc = Column(DateTime, nullable=True)
    created_at_utc = Column(DateTime, default=datetime.utcnow, nullable=False)


class PotChange(Base):
    """What a pot rule changed on an entry, so removing the rule puts it back."""
    __tablename__ = "pot_changes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pot_id = Column(Integer, ForeignKey("pot_accounts.id"), nullable=False, index=True)
    txn_id = Column(Integer, ForeignKey("transactions.id"), nullable=False, index=True)
    role = Column(String(16), nullable=False)  # my_share | own_deposit | others | paid_out
    pair_txn_id = Column(Integer, nullable=True)
    prev_category = Column(String(64), nullable=True)
    prev_needs_review = Column(Boolean, default=False, nullable=False)
    prev_review_source = Column(String(32), nullable=False, default="auto")
