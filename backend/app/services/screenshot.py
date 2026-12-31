"""
Reads the split out of the text a phone recognised on a screenshot of
Splitwise, a Google Pay split request, or a bill-splitting table.
The result is only a draft: the user confirms it before anything is saved.
"""
import re
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.models.transaction import Transaction
from app.parser.normalizer import _own_names
from app.services import people

# The rupee sign is often misread as another symbol or letter, so any one is let through
_AMOUNT = r"(?:Rs\.?|INR|[^\d\s\w.,:-]|[FRZT])?\s?(\d[\d,]*(?:\.\d{1,2})?)"
# A figure in which a zero may have been read as the letter O: "160.0O"
_FIGURE = re.compile(r"(?<![A-Za-z0-9])[FRZT]?\d[\dOo,]*(?:\.[\dOo]{1,2})?(?![A-Za-z0-9])")
_ONLY_AMOUNT = re.compile(rf"^\s*{_AMOUNT}\s*$")
# The space before the amount is sometimes lost along with the rupee sign
_OWES = re.compile(rf"^(.{{1,60}}?)\s+owes?\s*{_AMOUNT}\s*$", re.I)
_PAID = re.compile(rf"^(.{{1,60}}?)\s+paid\s*{_AMOUNT}\s*$", re.I)
_TOTAL = re.compile(rf"\btotal\b\s*:?\s*{_AMOUNT}", re.I)
_STATUS = re.compile(r"^(unpaid|paid|sent this request|request sent|declined)\b", re.I)


class Amount(float):
    """
    A figure as read. Text recognition often sees the rupee sign as a 7 (or 2), so
    `alts` keeps other possible readings until the sum shows which is right.
    """
    alts: tuple = ()


def _number(text: str) -> Amount:
    digits = text.replace(",", "")
    value = Amount(float(digits))
    if digits[0] in "27" and len(digits.split(".")[0]) > 1 and digits[1] != "0":
        value.alts = (float(digits[1:]),)
    return value


def _middle(line: dict) -> float:
    return (line["top"] + line["bottom"]) / 2


def _height(line: dict) -> float:
    return max(1, line["bottom"] - line["top"])


def _rows(lines: list) -> list:
    """Lines that sit at the same height, joined left to right."""
    rows = []
    for line in sorted(lines, key=_middle):
        if rows and abs(_middle(line) - _middle(rows[-1][0])) < 0.6 * min(_height(line), _height(rows[-1][0])):
            rows[-1].append(line)
        else:
            rows.append([line])
    return [" ".join(part["text"].strip() for part in sorted(row, key=lambda l: l["left"])) for row in rows]


def _splitwise(rows: list) -> Optional[dict]:
    shares = [(m.group(1).strip(), _number(m.group(2))) for m in map(_OWES.match, rows) if m]
    payer = next((m for m in map(_PAID.match, rows) if m), None)
    if not shares or not payer:
        return None
    total = _number(payer.group(2))
    title = None
    for index, row in enumerate(rows[1:], 1):
        only = _ONLY_AMOUNT.match(row)
        if only and {p for p, _ in _readings(_number(only.group(1)))} & {p for p, _ in _readings(total)}:
            title = rows[index - 1]
            break
    added = next((m for m in (re.search(r"\bon (\d{1,2} [A-Za-z]{3} \d{4})", r) for r in rows) if m), None)
    day = None
    if added:
        try:
            day = datetime.strptime(added.group(1), "%d %b %Y").date()
        except ValueError:
            pass
    return {"app": "Splitwise", "title": title, "total": total, "day": day,
            "payer": payer.group(1).strip(), "shares": [(n, a, None) for n, a in shares]}


def _gpay(lines: list, rows: list) -> Optional[dict]:
    total = next((m for m in map(_TOTAL.search, rows) if m), None)
    statuses = [l for l in lines if _STATUS.match(l["text"].strip())]
    if not total or not statuses:
        return None
    width = max(l["right"] for l in lines)
    amounts = [l for l in lines if l["left"] > width * 0.6 and _ONLY_AMOUNT.match(l["text"])]
    shares, payer = [], None
    for status in statuses:
        word = status["text"].strip().lower()
        # The name is the line just above the status, the amount sits beside the pair
        above = [l for l in lines if l is not status and l["left"] < width * 0.6
                 and 0 < _middle(status) - _middle(l) < 3 * _height(status)
                 and abs(l["left"] - status["left"]) < width * 0.08]
        if not above or not amounts:
            continue
        name = max(above, key=_middle)
        centre = (_middle(name) + _middle(status)) / 2
        amount = min(amounts, key=lambda l: abs(_middle(l) - centre))
        if abs(_middle(amount) - centre) > 2.5 * _height(status):
            continue
        sent = word.startswith(("sent", "request"))
        if sent:
            payer = name["text"].strip()
        shares.append((name["text"].strip(), _number(_ONLY_AMOUNT.match(amount["text"]).group(1)),
                       True if sent else word.startswith("paid")))
    if not shares:
        return None
    heading = next((r for r in rows if not re.match(r"^\W*\d{1,2}:\d{2}", r) and re.search(r"[A-Za-z]{2}", r)), None)
    heading = heading.strip(" :.|\u22ee") if heading else None
    return {"app": "Google Pay", "title": heading, "total": _number(total.group(1)), "day": None,
            "payer": payer, "shares": shares}


def _table(lines: list, rows: list) -> Optional[dict]:
    """A table of names with each one's share in the last column."""
    # A photo of a screen can lose the column heading, so the summary labels count too
    if not any(label in r.lower() for r in rows for label in ("split share", "final expense", "dish expense")):
        return None
    shares = []
    for row in rows:
        row = re.sub(r"(?<!\S)([27]) (?=\d{2,}\.\d)", r"\1", row)
        found = re.match(rf"^(?:\S{{1,2}}\s+)?\W*([A-Za-z][A-Za-z .'-]*?)\s+(?:{_AMOUNT}\s+)?{_AMOUNT}\s*$", row)
        if found and "split" not in found.group(1).lower():
            amount, digits = _number(found.group(3)), found.group(3).replace(",", "")
            # These shares carry paise, so a long figure with no point has probably lost it
            if "." not in digits and len(digits) >= 4:
                amount.alts += tuple(v / 100 for v in (float(amount), *amount.alts))
            shares.append((found.group(1).strip(), amount, None))
    total = None
    label = next((l for l in lines if "final expense" in l["text"].lower()), None)
    if label:
        below = [l for l in lines if _ONLY_AMOUNT.match(l["text"]) and _middle(l) > _middle(label)
                 and abs(l["left"] - label["left"]) < 3 * _height(label)]
        if below:
            total = _number(_ONLY_AMOUNT.match(min(below, key=_middle)["text"]).group(1))
    if not shares:
        return None
    return {"app": "Split table", "title": None, "total": total or round(sum(a for _, a, _ in shares), 2),
            "day": None, "payer": None, "shares": shares}


def _adds_up(total: float, amounts: list) -> bool:
    return abs(sum(amounts) - total) <= 0.05 * max(1, len(amounts))


def _readings(value: float) -> list:
    """[(figure in paise, 1 if a leading digit was dropped)]"""
    return [(round(value * 100), 0)] + [(round(alt * 100), 1) for alt in getattr(value, "alts", ())]


def _repair(found: dict) -> None:
    """Picks, figure by figure, the readings under which the shares add up to the total."""
    total, shares = found["total"], found["shares"]
    if not _adds_up(total, [a for _, a, _ in shares]):
        # sum of shares so far -> (digits dropped, figures)
        sums = {0: (0, [])}
        for _, amount, _ in shares:
            step = {}
            for so_far, (dropped, figures) in sums.items():
                for paise, cut in _readings(amount):
                    best = step.get(so_far + paise)
                    if not best or dropped + cut > best[0]:
                        step[so_far + paise] = (dropped + cut, figures + [paise])
            sums = step if len(step) <= 20000 else dict(list(step.items())[:20000])
        fits = [(abs(s - paise), -(dropped + cut), paise, figures)
                for paise, cut in _readings(total)
                for s, (dropped, figures) in sums.items() if abs(s - paise) <= 5 * len(shares)]
        if fits:
            _, _, paise, figures = min(fits)
            total = paise / 100
            shares = [(n, f / 100, p) for (n, _, p), f in zip(shares, figures)]
    found["total"] = float(total)
    found["shares"] = [(n, float(a), p) for n, a, p in shares]


def payment_out(txn: Transaction) -> dict:
    return {
        "txn_id": txn.id, "merchant": txn.merchant_clean or "Payment", "amount_inr": txn.amount_paise / 100.0,
        "date": (txn.transacted_at_utc + timedelta(hours=5, minutes=30)).date().isoformat(),
        "account": txn.issuer, "category": txn.category,
        "already_split": bool(txn.is_split),
    }


ROUNDED_PAISE = 100  # how far a typed-in total may be from the payment


def _matching_payments(db: Session, total: float, day: Optional[date], title: Optional[str]) -> tuple:
    """
    (the one to fill in, every payment of that amount). Nothing is filled in when
    there is doubt: several payments and no single one whose name agrees.
    A dated screenshot is matched 4 days either side, an undated one 60 days back.
    """
    paise = int(round(total * 100))
    around = datetime.combine(day, datetime.min.time()) if day else datetime.utcnow()

    def within(slack: int) -> list:
        query = db.query(Transaction).filter(
            Transaction.transaction_type == "debit", Transaction.status != "ignored",
            Transaction.card_type != "friend", Transaction.amount_paise.between(paise - slack, paise + slack))
        return [t for t in query.all()
                if abs(t.transacted_at_utc - around) <= timedelta(days=4 if day else 60)]

    # People often type a bill in without its paise. Only a date makes a near amount safe to offer
    found = within(0) or (within(ROUNDED_PAISE) if day else [])
    found.sort(key=lambda t: (bool(t.is_split), abs(t.transacted_at_utc - around)))
    words = set(people.norm(title or "").split())
    named = [t for t in found if words & set(people.norm(t.merchant_clean or "").split())]
    chosen = named[0] if len(named) == 1 else found[0] if len(found) == 1 else None
    return chosen, found


def read(db: Session, lines: list, opened: Optional[Transaction] = None) -> Optional[dict]:
    """opened: the payment the user started from, so no other one is looked for."""
    lines = [{**line, "text": _FIGURE.sub(lambda m: re.sub("[Oo]", "0", m[0]), line["text"])} for line in lines]
    rows = _rows(lines)
    found = _splitwise(rows) or _gpay(lines, rows) or _table(lines, rows)
    if not found:
        return None
    _repair(found)

    has_you = any(people.norm(n) == "you" for n in [found["payer"] or "", *(n for n, _, _ in found["shares"])])
    firsts = {people.norm(n).split()[0] for n in _own_names() if people.norm(n)}

    def is_me(name: str) -> bool:
        # Where the app says "You", only that is the user: a friend may be spelt almost the same
        wanted = people.norm(name)
        return wanted == "you" or (not has_you and wanted in firsts)

    shares = []
    for name, amount, paid in found["shares"]:
        person, confirmed = (None, False) if is_me(name) else people.match_person(db, name)
        shares.append({"name": name, "amount_inr": amount, "is_me": is_me(name), "paid": paid,
                       "person_id": person.id if person else None,
                       "match_name": person.name if person else None, "confirmed": confirmed})

    warnings = []
    if not _adds_up(found["total"], [s["amount_inr"] for s in shares]):
        warnings.append("The shares don't add up to the total. Check the amounts.")
    mine = next((s["amount_inr"] for s in shares if s["is_me"]), None)
    if mine is None:
        warnings.append("I couldn't tell which share is yours.")

    payer = found["payer"]
    payer_is_me = None if payer is None else is_me(payer)
    payer_out = None
    if payer and not payer_is_me:
        person, confirmed = people.match_person(db, payer)
        payer_out = {"name": payer, "person_id": person.id if person else None,
                     "match_name": person.name if person else None, "confirmed": confirmed}

    match, matches = None, []
    if opened:
        if abs(opened.amount_paise - round(found["total"] * 100)) <= ROUNDED_PAISE:
            match, matches = opened, [opened]
    elif payer_is_me is not False:
        match, matches = _matching_payments(db, found["total"], found["day"], found["title"])
    extra = round(match.amount_paise / 100 - found["total"], 2) if match else 0
    if extra and mine is not None and mine + extra >= 0:
        mine = round(mine + extra, 2)
        warnings.append(f"You paid \u20b9{match.amount_paise / 100:.2f}. The \u20b9{abs(extra):.2f} "
                        f"{'more' if extra > 0 else 'less'} than the screenshot is in your share.")
    return {
        "app": found["app"], "title": found["title"], "total_inr": found["total"],
        "day": found["day"].isoformat() if found["day"] else None,
        "payer_is_me": payer_is_me, "payer": payer_out, "my_share_inr": mine, "people": shares,
        "match": payment_out(match) if match else None,
        "matches": [payment_out(t) for t in matches],
        "warnings": warnings,
    }
