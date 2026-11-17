"""
Petra Consulting AI: shared building blocks used by every agent and test.

  * Reading statements (CSV) with exact-cent math
  * Reading a client's chart of accounts and info
  * The audit log (add only, never edit)
  * Loading the private .env settings file
"""

import csv
import datetime as dt
import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
# Tests can point the agents at a throwaway copy of the clients folder.
CLIENTS = Path(os.environ["PETRA_CLIENTS_DIR"]) if os.environ.get("PETRA_CLIENTS_DIR") else PROJECT / "clients"

LOG_HEADER = ["timestamp", "agent", "run_id", "action", "details"]


class StopRun(Exception):
    """Raised when an agent must stop and flag a problem for a human."""


# ----------------------------------------------------------------- money

def to_cents(text):
    """Text like '-1234.50' to whole cents (-123450). Exact, no rounding errors."""
    raw = str(text).strip().replace(",", "").replace("$", "").replace(" ", "")
    if raw.startswith("(") and raw.endswith(")"):  # accountant style (1234.50) means negative
        raw = "-" + raw[1:-1]
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise StopRun(f"Could not read the amount '{text}' as money.")
    cents = value * 100
    if cents != cents.to_integral_value():
        raise StopRun(f"The amount '{text}' has more than 2 decimal places.")
    return int(cents)


def money(cents):
    """Whole cents to plain text like -1234.50."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def pretty(cents):
    """Whole cents to $1,234.50, or ($1,234.50) when negative."""
    s = f"${abs(cents) // 100:,}.{abs(cents) % 100:02d}"
    return f"({s})" if cents < 0 else s


def no_em_dashes(text):
    """Firm rule: never use em dashes. Replaces them in any text we write."""
    return str(text).replace("\u2014", ", ").replace("\u2013", "-")


# ----------------------------------------------------------------- vendors

PAYMENT_APP_WORDS = ("VENMO", "ZELLE", "PAYPAL", "CASH APP", "SQC*", "APPLE CASH")


def is_payment_app(description):
    return any(w in description.upper() for w in PAYMENT_APP_WORDS)


def clean_vendor(description):
    """
    Removes the random codes banks add so the same vendor is recognized every time.
    US FOODS CHEMPAY DES:6VZ41NAM  ->  US FOODS CHEMPAY
    GUSTO DES:NET 260815 ID:ABC    ->  GUSTO NET
    """
    text = description.upper()
    text = re.sub(r"\bID:\S+", " ", text)
    text = text.replace("DES:", " ")
    kept = []
    for token in text.split():
        if "*" in token and not token.startswith("*"):
            token = token.split("*")[0]  # US*KZMPJRHT -> US (the part after * is an order code)
        elif token.startswith("*") and re.search(r"\d", token[1:]):
            continue
        if re.search(r"\d", token) or token.startswith("#"):
            continue
        if not re.search(r"[A-Z]", token):
            continue
        kept.append(token)
    return " ".join(kept) or description.upper().strip()


# ----------------------------------------------------------------- clients

def client_folder(slug):
    """Find a client's folder. Only simple names are allowed, so no agent can wander outside clients/."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug or ""):
        raise StopRun(f"'{slug}' is not a valid client folder name. Use the folder name, like marias-tacos.")
    folder = CLIENTS / slug
    if not folder.is_dir():
        options = ", ".join(sorted(p.name for p in CLIENTS.iterdir() if p.is_dir() and not p.name.startswith("_")))
        raise StopRun(f"No client folder called '{slug}'. Clients: {options}")
    return folder


def load_client_info(folder):
    path = folder / "client-info.json"
    if not path.exists():
        raise StopRun("client-info.json is missing from the client folder.")
    return json.loads(path.read_text())


def load_chart(folder):
    path = folder / "chart-of-accounts.csv"
    if not path.exists():
        raise StopRun("chart-of-accounts.csv is missing from the client folder.")
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or "category" not in rows[0]:
        raise StopRun("chart-of-accounts.csv is empty or missing the 'category' column.")
    return {r["category"]: r for r in rows}


# ----------------------------------------------------------------- statements

def read_date(text, file_name="", row=""):
    """Accepts 2026-08-14, 08/14/2026, or 8/14/2026. Anything else stops the run."""
    text = text.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise StopRun(f"{file_name}: row {row} has a date I cannot read: '{text}'. Expected 2026-08-14 or 08/14/2026.")


def read_statement(path):
    """
    Reads one monthly statement. Returns:
      account ('checking' or 'card'), period ('2026-08'), start and end (cents),
      txns: list of {id, account, period, row, date, description, cents, balance}
    For the card, balances are the amount owed.
    """
    path = Path(path)
    m = re.fullmatch(r"(checking|credit-card)_(\d{4}-\d{2})\.csv", path.name)
    if not m:
        raise StopRun(f"Unexpected statement file name: {path.name}. Expected checking_YYYY-MM.csv or credit-card_YYYY-MM.csv.")
    account = "checking" if m.group(1) == "checking" else "card"
    period = m.group(2)

    with open(path, newline="") as f:
        lines = [line for line in f if line.strip() and not line.startswith("#")]
    rows = list(csv.reader(lines))
    if not rows or [c.strip().lower() for c in rows[0][:3]] != ["date", "description", "amount"]:
        raise StopRun(f"{path.name}: the header row should start with Date, Description, Amount.")
    body = rows[1:]
    if len(body) < 2 or body[0][1].strip().upper() != "BEGINNING BALANCE" or body[-1][1].strip().upper() != "ENDING BALANCE":
        raise StopRun(f"{path.name}: must start with a BEGINNING BALANCE row and end with an ENDING BALANCE row.")

    start = to_cents(body[0][3])
    end = to_cents(body[-1][3])
    txns = []
    for n, r in enumerate(body[1:-1], 1):
        if len(r) < 4:
            raise StopRun(f"{path.name}: row {n} is missing columns.")
        txns.append({
            "id": f"{account}-{period}-{n:03d}",
            "account": account,
            "period": period,
            "row": n,
            "date": read_date(r[0], path.name, n),
            "description": r[1].strip(),
            "cents": to_cents(r[2]),
            "balance": to_cents(r[3]),
        })
    return {"file": path.name, "account": account, "period": period, "start": start, "end": end, "txns": txns}


def read_all_statements(folder):
    bank = folder / "bank-files"
    files = sorted(list(bank.glob("checking_*.csv")) + list(bank.glob("credit-card_*.csv")))
    if not files:
        raise StopRun("No statement files found in bank-files/.")
    statements = [read_statement(p) for p in files]
    statements.sort(key=lambda s: (s["account"], s["period"]))
    return statements


def tie_out(statements):
    """
    Code-only tie-out. Returns a list of result rows. Each row has 'passed' True or False.
    Checking: start + activity = end. Card (amount owed): start - activity = end.
    """
    results = []
    for s in statements:
        owed = s["account"] == "card"
        activity = sum(t["cents"] for t in s["txns"])
        expected = s["start"] - activity if owed else s["start"] + activity
        running_ok, bad_row = True, None
        bal = s["start"]
        for t in s["txns"]:
            bal = bal - t["cents"] if owed else bal + t["cents"]
            if bal != t["balance"]:
                running_ok, bad_row = False, t["id"]
                break
        passed = expected == s["end"] and running_ok
        if expected != s["end"]:
            note = f"Off by {pretty(s['end'] - expected)}"
        elif not running_ok:
            note = f"Running balance does not match the math at {bad_row}"
        else:
            note = "Ties out to the cent"
        results.append({"check": f"{s['account']} {s['period']}", "start": s["start"], "activity": activity,
                        "expected_end": expected, "statement_end": s["end"],
                        "difference": s["end"] - expected, "passed": passed, "note": note})
    for acct in ("checking", "card"):
        seq = [s for s in statements if s["account"] == acct]
        for a, b in zip(seq, seq[1:]):
            passed = a["end"] == b["start"]
            results.append({"check": f"{acct} {a['period']} end = {b['period']} start", "start": b["start"],
                            "activity": 0, "expected_end": a["end"], "statement_end": b["start"],
                            "difference": b["start"] - a["end"], "passed": passed,
                            "note": "Matches" if passed else "Months do not connect"})
    return results


# ----------------------------------------------------------------- audit log

class AuditLog:
    """Adds timestamped lines to the client's logs/activity-log.csv. Never edits or deletes."""

    def __init__(self, folder, agent, run_id):
        self.path = folder / "logs" / "activity-log.csv"
        self.path.parent.mkdir(exist_ok=True)
        self.agent = agent
        self.run_id = run_id
        if not self.path.exists():
            with open(self.path, "w", newline="") as f:
                csv.writer(f).writerow(LOG_HEADER)

    def write(self, action, details=""):
        stamp = dt.datetime.now().isoformat(timespec="seconds")
        with open(self.path, "a", newline="") as f:
            csv.writer(f).writerow([stamp, self.agent, self.run_id, no_em_dashes(action), no_em_dashes(details)])


# ----------------------------------------------------------------- secrets

def load_env():
    """Reads PROJECT/.env (KEY=VALUE lines) into the environment. Never prints values."""
    path = PROJECT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
