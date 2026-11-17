"""
Petra Consulting AI: dashboard onboarding tests

Adds a new client through the dashboard and runs the whole interview with a
scripted AI stand-in: create, answer, follow-up, skip, refuse an account number,
resume, draft (with an unsafe change refused), approve all, and create fake
statements. Free, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_onboarding_dashboard.py
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import types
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
from test_lead_agent import Scripted  # noqa: E402

results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def change(reason, **kw):
    fields = ("section", "field", "value", "vendor", "category", "note", "agent", "on", "category_type",
              "description", "rename_from", "rename_to", "text")
    return types.SimpleNamespace(reason=reason, model_dump=lambda kw=kw: {**{k: None for k in fields}, **kw, "reason": reason})


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-onboard-"))
    shutil.copytree(ROOT / "clients" / "_template", tmp / "_template")
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    srv = server.make_server(8980)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = Client(srv.server_address[1])
    clear = lambda: types.SimpleNamespace(clear=True, follow_up="")  # noqa: E731
    ai = Scripted([types.SimpleNamespace(clear=False, follow_up="Who are the main customers?")] + [clear() for _ in range(20)] + [
        types.SimpleNamespace(changes=[
            change("From question 1", type="set_text", section="profile", field="business_description", value="Bakery for walk-ins and cafes"),
            change("From question 15", type="set_threshold", field="large_purchase_amount", value="3000"),
            change("Unsafe on purpose", type="add_vendor_rule", vendor="VENMO PAYMENT", category="Food Costs"),
            change("From question 14", type="add_vendor_rule", vendor="RESTAURANT DEPOT", category="Food Costs"),
        ])])
    server.AI_CLIENT = ai
    print("\nPetra Consulting AI: dashboard onboarding tests (scripted AI, nothing real touched)\n")
    try:
        s, _ = api.post("/api/clients-new", {"name": "", "business_type": "restaurant", "reviewer": "Nick"})
        s2, _ = api.post("/api/clients-new", {"name": "Sunrise Bakery", "business_type": "bank", "reviewer": "Nick"})
        s3, _ = api.call("POST", "/api/clients-new", None, headers={"Content-Type": "application/json", "Content-Length": "2"})
        check("A client needs a name and a real business type; other websites cannot create clients", s == 400 and s2 == 400 and s3 == 403)
        s, r = api.post("/api/clients-new", {"name": "Sunrise Bakery", "business_type": "restaurant", "location": "Dublin, CA",
                                             "employees": "5", "reviewer": "Nick"})
        f = tmp / "sunrise-bakery"
        info = json.loads((f / "client-info.json").read_text()) if f.exists() else {}
        check("Add client creates a fake test client folder with its chart of accounts",
              s == 200 and r["slug"] == "sunrise-bakery" and info.get("is_fake_test_client") is True
              and (f / "chart-of-accounts.csv").exists() and info.get("location") == "Dublin, CA")
        s, _ = api.post("/api/clients-new", {"name": "Sunrise Bakery", "business_type": "restaurant", "reviewer": "Nick"})
        check("The same client cannot be created twice", s == 400)

        s, o = api.get("/api/clients/sunrise-bakery/onboarding")
        check("Before starting, the interview shows 22 questions", s == 200 and o["started"] is False and o["total"] == 22)
        s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "start", "reviewer": "Nick"})
        check("Starting shows the first question", o["started"] and o["current"]["n"] == 1, o["current"]["text"][:60])

        s, r = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "answer", "text": "Account 123456789012", "reviewer": "Nick"})
        s2, o = api.get("/api/clients/sunrise-bakery/onboarding")
        check("An answer with an account number is refused, not saved, and not sent to the AI",
              s == 400 and "account number" in r["error"] and o["answered"] == 0 and "123456789012" not in " ".join(ai.sent))

        s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "answer", "text": "We sell bread", "reviewer": "Nick"})
        check("An unclear answer gets one follow-up question", o["current"]["kind"] == "follow_up", o["current"]["text"])
        s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "answer", "text": "Walk-ins and two cafes", "reviewer": "Nick"})
        s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "skip", "reviewer": "Nick"})
        check("After the follow-up the interview moves on, and Skip works", o["answered"] == 2 and o["current"]["n"] == 3)

        s, again = api.get("/api/clients/sunrise-bakery/onboarding")
        check("Closing and reopening picks up where you left off", again["answered"] == 2 and again["current"]["n"] == 3)

        for n in range(3, 23):
            s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "answer", "text": f"Answer {n}", "reviewer": "Nick"})
        check("All 22 questions can be answered", o["done"] and o["answered"] == 22 and not o["drafted"])

        s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "draft", "reviewer": "Nick"})
        check("Drafting suggests changes; an unsafe one is refused by code",
              s == 200 and o["drafted"] and len(o["changes"]) == 3 and len(o["refused"]) == 1 and "Payment apps" in o["refused"][0]["why"],
              f"{len(o['changes'])} suggested, {len(o['refused'])} refused")
        s, _ = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "draft", "reviewer": "Nick"})
        check("The playbook cannot be drafted twice", s == 400)
        check("Nothing takes effect before approval", playbook.load(f)["version"] == 0)
        s, o = api.post("/api/clients/sunrise-bakery/onboarding", {"action": "approve_all", "reviewer": "Nick"})
        pb = playbook.load(f)
        check("Approve all remaining approves every change that passed the safety floor, as one new playbook version",
              s == 200 and not o["changes"] and pb["version"] == 1 and pb["thresholds"]["large_purchase_amount"] == 3000
              and "RESTAURANT DEPOT" in pb["vendor_rules"] and "VENMO PAYMENT" not in pb["vendor_rules"])

        s, r = api.post("/api/clients/sunrise-bakery/fake-data", {"months": "2", "transactions": "120"})
        s2, o = api.get("/api/clients/sunrise-bakery/onboarding")
        check("Create fake statements makes the client ready to sort", s == 200 and o["has_statements"]
              and len(list((f / "bank-files").glob("checking_*.csv"))) == 2)
        s, _ = api.post("/api/clients/sunrise-bakery/fake-data", {"months": "2"})
        check("Statements cannot be created twice", s == 400)
        s, c = api.get("/api/clients/sunrise-bakery")
        check("The new client appears in the dashboard with its playbook", s == 200 and c["playbook_version"] == 1)
        log = (f / "logs" / "activity-log.csv").read_text()
        check("Every step is in the audit log", all(w in log for w in ("Client created", "Onboarding started", "Playbook drafted",
                                                                        "Playbook changes approved together", "Fake statements created")))
    finally:
        server.AI_CLIENT = None
        srv.shutdown()
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} dashboard onboarding tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
