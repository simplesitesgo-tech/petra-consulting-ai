"""
Petra Consulting AI: Fake Client Generator

Creates a complete FAKE test client: monthly checking and credit card
statements (CSV) plus an answer key with the correct category for every
transaction and every planted problem marked.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):

  Ask me questions one at a time:
    python3 tools/make_fake_client.py

  Or give everything at once:
    python3 tools/make_fake_client.py --name "Maria's Tacos" --type restaurant \
        --location "San Luis Obispo, CA" --employees 8 --months 3 \
        --transactions 240 --start 2026-08

SAFETY:
  * Everything this creates is fake and labeled FAKE.
  * It will never overwrite a client marked as a real client.
  * It will not overwrite existing statements unless you add --force.
  * Code checks that every balance ties out to the cent before saving anything.
"""

import argparse
import calendar
import csv
import datetime as dt
import importlib
import json
import os
import random
import re
import shutil
import string
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
CLIENTS = Path(os.environ["PETRA_CLIENTS_DIR"]) if os.environ.get("PETRA_CLIENTS_DIR") else PROJECT / "clients"  # tests use a temp copy
TEMPLATE = CLIENTS / "_template"
PROFILES = Path(__file__).resolve().parent / "profiles"
CHARTS = Path(__file__).resolve().parent / "charts-of-accounts"

FAKE_BANNER = "# FAKE TEST DATA. NOT A REAL CLIENT. Created by Petra Consulting AI fake client generator."
SIGN_NOTE = "# Amount: negative = money out (or a card charge), positive = money in (or a card payment or refund)."


# ----------------------------------------------------------------- helpers

def to_cents(dollars):
    """Dollars (number or text) to whole cents, exact."""
    return int(round(float(dollars) * 100))


def money(cents):
    """Whole cents to text like -1234.50."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def pretty(cents):
    """Whole cents to text like $1,234.50 or ($1,234.50)."""
    s = f"${abs(cents) // 100:,}.{abs(cents) % 100:02d}"
    return f"({s})" if cents < 0 else s


def slugify(name):
    s = name.lower().replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def city_short(location):
    city = location.split(",")[0].strip()
    words = city.split()
    if len(words) >= 3:
        return "".join(w[0] for w in words).upper()
    return " ".join(words).upper()[:12]


def last_day(year, month):
    return calendar.monthrange(year, month)[1]


def month_list(start, count):
    year, month = (int(x) for x in start.split("-"))
    out = []
    for _ in range(count):
        out.append((year, month))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


class Filler:
    """Fills in the {codes} in vendor descriptions with random messy text."""

    def __init__(self, rng, city):
        self.rng = rng
        self.city = city

    def __call__(self, template, date):
        r = self.rng
        out = template.replace("{CITY}", self.city)
        out = out.replace("{date6}", date.strftime("%y%m%d"))
        while "{id}" in out:
            out = out.replace("{id}", "".join(r.choices(string.ascii_uppercase + string.digits, k=8)), 1)
        while "{ref3}" in out:
            out = out.replace("{ref3}", str(r.randint(100, 999)), 1)
        while "{ref4}" in out:
            out = out.replace("{ref4}", str(r.randint(1000, 9999)), 1)
        return out


# ----------------------------------------------------------------- generator

def build_month(profile, rng, fill, year, month, month_number, target_count, card_owed_start):
    """Build all transactions for one month. Returns (checking list, card list)."""
    txns = []
    days = last_day(year, month)

    def add(day, account, description, cents, category, problem="", review="no", note="", key="", group=""):
        date = dt.date(year, month, day)
        txns.append({
            "date": date, "account": account, "description": fill(description, date),
            "cents": cents, "category": category, "problem": problem,
            "review": review, "note": note, "key": key, "group": group, "order": rng.random(),
        })
        return txns[-1]

    def pick(rng_range):
        lo, hi = to_cents(rng_range[0]), to_cents(rng_range[1])
        return rng.randint(lo, hi)

    # Scheduled items
    for item in profile["scheduled"]:
        sign = 1 if item["direction"] == "in" else -1
        sched = item["schedule"]
        if sched == "daily_open":
            closed = set(profile["closed_weekdays"])
            deposit_days = [d for d in range(1, days + 1)
                            if (dt.date(year, month, d) - dt.timedelta(days=1)).weekday() not in closed]
            total = pick(profile["monthly_card_sales"])
            each = total // len(deposit_days)
            for d in deposit_days:
                cents = int(each * rng.uniform(0.75, 1.25))
                add(d, item["account"], item["description"], sign * cents, item["category"], key=item["key"])
            continue
        if sched == "weekly":
            day_list = [d for d in range(1, days + 1) if dt.date(year, month, d).weekday() == item["weekday"]]
        elif sched == "semimonthly":
            day_list = [15, days]
        elif sched == "monthly":
            day_list = [days if item["day"] == "last" else item["day"]]
        else:
            raise ValueError(f"Unknown schedule: {sched}")
        for d in day_list:
            add(d, item["account"], item["description"], sign * pick(item["amount"]), item["category"], key=item["key"])

    # Credit card payment from checking (pays last month's ending balance owed)
    cp = profile["card_payment"]
    if card_owed_start > 0:
        add(cp["day"], "checking", cp["checking_description"], -card_owed_start, cp["category"], key="card_payment")
        add(cp["day"], "card", cp["card_description"], card_owed_start, cp["category"], key="card_payment")

    # One-time purchases
    for item in profile.get("one_time", []):
        if item["month"] == month_number:
            add(item["day"], item["account"], item["description"], -to_cents(item["amount"]),
                item["category"], note=item.get("note", ""), key="one_time")

    # Planted problems
    for item in profile["personal"]:
        if item["month"] == month_number:
            add(item["day"], item.get("account", "card"), item["description"], -to_cents(item["amount"]),
                "Owner Personal (Not Business)", problem="personal purchase", review="yes", note=item["note"])
    uv = profile["unclear_vendor"]
    if uv["month"] == month_number:
        add(uv["day"], uv["account"], uv["description"], -to_cents(uv["amount"]), uv["category"],
            problem="hard to identify vendor", review="yes", note=uv["note"])
    rf = profile["refund"]
    if rf["month"] == month_number:
        add(rf["day"], rf["account"], rf["description"], to_cents(rf["amount"]), rf["category"],
            problem="refund", review="yes", note=rf["note"])
    for item in profile.get("planted", []):
        if item["month"] == month_number:
            add(item["day"], item["account"], item["description"], to_cents(item["amount"]), item["category"],
                problem=item["problem"], review=item["review"], note=item["note"])
    for item in profile.get("legit_pairs", []):
        if item["month"] == month_number:
            first = add(item["day"], item["account"], item["description"], -to_cents(item["amount"]),
                        item["category"], problem="legit same-day pair", review="either", note=item["note"])
            second = dict(first)
            second["order"] = first["order"] + 1e-9
            txns.append(second)

    # Everyday purchases to reach the requested number of transactions
    dup_rules = [d for d in profile["duplicates"] if d["month"] == month_number]
    room = target_count - len(txns) - len(dup_rules)
    everyday = profile["everyday"]
    weights = [v["weight"] for v in everyday]
    for _ in range(max(0, room)):
        v = rng.choices(everyday, weights=weights, k=1)[0]
        add(rng.randint(1, days), v["account"], v["description"], -pick(v["amount"]), v["category"],
            key=v["key"], group=v.get("group", ""))

    # Make sure every duplicate rule has a charge to copy, then copy it
    for rule in dup_rules:
        candidates = [t for t in txns if t["key"] == rule["vendor_key"] and t["account"] == rule["account"]]
        if not candidates:
            v = next(x for x in everyday if x["key"] == rule["vendor_key"])
            candidates = [add(rng.randint(1, days - 1), v["account"], v["description"], -pick(v["amount"]),
                              v["category"], key=v["key"])]
        original = rng.choice(candidates)
        dup = dict(original)
        dup.update(problem="duplicate charge", review="yes", order=original["order"] + 1e-9,
                   note=f"Same vendor, same amount, same day as the charge just above it. One should be disputed or refunded.")
        txns.append(dup)

    checking = sorted([t for t in txns if t["account"] == "checking"], key=lambda t: (t["date"], t["order"]))
    card = sorted([t for t in txns if t["account"] == "card"], key=lambda t: (t["date"], t["order"]))
    return checking, card


def apply_balances(txns, start, owed=False):
    """Adds a running balance to each transaction. For the card, balance = amount owed."""
    bal = start
    for t in txns:
        bal = bal - t["cents"] if owed else bal + t["cents"]
        t["balance"] = bal
    return bal


def tie_out_check(statements, profile):
    """Code check: every statement must tie out exactly. Raises an error if not."""
    problems = []
    for s in statements:
        owed = s["account"] == "card"
        activity = sum(t["cents"] for t in s["txns"])
        expected_end = s["start"] - activity if owed else s["start"] + activity
        if expected_end != s["end"]:
            problems.append(f"{s['account']} {s['period']}: start + activity = {money(expected_end)}, but ending = {money(s['end'])}")
        bal = s["start"]
        for t in s["txns"]:
            bal = bal - t["cents"] if owed else bal + t["cents"]
            if bal != t["balance"]:
                problems.append(f"{s['account']} {s['period']}: running balance wrong at {t['id']}")
                break
            if not owed and bal < 0:
                problems.append(f"checking {s['period']}: balance went below zero at {t['id']}")
                break
    # Previous ending must equal next starting
    for acct in ("checking", "card"):
        seq = [s for s in statements if s["account"] == acct]
        for a, b in zip(seq, seq[1:]):
            if a["end"] != b["start"]:
                problems.append(f"{acct}: {a['period']} ending does not equal {b['period']} starting")
    if problems:
        raise RuntimeError("TIE-OUT FAILED. Nothing was saved.\n  " + "\n  ".join(problems))


def messy_money(cents):
    """Like some real bank exports: $1,234.50 and -$1,234.50."""
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def write_statement(path, client_name, account_label, mask, period_start, period_end, s, balance_header, messy=False, rng=None):
    fmt_money = messy_money if messy else money
    fmt_date = (lambda d: d.strftime("%m/%d/%Y")) if messy else (lambda d: d.isoformat())
    with open(path, "w", newline="") as f:
        f.write(FAKE_BANNER + "\n")
        f.write(f"# {client_name} | {account_label} {mask} | Statement period {period_start} to {period_end}\n")
        f.write(SIGN_NOTE + "\n")
        if messy:
            f.write("\n")
        w = csv.writer(f)
        w.writerow(["Date", "Description", "Amount", balance_header])
        w.writerow([fmt_date(dt.date.fromisoformat(period_start)), "BEGINNING BALANCE", "", fmt_money(s["start"])])
        for t in s["txns"]:
            w.writerow([fmt_date(t["date"]), t["description"], fmt_money(t["cents"]), fmt_money(t["balance"])])
            if messy and rng.random() < 0.05:
                f.write("\n")  # stray blank lines
        w.writerow([fmt_date(dt.date.fromisoformat(period_end)), "ENDING BALANCE", "", fmt_money(s["end"])])
        if messy:
            f.write("\n\n")


def write_bank_downloads(folder, bank, statements, seed):
    """FAKE bank downloads (one file per account, all months) plus statement-balances.csv."""
    from bank_formats import write_download
    names = {"chase": "Chase", "bofa": "BankOfAmerica", "wellsfargo": "WellsFargo"}
    rows = []
    for acct, sub in (("checking", "checking"), ("card", "credit-card")):
        stmts = [s for s in statements if s["account"] == acct]
        txns = [t for s in stmts for t in s["txns"]]
        first = dt.date.fromisoformat(stmts[0]["period"] + "-01")
        y, m = (int(x) for x in stmts[-1]["period"].split("-"))
        last = dt.date(y, m, last_day(y, m))
        text = write_download(bank, acct, txns, stmts[0]["start"], stmts[-1]["end"], first, last, seed)
        d = folder / "bank-files" / "downloads" / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{names[bank]}_{sub}_FAKE_{first:%Y%m%d}_{last:%Y%m%d}.csv").write_text(text)
        for s in stmts:
            y, m = (int(x) for x in s["period"].split("-"))
            rows.append([sub, f"{s['period']}-01", f"{s['period']}-{last_day(y, m):02d}", money(s["start"]), money(s["end"])])
    with open(folder / "bank-files" / "statement-balances.csv", "w", newline="") as f:
        f.write("# FAKE TEST DATA. In real use, copy these from each monthly PDF statement. Card balance = amount owed.\n")
        w = csv.writer(f)
        w.writerow(["account", "statement_start", "statement_end", "beginning_balance", "ending_balance"])
        w.writerows(rows)


# ----------------------------------------------------------------- main

def ask(prompt, default):
    answer = input(f"{prompt} [{default}]: ").strip()
    return answer or str(default)


def main():
    p = argparse.ArgumentParser(description="Create a FAKE test client for Petra Consulting AI.")
    p.add_argument("--name", help="Client name, like \"Maria's Tacos\"")
    p.add_argument("--type", default="restaurant", help="Business type (a file in tools/profiles)")
    p.add_argument("--location", default="San Luis Obispo, CA")
    p.add_argument("--employees", type=int, default=8)
    p.add_argument("--months", type=int, default=3)
    p.add_argument("--transactions", type=int, default=240, help="About how many transactions in total")
    p.add_argument("--start", default="2026-08", help="First month, as YYYY-MM")
    p.add_argument("--seed", type=int, default=42, help="Same seed = same fake data every time")
    p.add_argument("--force", action="store_true", help="Replace this fake client's existing statements")
    p.add_argument("--bank", choices=["chase", "bofa", "wellsfargo"],
                   help="Instead of Petra's standard files, write FAKE bank downloads in this bank's real layout, "
                        "plus statement-balances.csv, ready for ./petra import")
    p.add_argument("--messy", action="store_true", help="Write statements the messy way some banks do ($, commas, MM/DD/YYYY, blank lines)")
    args = p.parse_args()

    if not args.name:
        print("Create a FAKE test client. Press Enter to accept the value in [brackets].\n")
        args.name = ask("Client name", "Test Client")
        args.type = ask("Business type", args.type)
        args.location = ask("Location (City, ST)", args.location)
        args.employees = int(ask("Number of employees", args.employees))
        args.months = int(ask("Number of months", args.months))
        args.transactions = int(ask("About how many transactions in total", args.transactions))
        args.start = ask("First month (YYYY-MM)", args.start)

    if not (1 <= args.months <= 24):
        sys.exit("Months must be between 1 and 24.")
    if not re.fullmatch(r"\d{4}-\d{2}", args.start):
        sys.exit("First month must look like 2026-08.")

    try:
        profile = importlib.import_module(f"profiles.{args.type}").PROFILE
    except ModuleNotFoundError:
        options = ", ".join(sorted(x.stem for x in PROFILES.glob("*.py") if not x.stem.startswith("_")))
        sys.exit(f"No business type called '{args.type}'. Available: {options}")

    slug = slugify(args.name)
    folder = CLIENTS / slug
    info_path = folder / "client-info.json"

    # Safety checks before touching anything
    if folder.exists() and info_path.exists():
        info = json.loads(info_path.read_text())
        if info.get("is_fake_test_client") is not True:
            sys.exit(f"STOP: '{slug}' is not marked as a fake test client. This tool never touches real clients.")
    existing = list((folder / "bank-files").glob("*.csv")) if folder.exists() else []
    if existing and not args.force:
        sys.exit(f"'{slug}' already has {len(existing)} statement files. Add --force to replace them.")

    rng = random.Random(args.seed)
    fill = Filler(rng, city_short(args.location))
    months = month_list(args.start, args.months)
    per_month = [args.transactions // args.months + (1 if i < args.transactions % args.months else 0)
                 for i in range(args.months)]

    # Planted problems are tied to months 1 to 3. With fewer months, move them into the last month.
    profile = json.loads(json.dumps(profile))
    for group in ("personal", "duplicates"):
        for item in profile[group]:
            item["month"] = min(item["month"], args.months)
    for key in ("unclear_vendor", "refund"):
        profile[key]["month"] = min(profile[key]["month"], args.months)
    for group in ("one_time", "planted", "legit_pairs"):
        for item in profile.get(group, []):
            item["month"] = min(item["month"], args.months)

    statements = []
    checking_bal = to_cents(profile["checking_opening_balance"])
    card_owed = to_cents(profile["card_opening_balance_owed"])
    short_count = False
    for i, (y, m) in enumerate(months):
        checking, card = build_month(profile, rng, fill, y, m, i + 1, per_month[i], card_owed)
        if len(checking) + len(card) > per_month[i]:
            short_count = True
        period = f"{y}-{m:02d}"
        for acct, txns in (("checking", checking), ("card", card)):
            for n, t in enumerate(txns, 1):
                t["id"] = f"{acct}-{period}-{n:03d}"
        c_start, k_start = checking_bal, card_owed
        checking_bal = apply_balances(checking, checking_bal)
        card_owed = apply_balances(card, card_owed, owed=True)
        statements.append({"account": "checking", "period": period, "start": c_start, "end": checking_bal, "txns": checking})
        statements.append({"account": "card", "period": period, "start": k_start, "end": card_owed, "txns": card})

    tie_out_check(statements, profile)

    # Count planted problems and make sure all were created
    all_txns = [t for s in statements for t in s["txns"]]
    counts = {}
    for t in all_txns:
        if t["problem"]:
            counts[t["problem"]] = counts.get(t["problem"], 0) + 1
    wanted = {"duplicate charge": len(profile["duplicates"]), "personal purchase": len(profile["personal"]),
              "hard to identify vendor": 1, "refund": 1}
    for item in profile.get("planted", []):
        wanted[item["problem"]] = wanted.get(item["problem"], 0) + 1
    if profile.get("legit_pairs"):
        wanted["legit same-day pair"] = 2 * len(profile["legit_pairs"])
    if counts != wanted:
        sys.exit(f"STOP: planted problems do not match. Wanted {wanted}, got {counts}. Nothing was saved.")

    # Every category in the answer key must exist in this business type's chart of accounts
    chart_source = CHARTS / f"{args.type}.csv"
    if not chart_source.exists():
        sys.exit(f"STOP: no chart of accounts for '{args.type}'. Add tools/charts-of-accounts/{args.type}.csv first.")
    with open(chart_source, newline="") as f:
        chart_categories = {row["category"] for row in csv.DictReader(f)}
    missing = sorted({t["category"] for t in all_txns} - chart_categories)
    if missing:
        sys.exit(f"STOP: these categories are not in the chart of accounts: {missing}. Nothing was saved.")

    # ------------------------------------------------ save files
    if not folder.exists():
        shutil.copytree(TEMPLATE, folder)
        (folder / "README.md").unlink(missing_ok=True)
    for sub in ("bank-files", "answer-key", "results", "review", "logs"):
        (folder / sub).mkdir(exist_ok=True)
    chart_dest = folder / "chart-of-accounts.csv"
    if not chart_dest.exists():  # never overwrite a chart that may have been customized
        shutil.copyfile(chart_source, chart_dest)
    if args.force:
        for old in list((folder / "bank-files").glob("*.csv")) + list((folder / "answer-key").glob("*.csv")):
            old.unlink()

    if args.bank:
        write_bank_downloads(folder, args.bank, statements, args.seed)
    for s in ([] if args.bank else statements):
        y, m = (int(x) for x in s["period"].split("-"))
        start, end = f"{s['period']}-01", f"{s['period']}-{last_day(y, m):02d}"
        if s["account"] == "checking":
            write_statement(folder / "bank-files" / f"checking_{s['period']}.csv", args.name,
                            "Business Checking", profile["checking_mask"], start, end, s, "Balance", args.messy, rng)
        else:
            write_statement(folder / "bank-files" / f"credit-card_{s['period']}.csv", args.name,
                            "Business Credit Card", profile["card_mask"], start, end, s, "Balance Owed", args.messy, rng)

    with open(folder / "answer-key" / "answer-key.csv", "w", newline="") as f:
        f.write(FAKE_BANNER + "\n")
        f.write("# ANSWER KEY. Only tests may read this file. Agents must never read it during a normal run.\n")
        w = csv.writer(f)
        w.writerow(["transaction_id", "account", "date", "description", "amount",
                    "correct_category", "planted_problem", "should_go_to_review", "note", "vendor_group"])
        for t in all_txns:
            w.writerow([t["id"], t["account"], t["date"].isoformat(), t["description"], money(t["cents"]),
                        t["category"], t["problem"], t["review"], t["note"], t.get("group", "")])

    info = {
        "client_name": args.name,
        "business_type": profile["label"],
        "location": args.location,
        "employees": args.employees,
        "is_fake_test_client": True,
        "notes": "Fake test client. All data is made up for testing.",
        "fake_data": {
            "created_by": "tools/make_fake_client.py",
            "created_at": dt.datetime.now().isoformat(timespec="seconds"),
            "months": [s["period"] for s in statements if s["account"] == "checking"],
            "seed": args.seed,
            "transactions": len(all_txns),
        },
    }
    info_path.write_text(json.dumps(info, indent=2) + "\n")

    # ------------------------------------------------ plain English summary
    print(f"\nCreated FAKE client: {args.name}  (folder: clients/{slug})")
    print(f"Business type: {profile['label']}, {args.location}, {args.employees} employees\n")
    print("Statements (all tie out to the cent):")
    for s in statements:
        label = "Checking   " if s["account"] == "checking" else "Credit card"
        word = "balance" if s["account"] == "checking" else "owed   "
        print(f"  {s['period']}  {label}  {len(s['txns']):>3} transactions   "
              f"start {word} {pretty(s['start']):>12}   end {word} {pretty(s['end']):>12}")
    print(f"\nTotal transactions: {len(all_txns)}")
    if short_count:
        print("Note: the fixed monthly items alone needed more rows than you asked for, so the total is a little higher.")
    print("Planted problems:")
    for name, n in counts.items():
        print(f"  {n} x {name}")
    print("Answer key: answer-key/answer-key.csv")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
