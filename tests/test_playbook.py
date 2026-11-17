"""
Petra Consulting AI: client playbook tests

Tries to break every safety-floor rule, then proves approved playbook changes
really change how the agents work. Uses a throwaway copy of Maria's Tacos and an
AI stand-in. Free, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_playbook.py
"""

import builtins
import csv
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# These tests use AI stand-ins (never the real AI). The AI gate honors this only inside a temporary test folder.
os.environ["PETRA_TEST_AI"] = "1"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "transaction-sorter"))
sys.path.insert(0, str(ROOT / "agents" / "report-writer"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import petra_common  # noqa: E402
import playbook  # noqa: E402
import report_writer  # noqa: E402
import sorter  # noqa: E402
from petra_common import StopRun  # noqa: E402
from test_safety import FakeAnthropic  # noqa: E402

CLIENT = "marias-tacos"
results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def refused(folder, change, words):
    try:
        playbook.suggest(folder, change, "test", "Tester")
    except StopRun as e:
        return words.lower() in str(e).lower()
    return False


def run_sorter():
    real_print, real = builtins.print, anthropic.Anthropic
    builtins.print, anthropic.Anthropic = (lambda *a, **k: None), FakeAnthropic
    try:
        return sorter.run(CLIENT)
    finally:
        builtins.print, anthropic.Anthropic = real_print, real


def latest_rows(folder):
    p = sorted((folder / "results").glob("transaction-sorter_*.csv"))[-1]
    return list(csv.DictReader(open(p)))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-playbook-"))
    shutil.copytree(ROOT / "clients" / CLIENT, tmp / CLIENT)
    f = tmp / CLIENT
    for p in list((f / "review").glob("*")):
        if p.name != "needs-review.csv":
            p.unlink()
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
    print("\nPetra Consulting AI: playbook tests (temporary copy, AI stand-in, nothing real touched)\n")
    try:
        # ---- the safety floor refuses bad changes before a person is even asked
        check("Thresholds below $1,000 are refused",
              refused(f, {"type": "set_threshold", "field": "large_purchase_amount", "value": 500}, "between"))
        check("Thresholds above $50,000 are refused",
              refused(f, {"type": "set_threshold", "field": "large_purchase_amount", "value": 90000}, "between"))
        check("A new vendor amount above the large purchase amount is refused",
              refused(f, {"type": "set_threshold", "field": "large_new_vendor_amount", "value": 9000}, "never be higher"))
        check("Payment apps can never get a vendor rule",
              refused(f, {"type": "add_vendor_rule", "vendor": "VENMO DES:PAYMENT", "category": "Supplies"}, "payment apps"))
        check("A vendor rule to a category not in the chart is refused",
              refused(f, {"type": "add_vendor_rule", "vendor": "COSTCO WHSE #123", "category": "Snacks"}, "not in this client"))
        check("The Sorter can never be removed from a team",
              refused(f, {"type": "set_team", "agent": "sorter", "on": False}, "never be removed"))
        check("Protected categories can never be renamed",
              refused(f, {"type": "rename_category", "from": "Owner Personal (Not Business)", "to": "Owner Stuff"}, "never be renamed"))
        check("Account numbers are refused in playbook text",
              refused(f, {"type": "set_text", "section": "money_flow", "field": "accounts", "value": "Chase checking 123456789012"}, "account number"))
        check("Tax ID numbers are refused in playbook text",
              refused(f, {"type": "set_text", "section": "profile", "field": "business_description", "value": "EIN 12-3456789"}, "tax id"))
        check("Vendor rules that are too short or too general are refused",
              refused(f, {"type": "add_vendor_rule", "vendor": "SQ", "category": "Supplies"}, "too general")
              and refused(f, {"type": "add_vendor_rule", "vendor": "POS", "category": "Supplies"}, "too general"))
        check("Nothing refused was recorded", not (f / "playbook-changes.csv").exists())

        # ---- suggest, then a person decides
        a = playbook.suggest(f, {"type": "add_vendor_rule", "vendor": "COSTCO", "category": "Supplies",
                                 "note": "Maria buys only paper goods at Costco"}, "Owner said so at onboarding", "Lead Agent")
        b = playbook.suggest(f, {"type": "set_threshold", "field": "large_purchase_amount", "value": 2000}, "Small shop", "Lead Agent")
        c = playbook.suggest(f, {"type": "rename_category", "from": "Supplies", "to": "Kitchen Supplies"}, "Client's wording", "Lead Agent")
        d = playbook.suggest(f, {"type": "set_team", "agent": "report_writer", "on": False}, "Client does not want reports", "Lead Agent")
        check("Suggestions wait for a person and change nothing yet",
              len(playbook.changes(f, "waiting")) == 4 and playbook.load(f)["version"] == 0 and not (f / "playbook.json").exists())
        try:
            playbook.decide(f, a["change_id"], True, "")
            nameless = False
        except StopRun:
            nameless = True
        check("A decision without a person's name is refused", nameless)
        r1 = playbook.decide(f, a["change_id"], True, "Nick")
        r2 = playbook.decide(f, b["change_id"], True, "Nick")
        pb = playbook.load(f)
        check("Approving applies the change and bumps the version",
              r2["version"] == 2 and pb["vendor_rules"]["COSTCO"]["category"] == "Supplies" and pb["thresholds"]["large_purchase_amount"] == 2000)
        md = (f / "playbook.md").read_text()
        check("A plain English playbook.md is written by code", "COSTCO is always **Supplies**" in md and "\u2014" not in md)
        try:
            playbook.decide(f, a["change_id"], True, "Nick")
            twice = False
        except StopRun:
            twice = True
        check("The same change cannot be decided twice", twice)

        # ---- the agents follow the playbook
        run_sorter()
        rows = latest_rows(f)
        costco = [r for r in rows if "COSTCO" in r["description"]]
        check("The Sorter uses the playbook's vendor rule (a rule for COSTCO covers COSTCO WHSE)", costco and all(r["category"] == "Supplies" and r["source"] == "playbook rule" for r in costco),
              f"{len(costco)} Costco transactions set to Supplies by the playbook")
        sent = json.dumps([s.get("messages") for s in FakeAnthropic.sent])
        check("A vendor with a playbook rule is not sent to the AI", "COSTCO" not in sent)
        big = [r for r in rows if r["category"] not in ("Payroll", "Payroll Taxes", "Rent", "Credit Card Payment (Transfer)")
               and float(r["amount"]) <= -2000]
        check("The Sorter uses the playbook's large purchase amount ($2,000)", big and all("Large purchase:" in r["reason"] for r in big),
              f"{len(big)} payments of $2,000 or more flagged")
        dup = [r for r in rows if "Possible duplicate charge." in r["reason"]]
        check("Problem checks still run with a playbook", len(dup) >= 2)
        summary = json.loads(sorted((f / "results").glob("run-summary_*.json"))[-1].read_text())
        check("Results record which playbook version was used", summary["playbook_version"] == 2)

        playbook.decide(f, c["change_id"], True, "Nick")
        chart = petra_common.load_chart(f)
        mem = json.loads((f / "vendor-memory.json").read_text())
        pb = playbook.load(f)
        check("Renaming a category updates the chart, vendor memory, and vendor rules",
              "Kitchen Supplies" in chart and "Supplies" not in chart
              and not any(e.get("category") == "Supplies" for e in mem.values())
              and pb["vendor_rules"]["COSTCO"]["category"] == "Kitchen Supplies")

        playbook.decide(f, d["change_id"], True, "Nick")
        real_print = builtins.print
        try:
            builtins.print = lambda *a, **k: None
            report_writer.run(CLIENT, use_ai=False)
            stopped = False
        except StopRun as e:
            stopped = "not on this client's team" in str(e)
        finally:
            builtins.print = real_print
        check("An agent taken off the team refuses to run", stopped)

        e = playbook.suggest(f, {"type": "add_open_question", "text": "Does the owner reimburse personal charges?"}, "", "Lead Agent")
        playbook.decide(f, e["change_id"], False, "Nick")
        hist = list(csv.DictReader(open(f / "playbook-changes.csv")))
        log = (f / "logs" / "activity-log.csv").read_text()
        check("Every suggestion and decision is kept in the change history and the audit log",
              len(hist) == 5 + 5 and "Playbook change rejected" in log and "Playbook change approved" in log and "by Nick" in log,
              f"{len(hist)} history rows")
    finally:
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} playbook tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
