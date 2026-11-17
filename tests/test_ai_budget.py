"""
Petra Consulting AI: AI switch and spending cap tests

Proves that with AI off (the default) or the monthly cap reached, NOTHING is sent
to the AI, and every agent still works on its free, code-only path. Also checks the
switch, the cap, and the spending ledger. Free, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_ai_budget.py
"""

import builtins
import csv
import json
import os
import shutil
import sys
import tempfile
import threading
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "transaction-sorter"))
sys.path.insert(0, str(ROOT / "agents" / "report-writer"))
sys.path.insert(0, str(ROOT / "agents" / "lead-agent"))
sys.path.insert(0, str(ROOT / "agents" / "master-agent"))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "tests"))

import ai_budget  # noqa: E402
import anthropic  # noqa: E402
import lead_agent  # noqa: E402
import master_agent  # noqa: E402
import onboarding  # noqa: E402
import petra_common  # noqa: E402
import report_writer  # noqa: E402
import server  # noqa: E402
import sorter  # noqa: E402
from petra_common import StopRun  # noqa: E402
from test_dashboard import Client  # noqa: E402
from test_lead_agent import Scripted  # noqa: E402
from test_safety import FakeAnthropic  # noqa: E402

os.environ.pop("PETRA_TEST_AI", None)  # this file tests the REAL switch, so the test lift must be off
results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def quiet(fn, *a, **k):
    real = builtins.print
    builtins.print = lambda *x, **y: None
    try:
        return fn(*a, **k)
    finally:
        builtins.print = real


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-ai-"))
    shutil.copytree(ROOT / "clients" / "marias-tacos", tmp / "marias-tacos")
    f = tmp / "marias-tacos"
    (f / "vendor-memory.json").write_text("{}\n")  # every vendor is new, so the Sorter WOULD need AI
    for p in (f / "review").glob("decisions.csv"):
        p.unlink()
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
    print("\nPetra Consulting AI: AI switch and spending cap tests (nothing real touched)\n")
    try:
        s = ai_budget.status()
        check("AI is off with a $0 cap by default", s["mode"] == "off" and s["monthly_cap_usd"] == 0)
        try:
            ai_budget.check("test")
            ok = False
        except ai_budget.AIOff:
            ok = True
        check("With AI off, every AI request is refused", ok)

        # ---- every agent works free with AI off, and nothing reaches the AI
        FakeAnthropic.sent = []
        real = anthropic.Anthropic
        anthropic.Anthropic = FakeAnthropic
        try:
            summ = quiet(sorter.run, "marias-tacos")
        finally:
            anthropic.Anthropic = real
        rows = list(csv.DictReader(open(sorted((f / "results").glob("transaction-sorter_*.csv"))[-1])))
        off_rows = [r for r in rows if r["source"] == "AI off"]
        check("Sorter with AI off: nothing is sent to the AI and it costs $0",
              not FakeAnthropic.sent and summ["estimated_ai_cost_usd"] == 0 and summ["ai_off"] is True)
        check("Sorter with AI off: new vendors go to review with a clear note; the tie-out still passes",
              off_rows and all(r["needs_review"] == "yes" and "AI is off" in r["reason"] for r in off_rows) and summ["tie_out_passed"],
              f"{len(off_rows)} transactions from new vendors sent to review")
        check("Sorter with AI off: transfers are still matched by code",
              any(r["source"] == "code: transfer match" for r in rows))

        report_writer.anthropic = None
        stand_in = Scripted([])
        anthropic.Anthropic = lambda *a, **k: stand_in
        try:
            r = quiet(report_writer.run, "marias-tacos")
        finally:
            anthropic.Anthropic = real
        check("Report Writer with AI off: every sentence is written by code, $0", r["sentences_by_ai"] == 0
              and r["ai_cost_usd"] == 0 and not stand_in.sent and r["summary_text"].startswith("Money in was"))

        ai = Scripted([])
        l = lead_agent.LeadSession("marias-tacos", "Nick", client=ai)
        res = l.ask("What needs my attention?")
        check("Lead with AI off: answers with a status written by code, nothing sent to the AI",
              res.get("ai_off") and "stage" in res["answer"] and not ai.sent, res["answer"].splitlines()[0][:80])
        m = master_agent.MasterSession("Nick", client=Scripted([]))
        res = m.ask("Give me a briefing")
        check("Master with AI off: answers with the briefing written by code", res.get("ai_off") and "Maria's Tacos" in res["answer"])

        nf = onboarding.new_client_folder("Free Bakery", "restaurant")
        ai = Scripted([])
        flow = onboarding.OnboardingFlow(nf, "Nick", client=ai)
        for q in onboarding.questions():
            text = "Anything over $2,500" if q["n"] == 15 else ("skip" if q["n"] == 6 else f"Answer {q['n']}")
            flow.answer(text, skip=text == "skip")
        out = flow.draft()
        texts = [x["text"] for x in out["suggested"]]
        check("Onboarding with AI off: no follow-ups, and the playbook draft is built by code",
              not ai.sent and any("Large purchase amount: $2,500.00" in t for t in texts)
              and any("Not known yet" in t for t in texts) and any("business description" in t for t in texts),
              f"{len(texts)} changes drafted by code")

        # ---- the switch and the cap
        for args, words in ((("best", 0, "Nick"), "Raise the monthly cap"), (("turbo", 1, "Nick"), "off, economy, or best"),
                            (("economy", 500, "Nick"), "between $0 and $100"), (("economy", 1, ""), "name")):
            try:
                ai_budget.set_settings(*args)
                ok = False
            except StopRun as e:
                ok = words in str(e)
            check(f"Refused: {args[0]} with a ${args[1]} cap" + (" and no name" if not args[2] else ""), ok)
        s = ai_budget.set_settings("economy", 0.05, "Nick")
        check("AI can be turned on only with a cap above $0", s["mode"] == "economy" and ai_budget.check("test") == "claude-haiku-5-5")
        cost = ai_budget.record("Test", "claude-haiku-5-5", types.SimpleNamespace(input_tokens=250000, output_tokens=40000))
        check("Every AI call is written to the ledger with its cost", abs(cost - 0.045) < 1e-9 and abs(ai_budget.spent_this_month() - 0.045) < 1e-9,
              f"${cost:.4f} recorded")
        try:
            ai_budget.check("test")
            ok = False
        except ai_budget.AIOff as e:
            ok = "cap is reached" in str(e)
        check("Once a call could cross the monthly cap, AI stops for the month", ok)
        led = tmp / "_firm" / "logs" / "ai-spend.csv"
        with open(led, "a", newline="") as h:
            csv.writer(h).writerow(["2020-01-01T00:00:00", "Old", "", "claude-haiku-5-5", 0, 0, "50.000000"])
        check("Only this month's spending counts toward the cap", abs(ai_budget.spent_this_month() - 0.045) < 1e-9)
        log = (tmp / "_firm" / "logs" / "activity-log.csv").read_text()
        check("Changing the AI settings is written to the audit log with the person's name", "AI settings changed" in log and "by Nick" in log)

        # ---- the test lift can never apply to the real clients folder
        os.environ["PETRA_TEST_AI"] = "1"
        petra_common.CLIENTS = ROOT / "clients"
        real_mode = ai_budget.settings().get("test", False)
        petra_common.CLIENTS = tmp
        os.environ.pop("PETRA_TEST_AI", None)
        check("The test lift is ignored in the real clients folder", real_mode is False)

        # ---- dashboard
        srv = server.make_server(8990)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        api = Client(srv.server_address[1])
        s1, st = api.get("/api/ai")
        s2, _ = api.call("POST", "/api/ai", None, headers={"Content-Type": "application/json", "Content-Length": "2"})
        s3, st2 = api.post("/api/ai", {"mode": "off", "cap": 0, "reviewer": "Nick"})
        srv.shutdown()
        check("The dashboard shows the AI switch and spending, and only this page can change it",
              s1 == 200 and "spent_this_month_usd" in st and s2 == 403 and s3 == 200 and st2["mode"] == "off")
    finally:
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} AI switch and spending tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
