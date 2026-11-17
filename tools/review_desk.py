"""
Petra Consulting AI: Review Desk

Walks a person through a client's Needs Review list, one item at a time.
For each item: Approve, Edit the category, Ask the client, Skip, or Save and quit.
The dashboard uses the same rules (tools/review_core.py).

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

import datetime as dt
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from petra_common import AuditLog, StopRun, client_folder, load_chart, load_client_info, pretty, to_cents  # noqa: E402
from review_core import (  # noqa: E402
    ASKED, SESSION_HEADER, UNCATEGORIZED, append_csv, is_open, read_csv, record, vendor_lookup,
)

AGENT = "Review Desk"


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
    _, rows = read_csv(folder / "review" / "needs-review.csv")
    if not rows:
        print("\nNothing to review. The Needs Review list is empty.")
        return
    blocked = [r for r in rows if not r.get("transaction_id")]
    if blocked:
        print("\nSTOP: the last sorter run failed its tie-out, so there is nothing to approve yet:")
        for r in blocked:
            print(f"  {r['description']}: {r['why_it_needs_review']}")
        print("Fix the statement problem and run the sorter again.")
        return
    pending = [r for r in rows if is_open(r)]
    if not pending:
        print("\nEvery item on the Needs Review list already has a decision.")
        return

    _, sessions = read_csv(folder / "review" / "review-sessions.csv")
    last_name = sessions[-1]["reviewed_by"] if sessions else ""
    name = ask(f"\nYour name (for the audit trail){' [' + last_name + ']' if last_name else ''}: ") or last_name
    while not name:
        name = ask("Please type your name: ")

    started = dt.datetime.now()
    log = AuditLog(folder, AGENT, "review-" + started.strftime("%Y%m%d-%H%M%S"))
    log.write("Review session started", f"reviewer {name}, {len(pending)} items waiting")
    vendors = vendor_lookup(folder, pending[0]["run_id"])

    decided = skipped = 0
    seconds_total = 0.0
    print(f"\n{info.get('client_name', slug)}: {len(pending)} items to review. Type a letter and press Enter.\n")
    for n, row in enumerate(pending, 1):
        t0 = time.perf_counter()
        print("-" * 72)
        print(f"Item {n} of {len(pending)}   {row['transaction_id']}   {nice_date(row['date'])}")
        print(f"{row['description']:<52} {pretty(to_cents(row['amount']))}")
        print(f"Suggested: {row['suggested_category']}  ({row['confidence']} confidence)")
        print(f"Why: {row['why_it_needs_review']}")
        if row.get("human_decision") == ASKED:
            print(f"Waiting on the client since {row['reviewed_at'][:10]}" + (f": {row['human_note']}" if row.get("human_note") else ""))
        print()
        choice = ask("[A] Approve   [E] Edit category   [C] Ask the client   [S] Skip   [Q] Save and quit: ",
                     {"A", "E", "C", "S", "Q"})
        if choice == "Q":
            break
        if choice == "S" or (choice == "C" and row.get("human_decision") == ASKED):
            if choice == "C":
                print("  Already waiting on the client.")
            skipped += 1
            seconds_total += time.perf_counter() - t0
            continue
        category = None
        if choice == "A" and (row["suggested_category"] not in chart or row["suggested_category"] == UNCATEGORIZED):
            print("  Uncategorized cannot be approved. Pick the right category:" if row["suggested_category"] == UNCATEGORIZED
                  else f"  '{row['suggested_category']}' is not a real category, so it cannot be approved. Pick the right one:")
            choice = "E"
        if choice == "E":
            category = pick_category(chart_names)
        note = ask("  Question for the client: " if choice == "C" else "  Note (optional, press Enter to skip): ")
        remember = False
        vendor = vendors.get(row["transaction_id"], "")
        if choice in ("A", "E") and vendor:
            print(f"  Vendor: {vendor}")
            remember = ask("  Use this category for this vendor from now on? Only say yes if this vendor is "
                           "ALWAYS this category. [Y/N]: ", {"Y", "N"}) == "Y"
        spent = time.perf_counter() - t0
        try:
            result = record(folder, row["transaction_id"], {"A": "approve", "E": "edit", "C": "ask"}[choice], name,
                            category=category, note=note, remember=remember, seconds=spent, agent=AGENT,
                            log=log, add_session=False)
        except StopRun as e:
            print(f"  Not saved: {e}")
            continue
        seconds_total += spent
        if result["decision"] == ASKED:
            skipped += 1
            print("  Saved: waiting on the client.\n")
        else:
            decided += 1
            print(f"  Saved: {result['category']} ({result['decision']}).\n")

    append_csv(folder / "review" / "review-sessions.csv", SESSION_HEADER, {
        "started_at": started.isoformat(timespec="seconds"), "reviewed_by": name,
        "items_decided": decided, "items_skipped": skipped, "seconds_spent": f"{seconds_total:.1f}",
    })
    log.write("Review session ended", f"{decided} decided, {skipped} skipped or asked, {seconds_total / 60:.1f} minutes")
    _, rows = read_csv(folder / "review" / "needs-review.csv")
    left = len([r for r in rows if is_open(r)])
    print("-" * 72)
    print(f"Done. {decided} decided, {skipped} skipped or asked, {left} still open. Time spent: {seconds_total / 60:.1f} minutes.")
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
