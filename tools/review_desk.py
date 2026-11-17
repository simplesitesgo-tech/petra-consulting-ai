"""
Petra Consulting AI: Review Desk

Walks a person through a client's Needs Review list, one item at a time.
For each item: Approve, Edit the category, Skip, or Save and quit.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra review marias-tacos

What it saves (nothing is ever deleted, no statement is ever changed):
  * review/needs-review.csv      the decision on each item
  * review/decisions.csv         permanent record of every human decision
  * review/review-sessions.csv   who reviewed, how many items, how long (real measured time)
  * vendor-memory.json           only when you say "use this for this vendor from now on"
  * logs/activity-log.csv        every decision, with a timestamp and the reviewer's name

A human decision is a bookkeeping decision, not an approval of any payment.
"""

import csv
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from petra_common import (  # noqa: E402
    AuditLog, StopRun, client_folder, load_chart, load_client_info, no_em_dashes, pretty, to_cents,
)

AGENT = "Review Desk"
UNCATEGORIZED = "Uncategorized"
REVIEW_FIELDS = ["human_decision", "human_category", "human_note", "reviewed_by", "reviewed_at"]
DECISION_HEADER = ["decided_at", "reviewed_by", "run_id", "transaction_id", "account", "date", "description",
                   "amount", "suggested_category", "human_decision", "human_category", "human_note",
                   "remembered_for_vendor", "vendor", "seconds_spent"]
SESSION_HEADER = ["started_at", "reviewed_by", "items_decided", "items_skipped", "seconds_spent"]


def ask(prompt, valid=None):
    """Ask until the answer is one of the valid choices (case does not matter)."""
    while True:
        try:
            answer = input(prompt).strip()
        except EOFError:
            return "Q" if valid else ""
        if valid is None:
            return answer
        if answer.upper() in valid:
            return answer.upper()
        print(f"  Please type one of: {', '.join(sorted(valid))}")


def nice_date(text):
    try:
        return dt.date.fromisoformat(text).strftime("%b %-d, %Y")
    except ValueError:
        return text


def read_csv(path):
    if not path.exists():
        return [], []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames or [], list(reader)


def append_csv(path, header, row):
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerow([row.get(h, "") for h in header])


def write_review(path, header, rows):
    for field in REVIEW_FIELDS:
        if field not in header:
            header.append(field)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)  # save in one step so a crash cannot leave a half-written file


def vendor_lookup(folder, run_id):
    """Clean vendor names come from the sorter's results for the same run."""
    stamp = run_id.replace("run-", "")
    _, rows = read_csv(folder / "results" / f"transaction-sorter_{stamp}.csv")
    return {r["transaction_id"]: r.get("vendor", "") for r in rows}


def pick_category(chart_names):
    print()
    for i, name in enumerate(chart_names, 1):
        print(f"   {i:>2}. {name}")
    while True:
        answer = ask("  Type the number of the right category: ")
        if answer.isdigit() and 1 <= int(answer) <= len(chart_names):
            return chart_names[int(answer) - 1]
        print(f"  Please type a number from 1 to {len(chart_names)}.")


def run(slug):
    folder = client_folder(slug)
    info = load_client_info(folder)
    if info.get("is_fake_test_client") is not True:
        raise StopRun("The Review Desk only runs on fake test clients until the owner says otherwise in writing.")
    chart = load_chart(folder)
    chart_names = list(chart)
    review_path = folder / "review" / "needs-review.csv"
    header, rows = read_csv(review_path)
    if not rows:
        print("\nNothing to review. The Needs Review list is empty.")
        return
    pending = [r for r in rows if not r.get("human_decision") and r.get("transaction_id")]
    blocked = [r for r in rows if not r.get("transaction_id")]
    if blocked:
        print("\nSTOP: the last sorter run failed its tie-out, so there is nothing to approve yet:")
        for r in blocked:
            print(f"  {r['description']}: {r['why_it_needs_review']}")
        print("Fix the statement problem and run the sorter again.")
        return
    if not pending:
        print("\nEvery item on the Needs Review list already has a decision.")
        return

    _, sessions = read_csv(folder / "review" / "review-sessions.csv")
    last_name = sessions[-1]["reviewed_by"] if sessions else ""
    name = ask(f"\nYour name (for the audit trail){' [' + last_name + ']' if last_name else ''}: ") or last_name
    while not name:
        name = ask("Please type your name: ")

    started = dt.datetime.now()
    session_id = "review-" + started.strftime("%Y%m%d-%H%M%S")
    log = AuditLog(folder, AGENT, session_id)
    log.write("Review session started", f"reviewer {name}, {len(pending)} items waiting")
    memory_path = folder / "vendor-memory.json"
    memory = json.loads(memory_path.read_text()) if memory_path.exists() else {}
    vendors = vendor_lookup(folder, pending[0]["run_id"])

    decided = skipped = 0
    seconds_total = 0.0
    print(f"\n{info.get('client_name', slug)}: {len(pending)} items to review. "
          "Type a letter and press Enter.\n")
    for n, row in enumerate(pending, 1):
        t0 = time.perf_counter()
        print("-" * 72)
        print(f"Item {n} of {len(pending)}   {row['transaction_id']}   {nice_date(row['date'])}")
        print(f"{row['description']:<52} {pretty(to_cents(row['amount']))}")
        print(f"Suggested: {row['suggested_category']}  ({row['confidence']} confidence)")
        print(f"Why: {row['why_it_needs_review']}")
        print()
        choice = ask("[A] Approve   [E] Edit category   [S] Skip for now   [Q] Save and quit: ",
                     {"A", "E", "S", "Q"})
        if choice == "Q":
            break
        if choice == "S":
            skipped += 1
            seconds_total += time.perf_counter() - t0
            continue
        if choice == "A" and row["suggested_category"] not in chart:
            print(f"  '{row['suggested_category']}' is not a real category, so it cannot be approved. Pick the right one:")
            choice = "E"
        if choice == "A" and row["suggested_category"] == UNCATEGORIZED:
            print("  Uncategorized cannot be approved. Pick the right category:")
            choice = "E"
        if choice == "A":
            decision, category = "approved", row["suggested_category"]
        else:
            category = pick_category(chart_names)
            decision = "approved" if category == row["suggested_category"] else "changed"
        note = no_em_dashes(ask("  Note (optional, press Enter to skip): "))

        vendor = vendors.get(row["transaction_id"], "")
        remembered = "no"
        if vendor:
            print(f"  Vendor: {vendor}")
            yes = ask("  Use this category for this vendor from now on? Only say yes if this vendor is "
                      "ALWAYS this category. [Y/N]: ", {"Y", "N"})
            if yes == "Y":
                old = memory.get(vendor, {})
                memory[vendor] = {
                    "category": category,
                    "confidence": "high",
                    "source": "human",
                    "status": "active",
                    "always_review": bool(old.get("always_review")) or category == "Owner Personal (Not Business)",
                    "reason": note or f"Set by {name}",
                    "example": row["description"],
                    "first_seen": old.get("first_seen", dt.date.today().isoformat()),
                    "last_seen": dt.date.today().isoformat(),
                    "times_seen": old.get("times_seen", 1),
                    "decided_by": name,
                    "decided_at": dt.datetime.now().isoformat(timespec="seconds"),
                }
                memory_path.write_text(json.dumps(dict(sorted(memory.items())), indent=2) + "\n")
                remembered = "yes"
                log.write("Vendor memory set by human", f"{vendor} = {category} (by {name})")

        spent = time.perf_counter() - t0
        seconds_total += spent
        stamp = dt.datetime.now().isoformat(timespec="seconds")
        row.update(human_decision=decision, human_category=category, human_note=note,
                   reviewed_by=name, reviewed_at=stamp)
        write_review(review_path, header, rows)
        append_csv(folder / "review" / "decisions.csv", DECISION_HEADER, {
            "decided_at": stamp, "reviewed_by": name, "run_id": row["run_id"],
            "transaction_id": row["transaction_id"], "account": row["account"], "date": row["date"],
            "description": row["description"], "amount": row["amount"],
            "suggested_category": row["suggested_category"], "human_decision": decision,
            "human_category": category, "human_note": note, "remembered_for_vendor": remembered,
            "vendor": vendor, "seconds_spent": f"{spent:.1f}",
        })
        log.write(f"Human {decision}", f"{row['transaction_id']} | {row['description']} | {row['amount']} | "
                  f"suggested {row['suggested_category']} | final {category} | by {name}"
                  + (f" | note: {note}" if note else ""))
        decided += 1
        print(f"  Saved: {category} ({decision}).\n")

    append_csv(folder / "review" / "review-sessions.csv", SESSION_HEADER, {
        "started_at": started.isoformat(timespec="seconds"), "reviewed_by": name,
        "items_decided": decided, "items_skipped": skipped, "seconds_spent": f"{seconds_total:.1f}",
    })
    log.write("Review session ended", f"{decided} decided, {skipped} skipped, {seconds_total / 60:.1f} minutes")
    left = len([r for r in rows if not r.get("human_decision") and r.get("transaction_id")])
    print("-" * 72)
    print(f"Done. {decided} decided, {skipped} skipped, {left} still waiting. "
          f"Time spent: {seconds_total / 60:.1f} minutes.")
    if decided:
        print("Run the sorter again to apply your decisions: ./petra sort " + slug)


def main():
    if len(sys.argv) != 2:
        print("Usage: ./petra review CLIENT-FOLDER-NAME")
        sys.exit(2)
    try:
        run(sys.argv[1])
    except StopRun as e:
        print(f"\nSTOPPED: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped. Every decision made so far was already saved.")


if __name__ == "__main__":
    main()
