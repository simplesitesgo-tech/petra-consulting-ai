"""
Petra Consulting AI: Transaction Sorter agent

Follows agents/transaction-sorter/INSTRUCTIONS.md (the SOP). If this code and
the SOP ever disagree, stop and ask the owner.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 agents/transaction-sorter/sorter.py marias-tacos
"""

import csv
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path
from typing import List, Literal

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "tools"))

import ai_budget  # noqa: E402
from petra_common import (  # noqa: E402
    PAYMENT_APP_WORDS, clean_vendor, is_payment_app,
    AuditLog, StopRun, client_folder, load_chart, load_client_info, load_env,
    money, no_em_dashes, pretty, read_all_statements, tie_out,
)

AGENT = "Transaction Sorter"
TRANSFER_CATEGORY = "Credit Card Payment (Transfer)"
PERSONAL_CATEGORY = "Owner Personal (Not Business)"
UNCATEGORIZED = "Uncategorized"
CARD_PAYMENT_WORDS = ("PAYMENT", "AUTOPAY", "THANK YOU")
PAYMENT_APP_REASON = ("Paid through a payment app. Confirm who this is and whether it is business or personal. "
                      "Subcontractors may need a 1099.")
CURRENT_LOG = None  # the audit log of the run in progress, so a stop can be recorded


def to_cents_setting(dollars):
    """A dollar amount from settings.json (like 5000) to whole cents."""
    return int(round(float(dollars) * 100))


# ----------------------------------------------------------------- step 4: clean vendor names

# ----------------------------------------------------------------- step 6: AI for new vendors

def ask_ai(new_vendors, chart, business_type, settings, log):
    """
    Sends ONLY: business type, chart of accounts, and for each new vendor its clean
    name, up to 3 example descriptions, up to 5 amounts, and money in or out.
    Never sends account numbers, balances, or the client's name.
    Returns {vendor_key: decision} and token usage.
    """
    import anthropic
    from pydantic import BaseModel

    class VendorDecision(BaseModel):
        vendor_ref: str
        category: str
        confidence: Literal["high", "medium", "low"]
        personal: bool
        reason: str

    class Decisions(BaseModel):
        decisions: List[VendorDecision]

    # Category name in quotes, type on its own, so the AI copies only the exact name.
    chart_text = "\n".join(f'- category "{name}" | type: {row.get("type", "")} | what goes here: {row.get("description", "")}'
                           for name, row in chart.items())
    system = (
        "You are a careful bookkeeper at a small-business accounting firm. You categorize bank and "
        "credit card transactions for a client. A human accountant reviews your work.\n\n"
        "Rules:\n"
        "1. Choose exactly one category for each vendor. Copy the category name exactly as written "
        "inside the quotes in the chart of accounts, with nothing added (no type, no quotes). "
        "Never invent a category.\n"
        "2. Base your answer only on the information given. Never invent facts about a vendor. If the "
        "name does not tell you what the business is, say so and use low confidence.\n"
        "3. Confidence: high = the vendor is clearly identifiable and the category is clear. medium = "
        "the vendor is identifiable but it could reasonably fit another category. low = you cannot tell "
        "what the vendor is, or it could fit several categories.\n"
        "4. personal = true if this looks like a personal purchase by the owner rather than a business "
        "expense for this type of business (for example home groceries at a consumer grocery store, "
        "streaming subscriptions, personal retail shopping). Think about what this kind of business "
        "really buys and where.\n"
        "5. reason: one short plain English sentence (under 25 words) a business owner would understand. "
        "Do not use em dashes.\n"
        "6. Return one decision for every vendor_ref you are given."
    )

    usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
    results = {}
    keys = list(new_vendors)
    batch_size = int(settings.get("vendors_per_ai_request", 40))
    client = anthropic.Anthropic()

    for start in range(0, len(keys), batch_size):
        batch = keys[start:start + batch_size]
        refs = {f"v{i + 1}": key for i, key in enumerate(batch)}
        lines = []
        for ref, key in refs.items():
            v = new_vendors[key]
            amounts = ", ".join(("money in " if c > 0 else "money out ") + pretty(abs(c)) for c in v["amounts"][:5])
            examples = " | ".join(v["examples"][:3])
            acct = "business credit card" if v["account"] == "card" else "business checking"
            lines.append(f"{ref}: vendor name '{key}'. Statement text: {examples}. Account: {acct}. "
                         f"Seen {v['count']} time(s). Amounts: {amounts}.")
        user = (f"Business type: {business_type}\n\nChart of accounts:\n{chart_text}\n\n"
                f"New vendors to categorize:\n" + "\n".join(lines))

        model = ai_budget.check("Transaction Sorter")  # the switch and the monthly cap, before every request
        log.write("Asked AI to categorize new vendors", f"{len(batch)} vendors sent to {model}")
        try:
            response = client.beta.messages.parse(
                model=model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": settings.get("effort", "high")},
                output_format=Decisions,
                **ai_budget.request_options(model),
            )
        except anthropic.AuthenticationError:
            raise StopRun("The Anthropic API key was rejected. Run: python3 tools/set_api_key.py")
        except anthropic.PermissionDeniedError:
            raise StopRun("The Anthropic API key does not have permission for this model. Check your Anthropic Console account.")
        except anthropic.RateLimitError:
            raise StopRun("Anthropic says we are sending too many requests or the account is out of credits. Wait a minute, or add credits in the Anthropic Console.")
        except anthropic.APIConnectionError:
            raise StopRun("Could not reach Anthropic. Check the internet connection and try again.")
        except anthropic.APIStatusError as e:
            raise StopRun(f"Anthropic returned an error (status {e.status_code}). Try again later.")

        usage["requests"] += 1
        usage["cost"] = usage.get("cost", 0) + ai_budget.record("Transaction Sorter", model, response.usage)
        usage["model"] = model
        usage["input_tokens"] += response.usage.input_tokens
        usage["output_tokens"] += response.usage.output_tokens

        parsed = response.parsed_output if response.stop_reason != "refusal" else None
        if parsed is None:
            log.write("AI did not return usable answers",
                      f"stop reason {response.stop_reason}. These vendors go to Needs Review as Uncategorized.")
            continue
        for d in parsed.decisions:
            if d.vendor_ref in refs and refs[d.vendor_ref] not in results:
                results[refs[d.vendor_ref]] = d.model_dump()
    return results, usage


# ----------------------------------------------------------------- main run

def run(slug):
    started = time.perf_counter()
    run_id = "run-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = client_folder(slug)
    log = AuditLog(folder, AGENT, run_id)
    global CURRENT_LOG
    CURRENT_LOG = log
    settings = json.loads((HERE / "settings.json").read_text())

    # Step 1: safety checks
    log.write("Run started", f"client folder {slug}")
    info = load_client_info(folder)
    if info.get("is_fake_test_client") is not True:
        raise StopRun("This client is not marked as a fake test client. The sorter only runs on fake data until the owner says otherwise in writing.")
    chart = load_chart(folder)
    import playbook
    pb = playbook.load(folder)
    if pb["version"]:
        log.write("Playbook loaded", f"version {pb['version']}: {len(pb['vendor_rules'])} vendor rules, thresholds {pb['thresholds'] or 'firm defaults'}")
    statements = read_all_statements(folder)
    all_txns = [t for s in statements for t in s["txns"]]
    log.write("Safety checks passed", f"fake test client confirmed. {len(statements)} statements, {len(all_txns)} transactions, {len(chart)} categories")

    # Step 2: tie-out before sorting
    tie_rows = tie_out(statements)
    for r in tie_rows:
        log.write("Tie-out passed" if r["passed"] else "TIE-OUT FAILED",
                  f"{r['check']}: expected {money(r['expected_end'])}, statement {money(r['statement_end'])}. {r['note']}")
    failed = [r for r in tie_rows if not r["passed"]]
    if failed:
        write_review(folder, run_id, [{
            "id": "", "account": "", "date": "", "description": r["check"], "cents": r["difference"],
            "category": "", "confidence": "", "reasons": [f"Tie-out failed: {r['note']}. Nothing was sorted."],
        } for r in failed])
        raise StopRun("Tie-out failed before sorting: " + "; ".join(f"{r['check']} ({r['note']})" for r in failed))

    # Step 3: match transfers between checking and the credit card (code only)
    for t in all_txns:
        t.update(vendor=clean_vendor(t["description"]), category=None, confidence=None,
                 source=None, reasons=[], personal_flag=False)
    checking_out = [t for t in all_txns if t["account"] == "checking" and t["cents"] < 0]
    card_payments = [t for t in all_txns if t["account"] == "card" and t["cents"] > 0
                     and any(w in t["description"].upper() for w in CARD_PAYMENT_WORDS)]
    matched = 0
    for p in card_payments:
        options = [c for c in checking_out if c["category"] is None and c["cents"] == -p["cents"]
                   and abs((c["date"] - p["date"]).days) <= 3]
        if options:
            c = min(options, key=lambda x: abs((x["date"] - p["date"]).days))
            for t, other in ((c, p), (p, c)):
                t.update(category=TRANSFER_CATEGORY, confidence="high", source="code: transfer match")
            matched += 1
            log.write("Matched card payment", f"{c['id']} {money(c['cents'])} with {p['id']} {money(p['cents'])}")
        else:
            p.update(category=TRANSFER_CATEGORY, confidence="low", source="code: transfer match")
            p["reasons"].append("Card payment with no matching payment from checking. Check where it was paid from.")
    log.write("Transfer matching done", f"{matched} card payments matched to checking")

    # Step 5a: human decisions from the Review Desk (SOP v1.3). Only applied when the
    # transaction still matches exactly: same ID, date, description, and amount.
    decisions_path = folder / "review" / "decisions.csv"
    human = {}
    if decisions_path.exists():
        with open(decisions_path, newline="") as f:
            for d in csv.DictReader(f):
                human[d["transaction_id"]] = d  # later decisions replace earlier ones
    applied_human = 0
    for t in all_txns:
        d = human.get(t["id"])
        if not d:
            continue
        if d["human_decision"] == "asked client":  # SOP v1.4: still open, waiting on the client
            if d["description"] == t["description"] and d["amount"] == money(t["cents"]):
                t["asked"] = {"by": d["reviewed_by"], "at": d["decided_at"], "note": d.get("human_note", "")}
            continue
        if (d["description"] != t["description"] or d["amount"] != money(t["cents"])
                or d["date"] != t["date"].isoformat() or d["human_category"] not in chart):
            log.write("Human decision not applied", f"{t['id']}: the statement no longer matches the decision, so it goes back to review")
            continue
        t.update(category=d["human_category"], confidence="high", source="human decision",
                 human_note=f"Reviewed by {d['reviewed_by']} on {d['decided_at'][:10]}: {d['human_decision']}"
                            + (f". Note: {d['human_note']}" if d.get("human_note") else ""))
        applied_human += 1
    log.write("Human decisions applied", f"{applied_human} transactions decided by a human at the Review Desk")

    # Step 5b: the client's approved playbook vendor rules (SOP v1.5). Problem checks still run on these.
    from_rules = 0
    for t in all_txns:
        if t["category"]:
            continue
        rule = pb["vendor_rules"].get(t["vendor"])
        if rule is None:  # a rule for "COSTCO" also covers "COSTCO WHSE" (the longest matching rule wins)
            keys = [k for k in pb["vendor_rules"] if t["vendor"].startswith(k + " ")]
            rule = pb["vendor_rules"][max(keys, key=len)] if keys else None
        if rule and rule["category"] in chart:
            t.update(category=rule["category"], confidence="high", source="playbook rule")
            from_rules += 1
    if pb["vendor_rules"]:
        log.write("Playbook vendor rules applied", f"{from_rules} transactions categorized by the client's playbook")

    # Step 5: vendor memory first
    memory_path = folder / "vendor-memory.json"
    memory = json.loads(memory_path.read_text()) if memory_path.exists() else {}
    from_memory = 0
    for t in all_txns:
        if t["category"]:
            continue
        entry = memory.get(t["vendor"])
        if entry and entry.get("status") == "active" and entry.get("category") in chart:
            saved_conf = entry.get("confidence", "high") if entry.get("source") == "ai" else "high"
            t.update(category=entry["category"], confidence=saved_conf, source="vendor memory")
            if entry.get("always_review"):
                t["personal_flag"] = True
                why = entry.get("reason", "")
                t["reasons"].append("Always reviewed for this vendor" + (f": {why}" if why else ".")
                                    + ("" if why.endswith(".") or not why else "."))
            from_memory += 1
    log.write("Vendor memory checked", f"{from_memory} transactions categorized from vendor memory")

    # Step 6: AI only for new vendors
    new_vendors = {}
    for t in all_txns:
        if t["category"]:
            continue
        v = new_vendors.setdefault(t["vendor"], {"examples": [], "amounts": [], "count": 0, "account": t["account"]})
        if t["description"] not in v["examples"]:
            v["examples"].append(t["description"])
        v["amounts"].append(t["cents"])
        v["count"] += 1

    usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0, "cost": 0.0}
    decisions = {}
    ai_off = None
    if new_vendors:
        try:
            ai_budget.check("Transaction Sorter")
            load_env()
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise StopRun("No Anthropic API key found, and there are new vendors to categorize. Run: python3 tools/set_api_key.py")
            decisions, usage = ask_ai(new_vendors, chart, info.get("business_type", "Small business"), settings, log)
        except ai_budget.AIOff as e:  # free path: new vendors go to a person instead of the AI
            ai_off = str(e)
            log.write("AI not used", f"{len(new_vendors)} new vendors go to review instead. {e}")

    from_ai = 0
    for t in all_txns:
        if t["category"]:
            continue
        d = decisions.get(t["vendor"])
        if d is None and ai_off:
            t.update(category=UNCATEGORIZED, confidence="low", source="AI off")
            t["reasons"].append("New vendor, and AI is off. Pick the category and tick 'use for this vendor from now on' "
                                "so it is sorted free next time.")
            continue
        if d is None:
            t.update(category=UNCATEGORIZED, confidence="low", source="AI (no answer)")
            t["reasons"].append("AI did not return an answer for this vendor.")
            continue
        if d["category"] not in chart:
            t.update(category=UNCATEGORIZED, confidence="low", source="AI (invalid answer)")
            t["reasons"].append(f"AI suggested '{no_em_dashes(d['category'])}', which is not in the chart of accounts.")
            continue
        t.update(category=d["category"], confidence=d["confidence"], source="AI", ai_reason=no_em_dashes(d["reason"]))
        if d["personal"]:
            t["personal_flag"] = True
        if d["confidence"] == "low":
            t["reasons"].append("Low confidence: " + no_em_dashes(d["reason"]))
        from_ai += 1
    log.write("AI categorization done", f"{from_ai} transactions categorized by AI across {len(new_vendors)} new vendors")

    # Step 7: problem checks on every transaction (code only)
    seen = {}
    for t in sorted(all_txns, key=lambda x: (x["account"], x["date"], x["row"])):
        key = (t["account"], t["date"], t["vendor"], t["cents"])
        if key in seen and t["category"] != TRANSFER_CATEGORY:
            t["reasons"].append(f"Same vendor, same amount, same day as {seen[key]}. Possible duplicate charge.")
        seen.setdefault(key, t["id"])

    by_vendor = {}
    for t in all_txns:
        if t["cents"] < 0 and t["category"] != TRANSFER_CATEGORY:
            by_vendor.setdefault(t["vendor"], []).append(t)
    mult = settings.get("unusual_amount_multiplier", 3)
    min_hist = settings.get("unusual_amount_min_history", 3)
    for vendor, items in by_vendor.items():
        for t in items:
            others = [abs(o["cents"]) for o in items if o is not t]
            if len(others) >= min_hist and abs(t["cents"]) > mult * statistics.median(others):
                t["reasons"].append(f"Much larger than usual for this vendor (usual is about {pretty(int(statistics.median(others)))}).")

    # Payment apps (SOP v1.2): fixed code rule, every time, never depends on AI confidence.
    for t in all_txns:
        if t["category"] != TRANSFER_CATEGORY and is_payment_app(t["description"]):
            t["reasons"].append(PAYMENT_APP_REASON)

    # Large purchases (SOP v1.1). "memory" here is vendor memory as it was when the run started.
    large = to_cents_setting(pb["thresholds"].get("large_purchase_amount", settings.get("large_purchase_amount", 5000)))
    large_new = to_cents_setting(pb["thresholds"].get("large_new_vendor_amount", settings.get("large_new_vendor_amount", 2500)))
    large_new = min(large_new, large)  # the new vendor amount is never higher than the large purchase amount
    skip = set(settings.get("large_purchase_skip_categories",
                            ["Payroll", "Payroll Taxes", "Rent", TRANSFER_CATEGORY]))
    times_in_run = {}
    for t in all_txns:
        times_in_run[t["vendor"]] = times_in_run.get(t["vendor"], 0) + 1
    for t in all_txns:
        if t["cents"] >= 0 or t["category"] in skip:
            continue
        if -t["cents"] >= large:
            t["reasons"].append(f"Large purchase: {pretty(-t['cents'])}. A human should confirm it.")
        elif -t["cents"] >= large_new and t["vendor"] not in memory and times_in_run[t["vendor"]] == 1:
            t["reasons"].append(f"First payment to a new vendor for {pretty(large_new)} or more. A human should confirm it.")

    for t in all_txns:
        ctype = chart.get(t["category"], {}).get("type", "")
        if t["cents"] > 0 and ctype in ("Expense", "Cost of Goods Sold"):
            t["reasons"].append("Money came back from a vendor. Looks like a refund. Match it to the original purchase.")
        if t["cents"] < 0 and ctype == "Income":
            t["reasons"].append("Money went out but the category is income. Possible chargeback or wrong category.")
        if t["category"] == PERSONAL_CATEGORY or t["personal_flag"]:
            if not any("personal" in r.lower() or "always review" in r.lower() for r in t["reasons"]):
                reason = t.get("ai_reason") or "Looks like a personal purchase, not a business expense."
                t["reasons"].append("Possible personal purchase. " + reason)
        if t["category"] == UNCATEGORIZED and not t["reasons"]:
            t["reasons"].append("Could not be categorized.")
        if t.get("asked"):
            a = t["asked"]
            t["reasons"].insert(0, f"Waiting on the client (asked by {a['by']} on {a['at'][:10]})"
                                   + (f": {a['note']}" if a["note"] else "") + ".")
        if t.get("source") == "human decision":
            t["reasons"] = [t["human_note"]]  # a human already looked at this exact transaction
            t["needs_review"] = False
            continue
        t["needs_review"] = bool(t["reasons"])

    # Step 8: final tie-out on the categorized results
    for s in statements:
        cats = [t for t in s["txns"]]
        if any(t["category"] is None for t in cats) or len(cats) != len(s["txns"]):
            raise StopRun(f"{s['account']} {s['period']}: not every transaction got exactly one category.")
        categorized_total = sum(t["cents"] for t in cats)
        expected_activity = (s["start"] - s["end"]) if s["account"] == "card" else (s["end"] - s["start"])
        if categorized_total != expected_activity:
            raise StopRun(f"{s['account']} {s['period']}: categorized total {money(categorized_total)} does not equal statement activity {money(expected_activity)}.")
        log.write("Final tie-out passed", f"{s['account']} {s['period']}: categorized total {money(categorized_total)} equals statement activity")

    # Every categorization goes in the audit log
    for t in all_txns:
        log.write("Categorized transaction",
                  f"{t['id']} | {t['description']} | {money(t['cents'])} | {t['category']} | {t['confidence']} | "
                  f"{t['source']}" + (" | NEEDS REVIEW: " + " ".join(t["reasons"]) if t["needs_review"] else ""))

    # Step 9: update vendor memory
    today = dt.date.today().isoformat()
    saved_new = 0
    for vendor, d in decisions.items():
        existing = memory.get(vendor)
        if existing and existing.get("source") in ("human", "answer_key"):
            continue  # never overwrite a human decision
        if d["category"] not in chart:
            continue
        example = new_vendors[vendor]["examples"][0]
        memory[vendor] = {
            "category": d["category"],
            "confidence": d["confidence"],
            "source": "ai",
            "status": "active" if d["confidence"] in ("high", "medium") else "waiting for human approval",
            "always_review": bool(d["personal"] or d["category"] == PERSONAL_CATEGORY or is_payment_app(example)),
            "reason": no_em_dashes(d["reason"]),
            "example": example,
            "first_seen": (existing or {}).get("first_seen", today),
            "last_seen": today,
            "times_seen": (existing or {}).get("times_seen", 0) + new_vendors[vendor]["count"],
        }
        saved_new += 1
    for t in all_txns:
        if t["source"] == "vendor memory":
            e = memory[t["vendor"]]
            e["last_seen"] = today
            e["times_seen"] = e.get("times_seen", 0) + 1
            if is_payment_app(t["description"]) and not e.get("always_review"):
                e["always_review"] = True  # SOP v1.2: payment app vendors are always reviewed
    memory_path.write_text(json.dumps(dict(sorted(memory.items())), indent=2) + "\n")
    waiting = sum(1 for d in decisions.values() if d["confidence"] == "low")
    log.write("Vendor memory updated", f"{saved_new} vendors saved ({waiting} waiting for human approval). Memory now has {len(memory)} vendors")

    # Step 11: time saved (estimate)
    seconds = time.perf_counter() - started
    review_items = [t for t in all_txns if t["needs_review"]]
    manual_minutes = (len(all_txns) * settings["minutes_per_transaction_by_hand"]
                      + len(statements) * settings["minutes_per_statement_tie_out_by_hand"])
    per_item = settings["minutes_per_review_item_for_human"]
    review_time_basis = "assumed"
    sessions_path = folder / "review" / "review-sessions.csv"
    if sessions_path.exists():
        with open(sessions_path, newline="") as f:
            sess = list(csv.DictReader(f))
        items = sum(int(x["items_decided"]) for x in sess)
        secs = sum(float(x["seconds_spent"]) for x in sess)
        if items >= 5:  # enough real data to measure
            per_item = secs / 60 / items
            review_time_basis = f"measured from {items} real review decisions"
    review_minutes = len(review_items) * per_item
    hours_saved = (manual_minutes - review_minutes - seconds / 60) / 60
    cost = usage.get("cost", 0.0)  # from the spending ledger (tools/ai_budget.py)

    summary = {
        "run_id": run_id, "client": slug, "run_at": dt.datetime.now().isoformat(timespec="seconds"),
        "model": usage.get("model") or "none (AI off)", "ai_off": bool(ai_off), "seconds": round(seconds, 2),
        "transactions": len(all_txns), "statements": len(statements),
        "from_vendor_memory": from_memory, "from_ai": from_ai, "from_code_transfer_match": matched * 2,
        "new_vendors_sent_to_ai": len(new_vendors), "ai_requests": usage["requests"],
        "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
        "estimated_ai_cost_usd": round(cost, 4),
        "needs_review": len(review_items), "tie_out_passed": True,
        "manual_hours_estimate": round(manual_minutes / 60, 2),
        "human_review_hours_estimate": round(review_minutes / 60, 2),
        "hours_saved_estimate": round(hours_saved, 2),
        "from_human_decisions": applied_human, "from_playbook_rules": from_rules, "playbook_version": pb["version"],
        "review_minutes_per_item": round(per_item, 2), "review_time_basis": review_time_basis,
        "assumptions": {k: settings[k] for k in ("minutes_per_transaction_by_hand",
                                                  "minutes_per_statement_tie_out_by_hand",
                                                  "minutes_per_review_item_for_human")},
    }

    # Step 10: save results
    stamp = run_id.replace("run-", "")
    results_dir = folder / "results"
    results_dir.mkdir(exist_ok=True)
    csv_path = results_dir / f"transaction-sorter_{stamp}.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["transaction_id", "account", "date", "description", "amount", "category", "confidence",
                    "source", "needs_review", "reason", "vendor"])
        for t in all_txns:
            w.writerow([t["id"], t["account"], t["date"].isoformat(), t["description"], money(t["cents"]),
                        t["category"], t["confidence"], t["source"], "yes" if t["needs_review"] else "no",
                        " ".join(t["reasons"]), t["vendor"]])
    xlsx_path = results_dir / f"transaction-sorter_{stamp}.xlsx"
    write_spreadsheet(xlsx_path, info, summary, all_txns, statements, chart, tie_rows)
    write_review(folder, run_id, review_items)
    (results_dir / f"run-summary_{stamp}.json").write_text(json.dumps(summary, indent=2) + "\n")
    log.write("Results saved", f"{xlsx_path.name}, {csv_path.name}, review/needs-review.csv")
    log.write("Run finished", f"{seconds:.1f} seconds. {len(review_items)} items need review. Estimated hours saved {hours_saved:.1f}")

    summary["spreadsheet"] = str(xlsx_path.relative_to(folder.parent.parent))
    return summary


# ----------------------------------------------------------------- outputs

def write_review(folder, run_id, items):
    review_dir = folder / "review"
    review_dir.mkdir(exist_ok=True)
    header = ["run_id", "transaction_id", "account", "date", "description", "amount", "suggested_category",
              "confidence", "why_it_needs_review", "human_decision", "human_category", "human_note"]
    header += ["reviewed_by", "reviewed_at"]
    rows = []
    for t in items:
        a = t.get("asked") or {}
        rows.append([run_id, t["id"], t["account"], t["date"].isoformat() if t["date"] else "", t["description"],
                     money(t["cents"]), t["category"], t["confidence"], no_em_dashes(" ".join(t["reasons"])),
                     "asked client" if a else "", t["category"] if a else "", a.get("note", ""),
                     a.get("by", ""), a.get("at", "")])
    for name in ("needs-review.csv", f"needs-review_{run_id.replace('run-', '')}.csv"):
        with open(review_dir / name, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)


def write_spreadsheet(path, info, summary, txns, statements, chart, tie_rows):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    money_fmt = '#,##0.00;(#,##0.00)'
    navy = PatternFill("solid", fgColor="1B3A6B")
    gold = PatternFill("solid", fgColor="FBF3DD")
    head_font = Font(bold=True, color="FFFFFF")

    def sheet(ws, header, rows, money_cols=(), widths=None):
        ws.append(header)
        for c in ws[1]:
            c.fill, c.font = navy, head_font
        for r in rows:
            ws.append(r)
        for col in money_cols:
            for cell in ws[get_column_letter(col)][1:]:
                cell.number_format = money_fmt
        for i, wdt in enumerate(widths or [], 1):
            ws.column_dimensions[get_column_letter(i)].width = wdt
        ws.freeze_panes = "A2"

    wb = Workbook()
    ws = wb.active
    ws.title = "Run Info"
    info_rows = [
        ["Client", info.get("client_name", "")],
        ["Data", "FAKE TEST DATA" if info.get("is_fake_test_client") else "Real client"],
        ["Run ID", summary["run_id"]],
        ["Run at", summary["run_at"]],
        ["AI model", summary["model"]],
        ["Run time (seconds)", summary["seconds"]],
        ["Transactions", summary["transactions"]],
        ["Statements", summary["statements"]],
        ["Categorized from vendor memory", summary["from_vendor_memory"]],
        ["Categorized by AI", summary["from_ai"]],
        ["Matched as transfers by code", summary["from_code_transfer_match"]],
        ["Decided by a human at the Review Desk", summary["from_human_decisions"]],
        ["New vendors sent to AI", summary["new_vendors_sent_to_ai"]],
        ["Needs review", summary["needs_review"]],
        ["Tie-out", "PASSED (every statement ties out to the cent)"],
        ["Estimated AI cost (USD)", summary["estimated_ai_cost_usd"]],
        ["Estimated hours by hand", summary["manual_hours_estimate"]],
        ["Estimated human review hours", summary["human_review_hours_estimate"]],
        ["ESTIMATED HOURS SAVED", summary["hours_saved_estimate"]],
        ["Assumption: minutes per transaction by hand", summary["assumptions"]["minutes_per_transaction_by_hand"]],
        ["Assumption: minutes per statement tie-out by hand", summary["assumptions"]["minutes_per_statement_tie_out_by_hand"]],
        ["Minutes per review item", f"{summary['review_minutes_per_item']} ({summary['review_time_basis']})"],
        ["Note", "Suggestions only. Nothing here is final until a human approves it."],
    ]
    sheet(ws, ["Item", "Value"], info_rows, widths=[48, 60])
    ws["A19"].font = Font(bold=True)
    ws["B19"].font = Font(bold=True)

    tx_rows = [[t["id"], t["account"], t["date"], t["description"], t["cents"] / 100, t["category"],
                t["confidence"], t["source"], "Yes" if t["needs_review"] else "No", " ".join(t["reasons"])]
               for t in txns]
    header = ["Transaction ID", "Account", "Date", "Description", "Amount", "Category", "Confidence",
              "Source", "Needs Review", "Why"]
    widths = [22, 10, 12, 44, 14, 32, 11, 22, 13, 70]
    ws2 = wb.create_sheet("All Transactions")
    sheet(ws2, header, tx_rows, money_cols=[5], widths=widths)
    for row in ws2.iter_rows(min_row=2):
        row[2].number_format = "yyyy-mm-dd"
        if row[8].value == "Yes":
            for c in row:
                c.fill = gold
    ws3 = wb.create_sheet("Needs Review")
    sheet(ws3, header, [r for r in tx_rows if r[8] == "Yes"], money_cols=[5], widths=widths)
    for row in ws3.iter_rows(min_row=2):
        row[2].number_format = "yyyy-mm-dd"
        row[9].alignment = Alignment(wrap_text=True, vertical="top")

    periods = sorted({t["period"] for t in txns})
    totals = {}
    for t in txns:
        totals.setdefault(t["category"], {}).setdefault(t["period"], 0)
        totals[t["category"]][t["period"]] += t["cents"]
    cat_rows = []
    for name in chart:
        if name in totals:
            vals = [totals[name].get(p, 0) / 100 for p in periods]
            cat_rows.append([name, chart[name].get("type", "")] + vals + [sum(vals)])
    ws4 = wb.create_sheet("Totals by Category")
    sheet(ws4, ["Category", "Type"] + periods + ["Total"], cat_rows,
          money_cols=range(3, 4 + len(periods)), widths=[34, 20] + [15] * (len(periods) + 1))
    ws4.append([])
    ws4.append(["Money in is positive. Money out is in parentheses. Transfers net to zero across checking and card."])

    ws5 = wb.create_sheet("Tie-Out")
    sheet(ws5, ["Check", "Start", "Activity", "Expected End", "Statement End", "Difference", "Result", "Note"],
          [[r["check"], r["start"] / 100, r["activity"] / 100, r["expected_end"] / 100, r["statement_end"] / 100,
            r["difference"] / 100, "PASSED" if r["passed"] else "FAILED", r["note"]] for r in tie_rows],
          money_cols=range(2, 7), widths=[34, 14, 14, 14, 14, 12, 10, 30])
    ws5.append([])
    ws5.append(["Credit card balances are the amount owed: charges increase it, payments and refunds decrease it."])
    wb.save(path)


# ----------------------------------------------------------------- plain English report

def main():
    if len(sys.argv) != 2:
        print("Usage: python3 agents/transaction-sorter/sorter.py CLIENT-FOLDER-NAME")
        print("Example: python3 agents/transaction-sorter/sorter.py marias-tacos")
        sys.exit(2)
    try:
        s = run(sys.argv[1])
    except StopRun as e:
        if CURRENT_LOG:
            CURRENT_LOG.write("STOPPED", str(e))
        print(f"\nSTOPPED: {e}")
        print("Nothing was marked final. See the client's logs/activity-log.csv for details.")
        sys.exit(1)

    print(f"\nTransaction Sorter finished for {s['client']}  ({s['run_id']})")
    print(f"  Tie-out:                  PASSED. Every statement ties out to the cent.")
    print(f"  Transactions sorted:      {s['transactions']}")
    print(f"    from vendor memory:     {s['from_vendor_memory']}")
    print(f"    by AI (new vendors):    {s['from_ai']}  ({s['new_vendors_sent_to_ai']} new vendors)")
    print(f"    transfers (by code):    {s['from_code_transfer_match']}")
    print(f"    human decisions:        {s['from_human_decisions']}")
    print(f"  Needs review:             {s['needs_review']}")
    print(f"  Run time:                 {s['seconds']:.1f} seconds")
    print(f"  Estimated AI cost:        ${s['estimated_ai_cost_usd']:.2f}")
    print(f"  Estimated hours saved:    {s['hours_saved_estimate']:.1f} hours "
          f"(by hand {s['manual_hours_estimate']:.1f} hrs, minus {s['human_review_hours_estimate']:.1f} hrs of review)")
    print(f"  Spreadsheet:              {s['spreadsheet']}")


if __name__ == "__main__":
    main()
