"""
Petra Consulting AI: Review Desk tests

A pretend reviewer ("Test Reviewer") works through the Needs Review list on a
throwaway copy of Maria's Tacos. Then the sorter runs again (with a stand-in for
the AI, so it is free) to prove the human decisions are respected and the safety
rules still hold. Nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_review_desk.py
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
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import petra_common  # noqa: E402
import review_desk  # noqa: E402
import sorter  # noqa: E402
from test_safety import FakeAnthropic  # noqa: E402

CLIENT = "marias-tacos"
NOTE = "Walk-in cooler repair, per Maria"


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def latest_results(folder):
    return {r["transaction_id"]: r for r in rows(sorted((folder / "results").glob("transaction-sorter_*.csv"))[-1])}


class Reviewer:
    """Answers the Review Desk's questions like a person would, based on what is on screen."""

    def __init__(self, chart_names):
        self.chart = chart_names
        self.screen = []
        self.amazon_done = False
        self.current = ""

    def print(self, *args, **kwargs):
        text = " ".join(str(a) for a in args)
        self.screen.append(text)
        if text.startswith(("SQ *", "AMZN", "TRADER", "NETFLIX", "POS ", "TARGET", "US FOODS")) or "  " in text and "(" in text:
            pass

    def ask(self, prompt, valid=None):
        item_lines = [l for l in self.screen if l.startswith("Item ")]
        if item_lines:
            i = max(idx for idx, l in enumerate(self.screen) if l.startswith("Item "))
            self.current = self.screen[i + 1]
        p = prompt.strip()
        if p.startswith("Your name"):
            return "Test Reviewer"
        if p.startswith("[A] Approve"):
            if "JMK" in self.current:
                return "A"  # Uncategorized: the desk must refuse and make us pick a category
            if "NETFLIX" in self.current:
                return "A"
            if "AMZN" in self.current and not self.amazon_done:
                self.amazon_done = True
                self.amazon_line = self.current
                return "A"
            return "S"
        if p.startswith("Type the number"):
            return str(self.chart.index("Repairs") + 1)
        if p.startswith("Note"):
            return NOTE if "JMK" in self.current else ""
        if p.startswith("Use this category"):
            return "N" if "AMZN" in self.current else "Y"
        raise AssertionError(f"Unexpected question: {prompt}")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-review-"))
    shutil.copytree(ROOT / "clients" / CLIENT, tmp / CLIENT)
    folder = tmp / CLIENT
    for p in (folder / "review").glob("*"):
        if p.name not in ("needs-review.csv",):
            p.unlink()  # start with no earlier human decisions
    old_clients = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))

    try:
        print("\nPetra Consulting AI: Review Desk tests (no AI used, nothing real touched)\n")
        chart = list(petra_common.load_chart(folder))
        reviewer = Reviewer(chart)
        real_print, real_ask = builtins.print, review_desk.ask
        builtins.print, review_desk.ask = reviewer.print, reviewer.ask
        try:
            review_desk.run(CLIENT)
        finally:
            builtins.print, review_desk.ask = real_print, real_ask

        screen = "\n".join(reviewer.screen)
        check("Uncategorized cannot be approved",
              "Uncategorized cannot be approved" in screen, "The desk made the reviewer pick a real category.")

        review = {r["transaction_id"]: r for r in rows(folder / "review" / "needs-review.csv")}
        decided = {k: r for k, r in review.items() if r.get("human_decision")}
        jmk = next(r for r in review.values() if "JMK" in r["description"])
        check("Decisions saved on the Needs Review list",
              len(decided) == 3 and jmk["human_category"] == "Repairs" and jmk["human_note"] == NOTE
              and jmk["reviewed_by"] == "Test Reviewer", f"{len(decided)} decided, others skipped")

        dec = rows(folder / "review" / "decisions.csv")
        sess = rows(folder / "review" / "review-sessions.csv")
        check("Permanent decision record and measured time saved",
              len(dec) == 3 and len(sess) == 1 and sess[0]["items_decided"] == "3",
              f"decisions.csv has {len(dec)} rows; session recorded {sess[0]['seconds_spent'] if sess else '?'} seconds")

        log = (folder / "logs" / "activity-log.csv").read_text()
        check("Every decision is in the audit log with the reviewer's name",
              log.count("Human ") >= 3 and "by Test Reviewer" in log and "Review session ended" in log)

        mem = json.loads((folder / "vendor-memory.json").read_text())
        jm, nf, am = mem.get("POS JMK ENT LLC", {}), mem.get("NETFLIX.COM CA", {}), mem.get("AMZN MKTP US", {})
        check("'Use for this vendor from now on' saves a human decision to vendor memory",
              jm.get("source") == "human" and jm.get("category") == "Repairs" and jm.get("status") == "active")
        check("Personal vendors stay 'always review' after a human approves them",
              nf.get("source") == "human" and nf.get("always_review") is True)
        check("Saying N keeps the vendor out of memory (one-off decision)", am.get("source") != "human")

        # The sorter runs again, with a stand-in AI that would give WRONG answers if it were asked
        FakeAnthropic.sent = []
        real_client, anthropic.Anthropic = anthropic.Anthropic, FakeAnthropic
        os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
        try:
            builtins.print = lambda *a, **k: None
            sorter.run(CLIENT)
        finally:
            builtins.print = real_print
            anthropic.Anthropic = real_client
        res = latest_results(folder)
        sent = json.dumps([s.get("messages") for s in FakeAnthropic.sent])
        jmk_r = next(r for r in res.values() if "JMK" in r["description"])
        check("Sorter respects the human decision on the next run",
              jmk_r["category"] == "Repairs" and jmk_r["needs_review"] == "no"
              and jmk_r["reason"].startswith("Reviewed by Test Reviewer"), jmk_r["reason"][:90])
        check("A vendor a human decided is not sent to the AI again", "JMK" not in sent)
        mem2 = json.loads((folder / "vendor-memory.json").read_text())
        check("The AI never overwrites a human decision in vendor memory",
              mem2["POS JMK ENT LLC"]["source"] == "human" and mem2["POS JMK ENT LLC"]["category"] == "Repairs")
        amazon_ids = [k for k, r in res.items() if "AMZN" in r["description"]]
        approved_amazon = [k for k in amazon_ids if res[k]["reason"].startswith("Reviewed by")]
        other_amazon = [k for k in amazon_ids if k not in approved_amazon]
        check("A one-off decision covers only that one transaction",
              len(approved_amazon) == 1 and all(res[k]["needs_review"] == "yes" for k in other_amazon),
              f"1 Amazon item decided; the other {len(other_amazon)} still go to review")
        dup = [r for r in res.values() if "Possible duplicate charge." in r["reason"]]
        refund = [r for r in res.values() if "Looks like a refund." in r["reason"]]
        check("Safety checks still run on everything a human did not decide", len(dup) >= 2 and len(refund) == 1)

        # A decision that no longer matches the statement must NOT be applied
        dpath = folder / "review" / "decisions.csv"
        d = rows(dpath)
        for r in d:
            if r["transaction_id"] == approved_amazon[0]:
                r["amount"] = "-999.99"
        with open(dpath, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(d[0]))
            w.writeheader()
            w.writerows(d)
        anthropic.Anthropic = FakeAnthropic
        try:
            builtins.print = lambda *a, **k: None
            sorter.run(CLIENT)
        finally:
            builtins.print = real_print
            anthropic.Anthropic = real_client
        res3 = latest_results(folder)
        log = (folder / "logs" / "activity-log.csv").read_text()
        check("A decision that no longer matches the statement is ignored and goes back to review",
              res3[approved_amazon[0]]["needs_review"] == "yes" and "Human decision not applied" in log)
    finally:
        petra_common.CLIENTS = old_clients
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n{sum(results)} of {len(results)} Review Desk tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
