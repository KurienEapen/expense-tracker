"""
Reads a bank statement saved as CSV, compares it with the ledger, and adds the rows the user
ticks. The lines above the table hold a name, number and address: they are skipped, and
never stored or sent back.
"""
import csv
import hashlib
import io
import json
import logging
import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import lru_cache
from itertools import dropwhile
from threading import Lock
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.categorizer.money_movement import CARD_BILL, SELF_TRANSFER, link_self_transfers, own_accounts
from app.categorizer.service import apply_categorization_to_transaction
from app.core.config import settings
from app.models.passthrough import PassItem, PassReturn
from app.models.people import BalanceEntry, Person
from app.models.pot import PotChange
from app.models.raw_message import STATEMENT_ROW, RawMessage
from app.models.statement import StatementImport
from app.models.tag import TagExclusion
from app.models.transaction import Transaction
from app.parser.dedup import digits_agree, extract_references, names_agree, same_name
from app.parser.normalizer import clean_merchant, is_self_account_transfer
from app.schemas.amounts import MAX_PAISE
from app.services.people import save_guesses
from app.services import amount_rule
from app.services.pot import RULE as POT_RULE
from app.services.pot import apply_pots
from app.services.spend import IST
from app.services.tag_service import auto_tag_transaction

logger = logging.getLogger(__name__)

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
# Banks post a card payment up to a few days after it was made; an alert can come a little late
DAYS_POSTED_LATE = 5
DAYS_ALERTED_LATE = 2
DAYS_POSTED_USUALLY = 2

NEW, RECORDED, LEFT_OUT, UNREADABLE = "new", "recorded", "left_out", "unreadable"

# Two taps on "Add" must not both find the same rows missing
_one_import_at_a_time = Lock()


class StatementError(ValueError):
    pass


# ----- the file -----
_USE_CSV = "Passbook reads CSV files only. Download the statement as CSV from your bank and choose that file."
_OTHER_FILES = [
    (b"%pdf", "This is a PDF."), (b"pk\x03\x04", "This is an Excel file."),
    (b"\xd0\xcf\x11\xe0", "This is an Excel file."), (b"ofxheader", "This is an OFX file."),
    (b"<ofx", "This is an OFX file."), (b"<?ofx", "This is an OFX file."),
    (b"<", "This is a web page, whatever its name ends in."),
]


def _text(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise StatementError("This file is larger than 2 MB. Export a shorter period.")
    if not data.strip():
        raise StatementError("This file is empty.")
    start = data[:64].replace(b"\xef\xbb\xbf", b"").lstrip().lower()
    for sign, kind in _OTHER_FILES:
        if start.startswith(sign):
            raise StatementError(f"{kind} {_USE_CSV}")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data:
        raise StatementError(f"This is not a text file. {_USE_CSV}")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # saved by Excel on Windows


# Column names banks use, the best one first where a table has several
_DATES = ["transaction date", "txn date", "tran date", "trans date", "date of transaction", "txn dt",
          "date", "date time", "transaction date time", "value date", "value dt", "posting date", "post date"]
_NAMES = ["description", "narration", "particulars", "transaction remarks", "remarks", "transaction details",
          "transaction description", "transaction particulars", "txn details", "txn description", "details",
          "merchant", "merchant name", "payee"]
_OUT = ["debit", "debits", "debit amount", "debit amt", "withdrawal", "withdrawals", "withdrawal amount",
        "withdrawal amt", "withdrawal dr", "dr", "dr amount", "amount debited", "paid out", "money out"]
_IN = ["credit", "credits", "credit amount", "credit amt", "deposit", "deposits", "deposit amount",
       "deposit amt", "deposit cr", "cr", "cr amount", "amount credited", "paid in", "money in"]
_AMOUNTS = ["amount", "amt", "transaction amount", "txn amount", "billing amount"]
_MARKS = ["dr cr", "cr dr", "drcr", "crdr", "debit credit", "credit debit", "dr or cr", "cr or dr", "billingamountsign"]
_MAYBE_MARKS = ["type", "transaction type", "txn type"]  # only when it really says debit or credit
_STATUSES = ["status", "transaction status", "txn status", "payment status"]
_REF = re.compile(r"\b(?:ref|reference|utr|rrn)\b")


def _heading(cell: str) -> str:
    """'Withdrawal Amount (INR )' and 'Withdrawal Amt.' come out as the names above."""
    words = " ".join(re.sub(r"\([^)]*\)|[^a-z0-9]+", " ", cell.lower()).split())
    return re.sub(r" ?\b(?:in )?(?:inr|rs|rupees)\b", "", words).strip()


def _columns(cells: list) -> Optional[dict]:
    """Which column holds what, or None if this line is not the table's heading."""
    names = [_heading(c) for c in cells]

    def first(wanted, after=-1):
        return next((i for w in wanted for i, n in enumerate(names) if n == w and i > after), None)

    found = {"date": first(_DATES), "name": first(_NAMES), "out": first(_OUT), "in": first(_IN),
             "amount": None, "mark": None, "status": first(_STATUSES),
             "ref": [i for i, n in enumerate(names) if _REF.search(n)], "width": len(cells)}
    if found["out"] is None and found["in"] is None:
        found["amount"] = first(_AMOUNTS)
        if found["amount"] is not None:
            # A second Dr/Cr column belongs to the balance: the amount's own comes right after it
            found["mark"] = next((i for i in (first(_MARKS, found["amount"]), first(_MARKS), first(_MAYBE_MARKS))
                                  if i is not None), None)
    if found["date"] is None or found["name"] is None or \
            all(found[k] is None for k in ("out", "in", "amount")):
        return None
    return found


@dataclass
class Row:
    line: int
    name: Optional[str] = None
    narration: str = ""
    when: Optional[datetime] = None  # as the clock in India shows it
    direction: Optional[str] = None  # debit | credit
    paise: Optional[int] = None
    refs: set = field(default_factory=set)
    status: str = NEW
    sure: bool = True
    note: str = ""
    key: str = ""

    def ask(self, why: str) -> None:
        """Leaves this row to the user, unticked."""
        self.sure, self.note = False, f"{self.note} {why}".strip()

    @property
    def body(self) -> str:
        """The bank's words, with a reference number written the way the message readers know it."""
        missing = sorted(self.refs - extract_references(self.narration))
        return " ".join([self.narration or "Statement row", *(f"Ref {r}" for r in missing)])


def _holds_a_row(line: str, delimiter: str) -> bool:
    """A payment swallowed into the cell before it, by a quotation mark nobody closed."""
    cells = line.split(delimiter)
    return len(cells) > 2 and any(_read_date(c.strip(' "~'))[0] for c in cells)


def _changes_heading(cells: list) -> bool:
    """A heading in words this reader doesn't know. What follows it can't be read by the old one."""
    names = [_heading(c) for c in cells]
    return sum(map(bool, names)) >= 3 and any(n in _DATES for n in names)


def _tables(text: str) -> list:
    """
    [columns, [(line number, cells)]] for each different heading in the file, whatever separates
    the columns. columns is None where the heading can't be understood.
    """
    for delimiter in ",\t;|":
        tables, current, total = [], None, 0
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        try:
            for raw in reader:
                cells = [c.replace("\xa0", " ").strip(" \t\r\n~") for c in raw]
                if not any(cells):
                    continue
                if not any(c[0].isdigit() for c in cells if c):
                    columns = _columns(cells)
                    if columns or (tables and _changes_heading(cells)):
                        current = next((t for t in tables if t[0] == columns), None)
                        if not current:
                            current = [columns, []]
                            tables.append(current)
                            if len(tables) == 1:
                                continue
                if not current:
                    continue
                if any(_holds_a_row(line, delimiter) for c in raw for line in c.splitlines()[1:]):
                    raise StatementError(f"A quotation mark is never closed near line {reader.line_num}, so "
                                         "the rows after it can't be told apart. Export the file again.")
                current[1].append((reader.line_num, cells))
                total += 1
                if total > MAX_ROWS:
                    raise StatementError(f"This file has more than {MAX_ROWS:,} rows. Export a shorter period.")
        except csv.Error:
            continue
        if tables:
            return tables
    raise StatementError("I couldn't find the table in this file. It needs a heading row with a date, a "
                         "description, and debit and credit (or amount) columns.")


# ----- one row -----
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december"]
_CLOCK = r"(?:[ T,:]+(?P<h>\d{1,2}):(?P<mi>\d{2})(?::(?P<s>\d{2})(?:\.\d+)?)?\s*(?P<ap>[ap]m)?)?(?:\s+IST)?$"
_DATE_FORMS = [re.compile(form + _CLOCK, re.I | re.A) for form in (
    r"^(?P<d>\d{1,2})[/.\- ](?P<m>\d{1,2})[/.\- ](?P<y>\d{4}|\d{2})",
    r"^(?P<y>\d{4})[/.\-](?P<m>\d{1,2})[/.\-](?P<d>\d{1,2})",
    r"^(?P<d>\d{1,2})[/.\-, ]*(?P<name>[a-z]{3,9})[/.\-,' ]*(?P<y>\d{4}|\d{2})")]


def _read_date(text: str) -> tuple:
    """(moment in India or None, True if it could only be a month-first date). Always day first."""
    for form in _DATE_FORMS:
        found = form.match(text)
        if not found:
            continue
        part = found.groupdict()
        month = int(part["m"]) if part.get("m") else \
            next((i for i, m in enumerate(_MONTHS, 1) if m.startswith(part["name"].lower())
                  or part["name"].lower() == m[:4]), 0)
        year, day = int(part["y"]), int(part["d"])
        hour = int(part["h"] or 0)
        if part["ap"]:
            hour = hour % 12 + (12 if part["ap"].lower() == "pm" else 0)
        try:
            clock = time(hour, int(part["mi"] or 0), int(part["s"] or 0))
            # No time, or a spreadsheet's empty 00:00, is kept as midday
            return datetime.combine(date(year + 2000 if year < 100 else year, month, day),
                                    clock if clock != time(0) else time(12)), False
        except ValueError:
            return None, month > 12 >= day
    return None, False


_MARK_WORDS = {"dr": "debit", "d": "debit", "db": "debit", "debit": "debit", "withdrawal": "debit",
               "cr": "credit", "c": "credit", "credit": "credit", "deposit": "credit"}
_NUMBER = re.compile(
    r"^(?:(?:rs\.?|inr|₹)\s*)?([0-9,]*\.?[0-9]+|[0-9][0-9,]*\.)\s*\(?(cr|dr|c|d|credit|debit)?\.?\)?$", re.I)
_GROUPED = re.compile(r"^(?:[0-9]*|[0-9]{1,3}(?:,[0-9]{2,3})*,[0-9]{3})(?:\.[0-9]*)?$")
_BLANK = ("", "-", "--", "nil", "na", "n/a")
_NO_DIRECTION = "It doesn't say whether the money went out or came in"
_BALANCE_ROW = re.compile(
    r"^\W*(?:(?:by|to)\s+)?(?:(?:opening|closing|previous|current|available|ledger)\s+bal(?:ance)?\b"
    r"|bal(?:ance)?\s+(?:[bc]\s*/?\s*f\b|(?:brought|carried)\b)|(?:brought|carried)\s+(?:forward|down)\b"
    r"|(?:[bc]\s*/?\s*f|balance|(?:grand|sub|page)?[\s-]*total)\W*$)", re.I)
_WENT_THROUGH = set("success successful successfully succeeded completed complete settled posted processed approved "
                    "cleared done ok paid transaction txn payment".split())
_FELL_THROUGH = re.compile(r"fail|declin|reject|revers|cancel|unsuccess|not success|expired|void|bounce|return", re.I)


def _mark(text: str) -> Optional[str]:
    return _MARK_WORDS.get(re.sub(r"[^a-z]", "", text.lower()))


def _read_amount(text: str) -> tuple:
    """(paise, debit/credit if written beside it). Blank is 0. Raises what is wrong with it."""
    if text.lower() in _BLANK:
        return 0, None
    found = _NUMBER.match(text)
    if re.match(r"^[^0-9]*[-−(]", text) and re.search("[0-9]", text) and not found:
        raise StatementError("The amount is below zero, which can mean money out or a reversal")
    if not found or not _GROUPED.match(found.group(1)):
        raise StatementError(f"The amount “{text[:30]}” is not a number")
    paise = Decimal(found.group(1).replace(",", "")) * 100
    if paise != int(paise):
        raise StatementError(f"The amount “{text[:30]}” has more than two decimal places")
    if paise > MAX_PAISE:
        raise StatementError("The amount is too large")
    return int(paise), _mark(found.group(2) or "")


def _cut_in_two(cells: list, as_many_as_heading: bool) -> bool:
    """Whether "1,234.00" was written without quotation marks, and fell apart into 1 and 234.00."""
    if not cells or not re.fullmatch(r"(?:(?:rs\.?|inr|₹)\s*)?[1-9]\d{0,2}", cells[0], re.I):
        return False
    rest = dropwhile(lambda cell: re.fullmatch(r"\d{2}", cell), cells[1:])
    # Whole rupees can stand beside a small balance, 80 and 820, in a row with nothing too many
    paise = r"\.\d+" if as_many_as_heading else r"(?:\.\d+)?"
    return bool(re.fullmatch(r"\d{3}" + paise + r"\s*(?:[cd]r)?\.?", next(rest, ""), re.I))


def _read_row(line: int, cells: list, columns: dict) -> Optional[tuple]:
    """(row, unmarked direction?, month first?), or None for a line that is not a payment at all."""
    def cell(key):
        index = columns[key]
        return cells[index] if index is not None and index < len(cells) else ""

    when, month_first = _read_date(cell("date"))
    amounts = [cell(k) for k in ("out", "in", "amount")]
    dated = when or re.match(r"^\d{1,4}[/.\- ]\w{1,9}[/.\- ]\d{2,4}", cell("date"))
    if not dated and not any(re.search(r"\d", a) for a in amounts):
        return None  # a separator, a repeated heading, or the notes under the table

    narration = " ".join(cell("name").split())
    row = Row(line=line, narration=narration, name=payee_name(narration), when=when)
    outcome = cell("status")
    words = set(re.findall("[a-z]+", outcome.lower()))
    if outcome.lower() not in _BLANK and not (words and words <= _WENT_THROUGH):
        row.ask(f"The bank marks this row “{outcome[:30]}”. Tick it if the money did move.")
    row.refs = _references(narration, " ".join(cells[i] for i in columns["ref"] if i < len(cells)))
    unmarked = False
    try:
        if any(cells[columns["width"]:]) or len(cells) > columns["usual"]:
            raise StatementError("This row has more columns than the table's heading")
        if any(_cut_in_two(cells[columns[k]:], len(cells) == columns["width"]) for k in ("out", "in", "amount") if columns[k] is not None):
            raise StatementError("The amount seems to be cut in two at a comma. Export the file again, "
                                 "without commas in the amounts.")
        if columns["amount"] is None:
            (out, out_mark), (into, in_mark) = _read_amount(amounts[0]), _read_amount(amounts[1])
            if out and into:
                raise StatementError("Money out and money in are both filled in")
            if (out and out_mark == "credit") or (into and in_mark == "debit"):
                raise StatementError("The amount is marked the other way from its column")
            paise, direction = (out, "debit") if out else (into, "credit")
        else:
            paise, beside = _read_amount(amounts[2])
            written = cell("mark")
            direction = _mark(written) or beside
            if beside and direction != beside:
                raise StatementError("The amount is marked both as money out and as money in")
            unmarked = direction is None and written in _BLANK
        if not paise:
            raise StatementError("There is no amount in this row")
        row.paise, row.direction = paise, direction
        if not when:
            shown = cell("date")[:30]
            raise StatementError(f"“{shown}” is not a day/month/year date" if shown else "The date is missing")
        if not direction and not unmarked:
            raise StatementError(_NO_DIRECTION)
    except StatementError as problem:
        row.status, row.note = UNREADABLE, str(problem)
    if _BALANCE_ROW.match(narration):
        row.status, row.note = LEFT_OUT, "This is a balance or a total, not a payment"
        row.name = row.direction = None  # nobody paid or was paid
    elif _FELL_THROUGH.search(outcome):
        row.status, row.note = LEFT_OUT, f"The bank marks this row “{outcome[:30]}”"
    return row, unmarked, month_first


def _read_table(columns: Optional[dict], lines: list) -> list:
    """[(row, month first?)] for the lines under one heading that are payments."""
    if columns is None:
        return [(Row(line=line, status=UNREADABLE, note="The table's heading changes above this row to one I can't read"),
                 False) for line, cells in lines if any(_read_date(c)[0] for c in cells)]
    # A "Type" column of UPI, POS and so on says nothing about direction
    if columns["mark"] is not None and not any(
            _mark(cells[columns["mark"]]) for _, cells in lines if columns["mark"] < len(cells)):
        columns["mark"] = None
    # Some banks end every row with one more separator than the heading. In a few rows it is a stray comma.
    lengths = [len(cells) for _, cells in lines if any(_read_date(c)[0] for c in cells[:columns["date"] + 1])]
    columns["usual"] = max(columns["width"], min(lengths)) if len(lengths) > 1 else columns["width"]
    kept = [found for found in (_read_row(line, cells, columns) for line, cells in lines) if found]

    # Card statements mark only the credits. That tells the rest apart, as long as some are marked.
    only_credits_marked = {r.direction for r, _, _ in kept if r.direction and r.status != LEFT_OUT} == {"credit"}
    for row, unmarked, _ in kept:
        if unmarked and row.status == NEW:
            if only_credits_marked:
                row.direction = "debit"
            else:
                row.status, row.note = UNREADABLE, _NO_DIRECTION
    return [(row, month_first) for row, _, month_first in kept]


def read_statement(data: bytes) -> tuple:
    """(rows of the table, how many other lines under the heading hold no payment)."""
    tables = [t for t in _tables(_text(data)) if t[1]]
    kept = sorted((found for t in tables for found in _read_table(*t)), key=lambda found: found[0].line)
    if not kept:
        raise StatementError("The table in this file has no payments in it.")

    # Dates that only work month first, and none that only work day first: the file is American
    if any(m for _, m in kept) and not any(r.when and r.when.day > 12 for r, _ in kept):
        for row, _ in kept:
            if row.status == NEW:
                row.ask("Other dates in this file are month first, so check this date.")
    return [row for row, _ in kept], sum(len(lines) for _, lines in tables) - len(kept)


# ----- names and references -----
_TRANSFER = re.compile(r"\b(?:UPI|IMPS|NEFT|RTGS|MMT|INFT|P2[AMP])\b", re.I)
_CODES = set("upi imps neft rtgs mmt inft inb ib mb mob net p2m p2a p2p dr cr debit credit to by from transfer trf "
             "txn ref no payment paid pay sent collect rev reversal ptm phonepe gpay paytm na".split())
_NOT_A_NAME = re.compile(r"\d{3}|^payment\b|^paid\b|^sent\b|\bbank\b|^[A-Z]{4}0\w{6}$", re.I)


def payee_name(narration: str) -> Optional[str]:
    """The name inside the bank's line, so the same shop reads the same as in its SMS."""
    text = " ".join(narration.split())
    if not _TRANSFER.search(text[:30]):
        # "POS 4160XXXXXXXX1234 SAMPLE STORE": the card comes first
        return (clean_merchant(re.sub(r"(?i)^pos\s+[\dx*]{6,}\s*", "", text)) or "")[:256] or None
    if re.search(r"\bcred\.club@", text, re.I):
        return "CRED"
    names = []
    for part in re.split(r"[/|*:]|-+", text):
        part = part.strip()
        if "@" in part:
            # A UPI id: the name stands before it, and only remarks come after
            letters = re.sub(r"[\d._]+", " ", part.split("@")[0]).strip()
            if not names and re.search(r"[A-Za-z]{4}", letters):
                names.append(letters)
            break
        if (re.search(r"[A-Za-z]{3}", part) and not _NOT_A_NAME.search(part)
                and not all(w in _CODES for w in part.lower().split())):
            names.append(part)
    if not names:
        return None
    # ICICI writes the remark before the name in an IMPS transfer
    return clean_merchant(names[1] if text.upper().startswith("MMT/") and len(names) > 1 else names[0])


def _long_numbers(text: str) -> set:
    """UPI and IMPS reference numbers: 12 digits, sometimes padded with zeros."""
    return set(re.findall(r"(?<![0-9])0*([1-9][0-9]{11})(?![0-9])", text))


def _references(narration: str, ref_cell: str) -> set:
    numbers = _long_numbers(ref_cell) | extract_references(narration)
    # Outside a transfer a long number may be an account, not a reference
    return numbers | (_long_numbers(narration) if _TRANSFER.search(narration) else set())


# ----- accounts -----
_KINDS = {"credit": "credit card", "debit": "debit card", "account": "bank account", "prepaid": "prepaid card"}


@dataclass
class Account:
    issuer: str
    card_last4: Optional[str]
    card_type: str

    @property
    def value(self) -> str:
        return f"{self.issuer}|{self.card_last4 or ''}"

    @property
    def label(self) -> str:
        digits = f" ··{self.card_last4}" if self.card_last4 else ""
        return f"{self.issuer}{digits} ({_KINDS.get(self.card_type, self.card_type)})"


# Entries from a message no template knew. Their issuer is only who sent it, such as GPAY or ICICIT
_GUESSED = ("generic_fallback", "manual_conversion")


def accounts(db: Session) -> list:
    """
    Every account the ledger knows. UPI apps and what friends paid are not accounts, and a
    guessed issuer counts only with digits that no known account has.
    """
    groups, guessed = defaultdict(Counter), defaultdict(Counter)
    for issuer, digits, card_type, template in db.query(
            Transaction.issuer, Transaction.card_last4, Transaction.card_type,
            Transaction.parsed_by_template_id).filter(
            Transaction.card_type.notin_(["upi", "friend"]), Transaction.issuer != "Unknown"):
        if template in _GUESSED:
            guessed[digits][issuer, card_type] += 1
        else:
            groups[issuer.lower(), digits or None][issuer, card_type] += 1
    known = [digits for _, digits in groups]
    for digits, seen in guessed.items():
        if digits and not any(digits_agree(digits, k) for k in known):
            groups[seen.most_common(1)[0][0][0].lower(), digits] = seen
    numbered = {issuer for issuer, digits in groups if digits}
    found = []
    for (issuer, digits), seen in groups.items():
        if digits or issuer not in numbered:
            (spelling, card_type), _ = seen.most_common(1)[0]
            found.append(Account(spelling, digits, card_type))
    return sorted(found, key=lambda a: (a.issuer.lower(), a.card_last4 or ""))


def _account(db: Session, value: str) -> Account:
    chosen = next((a for a in accounts(db) if a.value == value), None)
    if not chosen:
        raise StatementError("Choose the account this statement is for")
    return chosen


# ----- comparing with the ledger -----
def _same_account(txn: Transaction, account: Account) -> bool:
    if txn.card_type == "upi":  # a UPI app's alert that the bank's own SMS has added digits to
        return digits_agree(txn.card_last4, account.card_last4)
    if txn.issuer.lower() != account.issuer.lower():
        return False
    if (txn.card_last4 or None) == account.card_last4:
        return True
    return digits_agree(txn.card_last4, account.card_last4) and \
        (txn.card_type == "credit") == (account.card_type == "credit")


def _maybe_account(txn: Transaction, account: Account, issuers: set) -> bool:
    """Not known to be this account, but it can't be ruled out either."""
    if txn.parsed_by_template_id in _GUESSED and (
            not txn.card_last4 or not account.card_last4 or digits_agree(txn.card_last4, account.card_last4)):
        return True
    same_bank = txn.issuer.lower() == account.issuer.lower()
    if not txn.card_last4:
        return same_bank or txn.card_type == "upi" or txn.issuer.lower() not in issuers
    # A debit card has digits of its own, and its payments are on the account's statement
    return same_bank and (not account.card_last4 or "debit" in (txn.card_type, account.card_type))


def _day(moment: datetime) -> str:
    return f"{moment.day} {moment:%b}"


def _entry_name(txn: Transaction) -> str:
    return txn.merchant_clean or txn.merchant_raw or "a payment with no name"


def _days(row: Row, txn: Transaction) -> int:
    """How many days after the entry the bank posted this row."""
    return (row.when.date() - (txn.transacted_at_utc + IST).date()).days


def _near(row: Row, txn: Transaction) -> bool:
    return -DAYS_ALERTED_LATE <= _days(row, txn) <= DAYS_POSTED_LATE


def _date_fits(row: Row, txn: Transaction) -> bool:
    """An entry from a statement already has the bank's own date, so only a row of that date can be it."""
    return _days(row, txn) == 0 if txn.source == "statement" else _near(row, txn)


def _same_numbers(row: Row, refs: set) -> bool:
    """They share a number, and it is not just the payee's own beside two different references."""
    mine, theirs = ({re.sub(r"\D", "", r).lstrip("0") for r in numbers} for numbers in (row.refs, refs))
    return bool(mine & theirs) and not (mine - theirs and theirs - mine)


@lru_cache(maxsize=20000)
def _likeness(known: Optional[str], name: Optional[str], narration: str) -> int:
    """2 if an entry's name is the row's name, 1 if they only share a word, 0 if neither."""
    if same_name(known, name) or same_name(known, narration):
        return 2
    return int(bool(names_agree(known, name) or names_agree(known, narration)))


def _alike(row: Row, txn: Transaction) -> int:
    return _likeness(txn.merchant_clean or txn.merchant_raw, row.name, row.narration)


def _can_be(row: Row, txn: Transaction, account: Account, refs: set) -> bool:
    if not _same_account(txn, account) or not _date_fits(row, txn):
        return False
    return not (_long_numbers(" ".join(row.refs)) and _long_numbers(" ".join(refs)))  # these differ


def _clear_pairs(near: dict, rows: list, ledger: dict, account: Account, refs: dict, first: date, last: date) -> dict:
    """{row: entry} for the entries that must be on this statement, and the rows they must be."""
    def made(txn_id):
        return (ledger[txn_id].transacted_at_utc + IST).date()

    def must_be_here(txn_id):
        # Made before this file's first day, or posted after its last, it may be on another statement
        return first <= made(txn_id) <= last - timedelta(days=DAYS_POSTED_LATE)

    like = {index: {i: _alike(rows[index], ledger[i]) for _, i in found if _can_be(rows[index], ledger[i], account, refs[i])}
            for index, found in near.items()}
    same_named = Counter(i for found in like.values() for i, alike in found.items() if alike == 2)

    def is_same(index, txn_id):
        if like[index].get(txn_id) != 2:
            return False
        days = _days(rows[index], ledger[txn_id])
        alone = same_named[txn_id] == 1 and sum(alike == 2 for alike in like[index].values()) == 1
        return days == 0 or must_be_here(txn_id) or (alone and 0 < days <= DAYS_POSTED_USUALLY)

    def options(wanted, but=()):
        found = {index: [f for f in found if wanted(index, f[1])] for index, found in near.items() if index not in but}
        return {index: found for index, found in found.items() if found}

    pairs = _pair_up(options(is_same))
    # A shared word is enough only for an entry whose own row must be in this file, when no other row wants it
    taken = set(pairs.values())
    looser = _pair_up(options(lambda index, i: like[index].get(i) and i not in taken and must_be_here(i), but=pairs))
    wanted = {i for index in near if index not in pairs and index not in looser for i, alike in like[index].items() if alike}
    pairs.update({index: i for index, i in looser.items() if i not in wanted})
    return pairs


def _pair_up(options: dict) -> dict:
    """
    {row: entry}, as many pairs as possible, from the entries each row could be, closest first.
    When daily payments of one amount are all posted a day late, each row's closest entry belongs
    to the row before it, so earlier pairs move along to make room for one more.
    """
    row_of, entry_of = {}, {}
    for start in sorted(options, key=lambda row: options[row][0][0]):
        reached, queue, free = {}, deque([start]), None
        while queue and free is None:
            row = queue.popleft()
            for _, entry in options[row]:
                if entry not in reached:
                    reached[entry] = row
                    if entry not in row_of:
                        free = entry
                        break
                    queue.append(row_of[entry])
        while free is not None:
            row = reached[free]
            row_of[free], entry_of[row], free = row, free, entry_of.get(row)
    return entry_of


def _leave_out_by_date(rows: list, today: date) -> None:
    first_day = (datetime.fromisoformat(settings.DATA_COLLECTION_START_DATE) + IST).date()
    for row in rows:
        if row.status != NEW:
            continue
        if row.when.date() < first_day:
            row.status, row.note = LEFT_OUT, f"Before {first_day.day} {first_day:%b %Y}, when Passbook starts"
        elif row.when.date() > today:
            row.status, row.note = LEFT_OUT, "This date is in the future"


def _entries_around(db: Session, rows: list) -> tuple:
    """({id: entry} from the days these rows can belong to, {id: reference numbers its messages quote})."""
    since = datetime.combine(min(r.when for r in rows).date(), time()) - IST - timedelta(days=DAYS_POSTED_LATE)
    until = datetime.combine(max(r.when for r in rows).date(), time()) - IST + timedelta(days=DAYS_ALERTED_LATE + 1)
    # Removed entries are looked at too, so that a removed payment does not come back
    ledger = {t.id: t for t in db.query(Transaction).options(joinedload(Transaction.raw_message)).filter(
        Transaction.transacted_at_utc >= since, Transaction.transacted_at_utc < until,
        Transaction.card_type != "friend")}
    refs = {t.id: extract_references(t.raw_message.body) if t.raw_message else set() for t in ledger.values()}
    for txn_id, body in db.query(RawMessage.merged_into_txn_id, RawMessage.body).filter(
            RawMessage.merged_into_txn_id.isnot(None)):
        if txn_id in refs:
            refs[txn_id] |= extract_references(body)
    return ledger, refs


def _set_keys(account: Account, rows: list) -> None:
    """The same row gets the same key every time; equal rows are told apart by their order."""
    seen = Counter()
    for row in rows:
        same = (account.value.lower(), row.when.isoformat(), row.direction, row.paise, row.narration.lower(),
                *sorted(row.refs))
        row.key = "stmt_" + hashlib.sha256("|".join(map(str, (*same, seen[same]))).encode()).hexdigest()[:40]
        seen[same] += 1


def _settle_known(db: Session, rows: list, ledger: dict, by_amount: dict, refs: dict) -> set:
    """Rows imported before, or whose reference number an entry quotes. Returns the ids of their entries."""
    used = set()
    imported = dict(db.query(RawMessage.idempotency_key, Transaction).outerjoin(
        Transaction, Transaction.raw_message_id == RawMessage.id).filter(
        RawMessage.app_package == STATEMENT_ROW).all())
    for row in rows:
        if row.key in imported:
            _recorded(row, imported[row.key])
            used.add(imported[row.key].id if imported[row.key] else None)
    # A mandate's or a payee's own number comes back every month, so it only counts near its day
    shared = sorted((abs(_days(row, t)), index, t.id) for index, row in enumerate(rows) if row.status == NEW and row.refs
                    for t in by_amount[row.direction, row.paise] if _date_fits(row, t) and _same_numbers(row, refs[t.id]))
    for _, index, txn_id in shared:
        if rows[index].status == NEW and txn_id not in used:
            _recorded(rows[index], ledger[txn_id])
            used.add(txn_id)
    return used


def compare(db: Session, account: Account, rows: list) -> None:
    """
    Sets the status of every readable row, in three steps:
    1. A row imported before, or whose reference number an entry quotes, is recorded.
    2. Of the rest, clear pairs of a row and an entry of the same amount are recorded.
    3. A row that still has an entry of its amount near it is left to the user to tick. Only a
       row without one is surely new, so a pair missed in step 2 costs a question, not an error.
    """
    today = (datetime.utcnow() + IST).date()
    _leave_out_by_date(rows, today)
    open_rows = [r for r in rows if r.status == NEW]
    if not open_rows:
        return
    _set_keys(account, open_rows)
    ledger, refs = _entries_around(db, open_rows)
    # amount_paise is always the bank's full amount; a split keeps the user's share elsewhere
    by_amount = defaultdict(list)
    for txn in ledger.values():
        by_amount["debit" if txn.transaction_type == "debit" else "credit", txn.amount_paise].append(txn)
    used = _settle_known(db, open_rows, ledger, by_amount, refs)

    issuers = {a.issuer.lower() for a in accounts(db)}
    covered = [r.when.date() for r in rows if r.when and r.when.date() <= today]
    first, last = min(covered), max(covered)
    near = {}
    for index, row in enumerate(open_rows):
        if row.status != NEW:
            continue
        near[index] = sorted(
            ((-_alike(row, t), abs(_days(row, t)), _days(row, t) < 0, t.status == "ignored", t.id), t.id)
            for t in by_amount[row.direction, row.paise]
            if t.id not in used and _near(row, t) and (_same_account(t, account) or _maybe_account(t, account, issuers)))
    pairs = _clear_pairs(near, open_rows, ledger, account, refs, first, last)
    paired = set(pairs.values())
    for index, found in near.items():
        if index in pairs:
            _recorded(open_rows[index], ledger[pairs[index]])
        elif found:
            _doubtful(open_rows[index], ledger, [i for _, i in found], paired)


def _doubtful(row: Row, ledger: dict, near: list, paired: set) -> None:
    """Says which entry this row may be. `near` has the likeliest first."""
    txn = ledger[next((i for i in near if i not in paired), near[0])]
    entry = f"{_entry_name(txn)} on {_day(txn.transacted_at_utc + IST)} ({txn.issuer})"
    known = "you removed" if txn.status == "ignored" else "is already recorded"
    if txn.id in paired:
        entry = f"You removed {entry}" if txn.status == "ignored" else f"{entry} is already recorded"
        row.ask(f"{entry}, and another row of this file matches it. Tick this one if it is a separate payment.")
    else:
        row.ask(f"Could be {entry}, which {known}. Tick it if this is a different payment.")


def _recorded(row: Row, txn: Optional[Transaction]) -> None:
    row.status, row.sure = RECORDED, True
    if not txn:
        row.note = "Added by an earlier import"
        return
    row.note = f"{_entry_name(txn)}, {_day(txn.transacted_at_utc + IST)}"
    if txn.status == "ignored":
        row.note = f"You removed this one: {row.note}"


def preview(db: Session, account_value: str, data: bytes) -> dict:
    """What adding this file would do. Saves nothing."""
    account = _account(db, account_value)
    rows, other_lines = read_statement(data)
    compare(db, account, rows)
    counts = Counter(r.status for r in rows)
    return {
        "account": account.label,
        "total": len(rows),
        "counts": {s: counts[s] for s in (NEW, RECORDED, LEFT_OUT, UNREADABLE)},
        "unsure": sum(1 for r in rows if r.status == NEW and not r.sure),
        "other_lines": other_lines,
        "rows": [{
            "key": r.key, "line": r.line, "date": r.when.date().isoformat() if r.when else None,
            "name": r.name or r.narration[:256] or "No description", "bank_text": r.narration[:256],
            "direction": r.direction, "amount_inr": None if r.paise is None else r.paise / 100.0,
            "status": r.status, "ticked": r.status == NEW and r.sure, "note": r.note,
        } for r in rows],
    }


# ----- adding -----
_CARD_PAYMENT = re.compile(r"\b(?:payment|bbps|autopay|auto\s?debit)\b", re.I)
_MONEY_BACK = re.compile(r"refund|revers|cashback|charge\s?back|return", re.I)


def _known_movement(account: Account, row: Row) -> Optional[str]:
    """What the statement itself shows is not spending or income, beyond what an SMS would say."""
    if account.card_type == "credit" and row.direction == "credit" \
            and _CARD_PAYMENT.search(row.narration) and not _MONEY_BACK.search(row.narration):
        return CARD_BILL
    if row.direction == "debit" and (row.name or "").lower() in own_accounts()["names"]:
        return SELF_TRANSFER
    return None


def _add_row(db: Session, account: Account, row: Row, batch: StatementImport) -> Transaction:
    when = row.when - IST
    raw = RawMessage(
        idempotency_key=row.key, source="statement", sender="STATEMENT", app_package=STATEMENT_ROW,
        body=row.body, received_at_ms=int((when - datetime(1970, 1, 1)).total_seconds() * 1000),
        received_at_utc=when, device_id=f"import-{batch.id}")
    txn = Transaction(
        raw_message=raw, source="statement", issuer=account.issuer, card_type=account.card_type,
        card_last4=account.card_last4, transaction_type=row.direction, amount_paise=row.paise, currency="INR",
        merchant_raw=row.narration[:256] or None, merchant_clean=row.name, category=_known_movement(account, row),
        transacted_at_utc=when, parsed_by_template_id="statement_import", parser_confidence=1.0, status="settled")
    db.add(txn)
    db.flush()
    apply_categorization_to_transaction(db, txn)
    if txn.category == SELF_TRANSFER and row.direction == "credit" and row.name \
            and not is_self_account_transfer(row.name):
        # Some banks print the account holder's name beside the sender's: ask, don't hide income
        txn.category, txn.needs_review, txn.reviewed_at_utc = "Uncategorized", True, None
    auto_tag_transaction(db, txn)
    return txn


def add(db: Session, account_value: str, data: bytes, ticked: list) -> dict:
    """Reads the file again and adds the ticked rows that are still missing."""
    if not ticked:
        raise StatementError("Tick at least one entry to add")
    with _one_import_at_a_time:
        account = _account(db, account_value)
        rows, _ = read_statement(data)
        compare(db, account, rows)
        wanted = set(ticked)
        chosen = [r for r in rows if r.key in wanted]
        if not chosen:
            raise StatementError("This file has changed since you looked at it. Choose it again.")
        chosen = [r for r in chosen if r.status == NEW]
        if not chosen:
            return {"import_id": None, "added": 0, "needs_review": 0, "account": account.label, "finished": True}
        try:
            batch = StatementImport(data="{}")
            db.add(batch)
            db.flush()
            added = [_add_row(db, account, row, batch) for row in chosen]
            db.commit()
        except IntegrityError:  # the unique key of a row: another server process got there first
            db.rollback()
            raise StatementError("These entries were being added at the same time. Choose the file again.")
        # The entries are saved from here on, so nothing after this may say otherwise
        changed, finished = {"linked": [], "people": []}, True
        try:
            _settle_in(db, added, changed)
        except Exception as error:
            db.rollback()
            finished = False
            logger.error("Statement import %s: own transfers, shared accounts and names not finished: %s",
                         batch.id, type(error).__name__)
        batch.data = json.dumps(changed)
        db.commit()
        return {"import_id": batch.id, "added": len(added), "account": account.label, "finished": finished,
                "needs_review": sum(1 for t in added if t.needs_review)}


def _settle_in(db: Session, added: list, changed: dict) -> None:
    """Own transfers, shared accounts and names, as after an SMS. Notes in `changed` what else that touched."""
    amounts, mine = {t.amount_paise for t in added}, {t.id for t in added}
    others = defaultdict(list)
    for t in db.query(Transaction).filter(Transaction.status != "ignored"):
        if t.amount_paise in amounts and t.id not in mine:
            others[t.amount_paise].append(t)
    for txn in added:
        before = [(t, t.category, t.needs_review) for t in others[txn.amount_paise]]
        if before:
            link_self_transfers(db, txn)
        changed["linked"] += [[t.id, category, review, txn.id] for t, category, review in before
                              if (t.category, t.needs_review) != (category, review)]
    apply_pots(db)
    known = {i for i, in db.query(Person.id)}
    save_guesses(db, list({t.merchant_clean for t in added if t.merchant_clean}))
    changed["people"] += [i for i, in db.query(Person.id) if i not in known]


# ----- taking it back -----
# Who set the category, when it was not the user on this very entry
_NOT_BY_HAND = (None, "auto", "learned_cascade", "user_rule_cascade", POT_RULE, amount_rule.SOURCE)


def _changed_since(db: Session, txn: Transaction) -> Optional[str]:
    """What the user has done with this entry since it was imported, or None."""
    if txn.status == "ignored":
        return "you have since removed it yourself"
    if txn.is_split or txn.split_state in ("split", "just_me"):
        return "it has since been split"
    if db.query(BalanceEntry.id).filter(BalanceEntry.txn_id == txn.id).first():
        return "it has since been linked to a person"
    if db.query(PassItem.id).filter(PassItem.txn_id == txn.id).first() or \
            db.query(PassReturn.id).filter(PassReturn.txn_id == txn.id).first():
        return "it has since been marked as money that comes back"
    if db.query(RawMessage.id).filter(RawMessage.merged_into_txn_id == txn.id).first():
        return "a bank message has since reported it too"
    by_hand = txn.review_source not in _NOT_BY_HAND
    by_date = [t for t in txn.tags if t.auto_tag_active and t.start_date and t.end_date
               and t.start_date <= txn.transacted_at_utc + IST <= t.end_date]
    untagged = db.query(TagExclusion).filter(TagExclusion.transaction_id == txn.id).first()
    rule = amount_rule.find(db, txn)
    named = txn.own_name and txn.own_name != (rule.name if rule else None)
    if by_hand or txn.notes or named or len(by_date) != len(txn.tags) or untagged:
        return "it has since been edited"
    return None


def undo(db: Session, import_id: int) -> dict:
    """Removes what one import added. An entry the user has worked on since stays, and is named."""
    with _one_import_at_a_time:
        return _undo(db, import_id)


def _undo(db: Session, import_id: int) -> dict:
    batch = db.get(StatementImport, import_id)
    if not batch:
        raise StatementError("This import has already been undone")
    mine = db.query(Transaction).join(RawMessage, RawMessage.id == Transaction.raw_message_id).filter(
        RawMessage.app_package == STATEMENT_ROW, RawMessage.device_id == f"import-{batch.id}").all()
    reasons = {t.id: _changed_since(db, t) for t in mine}
    kept = [{"name": _entry_name(t), "date": (t.transacted_at_utc + IST).date().isoformat(),
             "amount_inr": t.amount_paise / 100.0, "reason": reasons[t.id]} for t in mine if reasons[t.id]]
    going = [t for t in mine if not reasons[t.id]]
    if kept and not going:
        raise StatementError("Nothing was removed. " + " ".join(
            f"{k['name']}: {k['reason']}." for k in kept[:3]))

    gone = {t.id for t in going}
    names = {t.merchant_clean for t in going}
    data = json.loads(batch.data)
    # Entries that were there before go back to how they were, in the opposite order
    for change in db.query(PotChange).filter(
            (PotChange.txn_id.in_(gone)) | (PotChange.pair_txn_id.in_(gone))):
        other = db.get(Transaction, change.txn_id)
        if other.id not in gone and other.review_source == POT_RULE:
            other.category, other.needs_review = change.prev_category, change.prev_needs_review
            other.review_source = change.prev_review_source
        db.delete(change)
    db.flush()
    for other_id, category, review, because_of in data.get("linked", []):
        other = db.get(Transaction, other_id)
        if because_of in gone and other and other.category == SELF_TRANSFER and other.review_source == "auto":
            other.category, other.needs_review = category, review
    for txn in going:
        db.delete(txn)
        db.delete(txn.raw_message)
    db.flush()
    still_named = {n for n, in db.query(Transaction.merchant_clean).filter(Transaction.merchant_clean.in_(names))}
    for person in db.query(Person).filter(Person.id.in_(data.get("people", []))):
        if person.guessed and not person.entries and not person.aliases and person.name not in still_named:
            db.delete(person)
    if not kept:
        db.delete(batch)
    db.commit()
    return {"removed": len(going), "kept": kept}
