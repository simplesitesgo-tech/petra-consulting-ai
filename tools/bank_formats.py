"""
Petra Consulting AI: bank download formats

Reads (and, for fake test data, writes) the CSV files that banks let you
download. Each bank lays its file out differently:

  Chase checking         Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #   (newest first)
  Chase credit card      Transaction Date,Post Date,Description,Category,Type,Amount,Memo       (newest first)
  Bank of America chk    a summary block (beginning / ending balance), then
                         Date,Description,Amount,Running Bal.                                   (oldest first)
  Bank of America card   Posted Date,Reference Number,Payee,Address,Amount                      (newest first)
  Wells Fargo (both)     no heading row: "date","amount","*","","description"                   (newest first)

IMPORTANT: these layouts come from general knowledge of each bank's export.
Banks change them sometimes. Before using real files, confirm the heading row
against one real download from each bank (the heading row has no client data).

Sign convention everywhere in Petra: negative = money out (or a card charge),
positive = money in (or a card payment or refund).
"""

import csv
import datetime as dt
import io
import random

from petra_common import StopRun, read_date, to_cents

BANK_NAMES = {
    "chase_checking": "Chase checking",
    "chase_card": "Chase credit card",
    "bofa_checking": "Bank of America checking",
    "bofa_card": "Bank of America credit card",
    "wellsfargo": "Wells Fargo",
}
# Which folder each format belongs in ("either" = the file itself does not say)
FORMAT_ACCOUNT = {
    "chase_checking": "checking", "chase_card": "card",
    "bofa_checking": "checking", "bofa_card": "card",
    "wellsfargo": "either",
}


def _rows(text):
    return [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]


def _norm(row):
    return [c.strip().lower() for c in row]


def detect(text):
    """Returns the format name, or raises StopRun if the bank cannot be recognized."""
    rows = _rows(text)
    if not rows:
        raise StopRun("The file is empty.")
    first = _norm(rows[0])
    if first[:4] == ["details", "posting date", "description", "amount"]:
        return "chase_checking"
    if first[:3] == ["transaction date", "post date", "description"] and "amount" in first:
        return "chase_card"
    if first[:1] == ["description"] and len(first) >= 3 and first[2].startswith("summary amt"):
        return "bofa_checking"
    if first[:3] == ["posted date", "reference number", "payee"]:
        return "bofa_card"
    if len(rows[0]) == 5 and rows[0][2].strip() == "*":
        try:
            read_date(rows[0][0])
            to_cents(rows[0][1])
            return "wellsfargo"
        except StopRun:
            pass
    raise StopRun("Could not recognize which bank this file came from. Its first line is: "
                  + ",".join(rows[0])[:120])


def _txn(date, description, amount, balance=None, row=0):
    return {"date": read_date(date, "download", row), "description": " ".join(description.split()),
            "cents": to_cents(amount), "bank_balance": to_cents(balance) if balance not in (None, "") else None,
            "row": row}


def parse(text):
    """
    Returns {"format", "txns" (oldest first), "summary"} where summary may hold the
    beginning/ending balances a Bank of America checking file includes.
    """
    fmt = detect(text)
    rows = _rows(text)
    txns, summary = [], {}
    if fmt == "chase_checking":
        for n, r in enumerate(rows[1:], 2):
            txns.append(_txn(r[1], r[2], r[3], r[5] if len(r) > 5 else None, n))
    elif fmt == "chase_card":
        head = _norm(rows[0])
        i_date, i_desc, i_amt = head.index("transaction date"), head.index("description"), head.index("amount")
        for n, r in enumerate(rows[1:], 2):
            txns.append(_txn(r[i_date], r[i_desc], r[i_amt], None, n))
    elif fmt == "bofa_checking":
        start_at = None
        for n, r in enumerate(rows):
            label = r[0].strip().lower()
            if label.startswith("beginning balance as of"):
                summary["beginning"] = (read_date(label.split("as of")[1]), to_cents(r[2]))
            elif label.startswith("ending balance as of"):
                summary["ending"] = (read_date(label.split("as of")[1]), to_cents(r[2]))
            elif _norm(r)[:3] == ["date", "description", "amount"]:
                start_at = n + 1
                break
        if start_at is None:
            raise StopRun("Bank of America file: could not find the Date,Description,Amount heading row.")
        for n, r in enumerate(rows[start_at:], start_at + 1):
            if r[1].strip().lower().startswith("beginning balance as of") and not r[2].strip():
                continue
            txns.append(_txn(r[0], r[1], r[2], r[3] if len(r) > 3 else None, n))
    elif fmt == "bofa_card":
        for n, r in enumerate(rows[1:], 2):
            txns.append(_txn(r[0], r[2], r[4], None, n))
    elif fmt == "wellsfargo":
        for n, r in enumerate(rows, 1):
            txns.append(_txn(r[0], r[4], r[1], None, n))
    if len(txns) > 1 and txns[0]["date"] > txns[-1]["date"]:
        txns.reverse()  # file was newest first; make it oldest first, keeping same-day order exact
    return {"format": fmt, "txns": txns, "summary": summary}


# ----------------------------------------------------------------- writers (FAKE test data only)

def _us(d):
    return d.strftime("%m/%d/%Y")


def _amt(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def _amt_commas(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def write_download(bank, account, txns, start_balance, end_balance, first_day, last_day, seed=0):
    """
    Builds the text of a FAKE bank download in the bank's real layout.
    txns: oldest first, each {date, description, cents, balance(optional)}.
    """
    rng = random.Random(seed)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    newest_first = list(reversed(txns))
    if bank == "chase" and account == "checking":
        w.writerow(["Details", "Posting Date", "Description", "Amount", "Type", "Balance", "Check or Slip #", ""])
        for t in newest_first:
            credit = t["cents"] > 0
            w.writerow(["CREDIT" if credit else "DEBIT", _us(t["date"]), t["description"], _amt(t["cents"]),
                        "ACH_CREDIT" if credit else "ACH_DEBIT", _amt(t["balance"]), "", ""])
    elif bank == "chase" and account == "card":
        w.writerow(["Transaction Date", "Post Date", "Description", "Category", "Type", "Amount", "Memo"])
        for t in newest_first:
            post = t["date"] + dt.timedelta(days=rng.choice([0, 1, 1, 2]))
            kind = "Payment" if "PAYMENT" in t["description"] else ("Return" if t["cents"] > 0 else "Sale")
            w.writerow([_us(t["date"]), _us(post), t["description"], "" if kind == "Payment" else "Shopping",
                        kind, _amt(t["cents"]), ""])
    elif bank == "bofa" and account == "checking":
        credits = sum(t["cents"] for t in txns if t["cents"] > 0)
        debits = sum(t["cents"] for t in txns if t["cents"] < 0)
        w.writerow(["Description", "", "Summary Amt."])
        w.writerow([f"Beginning balance as of {_us(first_day)}", "", _amt_commas(start_balance)])
        w.writerow(["Total credits", "", _amt_commas(credits)])
        w.writerow(["Total debits", "", _amt_commas(debits)])
        w.writerow([f"Ending balance as of {_us(last_day)}", "", _amt_commas(end_balance)])
        out.write("\n")
        w.writerow(["Date", "Description", "Amount", "Running Bal."])
        w.writerow([_us(first_day), f"Beginning balance as of {_us(first_day)}", "", _amt_commas(start_balance)])
        for t in txns:
            w.writerow([_us(t["date"]), t["description"], _amt_commas(t["cents"]), _amt_commas(t["balance"])])
    elif bank == "bofa" and account == "card":
        w.writerow(["Posted Date", "Reference Number", "Payee", "Address", "Amount"])
        for t in newest_first:
            w.writerow([_us(t["date"]), str(rng.randint(10 ** 22, 10 ** 23 - 1)), t["description"], "", _amt(t["cents"])])
    elif bank == "wellsfargo":
        w = csv.writer(out, lineterminator="\n", quoting=csv.QUOTE_ALL)
        for t in newest_first:
            w.writerow([_us(t["date"]), _amt(t["cents"]), "*", "", t["description"]])
    else:
        raise ValueError(f"Unknown bank/account: {bank} {account}")
    return out.getvalue()
