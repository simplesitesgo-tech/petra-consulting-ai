"""
Petra Consulting AI: dashboard engine

A private web page that runs ONLY on this computer. It reads the client folders,
shows the agents and the Needs Review list, records review decisions (with the
same rules as the Review Desk), and can start the agents.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra dashboard
Then use the page that opens in your browser. Close the Terminal window (or press
Control + C) to stop it.

Safety:
  * Listens on 127.0.0.1 only, so no other computer or phone can reach it.
  * Refuses requests that do not come from this page (other websites cannot use it).
  * Agents keep all their own rules (fake clients only, stop on failed tie-outs).
  * Never deletes or overwrites a file. Approving is a bookkeeping decision only.
"""

import argparse
import csv
import datetime as dt
import json
import re
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "lead-agent"))
sys.path.insert(0, str(ROOT / "agents" / "master-agent"))
sys.path.insert(0, str(ROOT / "agents" / "exporter"))

import ai_budget  # noqa: E402
import client_status  # noqa: E402
import exporter  # noqa: E402
import lead_agent  # noqa: E402
import onboarding  # noqa: E402
import master_agent  # noqa: E402
import petra_common  # noqa: E402
import playbook  # noqa: E402
import review_core  # noqa: E402
from petra_common import StopRun, client_folder, load_chart, load_client_info, to_cents  # noqa: E402

AGENT_COMMANDS = {
    "import": ["tools/import_bank_files.py"],
    "sort": ["agents/transaction-sorter/sorter.py"],
    "report": ["agents/report-writer/report_writer.py"],
    "export": ["agents/exporter/exporter.py"],
}
AGENT_LOG_NAMES = {"import": "Bank Import", "sort": "Transaction Sorter", "report": "Report Writer", "export": "Exporter"}
STATIC_FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/app.css": ("app.css", "text/css; charset=utf-8"),
                "/app.js": ("app.js", "application/javascript; charset=utf-8")}
REPORT_NAME = re.compile(r"monthly-report_\d{4}-\d{2}_\d{8}-\d{6}\.html")
EXPORT_NAME = re.compile(r"(petra-books_\d{4}-\d{2}_\d{8}-\d{6}\.xlsx|quickbooks-import_\d{4}-\d{2}_\d{8}-\d{6}\.csv)")
RUNS = {}
RUNS_LOCK = threading.Lock()
SESSIONS = {}  # ongoing Lead and Master conversations, kept in memory while the dashboard runs
SESSIONS_LOCK = threading.Lock()
AI_CLIENT = None  # tests put an AI stand-in here; None means the real AI

FRIENDLY = {
    "Run started": "Starting up", "Safety checks passed": "Safety checks passed",
    "Tie-out passed": "Tying out", "Matched card payment": "Matching card payments to checking",
    "Transfer matching done": "Card payments matched", "Human decisions applied": "Applying your review decisions",
    "Vendor memory checked": "Checking vendor memory", "Asked AI to categorize new vendors": "Asking AI about new vendors",
    "AI categorization done": "AI categories received", "Final tie-out passed": "Final tie-out",
    "Categorized transaction": "Sorting transactions", "Vendor memory updated": "Updating vendor memory",
    "Results saved": "Saving results", "Run finished": "Finished",
    "Report started": "Starting the report", "Report tie-out passed": "Tying out the month",
    "Numbers calculated": "Calculating every number", "Asked AI to write the report sentences": "Asking AI to write the sentences",
    "Sentences ready": "Checking every sentence",
    "Export started": "Starting the export", "Export tie-out passed": "Tying out the month", "Export finished": "Finished", "Report saved": "Saving the report", "Report finished": "Finished",
    "Import started": "Starting the import", "Read download": "Reading bank downloads",
    "Import tie-out passed": "Tying out to the PDF balances", "Wrote statement file": "Writing statement files",
    "Kept original": "Keeping the originals", "Import finished": "Finished",
}


# ----------------------------------------------------------------- reading the folders

def clients_dir():
    return petra_common.CLIENTS


def list_clients():
    out = []
    for p in sorted(clients_dir().iterdir()):
        if p.is_dir() and not p.name.startswith("_") and (p / "client-info.json").exists():
            out.append(p.name)
    return out


def read_log(folder):
    path = folder / "logs" / "activity-log.csv"
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def latest(folder, pattern):
    files = sorted((folder / "results").glob(pattern)) if (folder / "results").exists() else []
    return files[-1] if files else None


def sorter_state(folder):
    path = latest(folder, "run-summary_*.json")
    if not path:
        return None, []
    summary = json.loads(path.read_text())
    stamp = path.stem.replace("run-summary_", "")
    _, rows = review_core.read_csv(folder / "results" / f"transaction-sorter_{stamp}.csv")
    return summary, rows


def accuracy_state(folder, run_id):
    path = latest(folder, "accuracy-report_*.json")
    if not path:
        return None
    a = json.loads(path.read_text())
    a["is_latest_run"] = a.get("run_id") == run_id
    return a


def problems_caught(rows):
    def total(test):
        hits = [r for r in rows if test(r)]
        return {"count": len(hits), "cents": sum(abs(to_cents(r["amount"])) for r in hits)}
    return {
        "duplicates": total(lambda r: "Possible duplicate charge." in r["reason"]),
        "personal": total(lambda r: r["category"] == review_core.PERSONAL),
        "refunds": total(lambda r: "Looks like a refund." in r["reason"]),
        "large": total(lambda r: "Large purchase:" in r["reason"] or "First payment to a new vendor" in r["reason"]),
        "payment_apps": total(lambda r: "Paid through a payment app." in r["reason"]),
    }


def last_run_of(log, agent_name):
    rows = [r for r in log if r["agent"] == agent_name]
    if not rows:
        return None
    run_id = rows[-1]["run_id"]
    run = [r for r in rows if r["run_id"] == run_id]
    stopped = next((r for r in run if r["action"] == "STOPPED"), None)
    return {"run_id": run_id, "at": run[-1]["timestamp"], "stopped": stopped["details"] if stopped else None}


def running_state(slug):
    with RUNS_LOCK:
        run = RUNS.get(slug)
        if not run:
            return None
        if run["proc"].poll() is None:
            return {"agent": run["agent"], "status": "running", "started": run["started"], "step": step_text(slug, run)}
        if not run.get("done"):
            run["done"] = True
            run["exit"] = run["proc"].returncode
            out = (run["proc"].stdout.read() if run["proc"].stdout else "") or ""
            run["output"] = out[-2000:]
        return {"agent": run["agent"], "status": "finished", "exit": run["exit"], "output": run.get("output", ""),
                "started": run["started"]}


def step_text(slug, run):
    log = read_log(client_folder(slug))
    name = AGENT_LOG_NAMES[run["agent"]]
    recent = [r for r in log if r["agent"] == name and r["timestamp"] >= run["started"]]
    if not recent:
        return "Starting up"
    r = recent[-1]
    text = FRIENDLY.get(r["action"], r["action"])
    if r["action"] in ("Tie-out passed", "Import tie-out passed", "Report tie-out passed", "Export tie-out passed"):
        text += " " + r["details"].split(":")[0]
    if r["action"] == "Asked AI to categorize new vendors":
        n = r["details"].split(" ")[0]
        text = f"Asking AI about {n} new vendor" + ("" if n == "1" else "s")
    return text


def client_data(slug, detail=False):
    folder = client_folder(slug)
    info = load_client_info(folder)
    summary, rows = sorter_state(folder)
    log = read_log(folder)
    _, review_rows = review_core.read_csv(folder / "review" / "needs-review.csv")
    open_rows = [r for r in review_rows if review_core.is_open(r)]
    asked = [r for r in open_rows if r.get("human_decision") == review_core.ASKED]
    acc = accuracy_state(folder, summary["run_id"]) if summary else None
    months = (summary["statements"] // 2) if summary else 0
    out = {
        "slug": slug, "name": info.get("client_name", slug), "business_type": info.get("business_type", ""),
        "location": info.get("location", ""), "fake": info.get("is_fake_test_client") is True,
        "has_run": bool(summary),
        "hours_saved": summary.get("hours_saved_estimate") if summary else None,
        "manual_hours": summary.get("manual_hours_estimate") if summary else None,
        "hours_basis": "measured" if summary and str(summary.get("review_time_basis", "")).startswith("measured") else "estimate",
        "assumptions": summary.get("assumptions") if summary else None,
        "review_minutes_per_item": summary.get("review_minutes_per_item") if summary else None,
        "transactions": summary.get("transactions") if summary else 0,
        "months": months, "seconds": summary.get("seconds") if summary else None,
        "seconds_per_month": round(summary["seconds"] / months, 1) if summary and months else None,
        "tie_out_passed": summary.get("tie_out_passed") if summary else None,
        "open_review": len(open_rows), "asked_client": len(asked),
        "accuracy": acc, "problems": problems_caught(rows) if rows else None,
        "running": running_state(slug),
    }
    st = client_status.status(folder)
    out["stage"], out["stage_number"], out["blockers"] = st["stage"], st["stage_number"], st["blockers"]
    out["latest_month"], out["report_marks"] = st["latest_month"], st["report_marks"]
    out["agents"] = agent_cards(folder, out, log, summary, open_rows, asked)
    pb = playbook.load(folder)
    out["playbook_version"] = pb["version"]
    out["changes_waiting"] = len(playbook.changes(folder, "waiting"))
    if detail:
        chart = load_chart(folder)
        twins = review_core.duplicate_twins(review_rows)
        out["categories"] = list(chart)
        out["review"] = [{
            "id": r["transaction_id"], "date": r["date"], "account": r["account"], "description": r["description"],
            "amount": r["amount"], "suggested": r["suggested_category"], "confidence": r["confidence"],
            "why": r["why_it_needs_review"], "asked": r.get("human_decision") == review_core.ASKED,
            "asked_note": r.get("human_note", ""), "safe": review_core.is_safe(r, chart, twins),
        } for r in open_rows]
        out["blocked"] = [r["why_it_needs_review"] for r in review_rows if not r.get("transaction_id")]
        out["reports"] = reports(folder)
        out["exports"] = exporter.export_state(folder)
        out["log"] = log_rows(log)
        out["playbook"] = {"version": pb["version"], "approved_by": pb.get("approved_by"), "approved_at": pb.get("approved_at"),
                           "vendor_rules": [{"vendor": v, **r} for v, r in sorted(pb["vendor_rules"].items())],
                           "thresholds": pb["thresholds"], "team": pb["team"], "open_questions": pb["open_questions"],
                           "filled": {sec: {k: v for k, v in pb[sec].items() if v} for sec in playbook.TEXT_SECTIONS}}
        out["changes"] = [{"id": c["change_id"], "text": c["text"], "reason": c["reason"], "by": c["by"], "at": c["at"]}
                          for c in playbook.changes(folder, "waiting")]
    return out


def agent_cards(folder, c, log, summary, open_rows, asked):
    running = c["running"] if c["running"] and c["running"]["status"] == "running" else None
    downloads = [p for p in (folder / "bank-files" / "downloads").rglob("*") if p.is_file() and not p.name.startswith(".")] \
        if (folder / "bank-files" / "downloads").exists() else []
    imp = last_run_of(log, "Bank Import")
    srt = last_run_of(log, "Transaction Sorter")
    rep = last_run_of(log, "Report Writer")
    report_path = latest(folder, "monthly-report_*.json")
    cards = []

    def card(key, name, role, status, says, action=None, action_label=None, detail=""):
        if running and running["agent"] == key:
            status, says = "running", "Working on it..."
        cards.append({"key": key, "name": name, "role": role, "status": status, "says": says, "action": action,
                      "action_label": action_label, "detail": detail,
                      "step": running["step"] if running and running["agent"] == key else None})

    if downloads:
        card("import", "Importer", "Reads bank downloads", "review", f"I see {len(downloads)} bank download(s) ready to import.",
             "import", "Import")
    elif imp and imp["stopped"]:
        card("import", "Importer", "Reads bank downloads", "problem", "I stopped: " + imp["stopped"], "import", "Try import again")
    elif imp:
        card("import", "Importer", "Reads bank downloads", "complete", "Every statement I imported tied out to the PDF balances.")
    else:
        card("import", "Importer", "Reads bank downloads", "idle", "No bank downloads to import yet.")

    if srt and srt["stopped"] and (not summary or srt["run_id"] != summary["run_id"]):
        card("sort", "Sorter", "Categorizes every transaction", "problem", "I stopped: " + srt["stopped"], "sort", "Run sorter")
    elif summary:
        n = summary["needs_review"]
        card("sort", "Sorter", "Categorizes every transaction", "complete",
             f"I sorted {summary['transactions']} transactions in {summary['seconds']:.1f} seconds. {n} needed a human look.",
             "sort", "Run sorter", f"Last run {summary['run_at'][:16].replace('T', ' ')}")
    else:
        card("sort", "Sorter", "Categorizes every transaction", "idle", "I have not sorted anything yet.", "sort", "Run sorter")

    if not summary:
        card("review", "Reviewer", "That is you", "idle", "Nothing to review yet.")
    elif open_rows:
        waiting = len(open_rows) - len(asked)
        extra = f" {len(asked)} waiting on the client." if asked else ""
        card("review", "Reviewer", "That is you", "review", f"{waiting} items need your decision.{extra}")
    else:
        card("review", "Reviewer", "That is you", "complete", "All caught up. Nothing waiting.")

    if rep and rep["stopped"] and (not report_path or rep["run_id"] not in report_path.read_text()):
        card("report", "Report Writer", "Writes the monthly report", "problem", "I stopped: " + rep["stopped"], "report", "Write report")
    elif report_path:
        r = json.loads(report_path.read_text())
        month = dt.date.fromisoformat(r["month"] + "-01").strftime("%B %Y")
        card("report", "Report Writer", "Writes the monthly report", "complete",
             f"I drafted the {month} report for your review.", "report", "Write report")
    else:
        card("report", "Report Writer", "Writes the monthly report", "idle", "No report yet.", "report" if summary else None,
             "Write report" if summary else None)
    exp = exporter.export_state(folder)
    exl = last_run_of(log, "Exporter")
    role = "Excel workbook and QuickBooks file"
    if exl and exl["stopped"]:
        card("export", "Exporter", role, "problem", "I stopped: " + exl["stopped"], "export", "Make files")
    elif exp and exp[0].get("workbook"):
        e = exp[0]
        month = dt.date.fromisoformat(e["month"] + "-01").strftime("%B %Y")
        if e.get("imported"):
            card("export", "Exporter", role, "complete", f"{month} was imported into QuickBooks by {e['imported']['by']}.",
                 "export", "Make files")
        elif e.get("import_file"):
            card("export", "Exporter", role, "review", f"The {month} QuickBooks file is ready for a person to import.",
                 "export", "Make files")
        else:
            card("export", "Exporter", role, "idle", f"I made the {month} workbook. No QuickBooks file yet: "
                 + (e["blockers"][0] if e.get("blockers") else ""), "export", "Make files")
    else:
        card("export", "Exporter", role, "idle", "No Excel or QuickBooks files yet.", "export" if summary else None,
             "Make files" if summary else None)
    for key, name, role in (("sales", "Sales Matcher", "Matches deposits to sales reports"),
                            ("reconcile", "Reconciliation", "Reconciles every account"),
                            ("flagger", "Problem Flagger", "Finds problems across months")):
        cards.append({"key": key, "name": name, "role": role, "status": "soon", "says": "Coming soon.",
                      "action": None, "action_label": None, "detail": "", "step": None})
    return cards


def reports(folder):
    out = []
    for p in sorted((folder / "results").glob("monthly-report_*.json"), reverse=True):
        r = json.loads(p.read_text())
        html_name = p.with_suffix(".html").name
        if not (folder / "results" / html_name).exists():
            continue
        out.append({"month": r["month"], "file": html_name, "net_profit": r["net_profit"],
                    "money_in": r["money_in"], "summary": r["summary_text"],
                    "waiting": r["items_waiting_for_review"]})
    return out


def log_rows(log, since=-1):
    rows = [{"n": i, "time": r["timestamp"], "agent": r["agent"], "action": r["action"], "details": r["details"]}
            for i, r in enumerate(log) if i > since and r["action"] != "Categorized transaction"]
    return rows[-60:]


def overview():
    clients = []
    for slug in list_clients():
        try:
            clients.append(client_data(slug))
        except StopRun:
            continue
    ran = [c for c in clients if c["has_run"]]
    acc = [c["accuracy"] for c in ran if c["accuracy"]]
    right = sum(a["right"] for a in acc)
    total = sum(a["total"] for a in acc)
    probs = {}
    for c in ran:
        for k, v in (c["problems"] or {}).items():
            p = probs.setdefault(k, {"count": 0, "cents": 0})
            p["count"] += v["count"]
            p["cents"] += v["cents"]
    spm = [c["seconds_per_month"] for c in ran if c["seconds_per_month"]]
    order = {4: 0, 2: 1, 6: 2, 3: 3, 5: 4, 1: 5, 7: 6, 8: 7}
    ranked = sorted(clients, key=lambda c: (0 if c["tie_out_passed"] is False else 1, order.get(c["stage_number"], 9),
                                             -c["open_review"]))
    first = ranked[0] if ranked else None
    master_says = ("No clients yet." if not first else
                   f"Start with {first['name']}: {first['stage'].lower()}" + (f", {first['blockers'][0]}." if first["blockers"] else "."))
    return {
        "clients": clients, "master_says": master_says, "ai": ai_budget.status(),
        "stages": [{"name": c["name"], "slug": c["slug"], "stage": c["stage"], "stage_number": c["stage_number"],
                    "blockers": c["blockers"]} for c in ranked],
        "totals": {
            "hours_saved": round(sum(c["hours_saved"] or 0 for c in ran), 1),
            "manual_hours": round(sum(c["manual_hours"] or 0 for c in ran), 1),
            "hours_basis": "measured" if ran and all(c["hours_basis"] == "measured" for c in ran) else "estimate",
            "accuracy": round(100 * right / total, 1) if total else None,
            "dangerous": sum(a["dangerous"] for a in acc), "graded_transactions": total,
            "transactions": sum(c["transactions"] for c in ran),
            "problems": probs,
            "problems_cents": sum(probs.get(k, {}).get("cents", 0) for k in ("duplicates", "personal", "refunds")),
            "seconds_per_month": round(sum(spm) / len(spm), 1) if spm else None,
            "open_review": sum(c["open_review"] for c in clients),
            "assumptions": next((c["assumptions"] for c in ran if c["assumptions"]), None),
        },
    }


# ----------------------------------------------------------------- actions

def start_agent(slug, agent):
    if agent not in AGENT_COMMANDS:
        raise StopRun("Unknown agent.")
    client_folder(slug)
    with RUNS_LOCK:
        run = RUNS.get(slug)
        if run and run["proc"].poll() is None:
            raise StopRun(f"The {AGENT_LOG_NAMES[run['agent']]} is already working on this client. One agent at a time.")
        proc = subprocess.Popen([sys.executable] + AGENT_COMMANDS[agent] + [slug], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                env=agent_env())
        RUNS[slug] = {"agent": agent, "proc": proc, "started": dt.datetime.now().isoformat(timespec="seconds")}
    return {"started": agent}


def agent_env():
    import os
    env = dict(os.environ)
    if clients_dir() != ROOT / "clients":  # tests run against a temporary copy
        env["PETRA_CLIENTS_DIR"] = str(clients_dir())
    return env


def record_error():
    """Technical details of an unexpected error go to a file for fixing, not onto the screen."""
    import traceback
    path = clients_dir() / "_firm" / "logs" / "dashboard-errors.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(f"--- {dt.datetime.now().isoformat(timespec='seconds')}\n{traceback.format_exc()}\n")


# ----------------------------------------------------------------- Lead and Master conversations

def lead_chat(slug, body, new=False):
    person = (body.get("reviewer") or "").strip()
    if not person:
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    key = ("lead", slug, person)
    with SESSIONS_LOCK:
        if new or key not in SESSIONS:
            SESSIONS[key] = {"session": lead_agent.LeadSession(slug, person, client=AI_CLIENT, defer_runs=True),
                             "lock": threading.Lock()}
        entry = SESSIONS[key]
    if new and not body.get("message"):
        return {"answer": None}
    with entry["lock"]:  # one question at a time per conversation
        return entry["session"].ask(body.get("message", ""))


def master_chat(body, new=False):
    person = (body.get("reviewer") or "").strip()
    if not person:
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    key = ("master", person)
    with SESSIONS_LOCK:
        if new or key not in SESSIONS:
            SESSIONS[key] = {"session": master_agent.MasterSession(person, client=AI_CLIENT, lead_client=AI_CLIENT,
                                                                   defer_runs=True), "lock": threading.Lock()}
        entry = SESSIONS[key]
    if new and not body.get("message"):
        return {"answer": None}
    with entry["lock"]:
        r = entry["session"].ask(body.get("message", ""))
    return r


# ----------------------------------------------------------------- onboarding a new client

ONBOARD_LOCKS = {}


def create_client(body):
    """Step 1: a new FAKE client folder. The real-data lock stays on."""
    name = " ".join(str(body.get("name", "")).split())
    if not (2 <= len(name) <= 60):
        raise StopRun("Give the client a name (2 to 60 characters).")
    if not (body.get("reviewer") or "").strip():
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    kind = body.get("business_type")
    if kind not in ("restaurant", "contractor"):
        raise StopRun("Pick a business type: restaurant or contractor.")
    from make_fake_client import slugify
    slug = slugify(name)
    if not slug or (clients_dir() / slug).exists():
        raise StopRun("A client with that name already exists. Pick a different name.")
    folder = onboarding.new_client_folder(name, kind)
    info = json.loads((folder / "client-info.json").read_text())
    info["location"] = " ".join(str(body.get("location", "")).split())[:80]
    try:
        info["employees"] = max(0, min(int(body.get("employees") or 0), 10000))
    except ValueError:
        info["employees"] = 0
    (folder / "client-info.json").write_text(json.dumps(info, indent=2) + "\n")
    petra_common.AuditLog(folder, "Dashboard", "new-client").write("Client created", f"{name} ({info['business_type']}), fake test client, by {body['reviewer']}")
    return {"slug": slug, "name": name}


def onboarding_view(folder):
    state_path = folder / "conversations" / "onboarding-state.json"
    waiting = [{"id": c["change_id"], "text": c["text"], "reason": c["reason"]} for c in playbook.changes(folder, "waiting")]
    base = {"name": load_client_info(folder).get("client_name"), "business_type": load_client_info(folder).get("business_type"),
            "playbook_version": playbook.load(folder)["version"], "changes": waiting,
            "has_statements": bool(list((folder / "bank-files").glob("checking_*.csv"))) if (folder / "bank-files").exists() else False}
    if not state_path.exists():
        return {**base, "started": False, "total": len(onboarding.questions())}
    flow = onboarding.OnboardingFlow(folder, "Dashboard", client=AI_CLIENT)
    return {**base, "started": True, **flow.state()}


def onboarding_step(folder, body):
    person = (body.get("reviewer") or "").strip()
    if not person:
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    lock = ONBOARD_LOCKS.setdefault(folder.name, threading.Lock())
    if not lock.acquire(blocking=False):
        raise StopRun("The Lead is still working on the last step. Wait a moment.")
    try:
        action = body.get("action")
        flow = onboarding.OnboardingFlow(folder, person, client=AI_CLIENT)
        if action == "answer":
            flow.answer(body.get("text", ""))
        elif action == "skip":
            flow.answer("", skip=True)
        elif action == "draft":
            flow.draft()
        elif action == "approve_all":
            playbook.decide_many(folder, [c["change_id"] for c in playbook.changes(folder, "waiting")], person)
        elif action != "start":
            raise StopRun("Unknown onboarding step.")
        return onboarding_view(folder)
    finally:
        lock.release()


def make_fake_data(folder, body):
    """For a FAKE client only: statements from the fake data generator, so the client is ready to sort."""
    info = load_client_info(folder)
    if list((folder / "bank-files").glob("checking_*.csv")):
        raise StopRun("This client already has statements.")
    kind = "contractor" if "contractor" in info.get("business_type", "").lower() else "restaurant"
    try:
        months = max(1, min(int(body.get("months") or 3), 12))
        txns = max(30, min(int(body.get("transactions") or 80 * months), 2000))
    except ValueError:
        raise StopRun("Months and transactions must be numbers.")
    today = dt.date.today().replace(day=1)
    y, m = today.year, today.month - months
    while m <= 0:
        y, m = y - 1, m + 12
    seed = sum(ord(ch) for ch in folder.name)
    cmd = [sys.executable, "tools/make_fake_client.py", "--name", info["client_name"], "--type", kind,
           "--location", info.get("location") or "Dublin, CA", "--employees", str(info.get("employees") or 6),
           "--months", str(months), "--transactions", str(txns), "--start", f"{y}-{m:02d}", "--seed", str(seed)]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=agent_env(), timeout=120)
    if p.returncode != 0:
        raise StopRun("The fake data generator stopped: " + (p.stdout + p.stderr).strip().splitlines()[-1][:200])
    petra_common.AuditLog(folder, "Dashboard", "fake-data").write("Fake statements created", f"{months} months, about {txns} transactions")
    return {"created": True, "months": months}


# ----------------------------------------------------------------- web server

class Handler(BaseHTTPRequestHandler):
    server_version = "Petra"

    def log_message(self, *args):
        pass  # keep the Terminal quiet

    def allowed_host(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else (json.dumps(body, default=str) if not isinstance(body, str) else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        self.wfile.write(data)

    def error(self, code, message):
        self.send(code, {"error": message})

    def do_GET(self):
        if not self.allowed_host():
            return self.error(403, "This dashboard only works on this computer.")
        url = urlparse(self.path)
        path = url.path
        try:
            if path in STATIC_FILES:
                name, ctype = STATIC_FILES[path]
                return self.send(200, (STATIC / name).read_bytes(), ctype)
            if path == "/api/overview":
                return self.send(200, overview())
            if path == "/api/ai":
                return self.send(200, ai_budget.status())
            m = re.fullmatch(r"/api/clients/([a-z0-9-]+)", path)
            if m:
                return self.send(200, client_data(m.group(1), detail=True))
            m = re.fullmatch(r"/api/clients/([a-z0-9-]+)/onboarding", path)
            if m:
                return self.send(200, onboarding_view(client_folder(m.group(1))))
            m = re.fullmatch(r"/api/clients/([a-z0-9-]+)/log", path)
            if m:
                since = int(parse_qs(url.query).get("since", ["-1"])[0])
                return self.send(200, {"log": log_rows(read_log(client_folder(m.group(1))), since),
                                       "running": running_state(m.group(1))})
            m = re.fullmatch(r"/api/clients/([a-z0-9-]+)/exports/([^/]+)", path)
            if m:
                folder = client_folder(m.group(1))
                f = folder / "exports" / m.group(2)
                if not EXPORT_NAME.fullmatch(m.group(2)) or not f.exists():
                    return self.error(404, "File not found.")
                ctype = "text/csv; charset=utf-8" if f.suffix == ".csv" else \
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                data = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition", f'attachment; filename="{f.name}"')
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                return self.wfile.write(data)
            m = re.fullmatch(r"/api/clients/([a-z0-9-]+)/reports/([^/]+)", path)
            if m:
                folder = client_folder(m.group(1))
                if not REPORT_NAME.fullmatch(m.group(2)) or not (folder / "results" / m.group(2)).exists():
                    return self.error(404, "Report not found.")
                return self.send(200, (folder / "results" / m.group(2)).read_bytes(), "text/html; charset=utf-8")
            return self.error(404, "Not found.")
        except StopRun as e:
            return self.error(400, str(e))
        except Exception:
            record_error()
            return self.error(500, "Something went wrong on this computer. Try again.")

    def do_POST(self):
        if not self.allowed_host():
            return self.error(403, "This dashboard only works on this computer.")
        # Other websites cannot set this header or send JSON here, so only this page can make changes.
        if self.headers.get("X-Petra-Request") != "1" or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self.error(403, "Request refused.")
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            return self.error(403, "Request refused.")
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 100_000)
            body = json.loads(self.rfile.read(length) or b"{}")
            path = urlparse(self.path).path
            if path in ("/api/master", "/api/master-new"):
                return self.send(200, master_chat(body, new=path.endswith("-new")))
            if path == "/api/clients-new":
                return self.send(200, create_client(body))
            if path == "/api/ai":
                return self.send(200, ai_budget.set_settings(body.get("mode"), body.get("cap"), body.get("reviewer", "")))
            m = re.fullmatch(r"/api/clients/([a-z0-9-]+)/(review|safe-approve|run|lead|lead-new|playbook-decision|report-mark|export-mark|onboarding|fake-data)", path)
            if not m:
                return self.error(404, "Not found.")
            slug, what = m.group(1), m.group(2)
            folder = client_folder(slug)
            if load_client_info(folder).get("is_fake_test_client") is not True:
                raise StopRun("The dashboard only changes fake test clients until the owner says otherwise in writing.")
            if what == "review":
                return self.send(200, review_core.record(
                    folder, body.get("id", ""), body.get("action", ""), body.get("reviewer", ""),
                    category=body.get("category"), note=body.get("note", ""), remember=bool(body.get("remember")),
                    seconds=float(body.get("seconds") or 0)))
            if what == "safe-approve":
                expected = set(body.get("ids") or [])
                safe = {r["transaction_id"] for r in review_core.safe_items(folder)}
                if not expected or not expected <= safe:
                    raise StopRun("The list of safe items changed. Refresh and check the list again.")
                done = []
                per = float(body.get("seconds") or 0) / max(len(expected), 1)
                for tid in sorted(expected):
                    done.append(review_core.record(folder, tid, "approve", body.get("reviewer", ""), seconds=per,
                                                   note="Approved with 'Approve all safe ones'"))
                return self.send(200, {"approved": len(done)})
            if what == "run":
                return self.send(200, start_agent(slug, body.get("agent", "")))
            if what in ("lead", "lead-new"):
                return self.send(200, lead_chat(slug, body, new=what == "lead-new"))
            if what == "playbook-decision":
                return self.send(200, playbook.decide(folder, body.get("id", ""), bool(body.get("approve")),
                                                      body.get("reviewer", ""), agent="Dashboard"))
            if what == "onboarding":
                return self.send(200, onboarding_step(folder, body))
            if what == "fake-data":
                return self.send(200, make_fake_data(folder, body))
            if what == "export-mark":
                return self.send(200, exporter.mark_imported(folder, body.get("month", ""), body.get("reviewer", "")))
            if what == "report-mark":
                client_status.mark_report(folder, body.get("month", ""), body.get("status", ""), body.get("reviewer", ""))
                return self.send(200, {"marked": body.get("status"), "month": body.get("month")})
        except StopRun as e:
            return self.error(400, str(e))
        except (ValueError, json.JSONDecodeError):
            return self.error(400, "Could not read the request.")
        except Exception:  # never drop the connection: say something went wrong, keep the details for fixing
            record_error()
            return self.error(500, "Something went wrong on this computer. Nothing was changed by this request. "
                                   "Try again, and if it keeps happening, tell Claude what you clicked.")


def make_server(port):
    for p in range(port, port + 20):
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), Handler)
        except OSError:
            continue
    raise SystemExit("Could not find a free port for the dashboard.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()
    server = make_server(args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"\nPetra Consulting AI dashboard is running at {url}")
    print("Only this computer can open it. Press Control + C (or close this window) to stop it.\n")
    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")


if __name__ == "__main__":
    main()
