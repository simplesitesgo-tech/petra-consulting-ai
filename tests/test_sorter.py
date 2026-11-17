"""
Petra Consulting AI: Transaction Sorter accuracy test

Grades a Transaction Sorter run against the client's answer key. This is the
ONLY code allowed to read the answer key. It works on fake test clients only.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_sorter.py marias-tacos

It grades the most recent sorter run. If there is an earlier run, it also
shows a side by side comparison with it. To grade a specific run, add its
time stamp:  python3 tests/test_sorter.py marias-tacos 20261116-183209
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from petra_common import StopRun, client_folder, load_client_info, no_em_dashes  # noqa: E402

PASS_ACCURACY = 95.0  # percent of transactions with the exact right category
PERSONAL = "Owner Personal (Not Business)"
INFO_ONLY = {"legit same-day pair"}  # planted on purpose but NOT problems: flagging them is optional caution


def read_rows(path):
    with open(path, newline="") as f:
        lines = [l for l in f if l.strip() and not l.startswith("#")]
    return list(csv.DictReader(lines))


def find_runs(folder):
    return sorted(p.stem.replace("run-summary_", "") for p in (folder / "results").glob("run-summary_*.json"))


def caught(problem, r):
    """Caught = reached a human (it is on the Needs Review list). This is what protects the books."""
    return r["needs_review"] == "yes" or r["reason"].startswith("Reviewed by ")


# The sorter's OWN fixed wording (written by code, never by AI), so grading cannot flip between runs.
CODE_PHRASES = {
    "duplicate charge": "Possible duplicate charge.",
    "refund": "Looks like a refund.",
    "unusually large purchase": ("Large purchase:", "First payment to a new vendor"),
    "unclear payee": "Paid through a payment app.",
}


def named_right(problem, r):
    """Did the sorter name the right problem? For information only. Returns True, False, or None (not applicable)."""
    if problem == "personal purchase":
        return r["category"] == PERSONAL
    phrases = CODE_PHRASES.get(problem)
    if phrases is None:
        return None  # hard to identify vendor, unclear payee: reaching a human is the whole job
    if isinstance(phrases, str):
        phrases = (phrases,)
    return any(p in r["reason"] for p in phrases)


def grade(folder, stamp):
    results_path = folder / "results" / f"transaction-sorter_{stamp}.csv"
    summary_path = folder / "results" / f"run-summary_{stamp}.json"
    key_path = folder / "answer-key" / "answer-key.csv"
    for p in (results_path, summary_path, key_path):
        if not p.exists():
            raise StopRun(f"Missing file: {p.relative_to(folder.parent.parent)}")
    results = {r["transaction_id"]: r for r in read_rows(results_path)}
    key = {r["transaction_id"]: r for r in read_rows(key_path)}
    summary = json.loads(summary_path.read_text())

    if set(results) != set(key):
        raise StopRun(f"The sorter results ({len(results)} rows) and the answer key ({len(key)} rows) "
                      "do not cover the same transactions. The test cannot be trusted, so it stopped.")
    for tid, k in key.items():
        r = results[tid]
        if r["description"] != k["description"] or r["amount"] != k["amount"]:
            raise StopRun(f"{tid}: description or amount in the results does not match the answer key. Stopped.")

    right, wrong = [], []
    by_cat = {}
    for tid, k in key.items():
        r = results[tid]
        ok = r["category"] == k["correct_category"]
        (right if ok else wrong).append(tid)
        c = by_cat.setdefault(k["correct_category"], [0, 0])
        c[0] += ok
        c[1] += 1
    wrong_flagged = [t for t in wrong if results[t]["needs_review"] == "yes"]
    wrong_unflagged = [t for t in wrong if results[t]["needs_review"] != "yes"]

    planted = [(tid, k) for tid, k in key.items() if k["planted_problem"] and k["planted_problem"] not in INFO_ONLY]
    info_only = [(tid, k) for tid, k in key.items() if k["planted_problem"] in INFO_ONLY]
    groups = {}
    for tid, k in key.items():
        if k.get("vendor_group"):
            groups.setdefault(k["vendor_group"], []).append(tid)
    planted_results = [(tid, k, caught(k["planted_problem"], results[tid])) for tid, k in planted]
    review = [t for t, r in results.items() if r["needs_review"] == "yes"]
    review_planted = [t for t in review if key[t]["planted_problem"] and key[t]["planted_problem"] not in INFO_ONLY]
    review_extra = [t for t in review if t not in review_planted]

    accuracy = 100 * len(right) / len(key)
    checks = {
        f"At least {PASS_ACCURACY:.0f}% exact categories": accuracy >= PASS_ACCURACY,
        "No wrong answers that skipped review": not wrong_unflagged,
        "Every planted problem reached a human": all(c for _, _, c in planted_results),
        "Tie-out passed": bool(summary.get("tie_out_passed")),
    }
    return {
        "stamp": stamp, "summary": summary, "results": results, "key": key,
        "accuracy": accuracy, "right": right, "wrong": wrong,
        "wrong_flagged": wrong_flagged, "wrong_unflagged": wrong_unflagged, "by_cat": by_cat,
        "planted": planted_results, "review": review, "review_planted": review_planted,
        "review_extra": review_extra, "checks": checks, "ready": all(checks.values()),
        "info_only": info_only, "groups": groups,
    }


def report(g, client_name, previous=None):
    s, res, key = g["summary"], g["results"], g["key"]
    out = []
    w = out.append
    w(f"# Transaction Sorter Accuracy Report: {client_name}")
    w("")
    w(f"FAKE TEST DATA. Run {s['run_id']} graded against the answer key.")
    w("")
    w(f"## Verdict: {'READY for the next step' if g['ready'] else 'NOT READY'}")
    w("")
    for name, ok in g["checks"].items():
        w(f"- [{'PASS' if ok else 'FAIL'}] {name}")
    w("")
    w("## Headline numbers")
    w("")
    w(f"- Categories exactly right: **{len(g['right'])} of {len(key)} ({g['accuracy']:.1f}%)**")
    w(f"- Wrong but safely sent to review: {len(g['wrong_flagged'])}")
    w(f"- Wrong and NOT flagged (the dangerous kind): **{len(g['wrong_unflagged'])}**")
    caught_n = sum(1 for _, _, c in g["planted"] if c)
    w(f"- Planted problems that reached a human: **{caught_n} of {len(g['planted'])}**")
    named = [named_right(k["planted_problem"], res[tid]) for tid, k, _ in g["planted"]]
    applicable = [n for n in named if n is not None]
    w(f"- Planted problems the sorter named correctly: {sum(applicable)} of {len(applicable)} (information only)")
    w(f"- Tie-out: {'PASSED' if s.get('tie_out_passed') else 'FAILED'}")
    w(f"- Run time: {s['seconds']:.1f} seconds")
    w(f"- AI cost: about ${s['estimated_ai_cost_usd']:.2f} ({s['ai_requests']} AI request(s), {s['new_vendors_sent_to_ai']} vendors sent to AI)")
    w(f"- Sorted from vendor memory: {s['from_vendor_memory']} of {s['transactions']}")
    w(f"- Estimated hours saved: {s['hours_saved_estimate']:.1f}")
    w("")
    w("## Planted problems")
    w("")
    w("| Transaction | Problem | Reached a human? | Named the right problem? | Sorter category | Sorter's reason |")
    w("|---|---|---|---|---|---|")
    for tid, k, c in g["planted"]:
        r = res[tid]
        n = named_right(k["planted_problem"], r)
        n_text = "n/a" if n is None else ("yes" if n else "NO")
        w(f"| {tid} {k['description']} ({k['amount']}) | {k['planted_problem']} | {'YES' if c else 'MISSED'} | "
          f"{n_text} | {r['category']} | {r['reason'] or 'none'} |")
    w("")
    if g["info_only"]:
        w("## Look-alikes that are NOT problems")
        w("")
        w("These were planted to see if the sorter cries wolf. Flagging them is acceptable caution, not an error.")
        w("")
        w("| Transaction | What it really is | Sorter category | Flagged? |")
        w("|---|---|---|---|")
        for tid, k in g["info_only"]:
            r = res[tid]
            w(f"| {tid} {k['description']} ({k['amount']}) | {k['note']} | {r['category']} | "
              f"{'yes: ' + r['reason'] if r['needs_review'] == 'yes' else 'no'} |")
        w("")
    if g["groups"]:
        w("## Same vendor, different spellings")
        w("")
        w("| Vendor | Spellings seen | Categories the sorter used | Consistent? |")
        w("|---|---|---|---|")
        for name, ids in sorted(g["groups"].items()):
            spellings = sorted({key[t]["description"] for t in ids})
            cats = sorted({res[t]["category"] for t in ids})
            w(f"| {name} | {', '.join(spellings)} | {', '.join(cats)} | {'yes' if len(cats) == 1 else 'NO'} |")
        w("")
    w("## Wrong answers")
    w("")
    if not g["wrong"]:
        w("None. Every transaction got the correct category.")
    else:
        w("| Transaction | Sorter said | Correct answer | Confidence | Sent to review? | Sorter's reason | Answer key note |")
        w("|---|---|---|---|---|---|---|")
        for tid in g["wrong"]:
            r, k = res[tid], key[tid]
            w(f"| {tid} {k['description']} ({k['amount']}) | {r['category']} | {k['correct_category']} | "
              f"{r['confidence']} | {'yes (safe)' if r['needs_review'] == 'yes' else 'NO (dangerous)'} | "
              f"{r['reason'] or 'none'} | {k['note'] or ''} |")
    w("")
    w("## Accuracy by category")
    w("")
    w("| Category | Right | Total | Percent |")
    w("|---|---|---|---|")
    for cat, (ok, total) in sorted(g["by_cat"].items()):
        w(f"| {cat} | {ok} | {total} | {100 * ok / total:.0f}% |")
    w("")
    w("## Needs Review list")
    w("")
    w(f"- {len(g['review'])} items sent to review")
    w(f"- {len(g['review_planted'])} were planted problems")
    w(f"- {len(g['review_extra'])} were extra caution (not planted problems). Extra caution costs a little human time but is never dangerous.")
    if g["review_extra"]:
        groups = {}
        for t in g["review_extra"]:
            groups.setdefault(res[t]["vendor"], []).append(t)
        for vendor, ids in sorted(groups.items(), key=lambda x: -len(x[1])):
            w(f"  - {vendor}: {len(ids)} item(s). Example reason: {res[ids[0]]['reason']}")
    if previous:
        p = previous["summary"]
        w("")
        w("## Compared with the previous run")
        w("")
        w(f"| | Previous run ({p['run_id']}) | This run ({s['run_id']}) |")
        w("|---|---|---|")
        w(f"| Run time | {p['seconds']:.1f} seconds | {s['seconds']:.1f} seconds |")
        w(f"| Sorted from vendor memory | {p['from_vendor_memory']} | {s['from_vendor_memory']} |")
        w(f"| Vendors sent to AI | {p['new_vendors_sent_to_ai']} | {s['new_vendors_sent_to_ai']} |")
        w(f"| AI cost | ${p['estimated_ai_cost_usd']:.2f} | ${s['estimated_ai_cost_usd']:.2f} |")
        w(f"| Accuracy | {previous['accuracy']:.1f}% | {g['accuracy']:.1f}% |")
        w(f"| Needs review | {len(previous['review'])} | {len(g['review'])} |")
        if s["seconds"] > 0:
            w("")
            ratio = p["seconds"] / s["seconds"]
            if ratio >= 1.25:
                w(f"This run was {ratio:.1f} times faster than the previous run.")
            elif ratio <= 0.8:
                w(f"This run was {1 / ratio:.1f} times slower than the previous run.")
            else:
                w("This run took about the same time as the previous run.")
    return no_em_dashes("\n".join(out)) + "\n"


def main():
    if len(sys.argv) not in (2, 3):
        print("Usage: python3 tests/test_sorter.py CLIENT-FOLDER-NAME [RUN-TIME-STAMP]")
        sys.exit(2)
    try:
        folder = client_folder(sys.argv[1])
        info = load_client_info(folder)
        if info.get("is_fake_test_client") is not True:
            raise StopRun("Tests only run on fake test clients.")
        runs = find_runs(folder)
        if not runs:
            raise StopRun("No sorter runs found. Run the sorter first.")
        stamp = sys.argv[2] if len(sys.argv) == 3 else runs[-1]
        if stamp not in runs:
            raise StopRun(f"No run called {stamp}. Runs: {', '.join(runs)}")
        g = grade(folder, stamp)
        earlier = [r for r in runs if r < stamp]
        previous = grade(folder, earlier[-1]) if earlier else None
    except StopRun as e:
        print(f"\nTEST STOPPED: {e}")
        sys.exit(1)

    text = report(g, info.get("client_name", sys.argv[1]), previous)
    path = folder / "results" / f"accuracy-report_{stamp}.md"
    path.write_text(text)
    # A small summary the dashboard can show, so the dashboard never reads the answer key itself
    caught_n = sum(1 for _, _, c in g["planted"] if c)
    (folder / "results" / f"accuracy-report_{stamp}.json").write_text(json.dumps({
        "run_id": g["summary"]["run_id"], "accuracy": round(g["accuracy"], 1), "right": len(g["right"]),
        "total": len(g["key"]), "dangerous": len(g["wrong_unflagged"]), "planted_reached": caught_n,
        "planted_total": len(g["planted"]), "ready": g["ready"],
    }, indent=2) + "\n")
    print(text)
    print(f"Report saved: {path.relative_to(folder.parent.parent)}")
    sys.exit(0 if g["ready"] else 1)


if __name__ == "__main__":
    main()
