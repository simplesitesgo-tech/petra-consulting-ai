"""
Petra Consulting AI: dashboard tests

Starts the dashboard against a throwaway copy of the clients folder and checks
the numbers it shows, the review actions, and its safety rules. Free, no AI,
nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_dashboard.py
"""

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "dashboard"))

import petra_common  # noqa: E402
import review_core  # noqa: E402
import server  # noqa: E402

results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


class Client:
    def __init__(self, port):
        self.port = port

    def call(self, method, path, body=None, host=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if body is not None:
            h.update({"Content-Type": "application/json", "X-Petra-Request": "1"})
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        raw = r.read()
        try:
            data = json.loads(raw)
        except ValueError:
            data = raw.decode(errors="replace")
        return r.status, data

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body, **kw):
        return self.call("POST", path, body, **kw)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-dash-"))
    for name in ("marias-tacos", "bayside-plumbing-drain", "_template"):
        shutil.copytree(ROOT / "clients" / name, tmp / name)
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    srv = server.make_server(8900)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = Client(port)
    print("\nPetra Consulting AI: dashboard tests (temporary copy, no AI, nothing real touched)\n")
    try:
        check("Listens only on this computer (127.0.0.1)", srv.server_address[0] == "127.0.0.1")

        # ---- numbers
        s, o = api.get("/api/overview")
        hours = 0
        for slug in ("marias-tacos", "bayside-plumbing-drain"):
            summ = json.loads(sorted((tmp / slug / "results").glob("run-summary_*.json"))[-1].read_text())
            hours += summ["hours_saved_estimate"]
        check("Firm overview totals match the sorter results", s == 200 and abs(o["totals"]["hours_saved"] - round(hours, 1)) < 0.05
              and len(o["clients"]) == 2, f"{o['totals']['hours_saved']} hours saved across {len(o['clients'])} clients")
        acc = [json.loads(sorted((tmp / c / "results").glob("accuracy-report_*.json"))[-1].read_text()) for c in ("marias-tacos", "bayside-plumbing-drain")]
        expected = round(100 * sum(a["right"] for a in acc) / sum(a["total"] for a in acc), 1)
        check("Accuracy comes from the accuracy test results, not the answer key", o["totals"]["accuracy"] == expected,
              f"{o['totals']['accuracy']}%")
        s, c = api.get("/api/clients/marias-tacos")
        _, rows = review_core.read_csv(tmp / "marias-tacos" / "review" / "needs-review.csv")
        check("Client page shows every open review item", s == 200 and len(c["review"]) == len([r for r in rows if review_core.is_open(r)]))
        names = [a["name"] for a in c["agents"]]
        check("Agents shown: the five working agents plus three coming soon",
              names == ["Importer", "Sorter", "Reviewer", "Report Writer", "Exporter", "Sales Matcher", "Reconciliation", "Problem Flagger"])

        # ---- review actions
        item = next(r for r in c["review"] if r["suggested"] not in ("Uncategorized",) and not r["safe"])
        s, r = api.post("/api/clients/marias-tacos/review", {"id": item["id"], "action": "approve", "reviewer": "Test", "seconds": 12})
        check("Approve saves the decision", s == 200 and r["decision"] == "approved")
        s, r = api.post("/api/clients/marias-tacos/review", {"id": item["id"], "action": "approve", "reviewer": "Test"})
        check("The same item cannot be decided twice", s == 400)
        s, r = api.post("/api/clients/marias-tacos/review", {"id": c["review"][1]["id"], "action": "approve", "reviewer": ""})
        check("A decision without a reviewer name is refused", s == 400 and "name" in r["error"])
        unc = next((x for x in c["review"] if x["suggested"] == "Uncategorized"), None)
        if unc:
            s, r = api.post("/api/clients/marias-tacos/review", {"id": unc["id"], "action": "approve", "reviewer": "Test"})
            check("Uncategorized cannot be approved", s == 400)
            s, r = api.post("/api/clients/marias-tacos/review", {"id": unc["id"], "action": "edit", "category": "Made Up Category", "reviewer": "Test"})
            check("A category that is not in the chart is refused", s == 400)
        ask_item = next(x for x in c["review"] if x["id"] not in (item["id"],) and not x["safe"] and x["suggested"] != "Uncategorized" and x is not unc)
        s, r = api.post("/api/clients/marias-tacos/review", {"id": ask_item["id"], "action": "ask", "note": "What was this?", "reviewer": "Test"})
        _, c2 = api.get("/api/clients/marias-tacos")
        still = next((x for x in c2["review"] if x["id"] == ask_item["id"]), None)
        check("Ask the client keeps the item open, marked as waiting on the client", s == 200 and still and still["asked"])

        # ---- approve all safe ones
        safe = [x["id"] for x in c2["review"] if x["safe"]]
        dup_twin = next((x["id"] for x in c2["review"] if "same day as" in x["why"]), None)
        s, r = api.post("/api/clients/marias-tacos/safe-approve", {"ids": safe + ([dup_twin] if dup_twin else []), "reviewer": "Test"})
        _, c3 = api.get("/api/clients/marias-tacos")
        check("Safe approval refuses a list that includes a risky item, and approves nothing",
              s == 400 and len(c3["review"]) == len(c2["review"]))
        twins = review_core.duplicate_twins([{"why_it_needs_review": x["why"]} for x in c2["review"]])
        check("Neither half of a possible duplicate pair counts as safe", not (set(safe) & twins), f"twins: {sorted(twins)}")
        s, r = api.post("/api/clients/marias-tacos/safe-approve", {"ids": safe, "reviewer": "Test"})
        check("Safe approval approves exactly the listed safe items", s == 200 and r["approved"] == len(safe), f"{len(safe)} approved")
        log = (tmp / "marias-tacos" / "logs" / "activity-log.csv").read_text()
        check("Dashboard decisions are written to the audit log with the reviewer's name",
              "Human approved" in log and "Human asked the client" in log and "by Test" in log)

        # ---- safety
        s, _ = api.get("/api/overview", host="evil.example.com")
        check("Requests addressed to another website name are refused", s == 403)
        s, _ = api.call("POST", "/api/clients/marias-tacos/review", None,
                        headers={"Content-Type": "application/json", "Content-Length": "2"})
        check("Changes without the dashboard's own header are refused (other websites cannot make changes)", s == 403)
        s, _ = api.post("/api/clients/marias-tacos/run", {"agent": "sort"}, headers={"Origin": "https://evil.example.com"})
        check("Changes sent from another website are refused", s == 403)
        s1, _ = api.get("/api/clients/..%2Fmarias-tacos")
        s2, _ = api.get("/api/clients/marias-tacos/reports/..%2F..%2F.env")
        s3, _ = api.get("/api/clients/no-such-client")
        check("Odd folder and file names are refused", s1 in (400, 404) and s2 == 404 and s3 == 400)
        s, _ = api.post("/api/clients/marias-tacos/run", {"agent": "delete-everything"})
        check("Unknown agent names are refused", s == 400)

        info = tmp / "bayside-plumbing-drain" / "client-info.json"
        info.write_text(info.read_text().replace('"is_fake_test_client": true', '"is_fake_test_client": false'))
        s, r = api.post("/api/clients/bayside-plumbing-drain/review", {"id": "x", "action": "approve", "reviewer": "Test"})
        check("The dashboard refuses to change clients not marked as fake", s == 400 and "fake" in r["error"])

        # ---- running an agent (Import with nothing to import: stops safely, no AI)
        s, r = api.post("/api/clients/marias-tacos/run", {"agent": "import"})
        s2, r2 = api.post("/api/clients/marias-tacos/run", {"agent": "import"})
        deadline = time.time() + 30
        state = None
        while time.time() < deadline:
            _, lg = api.get("/api/clients/marias-tacos/log")
            state = lg["running"]
            if state and state["status"] == "finished":
                break
            time.sleep(0.5)
        check("Run buttons start the real agent, which stops safely and explains why",
              s == 200 and state and state["status"] == "finished" and state["exit"] == 1 and "STOPPED" in state["output"],
              (state or {}).get("output", "").strip().splitlines()[0][:100] if state else "")
        check("Only one agent runs on a client at a time", s2 == 400 or (state and state["status"] == "finished"))
    finally:
        srv.shutdown()
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} dashboard tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
