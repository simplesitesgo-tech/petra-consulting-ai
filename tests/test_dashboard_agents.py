"""
Petra Consulting AI: dashboard tests for the Lead and Master Agents

Starts the dashboard against throwaway copies of two clients, with a scripted AI
stand-in, and checks the chats, playbook approvals, run requests, and report marks.
Free, no real AI, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_dashboard_agents.py
"""

import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# These tests use AI stand-ins (never the real AI). The AI gate honors this only inside a temporary test folder.
os.environ["PETRA_TEST_AI"] = "1"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "tests"))

import petra_common  # noqa: E402
import playbook  # noqa: E402
import server  # noqa: E402
from test_dashboard import Client  # noqa: E402
from test_lead_agent import Scripted, text, tool, tool_json  # noqa: E402

results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-dash-agents-"))
    for name in ("marias-tacos", "bayside-plumbing-drain"):
        shutil.copytree(ROOT / "clients" / name, tmp / name)
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    srv = server.make_server(8950)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = Client(srv.server_address[1])
    print("\nPetra Consulting AI: dashboard Lead and Master tests (scripted AI, nothing real touched)\n")
    try:
        s, c = api.get("/api/clients/marias-tacos")
        check("The client page includes its stage and playbook", s == 200 and c["stage"] and "playbook" in c and c["playbook"]["version"] == 0,
              c.get("stage"))
        s, o = api.get("/api/overview")
        check("The firm overview includes the Master's stage list and opening line",
              s == 200 and len(o["stages"]) == 2 and o["master_says"].startswith("Start with"), o["master_says"])

        # ---- Lead chat
        server.AI_CLIENT = Scripted([[tool("get_status", {})], lambda m: [text("We are at the " + tool_json(m)["stage"] + " stage.")]])
        s, r = api.post("/api/clients/marias-tacos/lead", {"message": "Where are we?", "reviewer": "Nick"})
        check("The Lead answers in the dashboard", s == 200 and "stage" in r["answer"] and r["warning"] is None, r.get("answer"))
        s, r = api.post("/api/clients/marias-tacos/lead", {"message": "Hi", "reviewer": ""})
        check("Chatting needs the person's name", s == 400)
        s, r = api.call("POST", "/api/clients/marias-tacos/lead", None, headers={"Content-Type": "application/json", "Content-Length": "2"})
        check("Other websites cannot use the chat", s == 403)
        server.AI_CLIENT = Scripted([])  # a used-up stand-in: the AI call fails
        s, r = api.post("/api/clients/marias-tacos/lead-new", {"message": "Hello?", "reviewer": "Nick"})
        check("If something unexpected breaks, the dashboard answers with a clear error instead of hanging up",
              s == 500 and "Nothing was changed" in r["error"])

        # ---- the Lead suggests; a person approves or rejects in the dashboard
        server.AI_CLIENT = Scripted([
            [tool("suggest_playbook_change", {"change": {"type": "add_vendor_rule", "vendor": "COSTCO WHSE", "category": "Food Costs"}, "reason": "Owner said so"})],
            [tool("suggest_playbook_change", {"change": {"type": "set_threshold", "field": "large_purchase_amount", "value": 8000}, "reason": "Bigger orders are normal"})],
            [text("I suggested two changes for you to approve.")]])
        s, r = api.post("/api/clients/marias-tacos/lead-new", {"message": "Remember Costco is food.", "reviewer": "Nick"})
        s2, c = api.get("/api/clients/marias-tacos")
        check("Suggested changes come back in the chat and wait on the client page",
              len(r["suggested"]) == 2 and len(c["changes"]) == 2 and c["changes_waiting"] == 2)
        ids = [x["id"] for x in c["changes"]]
        s, d = api.post("/api/clients/marias-tacos/playbook-decision", {"id": ids[0], "approve": True, "reviewer": "Nick"})
        s2, d2 = api.post("/api/clients/marias-tacos/playbook-decision", {"id": ids[1], "approve": False, "reviewer": "Nick"})
        s3, d3 = api.post("/api/clients/marias-tacos/playbook-decision", {"id": ids[0], "approve": True, "reviewer": "Nick"})
        pb = playbook.load(tmp / "marias-tacos")
        check("Approve and Reject work, and a change cannot be decided twice",
              d["status"] == "approved" and d2["status"] == "rejected" and s3 == 400 and pb["version"] == 1
              and "COSTCO WHSE" in pb["vendor_rules"] and not pb["thresholds"])

        # ---- run requests become a button, never an automatic run
        before = len(list((tmp / "marias-tacos" / "results").glob("run-summary_*.json")))
        server.AI_CLIENT = Scripted([[tool("run_agent", {"agent": "sort"})], [text("I asked you to confirm the Sorter run with the button.")]])
        s, r = api.post("/api/clients/marias-tacos/lead-new", {"message": "Run the sorter.", "reviewer": "Nick"})
        check("In the dashboard, a Lead's run request becomes a button and nothing runs by itself",
              r["run_requests"] == ["sort"] and len(list((tmp / "marias-tacos" / "results").glob("run-summary_*.json"))) == before)

        # ---- new conversation
        s, r = api.post("/api/clients/marias-tacos/lead-new", {"reviewer": "Nick"})
        check("A new conversation can be started", s == 200)

        # ---- Master chat with a hand-off
        server.AI_CLIENT = Scripted([
            [tool("hand_to_lead", {"client": "Bayside Plumbing & Drain", "question": "Was the Venmo payment resolved?"})],
            [text("Bayside's Lead says it was approved.")],
            [text("Bayside Plumbing & Drain Lead is answering that for you.")]])
        s, r = api.post("/api/master-new", {"message": "At Bayside, was the Venmo payment resolved?", "reviewer": "Nick"})
        h = (r.get("handoffs") or [{}])[0]
        check("The Master hands client questions to the right Lead in the dashboard",
              s == 200 and h.get("client_folder") == "bayside-plumbing-drain" and "approved" in h.get("answer", ""), h.get("answer"))

        # ---- report marks
        month = c["reports"][0]["month"]
        s1, _ = api.post("/api/clients/marias-tacos/report-mark", {"month": month, "status": "sent", "reviewer": "Nick"})
        s2, _ = api.post("/api/clients/marias-tacos/report-mark", {"month": month, "status": "approved", "reviewer": "Nick"})
        s3, _ = api.post("/api/clients/marias-tacos/report-mark", {"month": month, "status": "sent", "reviewer": "Nick"})
        _, c = api.get("/api/clients/marias-tacos")
        check("Reports are marked approved, then sent, only by a person",
              s1 == 400 and s2 == 200 and s3 == 200 and c["report_marks"].get(month) == "sent", f"{month}: sent")

        info = tmp / "bayside-plumbing-drain" / "client-info.json"
        info.write_text(info.read_text().replace('"is_fake_test_client": true', '"is_fake_test_client": false'))
        server.AI_CLIENT = Scripted([[text("hi")]])
        s, r = api.post("/api/clients/bayside-plumbing-drain/lead", {"message": "hi", "reviewer": "Nick"})
        check("The Lead chat refuses clients not marked as fake", s == 400)
    finally:
        server.AI_CLIENT = None
        srv.shutdown()
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} dashboard Lead and Master tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
