"""
Petra Consulting AI: Master Agent tests

A scripted AI stand-in plays the Master and a Lead on throwaway copies of two
clients. Proves the Master sees status only, hands client details to the right
Lead without seeing the answer, cannot run agents, passes the numbers check, and
that only a person can mark reports approved or sent. Free, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_master_agent.py
"""

import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# These tests use AI stand-ins (never the real AI). The AI gate honors this only inside a temporary test folder.
os.environ["PETRA_TEST_AI"] = "1"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "lead-agent"))
sys.path.insert(0, str(ROOT / "agents" / "master-agent"))
sys.path.insert(0, str(ROOT / "tests"))

import client_status  # noqa: E402
import master_agent  # noqa: E402
import petra_common  # noqa: E402
from petra_common import StopRun  # noqa: E402
from test_lead_agent import Scripted, text, tool, tool_json  # noqa: E402

results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-master-"))
    for name in ("marias-tacos", "bayside-plumbing-drain"):
        shutil.copytree(ROOT / "clients" / name, tmp / name)
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    print("\nPetra Consulting AI: Master Agent tests (scripted AI stand-in, nothing real touched)\n")
    try:
        try:
            master_agent.MasterSession("", client=Scripted([]))
            ok = False
        except StopRun:
            ok = True
        check("A conversation needs the person's name", ok)

        # ---- status only
        fs = master_agent.firm_status()
        blob = json.dumps(fs)
        check("Firm status covers every client", len(fs) == 2)
        check("Firm status has no transactions, vendors, or descriptions",
              "SYSCO" not in blob and "description" not in blob and "COSTCO" not in blob and "AMZN" not in blob)
        for c in fs:
            folder = tmp / c["client_folder"]
            check(f"{c['name']}: stage matches the shared status calculator",
                  c["stage"] == client_status.status(folder)["stage"], c["stage"])

        # ---- a firm question answered from status
        ai = Scripted([[tool("get_firm_status", {})],
                       lambda c: [text("Waiting for an accountant: " + ", ".join(
                           f"{x['name']} ({x['items_waiting_for_accountant']})" for x in tool_json(c)["clients"]) + ".")]])
        m = master_agent.MasterSession("Nick", client=ai)
        r = m.ask("Who has items waiting for review?")
        check("Firm questions are answered from code status, with no numbers warning",
              r["warning"] is None and all(x["name"] in r["answer"] for x in fs), r["answer"])

        # ---- invented numbers are caught
        ai = Scripted([[text("The firm saved 999 hours this year.")], [text("The firm saved 999 hours, truly.")]])
        r = master_agent.MasterSession("Nick", client=ai).ask("How many hours did we save?")
        check("An invented number gets a warning", r["warning"] == master_agent.UNVERIFIED_WARNING)

        # ---- the Master cannot run agents
        ai = Scripted([[tool("run_agent", {"agent": "sort"})], lambda c: [text("I can't run agents. " + tool_json(c)["error"][:40])]])
        before = len(list((tmp / "marias-tacos" / "results").glob("run-summary_*.json")))
        r = master_agent.MasterSession("Nick", client=ai).ask("Run the sorter for Maria's Tacos.")
        check("The Master has no way to run agents", "No tool called run_agent" in r["answer"]
              and len(list((tmp / "marias-tacos" / "results").glob("run-summary_*.json"))) == before)

        # ---- handing a client question to that client's Lead
        delivered = []
        secret = "The Sysco total is a secret only the Lead should say."
        master_ai = Scripted([[tool("hand_to_lead", {"client": "Maria's Tacos", "question": "How much went to Sysco?"})],
                              [text("Maria's Tacos Lead is answering that for you.")]])
        lead_ai = Scripted([[text(secret)]])
        m = master_agent.MasterSession("Nick", on_lead_answer=lambda n, res: delivered.append((n, res["answer"])),
                                       client=master_ai, lead_client=lead_ai)
        r = m.ask("How much did Maria's Tacos spend at Sysco?")
        check("Client details go to that client's Lead, and its answer goes straight to the person",
              delivered and delivered[0][0] == "Maria's Tacos" and delivered[0][1] == secret, delivered[0][0] if delivered else "")
        check("The Master never sees the Lead's answer", secret not in " ".join(master_ai.sent) and secret not in r["answer"])
        ai = Scripted([[tool("hand_to_lead", {"client": "Nobody's Diner", "question": "hi"})],
                       lambda c: [text("I couldn't find that client. Clients: " + ", ".join(tool_json(c)["clients"]))]])
        r = master_agent.MasterSession("Nick", client=ai).ask("Ask Nobody's Diner's Lead something.")
        check("An unknown client name is caught and the real clients are listed", "Maria's Tacos" in r["answer"])

        # ---- only a person marks reports
        f = tmp / "marias-tacos"
        month = sorted(p.name.split("_")[1] for p in (f / "results").glob("monthly-report_*.json"))[-1]
        try:
            client_status.mark_report(f, month, "sent", "Nick")
            ok = False
        except StopRun:
            ok = True
        check("A report cannot be marked sent before an accountant approves it", ok)
        try:
            client_status.mark_report(f, month, "approved", "")
            ok = False
        except StopRun:
            ok = True
        check("Marking a report needs the person's name", ok)
        client_status.mark_report(f, month, "approved", "Nick")
        a = client_status.status(f)["report_marks"].get(month)
        client_status.mark_report(f, month, "sent", "Nick")
        b = client_status.status(f)["report_marks"].get(month)
        check("Approved, then sent, is recorded for that month", a == "approved" and b == "sent", f"{month}: {a}, then {b}")

        firm = tmp / "_firm"
        log = (firm / "logs" / "activity-log.csv").read_text()
        check("Master conversations are saved and logged in the firm folder",
              list((firm / "conversations").glob("master-*.jsonl")) and "Handed a question to a Lead Agent" in log)
        check("The firm folder is not treated as a client", all(c["client_folder"] != "_firm" for c in master_agent.firm_status()))
    finally:
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} Master Agent tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
