"""
Petra Consulting AI: Report Writer tests

Runs the Report Writer on a throwaway copy of Maria's Tacos with AI stand-ins,
including stand-ins that misbehave on purpose (typing numbers, inventing
placeholders). Proves every number comes from code. Free, no real AI, nothing
real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_report_writer.py
"""

import csv
import json
import os
import re
import shutil
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# These tests use AI stand-ins (never the real AI). The AI gate honors this only inside a temporary test folder.
os.environ["PETRA_TEST_AI"] = "1"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "report-writer"))

import anthropic  # noqa: E402
import petra_common  # noqa: E402
import report_writer as rw  # noqa: E402
from petra_common import StopRun, pretty, to_cents  # noqa: E402

CLIENT = "marias-tacos"
results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


class StandIn:
    """Pretends to be the AI. mode: good, digits, unknown."""
    mode = "good"
    calls = 0
    sent = []

    def __init__(self, *a, **k):
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        StandIn.calls += 1
        StandIn.sent.append(json.dumps({"system": kw.get("system"), "messages": kw.get("messages")}))
        facts = json.loads(kw["messages"][0]["content"])
        if StandIn.mode == "digits":
            summary = "Net profit was $15,182.52, up 12% from last month."
        elif StandIn.mode == "unknown":
            summary = "The owner should save {secret_number} for taxes."
        else:
            summary = "In {month}, money in was {money_in} and the business kept {net_profit} as profit."
        items = []
        for it in facts["items"]:
            first = next(iter(it["placeholders"]))
            items.append(types.SimpleNamespace(id=it["id"], sentence=f"Please take a look at this: {{{first}}}."))
        qs = [types.SimpleNamespace(id=q["id"], text="Could you tell us about the {amount} on {date} at {vendor}?")
              for q in facts["questions"]]
        out = types.SimpleNamespace(summary=summary, items=items, questions=qs)
        return types.SimpleNamespace(stop_reason="end_turn", parsed_output=out,
                                     usage=types.SimpleNamespace(input_tokens=0, output_tokens=0))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-report-"))
    shutil.copytree(ROOT / "clients" / CLIENT, tmp / CLIENT)
    f = tmp / CLIENT
    for p in (f / "results").glob("monthly-report_*"):
        p.unlink()
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    real = anthropic.Anthropic
    anthropic.Anthropic = StandIn
    os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
    print("\nPetra Consulting AI: Report Writer tests (AI stand-ins, nothing real touched)\n")
    try:
        # 1. Numbers, checked with a separate, simple calculation
        StandIn.mode = "good"
        r = rw.run(CLIENT, "2026-09")
        chart = petra_common.load_chart(f)
        latest = sorted((f / "results").glob("transaction-sorter_*.csv"))[-1]
        rows = [x for x in csv.DictReader(open(latest)) if x["transaction_id"].rsplit("-", 1)[0].endswith("2026-09")]
        t = lambda kinds: sum(to_cents(x["amount"]) for x in rows if chart[x["category"]]["type"] in kinds)
        money_in, money_out = t({"Income"}), -t({"Cost of Goods Sold", "Expense", "Other"})
        check("Money in, money out, and profit match a separate calculation",
              (r["money_in"], r["money_out"], r["net_profit"]) == (money_in, money_out, money_in - money_out),
              f"money in {pretty(money_in)}, money out {pretty(money_out)}, profit {pretty(money_in - money_out)}")
        check("Profit minus owner draws plus transfers equals the change in cash",
              r["net_profit"] - r["owner_draws"] + r["transfers_net"] == r["cash_change"])
        page = Path(f.parent.parent / r["html"]) if False else next((f / "results").glob("monthly-report_2026-09_*.html")).read_text()
        check("Good AI text is used, with every number filled in by code",
              r["sentences_by_ai"] == r["sentences_total"] and pretty(r["net_profit"]) in r["summary_text"]
              and "{" not in r["summary_text"], r["summary_text"][:110])
        check("Every report says it is a draft and not sent to the client", rw.DRAFT_LINE in page)
        check("Items still waiting for review are called out", ("still waiting for review" in page) == (r["items_waiting_for_review"] > 0),
              f"{r['items_waiting_for_review']} waiting")
        check("No em dashes anywhere in the report", "\u2014" not in page)
        sent = " ".join(StandIn.sent)
        info = json.loads((f / "client-info.json").read_text())
        balances = [pretty(v) for a in r["cash"].values() for v in a.values()]
        check("The AI never sees the client name, account numbers, or bank balances",
              info["client_name"] not in sent and "Maria" not in sent and "xxxx" not in sent
              and not any(b in sent for b in balances))

        # 2. AI that types numbers itself: rejected twice, code sentences used
        StandIn.mode, StandIn.calls = "digits", 0
        r2 = rw.run(CLIENT, "2026-09")
        log = (f / "logs" / "activity-log.csv").read_text()
        check("AI that types its own numbers is rejected, retried once, then replaced by code",
              StandIn.calls == 2 and "15,182.52" not in r2["summary_text"] and "AI text rejected" in log
              and r2["summary_text"].startswith("Money in was"), r2["summary_text"][:110])

        # 3. AI that invents a placeholder: rejected
        StandIn.mode = "unknown"
        r3 = rw.run(CLIENT, "2026-09")
        check("AI that invents a placeholder is rejected", "secret_number" not in r3["summary_text"])

        # 4. First month: nothing to compare with
        StandIn.mode = "good"
        r4 = rw.run(CLIENT, "2026-08")
        page4 = next((f / "results").glob("monthly-report_2026-08_*.html")).read_text()
        check("The first month says there is nothing to compare with", r4["prior_month"] is None
              and "No earlier month to compare with." in page4)

        # 5. Tie-out failures stop the report
        before = len(list((f / "results").glob("monthly-report_*")))
        stmt = f / "bank-files" / "credit-card_2026-09.csv"
        good = stmt.read_text()
        lines = good.splitlines()
        lines[-1] = re.sub(r"(-?\d+\.\d\d)$", lambda m: f"{to_cents(m.group(1)) / 100 + 0.01:.2f}", lines[-1])
        stmt.write_text("\n".join(lines) + "\n")
        try:
            rw.run(CLIENT, "2026-09")
            stopped = False
        except StopRun as e:
            stopped = "TIE-OUT FAILED" in str(e)
        stmt.write_text(good)
        check("A statement off by one cent stops the report", stopped
              and len(list((f / "results").glob("monthly-report_*"))) == before)

        res = sorted((f / "results").glob("transaction-sorter_*.csv"))[-1]
        good_res = res.read_text()
        rows_all = list(csv.DictReader(open(res)))
        for x in rows_all:
            if x["transaction_id"] == "checking-2026-09-001":
                x["amount"] = "1.00"
        with open(res, "w", newline="") as h:
            w = csv.DictWriter(h, fieldnames=list(rows_all[0]))
            w.writeheader()
            w.writerows(rows_all)
        try:
            rw.run(CLIENT, "2026-09")
            stopped = False
        except StopRun as e:
            stopped = "categorized" in str(e)
        res.write_text(good_res)
        check("Sorter results that no longer match the statement stop the report", stopped)

        info_path = f / "client-info.json"
        good_info = info_path.read_text()
        info_path.write_text(good_info.replace('"is_fake_test_client": true', '"is_fake_test_client": false'))
        try:
            rw.run(CLIENT)
            refused = False
        except StopRun:
            refused = True
        info_path.write_text(good_info)
        check("Refuses clients not marked as fake", refused)

        try:
            rw.run(CLIENT, "2025-01")
            stopped = False
        except StopRun as e:
            stopped = "No sorter results" in str(e)
        check("A month with no sorter results stops with a clear message", stopped)
    finally:
        anthropic.Anthropic = real
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} Report Writer tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
