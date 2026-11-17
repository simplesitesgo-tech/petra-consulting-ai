"""
Petra Consulting AI: shared review logic

One place that records a human decision on a Needs Review item, used by both
the Review Desk (Terminal) and the dashboard, so the rules can never drift apart.

Decisions:
  approved      agree with the suggested category
  changed       a different category from the chart of accounts
  asked client  a question for the client; the item stays waiting until answered

A human decision is a bookkeeping decision, not an approval of any payment.
"""

import csv
import datetime as dt
import json
import re

from petra_common import AuditLog, StopRun, load_chart, no_em_dashes

UNCATEGORIZED = "Uncategorized"
PERSONAL = "Owner Personal (Not Business)"
ASKED = "asked client"
REVIEW_FIELDS = ["human_decision", "human_category", "human_note", "reviewed_by", "reviewed_at"]
DECISION_HEADER = ["decided_at", "reviewed_by", "run_id", "transaction_id", "account", "date", "description",
                   "amount", "suggested_category", "human_decision", "human_category", "human_note",
                   "remembered_for_vendor", "vendor", "seconds_spent"]
SESSION_HEADER = ["started_at", "reviewed_by", "items_decided", "items_skipped", "seconds_spent"]

# Reasons that always need a real look. "Approve all safe ones" never touches these.
RISK_PHRASES = ("Possible duplicate charge.", "Looks like a refund.", "Paid through a payment app.",
                "Large purchase:", "First payment to a new vendor", "Always reviewed", "Possible personal purchase.",
                "Much larger than usual", "category is income", "no matching payment", "Tie-out",
                "not in the chart", "did not return", "Waiting on the client")


def read_csv(path):
    if not path.exists():
        return [], []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def append_csv(path, header, row):
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerow([row.get(h, "") for h in header])


def save_review(path, header, rows):
    for field in REVIEW_FIELDS:
        if field not in header:
            header.append(field)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)  # one step, so a crash cannot leave a half-written file


def is_open(row):
    """Still needs a human: no decision yet, or asked the client and waiting."""
    return bool(row.get("transaction_id")) and row.get("human_decision", "") in ("", ASKED)


def vendor_lookup(folder, run_id):
    stamp = run_id.replace("run-", "")
    _, rows = read_csv(folder / "results" / f"transaction-sorter_{stamp}.csv")
    return {r["transaction_id"]: r.get("vendor", "") for r in rows}


def duplicate_twins(rows):
    """IDs named in another item's 'same day as ...' duplicate reason: the first charge of a possible duplicate pair."""
    twins = set()
    for r in rows:
        twins.update(re.findall(r"same day as ([a-z]+-\d{4}-\d{2}-\d{3})", r.get("why_it_needs_review", "")))
    return twins


def is_safe(row, chart, twins=frozenset()):
    """Safe = the ONLY reason for review was low confidence on a real, non-personal category,
    and it is not one half of a possible duplicate pair."""
    reason = row.get("why_it_needs_review", "")
    cat = row.get("suggested_category", "")
    return (is_open(row) and row.get("human_decision", "") == "" and reason.startswith("Low confidence:")
            and cat in chart and cat not in (UNCATEGORIZED, PERSONAL)
            and row.get("transaction_id") not in twins
            and not any(p in reason for p in RISK_PHRASES))


def safe_items(folder):
    _, rows = read_csv(folder / "review" / "needs-review.csv")
    chart = load_chart(folder)
    twins = duplicate_twins(rows)
    return [r for r in rows if is_safe(r, chart, twins)]


def record(folder, transaction_id, action, reviewer, category=None, note="", remember=False,
           seconds=0.0, agent="Dashboard", log=None, add_session=True):
    """
    Records one human decision. action: approve, edit, or ask.
    Raises StopRun with a plain English message if anything is not allowed.
    """
    reviewer = (reviewer or "").strip()
    if not reviewer:
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    chart = load_chart(folder)
    review_path = folder / "review" / "needs-review.csv"
    header, rows = read_csv(review_path)
    row = next((r for r in rows if r.get("transaction_id") == transaction_id), None)
    if row is None:
        raise StopRun(f"{transaction_id} is not on the Needs Review list.")
    if not is_open(row):
        raise StopRun(f"{transaction_id} already has a decision ({row['human_decision']}).")
    suggested = row["suggested_category"]
    if action == "approve":
        if suggested not in chart or suggested == UNCATEGORIZED:
            raise StopRun("This item has no real suggested category to approve. Use Edit to pick one.")
        decision, final = "approved", suggested
    elif action == "edit":
        if category not in chart:
            raise StopRun("Pick a category from the chart of accounts.")
        decision = "approved" if category == suggested else "changed"
        final = category
    elif action == "ask":
        decision, final, remember = ASKED, suggested, False
    else:
        raise StopRun(f"Unknown action: {action}")
    note = no_em_dashes((note or "").strip())[:500]
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    log = log or AuditLog(folder, agent, "review-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))

    vendor = vendor_lookup(folder, row["run_id"]).get(transaction_id, "")
    remembered = "no"
    if remember and vendor:
        memory_path = folder / "vendor-memory.json"
        memory = json.loads(memory_path.read_text()) if memory_path.exists() else {}
        old = memory.get(vendor, {})
        memory[vendor] = {
            "category": final, "confidence": "high", "source": "human", "status": "active",
            "always_review": bool(old.get("always_review")) or final == PERSONAL,
            "reason": note or f"Set by {reviewer}", "example": row["description"],
            "first_seen": old.get("first_seen", dt.date.today().isoformat()),
            "last_seen": dt.date.today().isoformat(), "times_seen": old.get("times_seen", 1),
            "decided_by": reviewer, "decided_at": stamp,
        }
        memory_path.write_text(json.dumps(dict(sorted(memory.items())), indent=2) + "\n")
        remembered = "yes"
        log.write("Vendor memory set by human", f"{vendor} = {final} (by {reviewer})")

    row.update(human_decision=decision, human_category=final, human_note=note, reviewed_by=reviewer, reviewed_at=stamp)
    save_review(review_path, header, rows)
    append_csv(folder / "review" / "decisions.csv", DECISION_HEADER, {
        "decided_at": stamp, "reviewed_by": reviewer, "run_id": row["run_id"], "transaction_id": transaction_id,
        "account": row["account"], "date": row["date"], "description": row["description"], "amount": row["amount"],
        "suggested_category": suggested, "human_decision": decision, "human_category": final, "human_note": note,
        "remembered_for_vendor": remembered, "vendor": vendor, "seconds_spent": f"{float(seconds or 0):.1f}",
    })
    if add_session and decision != ASKED:
        append_csv(folder / "review" / "review-sessions.csv", SESSION_HEADER, {
            "started_at": stamp, "reviewed_by": reviewer, "items_decided": 1, "items_skipped": 0,
            "seconds_spent": f"{min(float(seconds or 0), 600):.1f}",
        })
    word = {"approved": "Human approved", "changed": "Human changed", ASKED: "Human asked the client"}[decision]
    log.write(word, f"{transaction_id} | {row['description']} | {row['amount']} | suggested {suggested} | "
                    f"final {final} | by {reviewer}" + (f" | note: {note}" if note else ""))
    return {"transaction_id": transaction_id, "decision": decision, "category": final, "remembered": remembered}
