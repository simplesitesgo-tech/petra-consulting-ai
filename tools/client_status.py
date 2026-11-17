"""
Petra Consulting AI: where is each client in the monthly process?

Calculated by code only (never AI). Used by the Lead Agents, the Master Agent,
and the dashboard, so they always agree.

Stages (from agents/master-agent/INSTRUCTIONS.md, to be adjusted once the
firm's real monthly steps are known):
  1 Waiting on statements   2 Imported   3 Sorted   4 In review   5 Waiting on client
  6 Report drafted          7 Approved by accountant              8 Sent to client
"""

import csv
import datetime as dt
import json

from petra_common import load_client_info, read_all_statements, StopRun

STAGES = {1: "Waiting on statements", 2: "Imported", 3: "Sorted", 4: "In review", 5: "Waiting on client",
          6: "Report drafted", 7: "Approved by accountant", 8: "Sent to client"}
REPORT_STATUS_HEADER = ["month", "status", "by", "at"]


def _csv(path):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _n(count, word):
    """'1 item', '16 items': reads naturally on screen and out loud."""
    return f"{count} {word}{'' if count == 1 else 's'}"


def report_status(folder):
    """Latest human mark (approved or sent) for each report month."""
    out = {}
    for r in _csv(folder / "review" / "report-status.csv"):
        out[r["month"]] = r
    return out


def mark_report(folder, month, status, by):
    """Only a person marks a report approved or sent. Petra AI never sends anything."""
    from petra_common import AuditLog
    if status not in ("approved", "sent"):
        raise StopRun("A report can only be marked approved or sent.")
    if not (by or "").strip():
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    if not list((folder / "results").glob(f"monthly-report_{month}_*.json")):
        raise StopRun(f"There is no report for {month} yet.")
    current = report_status(folder).get(month, {}).get("status")
    if status == "sent" and current != "approved":
        raise StopRun("Mark the report approved by an accountant before marking it sent.")
    path = folder / "review" / "report-status.csv"
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(REPORT_STATUS_HEADER)
        w.writerow([month, status, by, dt.datetime.now().isoformat(timespec="seconds")])
    AuditLog(folder, "Dashboard", "report-" + month).write(f"Report marked {status}", f"{month} by {by}")


def main():
    """./petra mark CLIENT MONTH approved|sent  (a person marks a report; Petra AI never sends anything)"""
    import sys
    from petra_common import client_folder
    if len(sys.argv) != 4:
        print("Usage: ./petra mark CLIENT YYYY-MM approved|sent")
        sys.exit(2)
    try:
        folder = client_folder(sys.argv[1])
        if load_client_info(folder).get("is_fake_test_client") is not True:
            raise StopRun("Only fake test clients for now.")
        name = input("Your name (for the audit trail): ").strip()
        mark_report(folder, sys.argv[2], sys.argv[3], name)
        print(f"Marked the {sys.argv[2]} report {sys.argv[3]}. Stage is now: {status(folder)['stage']}.")
    except StopRun as e:
        print(f"STOPPED: {e}")
        sys.exit(1)


def status(folder):
    """Everything a Lead or the Master needs to know about where this client stands. No transactions."""
    info = load_client_info(folder)
    summaries = sorted((folder / "results").glob("run-summary_*.json")) if (folder / "results").exists() else []
    summary = json.loads(summaries[-1].read_text()) if summaries else None
    try:
        periods = sorted({s["period"] for s in read_all_statements(folder)})
    except StopRun:
        periods = []
    downloads = [p for p in (folder / "bank-files" / "downloads").rglob("*") if p.is_file() and not p.name.startswith(".")] \
        if (folder / "bank-files" / "downloads").exists() else []
    review = _csv(folder / "review" / "needs-review.csv")
    open_items = [r for r in review if r.get("transaction_id") and r.get("human_decision", "") in ("", "asked client")]
    asked = [r for r in open_items if r.get("human_decision") == "asked client"]
    blocked = [r for r in review if not r.get("transaction_id")]
    reports = sorted((folder / "results").glob("monthly-report_*.json")) if (folder / "results").exists() else []
    report_months = sorted({p.name.split("_")[1] for p in reports})
    marks = report_status(folder)

    latest = periods[-1] if periods else None
    sorted_months = set()
    if summary:
        stamp = summaries[-1].stem.replace("run-summary_", "")
        for r in _csv(folder / "results" / f"transaction-sorter_{stamp}.csv"):
            sorted_months.add(r["transaction_id"].rsplit("-", 1)[0][-7:])

    blockers = []
    if not periods:
        stage = 1
    elif latest not in sorted_months or blocked:
        stage = 2
    elif len(open_items) > len(asked):
        stage = 4
    elif asked:
        stage = 5
    elif latest not in report_months:
        stage = 3
    else:
        mark = marks.get(latest, {}).get("status")
        stage = 8 if mark == "sent" else 7 if mark == "approved" else 6
    if downloads:
        blockers.append(f"{_n(len(downloads), 'bank download')} waiting to be imported")
    if blocked:
        blockers.append("The last sorter run stopped on a failed tie-out")
    elif stage == 2:
        blockers.append(f"Statements through {latest} are ready for the Sorter")
    if stage == 4:
        blockers.append(f"{_n(len(open_items) - len(asked), 'item')} waiting for an accountant")
    if asked:
        blockers.append(f"{_n(len(asked), 'question')} waiting on the client")
    if stage == 3:
        blockers.append(f"No report yet for {latest}")
    if stage == 6:
        blockers.append(f"The {latest} report is waiting for accountant review")

    # QuickBooks: a person imports the Exporter's file and marks the month (agents never touch QuickBooks)
    imported = {r["month"]: r for r in _csv(folder / "exports" / "quickbooks-imports.csv")}
    ready_files = sorted((folder / "exports").glob(f"quickbooks-import_{latest}_*.csv")) if latest and (folder / "exports").exists() else []
    if stage >= 6 and latest not in imported:
        blockers.append(f"The {latest} QuickBooks file is ready for a person to import" if ready_files
                        else f"No QuickBooks file yet for {latest} (run the Exporter)")

    log = _csv(folder / "logs" / "activity-log.csv")
    last_activity = log[-1]["timestamp"] if log else None
    days_quiet = (dt.datetime.now() - dt.datetime.fromisoformat(last_activity)).days if last_activity else None

    return {
        "client_folder": folder.name, "last_activity": last_activity, "days_since_last_activity": days_quiet, "name": info.get("client_name", folder.name),
        "business_type": info.get("business_type", ""), "fake": info.get("is_fake_test_client") is True,
        "stage_number": stage, "stage": STAGES[stage], "latest_month": latest, "months": periods,
        "blockers": blockers, "items_waiting_for_accountant": len(open_items) - len(asked),
        "items_waiting_on_client": len(asked), "downloads_waiting": len(downloads),
        "last_sorter_run": summary["run_at"] if summary else None,
        "tie_out_passed": summary.get("tie_out_passed") if summary else None,
        "transactions_sorted": summary.get("transactions") if summary else 0,
        "hours_saved_estimate": summary.get("hours_saved_estimate") if summary else None,
        "report_months": report_months,
        "report_marks": {m: v["status"] for m, v in marks.items()},
        "quickbooks_imported_months": sorted(imported),
        "quickbooks_file_ready": bool(ready_files) and latest not in imported,
    }


if __name__ == "__main__":
    main()
