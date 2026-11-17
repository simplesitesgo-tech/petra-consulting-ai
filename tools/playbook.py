"""
Petra Consulting AI: client playbooks

Follows agents/lead-agent/PLAYBOOK-FORMAT.md. Every change is suggested, checked
against the safety floor by code, then approved or rejected by a person.

Files in each client folder:
  playbook.json          the approved playbook (agents read this)
  playbook.md            the same thing in plain English (written by code)
  playbook-changes.csv   every suggestion and decision (added to only, never edited)
"""

import csv
import datetime as dt
import json
import re

from petra_common import AuditLog, StopRun, clean_vendor, is_payment_app, load_chart, no_em_dashes, pretty

# Start of many unrelated statement descriptions; a rule on these alone would catch too much.
GENERIC_VENDOR_WORDS = {"SQ", "SQ *", "POS", "ACH", "ACH DEBIT", "ACH CREDIT", "DEBIT", "CREDIT", "CHECKCARD", "PURCHASE",
                        "PAYMENT", "ONLINE", "WEB", "CARD", "TST*", "TST", "IN *", "IN", "PP", "THE", "INC", "LLC"}
PROTECTED = {"Owner Personal (Not Business)", "Credit Card Payment (Transfer)", "Uncategorized"}
CATEGORY_TYPES = {"Income", "Cost of Goods Sold", "Expense", "Equity", "Transfer", "Other"}
TEXT_SECTIONS = {
    "profile": ["business_description", "size", "fiscal_year_end", "accounting_basis", "seasons"],
    "money_flow": ["accounts", "sales_channels", "cash_income", "payroll", "loans", "bill_payment", "main_vendors",
                   "regular_payments"],
    "owner_habits": ["personal_on_business", "business_on_personal", "owner_pay", "family_on_payroll", "shared_stores"],
    "reporting": ["wants", "deadline", "recipients", "tax_preparer"],
}
TEAM = {"importer": "Importer", "sorter": "Sorter", "report_writer": "Report Writer"}
THRESHOLDS = {"large_purchase_amount": "Large purchase amount", "large_new_vendor_amount": "New vendor amount"}
MIN_THRESHOLD, MAX_THRESHOLD = 1000, 50000
CHANGE_HEADER = ["change_id", "at", "status", "type", "details", "reason", "by", "playbook_version"]
SENSITIVE = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "a Social Security number"),
    (re.compile(r"\b\d{2}-\d{7}\b"), "a tax ID number"),
    (re.compile(r"\b\d{8,17}\b"), "an account number"),
    (re.compile(r"password|passcode|\bpin\b", re.I), "a password or PIN"),
]


def blank(slug=""):
    return {
        "client_folder": slug, "version": 0, "approved_at": None, "approved_by": None,
        "profile": {k: "" for k in TEXT_SECTIONS["profile"]},
        "money_flow": {k: "" for k in TEXT_SECTIONS["money_flow"]},
        "owner_habits": {k: "" for k in TEXT_SECTIONS["owner_habits"]},
        "reporting": {k: "" for k in TEXT_SECTIONS["reporting"]},
        "thresholds": {},  # empty = firm defaults from the agents' settings
        "vendor_rules": {},  # clean vendor name -> {category, note}
        "team": {"importer": True, "sorter": True, "report_writer": True},
        "chart_changes": [],
        "open_questions": [],
    }


def load(folder):
    path = folder / "playbook.json"
    if not path.exists():
        return blank(folder.name)
    pb = json.loads(path.read_text())
    base = blank(folder.name)
    for k, v in base.items():
        pb.setdefault(k, v)
    return pb


# ----------------------------------------------------------------- the safety floor (code only)

def _no_sensitive(text):
    for pattern, what in SENSITIVE:
        if pattern.search(text or ""):
            raise StopRun(f"That text looks like it contains {what}. Playbooks never store account numbers, "
                          "tax IDs, or passwords. Remove it and try again.")


def check(folder, pb, change):
    """Raises StopRun with a plain English reason if the change breaks the safety floor. Returns a cleaned change."""
    kind = change.get("type")
    chart = load_chart(folder)
    if kind == "set_text":
        section, field = change.get("section"), change.get("field")
        if section not in TEXT_SECTIONS or field not in TEXT_SECTIONS[section]:
            raise StopRun(f"'{section} / {field}' is not a part of the playbook.")
        value = no_em_dashes(str(change.get("value", "")).strip())[:1500]
        _no_sensitive(value)
        return {"type": kind, "section": section, "field": field, "value": value}
    if kind == "set_threshold":
        field = change.get("field")
        if field not in THRESHOLDS:
            raise StopRun("Only the large purchase amount and the new vendor amount can be changed.")
        try:
            value = int(round(float(change.get("value"))))
        except (TypeError, ValueError):
            raise StopRun("The threshold must be a dollar amount.")
        if not MIN_THRESHOLD <= value <= MAX_THRESHOLD:
            raise StopRun(f"Thresholds must stay between ${MIN_THRESHOLD:,} and ${MAX_THRESHOLD:,} (safety floor).")
        t = dict(pb["thresholds"])
        t[field] = value
        large = t.get("large_purchase_amount", 5000)
        new = t.get("large_new_vendor_amount", min(2500, large))  # the firm default caps at the large amount
        if new > large:
            raise StopRun("The new vendor amount can never be higher than the large purchase amount (safety floor).")
        return {"type": kind, "field": field, "value": value}
    if kind == "add_vendor_rule":
        raw = str(change.get("vendor", "")).strip()
        vendor = clean_vendor(raw) if raw else ""
        if not vendor:
            raise StopRun("Name the vendor for the rule.")
        first = vendor.split()[0].lstrip("*")
        if len(vendor.replace(" ", "")) < 4 or vendor in GENERIC_VENDOR_WORDS or (len(vendor.split()) == 1 and first in GENERIC_VENDOR_WORDS):
            raise StopRun(f"'{vendor}' is too short or too general for a vendor rule (it would match many different "
                          "businesses). Use more of the name, like it appears on the statement.")
        if is_payment_app(raw) or is_payment_app(vendor):
            raise StopRun("Payment apps (Venmo, Zelle, PayPal, Cash App, Apple Cash) can never get a vendor rule. "
                          "A person reviews every one of those payments (safety floor).")
        category = change.get("category")
        if category not in chart:
            raise StopRun(f"'{category}' is not in this client's chart of accounts.")
        note = no_em_dashes(str(change.get("note", "")).strip())[:300]
        _no_sensitive(note)
        return {"type": kind, "vendor": vendor, "category": category, "note": note}
    if kind == "remove_vendor_rule":
        vendor = clean_vendor(str(change.get("vendor", "")))
        if vendor not in pb["vendor_rules"]:
            raise StopRun(f"There is no vendor rule for '{vendor}'.")
        return {"type": kind, "vendor": vendor}
    if kind == "set_team":
        agent, on = change.get("agent"), bool(change.get("on"))
        if agent not in TEAM:
            raise StopRun("That agent is not on the team list.")
        if agent == "sorter" and not on:
            raise StopRun("The Sorter can never be removed from a team (safety floor).")
        return {"type": kind, "agent": agent, "on": on}
    if kind == "add_category":
        name = no_em_dashes(str(change.get("category", "")).strip())
        ctype = change.get("category_type")
        if not name or len(name) > 60:
            raise StopRun("Give the new category a short name.")
        if name in chart:
            raise StopRun(f"'{name}' is already in the chart of accounts.")
        if ctype not in CATEGORY_TYPES - {"Transfer", "Other"}:
            raise StopRun("The type must be Income, Cost of Goods Sold, Expense, or Equity.")
        desc = no_em_dashes(str(change.get("description", "")).strip())[:300]
        _no_sensitive(desc)
        return {"type": kind, "category": name, "category_type": ctype, "description": desc}
    if kind == "rename_category":
        old, new = change.get("from"), no_em_dashes(str(change.get("to", "")).strip())
        if old not in chart:
            raise StopRun(f"'{old}' is not in the chart of accounts.")
        if old in PROTECTED:
            raise StopRun(f"'{old}' can never be renamed or removed (safety floor).")
        if not new or new in chart or len(new) > 60:
            raise StopRun("Pick a new, unused, short name.")
        return {"type": kind, "from": old, "to": new}
    if kind == "add_open_question":
        text = no_em_dashes(str(change.get("text", "")).strip())[:300]
        if not text:
            raise StopRun("Write the open question.")
        _no_sensitive(text)
        return {"type": kind, "text": text}
    if kind == "resolve_open_question":
        text = str(change.get("text", "")).strip()
        if text not in pb["open_questions"]:
            raise StopRun("That open question is not in the playbook.")
        return {"type": kind, "text": text}
    raise StopRun(f"Unknown kind of change: {kind}")


def describe(c):
    """One plain English line for a change."""
    k = c["type"]
    if k == "set_text":
        return f"{c['section'].replace('_', ' ').title()}, {c['field'].replace('_', ' ')}: {c['value']}"
    if k == "set_threshold":
        return f"{THRESHOLDS[c['field']]}: {pretty(c['value'] * 100)}"
    if k == "add_vendor_rule":
        return f"Vendor rule: {c['vendor']} is always {c['category']}" + (f" ({c['note']})" if c.get("note") else "")
    if k == "remove_vendor_rule":
        return f"Remove the vendor rule for {c['vendor']}"
    if k == "set_team":
        return f"{TEAM[c['agent']]} {'on' if c['on'] else 'off'} this client's team"
    if k == "add_category":
        return f"Add category {c['category']} ({c['category_type']})"
    if k == "rename_category":
        return f"Rename category {c['from']} to {c['to']}"
    if k == "add_open_question":
        return f"Open question: {c['text']}"
    if k == "resolve_open_question":
        return f"Resolved open question: {c['text']}"
    return k


# ----------------------------------------------------------------- suggest and decide

def _history(folder):
    path = folder / "playbook-changes.csv"
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _append(folder, row):
    path = folder / "playbook-changes.csv"
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(CHANGE_HEADER)
        w.writerow([row.get(h, "") for h in CHANGE_HEADER])


def changes(folder, status=None):
    """Latest status of each suggested change, oldest first."""
    latest = {}
    for r in _history(folder):
        latest[r["change_id"]] = r
    out = list(latest.values())
    for r in out:
        r["change"] = json.loads(r["details"])
        r["text"] = describe(r["change"])
    return [r for r in out if status is None or r["status"] == status]


def suggest(folder, change, reason, by, agent="Lead Agent", log=None):
    """Checks the change against the safety floor and records it as waiting for a person."""
    if not (by or "").strip():
        raise StopRun("Who is suggesting this change?")
    pb = load(folder)
    clean = check(folder, pb, change)
    change_id = "chg-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    reason = no_em_dashes(str(reason or "").strip())[:400]
    _no_sensitive(reason)
    _append(folder, {"change_id": change_id, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": "waiting",
                     "type": clean["type"], "details": json.dumps(clean), "reason": reason, "by": by,
                     "playbook_version": pb["version"]})
    (log or AuditLog(folder, agent, change_id)).write("Playbook change suggested", f"{describe(clean)} | reason: {reason} | by {by}")
    return {"change_id": change_id, "text": describe(clean)}


def decide(folder, change_id, approve, by, agent="Dashboard", log=None):
    """A person approves or rejects a suggested change. Approved changes are re-checked, then applied."""
    if not (by or "").strip():
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    match = [r for r in changes(folder) if r["change_id"] == change_id]
    if not match:
        raise StopRun("That suggested change does not exist.")
    row = match[0]
    if row["status"] != "waiting":
        raise StopRun(f"That change was already {row['status']}.")
    log = log or AuditLog(folder, agent, change_id)
    now = dt.datetime.now().isoformat(timespec="seconds")
    if not approve:
        _append(folder, {**row, "at": now, "status": "rejected", "by": by})
        log.write("Playbook change rejected", f"{row['text']} | by {by}")
        return {"status": "rejected", "text": row["text"]}
    pb = load(folder)
    clean = check(folder, pb, row["change"])  # the playbook may have changed since it was suggested
    apply(folder, pb, clean)
    pb["version"] += 1
    pb["approved_at"], pb["approved_by"] = now, by
    save(folder, pb)
    _append(folder, {**row, "at": now, "status": "approved", "by": by, "playbook_version": pb["version"]})
    log.write("Playbook change approved", f"{row['text']} | by {by} | playbook version {pb['version']}")
    return {"status": "approved", "text": row["text"], "version": pb["version"]}


def decide_many(folder, change_ids, by, agent="Dashboard", log=None):
    """Approve several suggested changes as ONE decision: one new playbook version. Each is still checked."""
    if not (by or "").strip():
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    waiting = {r["change_id"]: r for r in changes(folder, "waiting")}
    rows = [waiting[i] for i in change_ids if i in waiting]
    if not rows:
        return {"approved": 0, "version": load(folder)["version"]}
    log = log or AuditLog(folder, agent, "approve-all")
    pb = load(folder)
    now = dt.datetime.now().isoformat(timespec="seconds")
    applied = []
    for row in rows:
        try:
            clean = check(folder, pb, row["change"])  # re-checked against the playbook as it is now
        except StopRun as e:
            log.write("Playbook change could not be applied", f"{row['text']} | {e}")
            continue
        apply(folder, pb, clean)
        applied.append(row)
    if not applied:
        return {"approved": 0, "version": pb["version"]}
    pb["version"] += 1
    pb["approved_at"], pb["approved_by"] = now, by
    save(folder, pb)
    for row in applied:
        _append(folder, {**row, "at": now, "status": "approved", "by": by, "playbook_version": pb["version"]})
    log.write("Playbook changes approved together", f"{len(applied)} changes by {by} | playbook version {pb['version']}")
    return {"approved": len(applied), "version": pb["version"]}


def apply(folder, pb, c):
    k = c["type"]
    if k == "set_text":
        pb[c["section"]][c["field"]] = c["value"]
    elif k == "set_threshold":
        pb["thresholds"][c["field"]] = c["value"]
    elif k == "add_vendor_rule":
        pb["vendor_rules"][c["vendor"]] = {"category": c["category"], "note": c.get("note", "")}
    elif k == "remove_vendor_rule":
        pb["vendor_rules"].pop(c["vendor"], None)
    elif k == "set_team":
        pb["team"][c["agent"]] = c["on"]
    elif k == "add_category":
        _chart_add(folder, c)
        pb["chart_changes"].append(c)
    elif k == "rename_category":
        _chart_rename(folder, c["from"], c["to"])
        for rule in pb["vendor_rules"].values():
            if rule["category"] == c["from"]:
                rule["category"] = c["to"]
        pb["chart_changes"].append(c)
    elif k == "add_open_question":
        if c["text"] not in pb["open_questions"]:
            pb["open_questions"].append(c["text"])
    elif k == "resolve_open_question":
        pb["open_questions"] = [q for q in pb["open_questions"] if q != c["text"]]


def _chart_rows(folder):
    with open(folder / "chart-of-accounts.csv", newline="") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def _chart_write(folder, header, rows):
    tmp = folder / "chart-of-accounts.tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(folder / "chart-of-accounts.csv")


def _chart_add(folder, c):
    header, rows = _chart_rows(folder)
    nums = [int(r["account_number"]) for r in rows if str(r.get("account_number", "")).isdigit()]
    base = {"Income": 4000, "Cost of Goods Sold": 5000, "Expense": 6000, "Equity": 3000}[c["category_type"]]
    used = {n for n in nums}
    n = base + 900
    while n in used:
        n += 1
    rows.append({"account_number": str(n), "category": c["category"], "type": c["category_type"],
                 "description": c.get("description", "")})
    _chart_write(folder, header, rows)


def _chart_rename(folder, old, new):
    header, rows = _chart_rows(folder)
    for r in rows:
        if r["category"] == old:
            r["category"] = new
    _chart_write(folder, header, rows)
    mem_path = folder / "vendor-memory.json"
    if mem_path.exists():  # keep vendor memory pointing at the renamed category (going forward)
        mem = json.loads(mem_path.read_text())
        for e in mem.values():
            if e.get("category") == old:
                e["category"] = new
        mem_path.write_text(json.dumps(mem, indent=2) + "\n")


# ----------------------------------------------------------------- saving

def save(folder, pb):
    tmp = folder / "playbook.tmp"
    tmp.write_text(json.dumps(pb, indent=2) + "\n")
    tmp.replace(folder / "playbook.json")
    (folder / "playbook.md").write_text(render_md(folder, pb))


def render_md(folder, pb):
    def section(title, part):
        lines = [f"## {title}", ""]
        filled = [(k, v) for k, v in pb[part].items() if v]
        if not filled:
            return lines + ["Not filled in yet.", ""]
        for k, v in filled:
            lines.append(f"- **{k.replace('_', ' ').capitalize()}:** {v}")
        return lines + [""]

    out = [f"# Client Playbook: {folder.name}", "",
           f"Version {pb['version']}" + (f", approved by {pb['approved_by']} on {pb['approved_at'][:10]}" if pb.get("approved_at") else ""),
           "", "Written by code from playbook.json. Every change was approved by a person. Do not edit this file by hand.", ""]
    out += section("Profile", "profile") + section("Money flow", "money_flow") + section("Owner habits", "owner_habits")
    out += ["## Vendor rules", ""]
    out += [f"- {v} is always **{r['category']}**" + (f" ({r['note']})" if r.get("note") else "") for v, r in sorted(pb["vendor_rules"].items())] or ["None yet."]
    out += ["", "## Thresholds", ""]
    if pb["thresholds"]:
        out += [f"- {THRESHOLDS[k]}: {pretty(v * 100)}" for k, v in pb["thresholds"].items()]
    else:
        out += ["Firm defaults ($5,000 large purchase, $2,500 new vendor)."]
    out += ["", "## Team", ""] + [f"- {TEAM[k]}: {'on' if v else 'off'}" for k, v in pb["team"].items()]
    out += ["", "## Chart changes", ""] + ([f"- {describe(c)}" for c in pb["chart_changes"]] or ["None."])
    out += [""] + section("Reporting", "reporting")
    out += ["## Open questions", ""] + ([f"- {q}" for q in pb["open_questions"]] or ["None."])
    return no_em_dashes("\n".join(out)) + "\n"


def team_on(folder, agent):
    return load(folder)["team"].get(agent, True)
