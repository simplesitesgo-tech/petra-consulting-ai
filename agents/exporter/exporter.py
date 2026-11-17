"""
Petra Consulting AI: Exporter

Turns one month of sorted and reviewed books into:
  1. an Excel workbook for a Petra accountant to review, and
  2. a QuickBooks Online journal entry import file (CSV), which a PERSON imports.

Follows agents/exporter/INSTRUCTIONS.md (the approved SOP). Code only, no AI, free.
It never opens QuickBooks or any website, and never marks anything imported or final.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra export marias-tacos              the latest month
    ./petra export marias-tacos 2026-09      a chosen month
    ./petra imported marias-tacos 2026-10    a PERSON marks a month as imported into QuickBooks
"""

import csv
import datetime as dt
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "tools"))

from petra_common import (AuditLog, StopRun, client_folder, load_chart, load_client_info,  # noqa: E402
                          money, no_em_dashes, pretty, read_all_statements, to_cents)

AGENT = "Exporter"
TRANSFER = "Credit Card Payment (Transfer)"
UNCATEGORIZED = "Uncategorized"
ASKED = "asked client"
BANK_ROWS = {"checking": "Checking account", "card": "Credit card account"}
ACCOUNTS_HEADER = ["petra_name", "quickbooks_account", "notes"]
IMPORTS_HEADER = ["month", "batch", "imported_by", "marked_at", "note"]
QB_HEADER = ["Journal No", "Journal Date", "Account Name", "Debits", "Credits", "Description"]
NAME_REQUIRED = ("accounts receivable", "accounts payable", "a/r", "a/p")


def _csv(path):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def period_of(tid):
    return tid.rsplit("-", 1)[0][-7:]


def month_name(period):
    return dt.date(int(period[:4]), int(period[5:]), 1).strftime("%B %Y")


# ----------------------------------------------------------------- the QuickBooks matching list

def accounts_path(folder):
    return folder / "quickbooks-accounts.csv"


def load_accounts(folder, chart):
    """
    Reads quickbooks-accounts.csv. If it does not exist yet, writes a blank one for a person
    to fill in (never guessed) and stops.
    """
    path = accounts_path(folder)
    if not path.exists():
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(ACCOUNTS_HEADER)
            for key, label in BANK_ROWS.items():
                w.writerow([label, "", f"The {key} account's exact name in QuickBooks"])
            for name, row in chart.items():
                if name not in (TRANSFER, UNCATEGORIZED):
                    w.writerow([name, "", row.get("type", "")])
        raise StopRun("This client has no QuickBooks matching list yet. I made a blank one: quickbooks-accounts.csv in the "
                      "client's folder. Open it in Excel, type each account's exact QuickBooks name in the "
                      "quickbooks_account column, save it, and run the Exporter again.")
    out = {}
    for r in _csv(path):
        name = (r.get("petra_name") or "").strip()
        qb = (r.get("quickbooks_account") or "").strip()
        if name and qb:
            out[name] = ":".join(p.strip() for p in qb.split(":"))  # QuickBooks sub-accounts: Parent:Sub
    return out


def fake_accounts(chart):
    """Made-up QuickBooks names for FAKE test clients only, in the style of a QuickBooks Online chart."""
    rename = {
        "Food Costs": "Cost of Goods Sold:Food Costs", "Materials and Parts": "Cost of Goods Sold:Materials and Parts",
        "Subcontractors": "Cost of Goods Sold:Subcontractors", "Payroll": "Payroll Expenses:Wages",
        "Payroll Taxes": "Payroll Expenses:Taxes", "Bank and Card Fees": "Bank Charges & Fees",
        "Repairs": "Repairs & Maintenance", "Rent": "Rent & Lease", "Owner Personal (Not Business)": "Owner's Draw",
        "Supplies": "Supplies & Materials", "Vehicle and Fuel": "Car & Truck",
    }
    rows = [["Checking account", "Business Checking", "FAKE test name"],
            ["Credit card account", "Business Credit Card", "FAKE test name"]]
    for name in chart:
        if name not in (TRANSFER, UNCATEGORIZED):
            rows.append([name, rename.get(name, name), "FAKE test name"])
    return rows


def write_fake_accounts(folder):
    info = load_client_info(folder)
    if info.get("is_fake_test_client") is not True:
        raise StopRun("Made-up QuickBooks names are only for fake test clients.")
    with open(accounts_path(folder), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(ACCOUNTS_HEADER)
        w.writerows(fake_accounts(load_chart(folder)))


# ----------------------------------------------------------------- "imported into QuickBooks" marks (people only)

def imports(folder):
    return _csv(folder / "exports" / "quickbooks-imports.csv")


def imported_months(folder):
    return {r["month"]: r for r in imports(folder)}


def latest_export(folder, period):
    files = sorted((folder / "exports").glob(f"quickbooks-import_{period}_*.csv")) if (folder / "exports").exists() else []
    return files[-1] if files else None


def mark_imported(folder, period, by, note=""):
    """Only a person makes this mark, after importing the file into QuickBooks themselves."""
    by = (by or "").strip()
    if not by:
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    f = latest_export(folder, period)
    if f is None:
        raise StopRun(f"There is no QuickBooks import file for {period} yet. Run the Exporter first.")
    already = imported_months(folder).get(period)
    if already:
        raise StopRun(f"{month_name(period)} was already marked imported by {already['imported_by']} on "
                      f"{already['marked_at'][:10]}. Importing again would count it twice.")
    batch = f.stem.replace("quickbooks-import_", "")
    path = folder / "exports" / "quickbooks-imports.csv"
    new = not path.exists()
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    with open(path, "a", newline="") as h:
        w = csv.writer(h)
        if new:
            w.writerow(IMPORTS_HEADER)
        w.writerow([period, batch, by, stamp, no_em_dashes((note or "").strip())[:300]])
    AuditLog(folder, "Dashboard", "quickbooks-" + period).write(
        "Marked imported into QuickBooks", f"{period}, batch {batch}, by {by} (a person imported the file)")
    return {"month": period, "batch": batch, "imported_by": by, "marked_at": stamp}


def export_state(folder):
    """The latest export for each month, plus who marked it imported. For the dashboard, Leads, and the Master."""
    import json
    marks = imported_months(folder)
    latest = {}
    for p in sorted((folder / "exports").glob("export-summary_*.json")) if (folder / "exports").exists() else []:
        r = json.loads(p.read_text())
        latest[r["month"]] = r
    out = []
    for month in sorted(set(latest) | set(marks), reverse=True):
        r = dict(latest.get(month, {"month": month}))
        m = marks.get(month)
        r["imported"] = {"by": m["imported_by"], "at": m["marked_at"], "batch": m["batch"]} if m else None
        out.append(r)
    return out


# ----------------------------------------------------------------- the run

def read_latest_run(folder):
    summaries = sorted((folder / "results").glob("run-summary_*.json")) if (folder / "results").exists() else []
    if not summaries:
        raise StopRun("No Transaction Sorter results found. Run the Sorter first.")
    import json
    summary = json.loads(summaries[-1].read_text())
    stamp = summaries[-1].stem.replace("run-summary_", "")
    path = folder / "results" / f"transaction-sorter_{stamp}.csv"
    if not path.exists():
        raise StopRun(f"The Sorter results file for run {stamp} is missing.")
    rows = _csv(path)
    for r in rows:
        r["cents"] = to_cents(r["amount"])
        r["period"] = period_of(r["transaction_id"])
    return summary, rows


def final_categories(folder, rows, run_id):
    """Step 3: the Sorter's category, or the person's decision. Returns the open items."""
    review = [r for r in _csv(folder / "review" / "needs-review.csv") if r.get("transaction_id")]
    other_runs = {r["run_id"] for r in review} - {run_id}
    if other_runs:
        raise StopRun("The Needs Review list belongs to a different Sorter run than the latest results. "
                      "Run the Sorter again so every decision lines up with the right transaction.")
    decided = {r["transaction_id"]: r for r in review}
    open_items = []
    for r in rows:
        r.update(final=r["category"], reviewed_by="", note="", status="done")
        if r["needs_review"] != "yes":
            continue
        d = decided.get(r["transaction_id"])
        if d and d.get("human_decision") in ("approved", "changed"):
            r.update(final=d["human_category"], reviewed_by=d.get("reviewed_by", ""), note=d.get("human_note", ""))
        else:
            why = (d or {}).get("why_it_needs_review") or r.get("reason", "")
            r["status"] = "asked client" if d and d.get("human_decision") == ASKED else "waiting for review"
            open_items.append({**r, "why": why})
    return open_items


def pair_transfers(month_rows):
    """A card payment appears on both statements. Pair them so each becomes ONE entry. Returns (pairs, problems)."""
    checking = [r for r in month_rows if r["final"] == TRANSFER and r["account"] == "checking"]
    card = [r for r in month_rows if r["final"] == TRANSFER and r["account"] == "card"]
    pairs, problems, used = [], [], set()
    for c in checking:
        options = [k for k in card if k["transaction_id"] not in used and k["cents"] == -c["cents"]]
        if not options:
            problems.append(c)
            continue
        best = min(options, key=lambda k: abs((dt.date.fromisoformat(k["date"]) - dt.date.fromisoformat(c["date"])).days))
        used.add(best["transaction_id"])
        pairs.append((c, best))
    problems += [k for k in card if k["transaction_id"] not in used]
    return pairs, problems


def journal_no(tid):
    acct, rest = tid.split("-", 1)
    year, month, n = rest.split("-")
    return f"PC-{'C' if acct == 'checking' else 'K'}{year[2:]}{month}-{n}"


def qb_date(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.month:02d}/{d.day:02d}/{d.year}"


def build_entries(month_rows, pairs, qb):
    """Step 4: one balanced journal entry per transaction (one per transfer pair). Amounts in cents."""
    bank = {"checking": qb.get(BANK_ROWS["checking"]), "card": qb.get(BANK_ROWS["card"])}
    paired_card = {k["transaction_id"] for _, k in pairs}
    entries = []

    def entry(r, debit_acct, credit_acct, cents, desc):
        entries.append({"journal_no": journal_no(r["transaction_id"]), "date": qb_date(r["date"]), "tid": r["transaction_id"],
                        "lines": [(debit_acct, cents, 0, desc), (credit_acct, 0, cents, desc)]})

    for r in month_rows:
        desc = r["description"] + (f" | {r['note']}" if r.get("note") else "")
        if r["final"] == TRANSFER:
            if r["account"] == "checking":
                card_row = next(k for c, k in pairs if c is r)
                entry(r, bank["card"], bank["checking"], -r["cents"],
                      f"Credit card payment | {r['description']} | card line {card_row['transaction_id']}")
            elif r["transaction_id"] not in paired_card:
                raise StopRun(f"{r['transaction_id']} is a transfer with no partner.")
            continue
        side, cat = bank[r["account"]], qb[r["final"]]
        if r["cents"] > 0:
            entry(r, side, cat, r["cents"], desc)
        elif r["cents"] < 0:
            entry(r, cat, side, -r["cents"], desc)
    return entries


def check_entries(entries, month_rows, qb, statements):
    """Step 6: every entry balances, the file balances, and each bank account's net change equals the statement."""
    for e in entries:
        if sum(l[1] for l in e["lines"]) != sum(l[2] for l in e["lines"]):
            raise StopRun(f"Journal entry {e['journal_no']} does not balance. No import file was written.")
    total_dr = sum(l[1] for e in entries for l in e["lines"])
    total_cr = sum(l[2] for e in entries for l in e["lines"])
    if total_dr != total_cr:
        raise StopRun("The import file's debits and credits do not match. No import file was written.")
    for acct, label in BANK_ROWS.items():
        name = qb[label]
        net = sum(l[1] - l[2] for e in entries for l in e["lines"] if l[0] == name)
        activity = statements[acct]["activity"]
        if net != activity:
            raise StopRun(f"The import file moves {name} by {pretty(net)}, but the statement shows {pretty(activity)}. "
                          "No import file was written.")
    return total_dr


def run(slug, period=None):
    """Runs the export. Any stop is written to the audit log as STOPPED, then raised."""
    folder = client_folder(slug)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log = AuditLog(folder, AGENT, "export-" + stamp)
    try:
        return _run(slug, period, folder, stamp, log)
    except StopRun as e:
        log.write("STOPPED", str(e))
        raise


def _run(slug, period, folder, stamp, log):
    started = time.perf_counter()
    log.write("Export started", f"client folder {slug}" + (f", month {period}" if period else ""))

    # Step 1: safety checks
    info = load_client_info(folder)
    if info.get("is_fake_test_client") is not True:
        raise StopRun("The Exporter only runs on fake test clients until the owner says otherwise in writing.")
    chart = load_chart(folder)
    summary, rows = read_latest_run(folder)
    if not summary.get("tie_out_passed"):
        raise StopRun("The latest Transaction Sorter run did not pass its tie-out. Fix that first.")
    periods = sorted({r["period"] for r in rows})
    period = period or periods[-1]
    if period not in periods:
        raise StopRun(f"No Sorter results for {period}. Months available: {', '.join(periods)}.")
    month_rows = [r for r in rows if r["period"] == period]

    # Step 2: tie-out again (code only)
    all_statements = {(s["account"], s["period"]): s for s in read_all_statements(folder)}
    statements = {}
    for acct in ("checking", "card"):
        s = all_statements.get((acct, period))
        if s is None:
            raise StopRun(f"The {acct} statement for {period} is missing.")
        activity = sum(t["cents"] for t in s["txns"])
        expected = s["start"] - activity if acct == "card" else s["start"] + activity
        sorted_total = sum(r["cents"] for r in month_rows if r["account"] == acct)
        statements[acct] = {"start": s["start"], "end": s["end"], "activity": activity, "expected": expected,
                            "sorted": sorted_total,
                            "money_in": sum(t["cents"] for t in s["txns"] if t["cents"] > 0),
                            "money_out": sum(t["cents"] for t in s["txns"] if t["cents"] < 0)}
        if expected != s["end"]:
            raise StopRun(f"TIE-OUT FAILED: {acct} {period} is off by {pretty(s['end'] - expected)}. No files were written.")
        if sorted_total != activity:
            raise StopRun(f"TIE-OUT FAILED: sorted {acct} transactions for {period} total {pretty(sorted_total)}, but the "
                          f"statement shows {pretty(activity)}. Run the Sorter again. No files were written.")
    log.write("Export tie-out passed", f"{period}: checking and card tie out, sorted totals match")

    # Step 3: final categories
    run_id = summary.get("run_id", "")
    open_all = final_categories(folder, rows, run_id)
    open_items = [r for r in open_all if r["period"] == period]
    if any(r["final"] == UNCATEGORIZED for r in month_rows if r["status"] == "done"):
        raise StopRun("A finished transaction is still Uncategorized. That should never happen. Nothing was written.")

    # Step 5 (before 4, so missing names are listed together): match accounts
    blockers = []
    qb, missing = {}, []
    try:
        qb = load_accounts(folder, chart)
    except StopRun as e:
        blockers.append(str(e))
    if qb:
        needed = [BANK_ROWS["checking"], BANK_ROWS["card"]] + sorted({r["final"] for r in month_rows
                                                                     if r["status"] == "done" and r["final"] != TRANSFER})
        missing = [n for n in needed if n not in qb]
        if missing:
            blockers.append("These need a QuickBooks account name in quickbooks-accounts.csv: " + ", ".join(missing) + ".")
        bad = sorted({v for k, v in qb.items() if k in needed and any(w in v.lower() for w in NAME_REQUIRED)})
        if bad:
            blockers.append("Accounts Receivable and Accounts Payable cannot be used for bank lines (QuickBooks needs a "
                            "customer or vendor name on those): " + ", ".join(bad) + ".")
    if open_items:
        blockers.append(f"{len(open_items)} item{'s' if len(open_items) != 1 else ''} in {month_name(period)} still "
                        "waiting for review or the client.")
    pairs, transfer_problems = pair_transfers([r for r in month_rows if r["status"] == "done"])
    if transfer_problems:
        blockers.append("These card payments have no matching partner on the other statement: "
                        + ", ".join(r["transaction_id"] for r in transfer_problems) + ".")

    already = imported_months(folder).get(period)
    warning = (f"{month_name(period)} was already imported into QuickBooks by {already['imported_by']} on "
               f"{already['marked_at'][:10]}. Importing again would count it twice.") if already else ""

    # Step 4 and 6: build and check the entries (only when nothing blocks them)
    entries, total = [], 0
    if not blockers:
        entries = build_entries(month_rows, pairs, qb)
        total = check_entries(entries, month_rows, qb, statements)

    # Step 7: write the files
    out = folder / "exports"
    out.mkdir(exist_ok=True)
    batch = f"{period}_{stamp}"
    import_file = None
    if not blockers:
        import_file = out / f"quickbooks-import_{batch}.csv"
        tmp = import_file.with_suffix(".tmp")
        with open(tmp, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(QB_HEADER)
            for e in entries:
                for acct, dr, cr, desc in e["lines"]:
                    w.writerow([e["journal_no"], e["date"], acct, money(dr) if dr else "", money(cr) if cr else "",
                                no_em_dashes(desc)[:4000]])
        tmp.replace(import_file)
    workbook = out / f"petra-books_{batch}.xlsx"
    write_workbook(workbook, info, period, month_rows, statements, open_items, entries, qb, blockers, warning, batch, chart)

    seconds = round(time.perf_counter() - started, 2)
    result = {"client": slug, "month": period, "workbook": workbook.name,
              "import_file": import_file.name if import_file else None, "entries": len(entries),
              "total_debits": money(total), "blockers": blockers, "warning": warning, "open_items": len(open_items),
              "seconds": seconds, "batch": batch, "made_at": dt.datetime.now().isoformat(timespec="seconds")}
    import json
    (out / f"export-summary_{batch}.json").write_text(json.dumps(result, indent=2) + "\n")
    log.write("Export finished", f"{workbook.name}" + (f" and {import_file.name}, {len(entries)} journal entries, "
                                                        f"total debits {pretty(total)}" if import_file else
                                                        ". No import file: " + " ".join(blockers)) + f". {seconds} seconds.")
    return result


# ----------------------------------------------------------------- the workbook

def write_workbook(path, info, period, month_rows, statements, open_items, entries, qb, blockers, warning, batch, chart):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    navy = "1B2A41"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=navy)
    open_fill = PatternFill("solid", fgColor="FFF2CC")
    red = Font(bold=True, color="C0392B", size=13)
    green = Font(bold=True, color="1E7B4A", size=13)
    fmt = '#,##0.00;(#,##0.00)'

    def table(ws, header, rows, money_cols=(), widths=None, start=1):
        for i, h in enumerate(header, 1):
            c = ws.cell(row=start, column=i, value=h)
            c.font, c.fill = head_font, head_fill
        for n, row in enumerate(rows, start + 1):
            for i, v in enumerate(row, 1):
                c = ws.cell(row=n, column=i, value=v)
                if i in money_cols and isinstance(v, (int, float)):
                    c.number_format = fmt
        for i, wdt in enumerate(widths or [], 1):
            ws.column_dimensions[get_column_letter(i)].width = wdt
        ws.freeze_panes = ws.cell(row=start + 1, column=1)

    wb = Workbook()
    name = info.get("client_name", "")
    fake = " (FAKE TEST CLIENT)" if info.get("is_fake_test_client") else ""

    # Transactions
    ws = wb.active
    ws.title = "Transactions"
    ws["A1"] = f"{name}{fake}: books for {month_name(period)}"
    ws["A1"].font = Font(bold=True, size=14)
    ready = not blockers
    ws["A2"] = ("READY TO IMPORT into QuickBooks. A person imports the file; Petra never does." if ready
                else "NOT READY TO IMPORT: " + " ".join(blockers))
    ws["A2"].font = green if ready else red
    if warning:
        ws["A3"] = "WARNING: " + warning
        ws["A3"].font = red
    ws["A4"] = f"Batch {batch}. Made by the Petra Exporter (code only). Money in is positive; money out is in parentheses."
    rows = []
    for r in month_rows:
        acct = qb.get(r["final"], "") if r["final"] != TRANSFER else "(transfer: card payment)"
        rows.append([r["date"], "Checking" if r["account"] == "checking" else "Credit card", r["description"],
                     r.get("vendor", ""), r["cents"] / 100, r["final"], acct, r.get("note", ""),
                     "yes" if r["status"] != "done" else "no", r.get("reviewed_by", ""), r.get("source", ""),
                     r["transaction_id"]])
    table(ws, ["Date", "Account", "Description", "Vendor", "Amount", "Category", "QuickBooks account", "Note",
               "Still open", "Reviewed by", "Where the category came from", "Petra ID"], rows, money_cols=(5,),
          widths=[11, 12, 38, 24, 13, 28, 30, 30, 10, 14, 22, 20], start=6)
    for n, r in enumerate(month_rows, 7):
        if r["status"] != "done":
            for i in range(1, 13):
                ws.cell(row=n, column=i).fill = open_fill

    # Tie-out
    t = wb.create_sheet("Tie-out")
    ties = all(s["expected"] == s["end"] and s["sorted"] == s["activity"] for s in statements.values())
    t["A1"] = "TIES OUT TO THE CENT" if ties else "DOES NOT TIE OUT"
    t["A1"].font = green if ties else red
    t["A2"] = "Card balances are the amount owed, so a charge raises it and a payment lowers it."
    trows = []
    for acct, s in statements.items():
        label = "Checking" if acct == "checking" else "Credit card (owed)"
        trows.append([label, s["start"] / 100, s["money_in"] / 100, s["money_out"] / 100, s["expected"] / 100,
                      s["end"] / 100, (s["end"] - s["expected"]) / 100, s["sorted"] / 100,
                      "Yes" if s["expected"] == s["end"] and s["sorted"] == s["activity"] else "NO"])
    table(t, ["Account", "Beginning", "Money in", "Money out", "Ending by the math", "Ending on statement",
              "Difference", "Sorted lines total", "Ties out"], trows, money_cols=(2, 3, 4, 5, 6, 7, 8),
          widths=[20, 14, 14, 14, 18, 18, 12, 18, 10], start=4)

    # Category totals
    c = wb.create_sheet("Category totals")
    c["A1"] = "Totals by category, added by code. Compare with QuickBooks' profit and loss for the month after importing."
    totals = {}
    for r in month_rows:
        totals.setdefault(r["final"], [0, 0])
        totals[r["final"]][0] += r["cents"]
        totals[r["final"]][1] += 1
    crow = [[k, chart.get(k, {}).get("type", ""), qb.get(k, "") if k != TRANSFER else "(transfer)", v[0] / 100, v[1]]
            for k, v in sorted(totals.items(), key=lambda kv: (chart.get(kv[0], {}).get("type", ""), kv[0]))]
    table(c, ["Category", "Type", "QuickBooks account", "Total", "Lines"], crow, money_cols=(4,),
          widths=[32, 20, 34, 14, 8], start=3)

    # Needs Review
    nr = wb.create_sheet("Needs Review")
    nr["A1"] = "Nothing is waiting. Every line has a final category." if not open_items else \
        f"{len(open_items)} still waiting. The import file is made only when this list is empty."
    table(nr, ["Date", "Description", "Amount", "Suggested category", "Status", "Why", "Petra ID"],
          [[r["date"], r["description"], r["cents"] / 100, r["category"], r["status"], r["why"], r["transaction_id"]]
           for r in open_items], money_cols=(3,), widths=[11, 38, 13, 28, 18, 60, 20], start=3)

    # QuickBooks entries
    q = wb.create_sheet("QuickBooks entries")
    q["A1"] = ("The same lines as the import file. A person imports the CSV file in QuickBooks: Settings, Import data, "
               "Journal entries." if entries else "No import file yet: " + " ".join(blockers))
    table(q, QB_HEADER, [[e["journal_no"], e["date"], a, dr / 100 if dr else None, cr / 100 if cr else None, d]
                         for e in entries for a, dr, cr, d in e["lines"]],
          money_cols=(4, 5), widths=[16, 13, 34, 13, 13, 60], start=3)
    for sheet in wb.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.value = no_em_dashes(cell.value)
                    cell.alignment = Alignment(vertical="top")
    tmp = path.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    tmp.replace(path)


# ----------------------------------------------------------------- Terminal

def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    try:
        if args[0] == "imported":
            folder = client_folder(args[1])
            if len(args) < 3:
                raise StopRun("Say which month, like: ./petra imported marias-tacos 2026-10")
            print(f"\nOnly mark this AFTER you imported the file into QuickBooks yourself.")
            name = input("Your name (for the audit trail): ").strip()
            m = mark_imported(folder, args[2], name)
            print(f"Marked {month_name(m['month'])} imported into QuickBooks (batch {m['batch']}) by {m['imported_by']}.")
            return
        r = run(args[0], args[1] if len(args) > 1 else None)
        print(f"\nExporter: {r['client']}, {month_name(r['month'])}")
        print(f"  Excel workbook:       exports/{r['workbook']}")
        if r["import_file"]:
            print(f"  QuickBooks file:      exports/{r['import_file']}  ({r['entries']} journal entries, "
                  f"debits ${r['total_debits']})")
            print("  Next: a person imports it in QuickBooks (Settings, Import data, Journal entries),")
            print(f"        then marks it: ./petra imported {r['client']} {r['month']}")
        else:
            print("  No QuickBooks file yet:")
            for b in r["blockers"]:
                print(f"    - {b}")
        if r["warning"]:
            print(f"  WARNING: {r['warning']}")
    except StopRun as e:
        print(f"STOPPED: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
