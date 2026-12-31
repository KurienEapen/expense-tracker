"""Who owes whom: names, balances, splits and settlements."""
import json
import re
from datetime import datetime, timedelta
from uuid import uuid4
from typing import Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.categorizer.money_movement import NON_SPEND_CATEGORIES
from app.services.payee import guesses
from app.services.spend import day_at
from app.models.people import BalanceEntry, MergeLog, Person, PersonAlias
from app.models.transaction import Transaction

REPAYMENTS = "Repayments"
ASK_FROM_PAISE = 35000
_NOT_SHARED = ("transfer", "rewards", "loan", "card bill", "investment", "cash", "repayment", "family support", "set aside")


class PeopleError(ValueError):
    pass


def norm(name: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", name or "").lower().split())


def match_person(db: Session, name: str) -> Tuple[Optional[Person], bool]:
    """
    (person, confirmed). A name or alias seen before is confirmed. A shared first name
    is only a suggestion, and only when exactly one person has it.
    """
    wanted = norm(name)
    if not wanted:
        return None, False
    # Only people owe or are owed; businesses are names and nothing more
    people = db.query(Person).filter(Person.kind != "business").all()
    for person in people:
        if wanted == norm(person.name) or wanted in [a.alias for a in person.aliases]:
            return person, True
    # A name the app merely saved is not someone to suggest until money is owed there
    people = [p for p in people if not p.guessed or p.entries]
    first = wanted.split()[0]
    close = [p for p in people
             if any(n.split()[0] == first for n in [norm(p.name), *[a.alias for a in p.aliases]] if n)]
    return (close[0], False) if len(close) == 1 else (None, False)


def add_alias(db: Session, person: Person, alias: str) -> None:
    alias = norm(alias)
    if not alias or alias == norm(person.name) or alias in [a.alias for a in person.aliases]:
        return
    if db.query(PersonAlias).filter(PersonAlias.alias == alias).first():
        raise PeopleError(f"'{alias}' already belongs to someone else")
    person.aliases.append(PersonAlias(alias=alias))


def resolve_person(db: Session, person_id: Optional[int], name: str) -> Person:
    """The chosen person (learning this spelling), else the one with this name, else a new one."""
    name = " ".join((name or "").split())
    if person_id:
        person = db.get(Person, person_id)
        if not person:
            raise PeopleError("No such person")
        if person.kind == "business":
            raise PeopleError(f"{person.name} is a business, so it can't owe or be owed")
        if name:
            add_alias(db, person, name)
        return person
    holder = person_for_spelling(db, name)
    if holder and holder.kind == "business":
        raise PeopleError(f"{holder.name} is marked as a business, so it can't owe or be owed")
    person, confirmed = match_person(db, name)
    if person and confirmed:
        return person
    if not norm(name):
        raise PeopleError("A name is required")
    person = Person(name=name)
    db.add(person)
    db.flush()
    return person


def balance(person: Person) -> int:
    return sum(e.amount_paise for e in person.entries)


def unassigned_paise(db: Session, txn: Transaction) -> int:
    """The part of a split bill owed to the user that has no name on it yet."""
    named = db.query(func.coalesce(func.sum(BalanceEntry.amount_paise), 0)).filter(
        BalanceEntry.txn_id == txn.id, BalanceEntry.kind == "share").scalar()
    return max(0, (txn.reimbursable_paise or 0) - named)


def totals(db: Session) -> dict:
    balances = [balance(p) for p in db.query(Person).all()]
    open_bills = db.query(Transaction).filter(
        Transaction.is_split == True, Transaction.status != "ignored",
        Transaction.transaction_type == "debit").all()
    unassigned = sum(unassigned_paise(db, t) for t in open_bills)
    return {
        "owed_to_me_paise": sum(b for b in balances if b > 0) + unassigned,
        "i_owe_paise": -sum(b for b in balances if b < 0),
        "unassigned_paise": unassigned,
    }


def _paid_note(txn_id: int) -> str:
    return f"Paid for bill {txn_id}"


def clear_shares(db: Session, txn: Transaction, person_id: Optional[int] = None) -> None:
    """
    Takes back everything a split of this bill did: shares, offsets and linked payments.
    For one person when given, else for everyone on the bill.
    """
    mine = db.query(BalanceEntry).filter(
        BalanceEntry.txn_id == txn.id, BalanceEntry.kind.in_(["share", "carried", "cash"]))
    linked = db.query(BalanceEntry).filter(
        BalanceEntry.kind == "payment", BalanceEntry.note == _paid_note(txn.id))
    if person_id:
        mine = mine.filter(BalanceEntry.person_id == person_id)
        linked = linked.filter(BalanceEntry.person_id == person_id)
    for entry in mine:
        db.delete(entry)
    for entry in linked:
        undo(db, entry)
    db.flush()


def _take_from_carried(db: Session, person: Person, txn: Transaction, paise: int) -> None:
    """
    A bill older than a person's carried-over balance is already inside it, so its
    share is taken out of that figure rather than owed twice.
    """
    openings = [e for e in person.entries if e.kind == "opening" and e.amount_paise > 0
                and txn.transacted_at_utc < e.happened_at_utc]
    if not openings:
        return
    used = -sum(e.amount_paise for e in person.entries if e.kind == "carried")
    part = min(paise, sum(e.amount_paise for e in openings) - used)
    if part > 0:
        person.entries.append(BalanceEntry(
            kind="carried", amount_paise=-part, txn_id=txn.id, note=txn.merchant_clean))


def _settle_paid(db: Session, person: Person, txn: Transaction, paise: int) -> None:
    """For someone already shown as paid: their bank payment if it can be found, else as received."""
    later = db.query(Transaction).filter(
        Transaction.transaction_type == "credit", Transaction.status != "ignored",
        Transaction.amount_paise == paise,
        Transaction.category.in_([REPAYMENTS, "Uncategorized"]),
        Transaction.transacted_at_utc >= txn.transacted_at_utc,
        Transaction.transacted_at_utc <= txn.transacted_at_utc + timedelta(days=60),
    ).order_by(Transaction.transacted_at_utc)
    # A receipt in their full name comes before one that only shares the first name
    theirs = []
    for credit in later:
        found, confirmed = match_person(db, credit.merchant_clean or "")
        if found and found.id == person.id and not is_linked(db, credit.id):
            theirs.append((not confirmed, credit))
    if theirs:
        record_payment(db, person, min(theirs, key=lambda pair: pair[0])[1])
        person.entries[-1].note = _paid_note(txn.id)
        return
    person.entries.append(BalanceEntry(
        kind="cash", amount_paise=-paise, txn_id=txn.id, note="Already marked paid"))


def split_bill(db: Session, txn: Transaction, my_share_paise: int, shares: list,
               paid: list = None, carried: bool = True) -> None:
    """
    shares: [(person_id, name, paise)]. Replaces any earlier split of this bill.
    paid: positions in shares of people who have already paid back.
    carried: shares of an older bill are already inside the carried-over balances.
    """
    if txn.transaction_type != "debit":
        raise PeopleError("Only a payment can be split")
    if txn.card_type == "friend":
        raise PeopleError("A friend paid this one, so there is nothing to split")
    named = sum(p for _, _, p in shares)
    # A few paise of rounding is normal in equal splits
    if my_share_paise < 0 or any(p <= 0 for _, _, p in shares) or my_share_paise + named > txn.amount_paise + 5:
        raise PeopleError("The shares add up to more than the bill")
    # Saving again without saying who paid keeps what was known
    before = {e.person_id for e in db.query(BalanceEntry).filter(
        BalanceEntry.kind == "cash", BalanceEntry.txn_id == txn.id)}
    before |= {e.person_id for e in db.query(BalanceEntry).filter(
        BalanceEntry.kind == "payment", BalanceEntry.note == _paid_note(txn.id))}
    clear_shares(db, txn)
    txn.is_split = True
    txn.my_share_paise = my_share_paise
    txn.reimbursable_paise = txn.amount_paise - my_share_paise
    txn.split_ratio_label = "custom"
    txn.split_state = "split"
    txn.updated_at_utc = datetime.utcnow()
    for index, (person_id, name, paise) in enumerate(shares):
        person = resolve_person(db, person_id, name)
        db.refresh(person, ["entries"])
        has_paid = index in paid if paid is not None else person.id in before
        if carried and not has_paid:
            _take_from_carried(db, person, txn, paise)
        person.entries.append(BalanceEntry(
            kind="share", amount_paise=paise, txn_id=txn.id,
            note=txn.merchant_clean, happened_at_utc=txn.transacted_at_utc))
        if has_paid:
            _settle_paid(db, person, txn, paise)
        db.flush()


def not_shared(db: Session, txn: Transaction) -> None:
    clear_shares(db, txn)
    txn.is_split = False
    txn.my_share_paise = None
    txn.reimbursable_paise = 0
    txn.split_ratio_label = None
    txn.split_state = "just_me"
    txn.updated_at_utc = datetime.utcnow()


def should_ask_split(db: Session, txn: Transaction) -> bool:
    """₹350 and up is asked. Outside food, two "Just me" answers in a row quiet a place."""
    if txn.transaction_type != "debit" or (txn.amount_paise or 0) < ASK_FROM_PAISE or txn.fund_id:
        return False
    category = (txn.category or "").lower()
    if txn.category in NON_SPEND_CATEGORIES or any(k in category for k in _NOT_SHARED):
        return False
    if "food" in category or "dining" in category:
        return True
    name = (txn.merchant_clean or "").strip().lower()
    if name in ("", "transaction"):
        return True
    answered = db.query(Transaction.split_state).filter(
        func.lower(func.trim(Transaction.merchant_clean)) == name,
        Transaction.id != txn.id,
        Transaction.split_state.in_(["split", "just_me"]),
    ).order_by(Transaction.transacted_at_utc.desc()).limit(2).all()
    return not (len(answered) == 2 and all(state == "just_me" for state, in answered))


def open_person_for(db: Session, txn: Transaction, name: Optional[str]) -> Tuple[Optional[Person], bool]:
    """
    (person, confirmed): who this money could settle with, named like them and with a
    balance that way. Unconfirmed means only the first name agrees, so the user must be
    shown who it is before any balance moves.
    """
    person, confirmed = match_person(db, name or "")
    if not person:
        return None, False
    owed = balance(person)
    if owed > 0 if txn.transaction_type == "credit" else owed < 0:
        return person, confirmed
    return None, False


def is_linked(db: Session, txn_id: int) -> bool:
    return db.query(BalanceEntry.id).filter(
        BalanceEntry.txn_id == txn_id, BalanceEntry.kind == "payment").first() is not None


def record_payment(db: Session, person: Person, txn: Transaction) -> None:
    """A bank payment to or from this person: it moves the balance, and is neither income nor spending."""
    if is_linked(db, txn.id):
        raise PeopleError("This payment is already linked to someone")
    sign = -1 if txn.transaction_type == "credit" else 1
    person.entries.append(BalanceEntry(
        kind="payment", amount_paise=sign * txn.amount_paise, txn_id=txn.id,
        prev_category=txn.category, happened_at_utc=txn.transacted_at_utc))
    txn.category = REPAYMENTS
    txn.needs_review = False
    txn.review_source = "user_repayment"
    txn.reviewed_at_utc = datetime.utcnow()


def _manual_spend(db: Session, paise: int, title: str, category: str, when: datetime) -> Transaction:
    """Spending with no bank message behind it."""
    txn = Transaction(
        source="manual", issuer="No bank message", card_type="friend", transaction_type="debit",
        amount_paise=paise, currency="INR", merchant_raw=title, merchant_clean=title,
        category=category, needs_review=category == "Uncategorized", review_source="user",
        transacted_at_utc=when, status="settled", split_state="just_me")
    db.add(txn)
    db.flush()
    return txn


def friend_paid(db: Session, person: Person, my_share_paise: int, title: str,
                category: str, when: datetime) -> Transaction:
    if my_share_paise <= 0:
        raise PeopleError("Your share must be more than zero")
    txn = _manual_spend(db, my_share_paise, title, category, when)
    person.entries.append(BalanceEntry(
        kind="friend_paid", amount_paise=-my_share_paise, txn_id=txn.id, note=title, happened_at_utc=when))
    return txn


def record_cash(db: Session, person: Person, paise: int, received: bool) -> None:
    if paise <= 0:
        raise PeopleError("The amount must be more than zero")
    person.entries.append(BalanceEntry(kind="cash", amount_paise=-paise if received else paise))


def record_opening(person: Person, paise: int, note: str) -> None:
    """
    What was already owed when tracking began. Positive: they owe the user.
    It moves only the balance: the bills behind it are already counted as spending.
    """
    if paise == 0:
        raise PeopleError("The amount must not be zero")
    person.entries.append(BalanceEntry(kind="opening", amount_paise=paise, note=note[:256] or None))


def settle_rest(db: Session, person: Person) -> None:
    """
    Closes the balance. What they will not pay becomes the user's own spending;
    what the user no longer has to pay is simply dropped.
    """
    owed = balance(person)
    if owed == 0:
        return
    txn_id = None
    if owed > 0:
        txn_id = _manual_spend(db, owed, f"Written off: {person.name}", "Other", day_at()).id
    person.entries.append(BalanceEntry(kind="settle", amount_paise=-owed, txn_id=txn_id))


def undo(db: Session, entry: BalanceEntry) -> None:
    txn = db.get(Transaction, entry.txn_id) if entry.txn_id else None
    if txn and entry.kind == "payment":
        txn.category = entry.prev_category
        txn.needs_review = entry.prev_category in (None, "Uncategorized")
        txn.review_source = "auto"
    elif txn and entry.kind in ("friend_paid", "settle"):
        db.delete(txn)
    elif txn and entry.kind == "share":
        # The share returns to "no name yet" on the same bill, and whatever had settled
        # it goes too: a payment for a share that is gone would read as a debt
        clear_shares(db, txn, entry.person_id)
        return
    db.delete(entry)


# ----- names shown to the user -----
def person_for_spelling(db: Session, spelling: Optional[str]) -> Optional[Person]:
    """Whose confirmed name this is. Exact only: a shared first name never renames anything."""
    wanted = norm(spelling or "")
    if not wanted or wanted == "transaction":
        return None
    alias = db.query(PersonAlias).filter(PersonAlias.alias == wanted).first()
    if alias:
        return db.get(Person, alias.person_id)
    # Names only: an import asks this for hundreds of names in a row
    found = next((i for i, name in db.query(Person.id, Person.name) if norm(name) == wanted), None)
    return db.get(Person, found) if found else None


def spellings_matching(db: Session, search: str) -> list:
    """Every spelling of the people whose chosen or other name contains the search."""
    wanted = norm(search)
    found = []
    for person in db.query(Person):
        names = [person.name.lower(), *[a.alias for a in person.aliases]]
        if wanted and any(wanted in norm(n) for n in names):
            found += names
    return found


def rename(db: Session, person: Person, name: str) -> None:
    """The name to show from now on. The old one stays as another spelling."""
    name = " ".join((name or "").split())
    if not norm(name):
        raise PeopleError("A name is required")
    holder = person_for_spelling(db, name)
    if holder and holder.id != person.id:
        raise PeopleError(f"'{name}' already belongs to {holder.name}. Merge them instead.")
    old = person.name
    alias = db.query(PersonAlias).filter(PersonAlias.alias == norm(name)).first()
    if alias:
        person.aliases.remove(alias)
    person.name = name
    person.guessed = False
    db.flush()
    add_alias(db, person, old)


def remove_alias(db: Session, person: Person, alias: str) -> None:
    for entry in list(person.aliases):
        if entry.alias == norm(alias):
            person.aliases.remove(entry)
    db.flush()


def merge(db: Session, keep: Person, other: Person, batch: Optional[str] = None) -> str:
    """One person added twice: balances and names come together under `keep`."""
    if keep.id == other.id:
        raise PeopleError("Choose a different name")
    if keep.kind != other.kind:
        raise PeopleError("A person and a business can't be merged. Change one first.")
    batch = batch or uuid4().hex
    other_name, other_id = other.name, other.id
    gained = norm(other_name) not in [norm(keep.name), *[a.alias for a in keep.aliases]]
    record = {
        "name": other_name, "kind": other.kind, "default_category": other.default_category,
        "guessed": other.guessed, "alias_ids": [a.id for a in other.aliases],
        "entry_ids": [e.id for e in other.entries], "gained": norm(other_name) if gained else None,
    }
    db.query(BalanceEntry).filter(BalanceEntry.person_id == other_id).update({"person_id": keep.id})
    db.query(PersonAlias).filter(PersonAlias.person_id == other_id).update({"person_id": keep.id})
    db.expire(other)
    db.delete(other)
    db.flush()
    db.expire(keep)
    add_alias(db, keep, other_name)
    db.add(MergeLog(batch=batch, keep_id=keep.id, removed_name=other_name, data=json.dumps(record)))
    db.flush()
    return batch


def undo_merge(db: Session, batch: str) -> None:
    """Puts back every record a merge removed. Anything added since stays with the kept name."""
    logs = db.query(MergeLog).filter(MergeLog.batch == batch).order_by(MergeLog.id.desc()).all()
    if not logs:
        raise PeopleError("That merge has already been undone")
    for log in logs:
        keep = db.get(Person, log.keep_id)
        if not keep:
            raise PeopleError("The kept name has since been merged away. Undo that merge first.")
        record = json.loads(log.data)
        if record["gained"]:
            remove_alias(db, keep, record["gained"])
        if person_for_spelling(db, record["name"]):
            raise PeopleError(f"'{record['name']}' is now used by another name")
        other = Person(name=record["name"], kind=record["kind"],
                       default_category=record["default_category"], guessed=record["guessed"])
        db.add(other)
        db.flush()
        for model, ids in ((PersonAlias, record["alias_ids"]), (BalanceEntry, record["entry_ids"])):
            db.query(model).filter(model.id.in_(ids), model.person_id == keep.id).update(
                {"person_id": other.id}, synchronize_session=False)
        db.delete(log)
        db.flush()
        db.expire_all()


def link_spelling(db: Session, person: Person, spelling: str) -> None:
    """"This bank name is that person", said from a transaction."""
    person.guessed = False
    holder = person_for_spelling(db, spelling)
    if holder and holder.id != person.id:
        if norm(holder.name) != norm(spelling):
            remove_alias(db, holder, spelling)
        elif holder.entries:
            raise PeopleError(f"That is {holder.name}'s own name, with a balance. Merge the two instead.")
        else:
            # An entry that was only marked, under the bank's name, is being renamed
            person.default_category = person.default_category or holder.default_category
            holder.kind = person.kind
            merge(db, person, holder)
            return
    add_alias(db, person, spelling)


def set_kind(person: Person, kind: str) -> None:
    if kind not in ("person", "business"):
        raise PeopleError("Choose person or business")
    if kind == "business" and balance(person) != 0:
        raise PeopleError(f"Settle {person.name}'s balance before marking it as a business")
    person.kind = kind
    person.guessed = False
    if kind == "person":
        person.default_category = None


def merchant_names(db: Session) -> dict:
    """
    What each bank name in the ledger is: {bank name: (shown name, kind)}. The user's
    own choice first, otherwise a guess, which keeps the bank's name.
    """
    known = {}
    for entry in db.query(Person):
        for spelling in [norm(entry.name), *[a.alias for a in entry.aliases]]:
            known[spelling] = (entry.name, entry.kind)
    found = {}
    for bank_name, guessed in guesses(db).items():
        if norm(bank_name) in known:
            found[bank_name] = known[norm(bank_name)]
        elif guessed:
            found[bank_name] = (bank_name, guessed)
    return found


def business_category(db: Session, merchant: Optional[str]) -> Optional[str]:
    holder = person_for_spelling(db, merchant)
    return holder.default_category if holder and holder.kind == "business" else None


def save_guesses(db: Session, names: Optional[list] = None) -> int:
    """
    Saves a name for every bank name that looks like a person or a business and has
    none yet. Safe to run again; it never touches one that exists.
    """
    added = 0
    for bank_name, kind in guesses(db, names).items():
        if kind and not person_for_spelling(db, bank_name):
            db.add(Person(name=" ".join(bank_name.split()), kind=kind, guessed=True))
            db.flush()
            added += 1
    db.commit()
    return added
