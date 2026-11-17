"""
Petra Consulting AI: Exporter tests (Excel workbook and QuickBooks import file)

Works on a throwaway copy of Maria's Tacos. Proves every journal entry balances, the file
matches the bank statements to the cent, card payments are not counted twice, unfinished
or broken books never get an import file, the "imported" mark is people-only and stops a
second import, and no AI is used. Free, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_exporter.py
"""

import csv
import json
import os
import shutil
import sys
import tempfile
import threading
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "exporter"))
sys.path.insert(0, str(ROOT / "agents" / "lead-agent"))
sys.path.insert(0, str(ROOT / "agents" / "master-agent"))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import client_status  # noqa: E402
import exporter  # noqa: E402
import petra_common  # noqa: E402
import review_core  # noqa: E402
from petra_common import StopRun, read_all_statements, to_cents  # noqa: E402

CLIENT = "marias-tacos"
results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def stops(fn, *a, words=""):
    try:
        fn(*a)
        return False
    except StopRun as e:
        return words in str(e)


def decide_all(folder, month=None):
    _, rows = review_core.read_csv(folder / "review" / "needs-review.csv")
    chart = petra_common.load_chart(folder)
    for r in rows:
        if review_core.is_open(r) and r.get("human_decision") != review_core.ASKED and (month is None or r["date"].startswith(month)):
            ok = r["suggested_category"] in chart and r["suggested_category"] != "Uncategorized"
            review_core.record(folder, r["transaction_id"], "approve" if ok else "edit", "Test Person",
                               category=None if ok else "Supplies", note="Test note")


def read_import(folder, name):
    with open(folder / "exports" / name, newline="") as f:
        return list(csv.DictReader(f))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-export-"))
    shutil.copytree(ROOT / "clients" / CLIENT, tmp / CLIENT)
    f = tmp / CLIENT
    shutil.rmtree(f / "exports", ignore_errors=True)
    (f / "quickbooks-accounts.csv").unlink(missing_ok=True)
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    real_anthropic = anthropic.Anthropic

    def no_ai(*a, **k):
        raise AssertionError("The Exporter must never call the AI")
    anthropic.Anthropic = no_ai
    print("\nPetra Consulting AI: Exporter tests (no AI used, nothing real touched)\n")
    try:
        month = "2026-10"
        # ---- no matching list yet: a blank one is made for a person, never guessed
        r = exporter.run(CLIENT, month)
        blank = list(csv.DictReader(open(f / "quickbooks-accounts.csv")))
        check("No QuickBooks matching list: a blank one is made for a person to fill in (nothing guessed)",
              r["import_file"] is None and blank and all(not x["quickbooks_account"] for x in blank)
              and any("matching list" in b for b in r["blockers"]))
        exporter.write_fake_accounts(f)

        # ---- open items block the import file, but the workbook is still made
        r = exporter.run(CLIENT, month)
        check("Items still waiting for review: workbook made, NO import file, and it says why",
              r["import_file"] is None and (f / "exports" / r["workbook"]).exists() and r["open_items"] > 0
              and any("waiting for review" in b for b in r["blockers"]), r["blockers"][0])

        from openpyxl import load_workbook
        wb = load_workbook(f / "exports" / r["workbook"])
        ws = wb["Transactions"]
        highlighted = sum(1 for row in ws.iter_rows(min_row=7) if row[8].value == "yes" and row[0].fill.fgColor.rgb.endswith("FFF2CC"))
        check("The workbook opens in Excel with all five tabs, NOT READY at the top, and open items highlighted",
              wb.sheetnames == ["Transactions", "Tie-out", "Category totals", "Needs Review", "QuickBooks entries"]
              and ws["A2"].value.startswith("NOT READY") and highlighted == r["open_items"],
              f"{highlighted} open items highlighted")

        # ---- all decided: the import file is made
        decide_all(f)
        r = exporter.run(CLIENT, month)
        lines = read_import(f, r["import_file"])
        check("Everything decided: the QuickBooks import file is made", r["import_file"] and not r["blockers"],
              f"{r['entries']} journal entries")
        check("The file has exactly the QuickBooks columns", list(lines[0]) == exporter.QB_HEADER)

        by_entry = defaultdict(lambda: [0, 0])
        for x in lines:
            by_entry[x["Journal No"]][0] += to_cents(x["Debits"] or "0")
            by_entry[x["Journal No"]][1] += to_cents(x["Credits"] or "0")
        check("Every journal entry balances to the cent (debits = credits)",
              all(d == c and d > 0 for d, c in by_entry.values()) and len(by_entry) == r["entries"])

        stm = {s["account"]: sum(t["cents"] for t in s["txns"]) for s in read_all_statements(f) if s["period"] == month}
        qb = exporter.load_accounts(f, petra_common.load_chart(f))
        net = {a: sum(to_cents(x["Debits"] or "0") - to_cents(x["Credits"] or "0") for x in lines
                      if x["Account Name"] == qb[exporter.BANK_ROWS[a]]) for a in ("checking", "card")}
        check("Checking and card in the file move by exactly the statement activity", net == stm,
              f"checking {net['checking']} vs {stm['checking']}, card {net['card']} vs {stm['card']}")

        results_rows = list(csv.DictReader(open(sorted((f / "results").glob("transaction-sorter_*.csv"))[-1])))
        transfers = [x for x in results_rows if x["transaction_id"].startswith("checking-" + month)
                     and x["category"] == exporter.TRANSFER]
        payment_entries = {x["Journal No"] for x in lines if x["Description"].startswith("Credit card payment")}
        check("A card payment on both statements becomes ONE entry (not counted twice)",
              len(payment_entries) == len(transfers) and transfers, f"{len(transfers)} card payment(s)")

        month_ids = [x for x in results_rows if x["transaction_id"][-11:-4] == month and x["amount"] not in ("0", "0.00")]
        check("One entry per bank or card line, so every entry traces back to the statement",
              r["entries"] == len(month_ids) - len(transfers))
        edited = [x for x in lines if "Test note" in x["Description"]]
        check("A reviewer's note carries into the QuickBooks description", len(edited) >= 2, f"{len(edited)} lines")

        r2 = exporter.run(CLIENT, month)
        nums2 = {x["Journal No"] for x in read_import(f, r2["import_file"])}
        check("Journal numbers stay the same for the month, so QuickBooks' duplicate warning catches a second import",
              nums2 == set(by_entry) and all(n.startswith("PC-") and len(n) <= 21 for n in nums2))

        # ---- a missing account match and Accounts Payable are refused
        acc_path = f / "quickbooks-accounts.csv"
        saved = acc_path.read_text()
        acc_path.write_text("\n".join(l for l in saved.splitlines() if not l.startswith("Food Costs,")) + "\n")
        r = exporter.run(CLIENT, month)
        check("A category with no QuickBooks account stops the import file and is named",
              r["import_file"] is None and any("Food Costs" in b for b in r["blockers"]))
        acc_path.write_text(saved.replace("Rent & Lease", "Accounts Payable"))
        r = exporter.run(CLIENT, month)
        check("Accounts Payable or Receivable cannot be used for bank lines",
              r["import_file"] is None and any("Accounts Payable" in b for b in r["blockers"]))
        acc_path.write_text(saved)

        # ---- the "imported" mark: people only, once
        check("Marking imported needs a person's name", stops(exporter.mark_imported, f, month, "", words="name"))
        check("A month with no import file cannot be marked imported",
              stops(exporter.mark_imported, f, "2026-08", "Test Person", words="no QuickBooks import file"))
        m = exporter.mark_imported(f, month, "Test Person")
        check("A person marks the month imported; a second mark is refused (no double import)",
              m["imported_by"] == "Test Person" and stops(exporter.mark_imported, f, month, "Test Person", words="twice"))
        r = exporter.run(CLIENT, month)
        wb = load_workbook(f / "exports" / r["workbook"])
        check("Making files again for an imported month warns at the top of the workbook",
              "count it twice" in r["warning"] and "count it twice" in (wb["Transactions"]["A3"].value or ""))
        log = (f / "logs" / "activity-log.csv").read_text()
        check("Every export and the imported mark are in the audit log with the person's name",
              "Export finished" in log and "Marked imported into QuickBooks" in log and "by Test Person" in log)

        # ---- broken books never get files
        before = set(p.name for p in (f / "exports").iterdir())
        stmt = f / "bank-files" / f"checking_{month}.csv"
        good = stmt.read_text()
        lines_ = good.rstrip("\n").split("\n")
        parts = lines_[-1].split(",")
        parts[-1] = f"{float(parts[-1]) + 1:.2f}"
        stmt.write_text("\n".join(lines_[:-1] + [",".join(parts)]) + "\n")
        ok = stops(exporter.run, CLIENT, month, words="TIE-OUT FAILED")
        stmt.write_text(good)
        after = set(p.name for p in (f / "exports").iterdir())
        log = (f / "logs" / "activity-log.csv").read_text()
        check("A month that does not tie out stops with NO files written, and STOPPED is logged",
              ok and before == after and "STOPPED" in log)

        nr = f / "review" / "needs-review.csv"
        saved_nr = nr.read_text()
        nr.write_text(saved_nr.replace("run-2026", "run-1999", 1))
        check("A Needs Review list from a different Sorter run stops the export",
              stops(exporter.run, CLIENT, month, words="different Sorter run"))
        nr.write_text(saved_nr)

        info_path = f / "client-info.json"
        info = json.loads(info_path.read_text())
        info["is_fake_test_client"] = False
        info_path.write_text(json.dumps(info))
        check("Real clients are locked out", stops(exporter.run, CLIENT, month, words="fake test clients")
              and stops(exporter.write_fake_accounts, f, words="fake test clients"))
        info["is_fake_test_client"] = True
        info_path.write_text(json.dumps(info))

        dashes = [p.name for p in (f / "exports").glob("*.csv") if "\u2014" in p.read_text()]
        check("No em dashes in any file", not dashes)

        # ---- status, the Lead, and the dashboard
        decide_all(f)
        r = exporter.run(CLIENT, "2026-09")
        st = client_status.status(f)
        check("Status shows which months were imported into QuickBooks", "2026-10" in st["quickbooks_imported_months"])

        import lead_agent
        lead = lead_agent.LeadSession(CLIENT, "Test Person", client=object(), defer_runs=True)
        res = lead.tool_run_agent({"agent": "export"})
        check("The Lead can offer the Exporter, but only a person's button starts it",
              "waiting" in res and lead.run_requests == ["export"])

        import server
        from test_dashboard import Client
        srv = server.make_server(8992)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        api = Client(srv.server_address[1])
        s1, data = api.get(f"/api/clients/{CLIENT}")
        e = next(x for x in data["exports"] if x["month"] == "2026-09")
        s2, body = api.get(f"/api/clients/{CLIENT}/exports/{e['import_file']}")
        s3, _ = api.get(f"/api/clients/{CLIENT}/exports/..%2Fclient-info.json")
        s4, _ = api.call("POST", f"/api/clients/{CLIENT}/export-mark", None,
                         headers={"Content-Type": "application/json", "Content-Length": "2"})
        s5, marked = api.post(f"/api/clients/{CLIENT}/export-mark", {"month": "2026-09", "reviewer": "Test Person"})
        s6, again = api.post(f"/api/clients/{CLIENT}/export-mark", {"month": "2026-09", "reviewer": "Test Person"})
        cards = {c["key"]: c for c in data["agents"]}
        srv.shutdown()
        check("The dashboard lists the files, downloads them, and only lets a person mark a month imported once",
              s1 == 200 and s2 == 200 and str(body).startswith("Journal No") and s3 == 404 and s4 == 403
              and s5 == 200 and s6 == 400 and "twice" in again.get("error", "") and cards["export"]["action"] == "export")
    finally:
        anthropic.Anthropic = real_anthropic
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} Exporter tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
