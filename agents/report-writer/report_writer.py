"""
Petra Consulting AI: Report Writer agent

Follows agents/report-writer/INSTRUCTIONS.md (the SOP). If this code and the
SOP ever disagree, stop and ask the owner.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra report marias-tacos            (latest month)
    ./petra report marias-tacos 2026-09    (a specific month)
"""

import csv
import datetime as dt
import html
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "tools"))

import ai_budget  # noqa: E402
from petra_common import (  # noqa: E402
    AuditLog, StopRun, client_folder, load_chart, load_client_info, load_env, no_em_dashes, pretty,
    read_all_statements, to_cents,
)

AGENT = "Report Writer"
DRAFT_LINE = "Draft for review by a Petra accountant. Not sent to the client."
PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\}")
PERSONAL = "Owner Personal (Not Business)"
CURRENT_LOG = None


# ----------------------------------------------------------------- helpers

def pct(part, whole):
    return None if whole == 0 else 100.0 * part / whole


def fmt_pct(value):
    return "not available" if value is None else f"{value:.1f}%"


def month_name(period):
    return dt.date.fromisoformat(period + "-01").strftime("%B %Y")


def short_month(period):
    return dt.date.fromisoformat(period + "-01").strftime("%b %Y")


def nice_date(d):
    return dt.date.fromisoformat(d).strftime("%b %-d")


def period_of(tid):
    return tid.rsplit("-", 1)[0][-7:]


def read_results(folder):
    summaries = sorted((folder / "results").glob("run-summary_*.json"))
    if not summaries:
        raise StopRun("No Transaction Sorter results found. Run the sorter first: ./petra sort CLIENT")
    summary = json.loads(summaries[-1].read_text())
    stamp = summaries[-1].stem.replace("run-summary_", "")
    path = folder / "results" / f"transaction-sorter_{stamp}.csv"
    if not path.exists():
        raise StopRun(f"The sorter results file for run {stamp} is missing.")
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["cents"] = to_cents(r["amount"])
        r["period"] = period_of(r["transaction_id"])
    return summary, rows


# ----------------------------------------------------------------- step 3: the numbers (code only)

def month_numbers(rows, chart, ratio_defs):
    by_cat = {}
    for r in rows:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + r["cents"]
    kind = lambda c: chart.get(c, {}).get("type", "Other")
    income = {c: v for c, v in by_cat.items() if kind(c) == "Income"}
    spend = {c: -v for c, v in by_cat.items() if kind(c) in ("Cost of Goods Sold", "Expense", "Other")}
    money_in = sum(income.values())
    money_out = sum(spend.values())
    owner = -sum(v for c, v in by_cat.items() if kind(c) == "Equity")
    transfers = sum(v for c, v in by_cat.items() if kind(c) == "Transfer")
    ratios = {d["key"]: {"label": d["label"], "value": pct(sum(spend.get(c, 0) for c in d["categories"]), money_in)}
              for d in ratio_defs}
    ratios["profit_margin"] = {"label": "Profit margin", "value": pct(money_in - money_out, money_in)}
    return {"by_category": by_cat, "income": income, "spend": spend, "money_in": money_in, "money_out": money_out,
            "net_profit": money_in - money_out, "owner_draws": owner, "transfers_net": transfers,
            "uncategorized": -by_cat.get("Uncategorized", 0), "ratios": ratios}


# ----------------------------------------------------------------- step 4 and 5: flags and questions (code only)

def find_flags(rows, nums, prior, settings):
    flags = []
    if prior:
        for cat in sorted((set(nums["spend"]) | set(prior["spend"])) - {"Uncategorized"}):
            now, before = nums["spend"].get(cat, 0), prior["spend"].get(cat, 0)
            change = now - before
            change_pct = pct(change, before)
            if abs(change) > settings["big_change_dollars"] * 100 and (
                    change_pct is None or abs(change_pct) > settings["big_change_percent"]):
                flags.append({"id": f"change_{len(flags)}", "kind": "big change",
                              "values": {"category": cat, "this_month": pretty(now), "last_month": pretty(before),
                                         "change": pretty(abs(change)), "direction": "up" if change > 0 else "down",
                                         "change_pct": fmt_pct(abs(change_pct) if change_pct is not None else None)},
                              "fallback": "{category} went {direction} by {change} ({change_pct}), from {last_month} to {this_month}."})

    def group(kind, test, fallback):
        hits = [r for r in rows if test(r)]
        if hits:
            one = len(hits) == 1
            text = fallback[0] if one else fallback[1]
            flags.append({"id": f"{kind.replace(' ', '_')}", "kind": kind,
                          "values": {"count": "One" if one else str(len(hits)),
                                     "total": pretty(sum(abs(r["cents"]) for r in hits))},
                          "fallback": text})

    group("waiting for review", lambda r: r["needs_review"] == "yes",
          ("{count} transaction of {total} is still waiting for review, so these numbers may change.",
           "{count} transactions adding up to {total} are still waiting for review, so these numbers may change."))
    group("personal purchases", lambda r: r["category"] == PERSONAL,
          ("{count} personal purchase of {total} was paid with business money. It is shown as an owner draw, not an expense.",
           "{count} personal purchases adding up to {total} were paid with business money. They are shown as owner draws, not expenses."))
    group("uncategorized", lambda r: r["category"] == "Uncategorized",
          ("{count} transaction of {total} could not be categorized yet.",
           "{count} transactions adding up to {total} could not be categorized yet."))
    group("possible duplicates", lambda r: "Possible duplicate charge." in r["reason"],
          ("{count} charge of {total} may be a duplicate and could be refunded.",
           "{count} charges adding up to {total} may be duplicates and could be refunded."))
    group("large purchases", lambda r: "Large purchase:" in r["reason"] or "First payment to a new vendor" in r["reason"],
          ("{count} large payment of {total} should be confirmed.",
           "{count} large payments adding up to {total} should be confirmed."))
    group("refunds", lambda r: "Looks like a refund." in r["reason"],
          ("{count} refund of {total} came back from a vendor.",
           "{count} refunds adding up to {total} came back from vendors."))
    group("payment apps", lambda r: "Paid through a payment app." in r["reason"],
          ("{count} payment of {total} went through a payment app like Venmo or Zelle.",
           "{count} payments adding up to {total} went through payment apps like Venmo or Zelle."))
    return flags


def client_questions(rows):
    qs = []
    waiting_first = sorted(rows, key=lambda r: 0 if r["reason"].startswith("Waiting on the client") else 1)
    for r in waiting_first:
        if r["needs_review"] != "yes":
            continue
        reason = r["reason"]
        v = {"amount": pretty(abs(r["cents"])), "date": nice_date(r["date"]), "vendor": r["description"]}
        if "Possible duplicate charge." in reason:
            fb = "Were you charged twice for the {amount} charge on {date} from {vendor}?"
        elif "Looks like a refund." in reason:
            fb = "Which purchase was the {amount} refund on {date} from {vendor} for?"
        elif "Paid through a payment app." in reason:
            fb = "Who was the {amount} payment on {date} ({vendor}) for, and was it for the business?"
        elif r["category"] == PERSONAL or "Possible personal purchase." in reason:
            fb = "Was the {amount} charge on {date} at {vendor} a personal purchase?"
        elif "Large purchase:" in reason or "First payment to a new vendor" in reason:
            fb = "What was the {amount} payment on {date} to {vendor} for?"
        else:
            fb = "What was the {amount} charge on {date} to {vendor} for?"
        qs.append({"id": f"q{len(qs) + 1}", "values": v, "fallback": fb})
    return qs


# ----------------------------------------------------------------- step 6: AI writes words, code writes numbers

def fill(template, values):
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def check_ai_text(text, allowed, must_have=()):
    """Returns a problem description, or None if the text is safe to use."""
    if not text or not text.strip():
        return "empty"
    if "\u2014" in text or "\u2013" in text:
        return "used a dash that is not allowed"
    names = PLACEHOLDER.findall(text)
    unknown = [n for n in names if n not in allowed]
    if unknown:
        return f"used placeholders that do not exist: {unknown}"
    bare = PLACEHOLDER.sub("", text)
    if re.search(r"[0-9$%]", bare):
        return "wrote a number, dollar sign, or percent sign itself"
    if "{" in bare or "}" in bare:
        return "broken placeholder"
    missing = [m for m in must_have if m not in names]
    if missing:
        return f"left out {missing}"
    return None


def ask_ai(facts, settings, log):
    import anthropic
    from pydantic import BaseModel

    class Item(BaseModel):
        id: str
        sentence: str

    class Question(BaseModel):
        id: str
        text: str

    class ReportText(BaseModel):
        summary: str
        items: List[Item]
        questions: List[Question]

    system = (
        "You write the plain English sentences in a monthly bookkeeping report that an accountant will review "
        "before a small business owner sees it.\n\n"
        "THE MOST IMPORTANT RULE: never type a number, a dollar sign, or a percent sign. Wherever a number "
        "belongs, write the placeholder for it in curly braces, exactly as listed, for example {net_profit}. "
        "Code replaces each placeholder with the real figure. Only use placeholders listed for that part.\n\n"
        "Other rules:\n"
        "1. Only say what the facts show. Never invent causes, trends, or advice the facts do not support.\n"
        "2. Write for a busy business owner: short, warm, clear sentences. No jargon. No em dashes.\n"
        "3. summary: three to five sentences about the month, using the summary placeholders.\n"
        "4. items: one sentence for each item id, using that item's placeholders.\n"
        "5. questions: one polite question for each question id. Each question must include {amount}, "
        "{date}, and {vendor}.\n"
        "6. Keep every id exactly as given."
    )
    user = json.dumps(facts, indent=2)
    client = anthropic.Anthropic()
    usage = {"input_tokens": 0, "output_tokens": 0, "cost": 0.0}
    messages = [{"role": "user", "content": user}]
    try:
        model = ai_budget.check("Report Writer")  # the switch and the monthly cap, before every request
    except ai_budget.AIOff as e:
        log.write("AI not used", f"{e} Code-written sentences will be used.")
        return None, usage
    log.write("Asked AI to write the report sentences", f"{len(facts['items'])} items, {len(facts['questions'])} questions")
    try:
        response = client.beta.messages.parse(
            model=model, max_tokens=16000, system=system, messages=messages,
            output_config={"effort": settings.get("effort", "high")}, output_format=ReportText,
            **ai_budget.request_options(model),
        )
    except anthropic.APIError as e:
        log.write("AI unavailable", f"{type(e).__name__}. Code-written sentences will be used.")
        return None, usage
    usage["input_tokens"] += response.usage.input_tokens
    usage["output_tokens"] += response.usage.output_tokens
    usage["cost"] += ai_budget.record("Report Writer", model, response.usage)
    if response.stop_reason == "refusal" or response.parsed_output is None:
        log.write("AI did not return usable text", f"stop reason {response.stop_reason}")
        return None, usage
    out = response.parsed_output
    return {"summary": out.summary, "items": {i.id: i.sentence for i in out.items},
            "questions": {q.id: q.text for q in out.questions}}, usage


def write_sentences(summary_values, flags, questions, business_type, period, settings, log, use_ai=True):
    """Returns the final sentences, every number filled in by code. AI text is used only if it passes the checks."""
    summary_fallback = ("Money in was {money_in} and money out was {money_out}, for a net profit of {net_profit} "
                        "and a profit margin of {profit_margin}.")
    facts = {
        "business_type": business_type, "month": month_name(period),
        "summary_placeholders": summary_values,
        "items": [{"id": f["id"], "what": f["kind"], "placeholders": f["values"]} for f in flags],
        "questions": [{"id": q["id"], "placeholders": q["values"]} for q in questions],
    }
    ai, usage, attempts = None, {"input_tokens": 0, "output_tokens": 0, "cost": 0.0}, 0
    result = {"summary": None, "items": {}, "questions": {}}
    rejected = []
    if use_ai and os.environ.get("ANTHROPIC_API_KEY"):
        for attempt in (1, 2):
            attempts = attempt
            ai, u = ask_ai(facts, settings, log)
            usage = {k: usage[k] + u[k] for k in usage}
            if ai is None:
                break
            rejected = []
            problem = check_ai_text(ai["summary"], summary_values)
            if problem:
                rejected.append(f"summary: {problem}")
            for f in flags:
                p = check_ai_text(ai["items"].get(f["id"], ""), f["values"])
                if p:
                    rejected.append(f"{f['id']}: {p}")
            for q in questions:
                p = check_ai_text(ai["questions"].get(q["id"], ""), q["values"], must_have=("amount", "date", "vendor"))
                if p:
                    rejected.append(f"{q['id']}: {p}")
            if not rejected:
                break
            log.write("AI text rejected", f"attempt {attempt}: " + "; ".join(rejected[:8]))
            facts["note_from_code"] = ("Your last answer broke these rules: " + "; ".join(rejected[:8])
                                       + ". Never type digits, dollar signs, or percent signs. Use only the listed placeholders.")

    used_ai = 0
    if ai and not check_ai_text(ai["summary"], summary_values):
        result["summary"] = fill(ai["summary"], summary_values)
        used_ai += 1
    else:
        result["summary"] = fill(summary_fallback, summary_values)
    for f in flags:
        t = (ai or {}).get("items", {}).get(f["id"], "")
        if ai and not check_ai_text(t, f["values"]):
            result["items"][f["id"]] = fill(t, f["values"])
            used_ai += 1
        else:
            result["items"][f["id"]] = fill(f["fallback"], f["values"])
    for q in questions:
        t = (ai or {}).get("questions", {}).get(q["id"], "")
        if ai and not check_ai_text(t, q["values"], must_have=("amount", "date", "vendor")):
            result["questions"][q["id"]] = fill(t, q["values"])
            used_ai += 1
        else:
            result["questions"][q["id"]] = fill(q["fallback"], q["values"])
    total = 1 + len(flags) + len(questions)
    log.write("Sentences ready", f"{used_ai} of {total} written by AI and checked; {total - used_ai} written by code")
    for k in ("summary",):
        result[k] = no_em_dashes(result[k])
    result["items"] = {k: no_em_dashes(v) for k, v in result["items"].items()}
    result["questions"] = {k: no_em_dashes(v) for k, v in result["questions"].items()}
    return result, usage, used_ai, total, attempts


# ----------------------------------------------------------------- main run

def run(slug, period=None, use_ai=True):
    global CURRENT_LOG
    started = time.perf_counter()
    run_id = "report-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = client_folder(slug)
    log = AuditLog(folder, AGENT, run_id)
    CURRENT_LOG = log
    settings = json.loads((HERE / "settings.json").read_text())
    log.write("Report started", f"client folder {slug}" + (f", month {period}" if period else ""))

    # Step 1: safety checks
    info = load_client_info(folder)
    if info.get("is_fake_test_client") is not True:
        raise StopRun("The Report Writer only runs on fake test clients until the owner says otherwise in writing.")
    chart = load_chart(folder)
    import playbook
    pb = playbook.load(folder)
    if not pb["team"].get("report_writer", True):
        raise StopRun("The Report Writer is not on this client's team (see the client's playbook).")
    summary, rows = read_results(folder)
    if not summary.get("tie_out_passed"):
        raise StopRun("The latest Transaction Sorter run did not pass its tie-out. Fix that first.")
    periods = sorted({r["period"] for r in rows})
    if period is None:
        period = periods[-1]
    if period not in periods:
        raise StopRun(f"No sorter results for {period}. Months available: {', '.join(periods)}. Run the sorter first.")
    month_rows = [r for r in rows if r["period"] == period]

    # Step 2: tie-out again (code only)
    statements = {(s["account"], s["period"]): s for s in read_all_statements(folder)}
    cash = {}
    for acct in ("checking", "card"):
        s = statements.get((acct, period))
        if s is None:
            raise StopRun(f"The {acct} statement for {period} is missing.")
        activity = sum(t["cents"] for t in s["txns"])
        expected = s["start"] - activity if acct == "card" else s["start"] + activity
        if expected != s["end"]:
            raise StopRun(f"TIE-OUT FAILED: {acct} {period} is off by {pretty(s['end'] - expected)}. No report was written.")
        sorted_total = sum(r["cents"] for r in month_rows if r["account"] == acct)
        if sorted_total != activity:
            raise StopRun(f"TIE-OUT FAILED: categorized {acct} transactions for {period} total {pretty(sorted_total)}, "
                          f"but the statement shows {pretty(activity)}. Run the sorter again. No report was written.")
        cash[acct] = {"start": s["start"], "end": s["end"]}
    log.write("Report tie-out passed", f"{period}: checking and card tie out, categorized totals match")

    # Step 3: numbers (code only)
    btype = info.get("business_type", "")
    ratio_defs = next((v for k, v in settings["ratios"].items() if k in btype.lower()), [])
    nums = month_numbers(month_rows, chart, ratio_defs)
    prior_period = periods[periods.index(period) - 1] if periods.index(period) > 0 else None
    prior = month_numbers([r for r in rows if r["period"] == prior_period], chart, ratio_defs) if prior_period else None
    cash_change = (cash["checking"]["end"] - cash["checking"]["start"]) - (cash["card"]["end"] - cash["card"]["start"])
    if nums["net_profit"] - nums["owner_draws"] + nums["transfers_net"] != cash_change:
        raise StopRun("The report's profit, owner draws, and transfers do not explain the change in cash. No report was written.")
    log.write("Numbers calculated", f"money in {pretty(nums['money_in'])}, money out {pretty(nums['money_out'])}, "
                                    f"net profit {pretty(nums['net_profit'])}")

    # Step 4 and 5: flags and questions (code only)
    flags = find_flags(month_rows, nums, prior, settings)
    questions = client_questions(month_rows)
    pending = sum(1 for r in month_rows if r["needs_review"] == "yes")

    # Step 6: sentences
    summary_values = {"month": month_name(period), "money_in": pretty(nums["money_in"]),
                      "money_out": pretty(nums["money_out"]), "net_profit": pretty(nums["net_profit"]),
                      "profit_margin": fmt_pct(nums["ratios"]["profit_margin"]["value"]),
                      "owner_draws": pretty(nums["owner_draws"])}
    for key, r in nums["ratios"].items():
        summary_values[key] = fmt_pct(r["value"])
    if prior:
        summary_values["last_month"] = month_name(prior_period)
        summary_values["last_month_net_profit"] = pretty(prior["net_profit"])
        summary_values["last_month_money_in"] = pretty(prior["money_in"])
    if use_ai:
        load_env()
    sentences, usage, used_ai, total_sentences, attempts = write_sentences(
        summary_values, flags, questions, btype or "Small business", period, settings, log, use_ai)

    # Step 7: save
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    report = {
        "run_id": run_id, "client": info.get("client_name", slug), "client_folder": slug,
        "is_fake_test_client": True, "status": DRAFT_LINE, "month": period, "basis": "cash",
        "sorter_run": summary.get("run_id"), "items_waiting_for_review": pending, "playbook_version": pb["version"],
        "money_in": nums["money_in"], "money_out": nums["money_out"], "net_profit": nums["net_profit"],
        "owner_draws": nums["owner_draws"], "transfers_net": nums["transfers_net"],
        "income_by_category": nums["income"], "money_out_by_category": nums["spend"],
        "prior_month": prior_period,
        "prior_money_out_by_category": prior["spend"] if prior else None,
        "prior_money_in": prior["money_in"] if prior else None,
        "prior_net_profit": prior["net_profit"] if prior else None,
        "ratios": {k: v for k, v in nums["ratios"].items()},
        "cash": cash, "cash_change": cash_change,
        "flags": [{"kind": f["kind"], "sentence": sentences["items"][f["id"]]} for f in flags],
        "questions": [sentences["questions"][q["id"]] for q in questions],
        "summary_text": sentences["summary"],
        "hours_saved_estimate": summary.get("hours_saved_estimate"),
        "sentences_by_ai": used_ai, "sentences_total": total_sentences, "ai_attempts": attempts,
        "ai_cost_usd": round(usage.get("cost", 0.0), 4),  # from the spending ledger (tools/ai_budget.py)
        "note_amounts": "All amounts are in cents in this file.",
    }
    results = folder / "results"
    json_path = results / f"monthly-report_{period}_{stamp}.json"
    html_path = results / f"monthly-report_{period}_{stamp}.html"
    json_path.write_text(json.dumps(report, indent=2, default=str) + "\n")
    html_path.write_text(render_html(report, info))
    seconds = time.perf_counter() - started
    log.write("Report saved", f"{html_path.name} and {json_path.name}")
    log.write("Report finished", f"{seconds:.1f} seconds. {pending} items still waiting for review. Not sent to the client.")
    report["html"] = str(html_path.relative_to(folder.parent.parent))
    report["seconds"] = seconds
    return report


# ----------------------------------------------------------------- the report page

def render_html(r, info):
    e = html.escape
    money = lambda c: e(pretty(c))
    period = r["month"]
    prior = r["prior_month"]
    rows_out = []
    cats = set(r["money_out_by_category"]) | set((r["prior_money_out_by_category"] or {}) if prior else {})
    for cat in sorted(cats, key=lambda c: -r["money_out_by_category"].get(c, 0)):
        now = r["money_out_by_category"].get(cat, 0)
        if prior:
            before = (r["prior_money_out_by_category"] or {}).get(cat, 0)
            ch = now - before
            p = pct(ch, before)
            p_text = "new" if p is None else f"{p:+.1f}%"
            rows_out.append(f"<tr><td>{e(cat)}</td><td class='n'>{money(now)}</td><td class='n muted'>{money(before)}</td>"
                            f"<td class='n muted'>{money(ch)}</td><td class='n muted'>{e(p_text)}</td></tr>")
        else:
            rows_out.append(f"<tr><td>{e(cat)}</td><td class='n'>{money(now)}</td></tr>")
    rows_in = "".join(f"<tr><td>{e(c)}</td><td class='n'>{money(v)}</td></tr>" for c, v in
                      sorted(r["income_by_category"].items(), key=lambda kv: -kv[1]))
    ratios = "".join(f"<div class='ratio'><b>{e(fmt_pct(v['value']))}</b><span>{e(v['label'])}</span></div>"
                     for k, v in r["ratios"].items())
    flags = "".join(f"<li><span class='tag'>{e(f['kind'])}</span>{e(f['sentence'])}</li>" for f in r["flags"]) \
        or "<li>Nothing unusual this month.</li>"
    qs = "".join(f"<li>{e(q)}</li>" for q in r["questions"]) or "<li>No questions for the client this month.</li>"
    pending = (f"<p class='warn'>{r['items_waiting_for_review']} items are still waiting for review. Numbers may change.</p>"
               if r["items_waiting_for_review"] else "")
    compare_head = f"<th class='n'>{e(short_month(prior))}</th><th class='n'>Change</th><th class='n'>%</th>" if prior else ""
    compare_note = "" if prior else "<p class='muted small'>No earlier month to compare with.</p>"
    total_compare = ""
    if prior:
        prior_total = sum((r["prior_money_out_by_category"] or {}).values())
        total_compare = (f"<td class='n muted'>{money(prior_total)}</td>"
                         f"<td class='n muted'>{money(r['money_out'] - prior_total)}</td><td></td>")
    c = r["cash"]
    fake = "<span class='fake'>Fake test client</span>" if r.get("is_fake_test_client") else ""
    hours = r.get("hours_saved_estimate")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(r['client'])} {e(month_name(period))} Report</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap">
<style>
:root {{ --bg:#f7f8fb; --paper:#fff; --fg:#1d2433; --muted:#5b6475; --line:#dfe3ec; --navy:#1b3a6b; --gold:#c9a84c;
  --warn-bg:#fbf3dd; --warn:#7a5a0e; --tag:#eef3fb; --tag-fg:#1e4a8a;
  --serif:'Playfair Display', Georgia, serif; --sans:'Inter', system-ui, -apple-system, sans-serif; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--fg); font-family:var(--sans); line-height:1.55; }}
.page {{ max-width:820px; margin:24px auto; background:var(--paper); border:1px solid var(--line); border-radius:12px; padding:36px 32px; }}
.top {{ display:flex; justify-content:space-between; align-items:flex-start; gap:16px; flex-wrap:wrap; }}
.logo {{ display:flex; gap:12px; align-items:center; }}
.mark {{ width:40px; height:40px; border-radius:8px; background:var(--navy); color:#fff; font-family:var(--serif); font-weight:700; font-size:1.4rem; display:grid; place-items:center; }}
.name {{ font-family:var(--serif); font-weight:700; font-size:1.1rem; line-height:1.1; }}
.sub {{ font-size:.62rem; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); }}
.draft {{ background:var(--warn-bg); color:var(--warn); font-weight:600; font-size:.85rem; padding:10px 14px; border-radius:8px; margin:22px 0 8px; }}
.warn {{ color:var(--warn); font-weight:600; margin:6px 0 0; font-size:.9rem; }}
.fake {{ background:var(--tag); color:var(--tag-fg); border-radius:100px; padding:3px 12px; font-size:.75rem; font-weight:600; }}
h1 {{ font-family:var(--serif); font-size:2rem; margin:18px 0 2px; line-height:1.2; }}
.basis {{ color:var(--muted); font-size:.88rem; margin:0; }}
h2 {{ display:flex; align-items:center; gap:8px; font-size:.75rem; letter-spacing:.12em; text-transform:uppercase; color:var(--navy); margin:34px 0 10px; }}
h2::before {{ content:""; width:18px; height:2px; background:var(--gold); border-radius:2px; }}
.summary {{ font-size:1.05rem; margin:0; }}
.kpis {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-top:18px; }}
.kpi {{ border:1px solid var(--line); border-top:4px solid var(--navy); border-radius:10px; padding:14px 16px; }}
.kpi:nth-child(2) {{ border-top-color:#0f766e; }} .kpi:nth-child(3) {{ border-top-color:var(--gold); }}
.kpi b {{ display:block; font-family:var(--serif); font-size:1.45rem; font-variant-numeric:tabular-nums; }}
.kpi span, .ratio span {{ font-size:.8rem; color:var(--muted); }}
table {{ width:100%; border-collapse:collapse; font-size:.92rem; }}
th, td {{ text-align:left; padding:7px 6px; border-bottom:1px solid var(--line); }}
th {{ font-size:.75rem; color:var(--muted); font-weight:600; text-transform:uppercase; letter-spacing:.04em; }}
.n {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
.total td {{ font-weight:700; border-top:2px solid var(--fg); }}
.muted {{ color:var(--muted); }} .small {{ font-size:.85rem; }}
.ratios {{ display:flex; flex-wrap:wrap; gap:12px 36px; }}
.ratio b {{ display:block; font-family:var(--serif); font-size:1.3rem; }}
ul.list {{ padding-left:0; list-style:none; margin:0; display:grid; gap:10px; }}
ul.list li {{ border:1px solid var(--line); border-radius:8px; padding:10px 14px; }}
ol.qs {{ margin:0; padding-left:22px; display:grid; gap:8px; }}
.tag {{ display:inline-block; background:var(--tag); color:var(--tag-fg); border-radius:100px; padding:1px 10px; font-size:.72rem; font-weight:600; margin-right:8px; text-transform:capitalize; }}
.table-wrap {{ overflow-x:auto; }}
footer {{ margin-top:36px; padding-top:14px; border-top:1px solid var(--line); color:var(--muted); font-size:.8rem; }}
@media (max-width:600px) {{ .page {{ padding:24px 18px; margin:0; border-radius:0; border:0; }} }}
@media print {{ body {{ background:#fff; }} .page {{ border:0; margin:0; padding:0; }} }}
</style></head><body><div class="page">
<div class="top"><div class="logo"><div class="mark">P</div><div><div class="name">Petra</div><div class="sub">Consulting &amp; Accounting</div></div></div>{fake}</div>
<div class="draft">{e(r['status'])}</div>{pending}
<h1>{e(r['client'])}: {e(month_name(period))}</h1>
<p class="basis">Monthly bookkeeping report, cash basis (money as it moved through the bank and credit card).</p>

<h2>The month in brief</h2>
<p class="summary">{e(r['summary_text'])}</p>
<div class="kpis">
  <div class="kpi"><b>{money(r['money_in'])}</b><span>Money in</span></div>
  <div class="kpi"><b>{money(r['money_out'])}</b><span>Money out</span></div>
  <div class="kpi"><b>{money(r['net_profit'])}</b><span>Net profit</span></div>
</div>

<h2>Key ratios</h2><div class="ratios">{ratios}</div>

<h2>Money in</h2>
<div class="table-wrap"><table><tr><th>Category</th><th class="n">{e(month_name(period))}</th></tr>{rows_in}
<tr class="total"><td>Total money in</td><td class="n">{money(r['money_in'])}</td></tr></table></div>

<h2>Money out</h2>{compare_note}
<div class="table-wrap"><table><tr><th>Category</th><th class="n">{e(short_month(period))}</th>{compare_head}</tr>{''.join(rows_out)}
<tr class="total"><td>Total money out</td><td class="n">{money(r['money_out'])}</td>{total_compare}</tr></table></div>

<h2>Cash</h2>
<div class="table-wrap"><table>
<tr><th></th><th class="n">Start of month</th><th class="n">End of month</th></tr>
<tr><td>Business checking</td><td class="n">{money(c['checking']['start'])}</td><td class="n">{money(c['checking']['end'])}</td></tr>
<tr><td>Owed on business credit card</td><td class="n">{money(c['card']['start'])}</td><td class="n">{money(c['card']['end'])}</td></tr>
</table></div>
<p class="small">Change in cash after the card balance: <b>{money(r['cash_change'])}</b>. That equals net profit of {money(r['net_profit'])}, minus owner draws (personal purchases) of {money(r['owner_draws'])}. Card payments from checking are transfers and are not counted as expenses.</p>

<h2>Things to look into</h2><ul class="list">{flags}</ul>

<h2>Questions for the client</h2><ol class="qs">{qs}</ol>

<footer>Prepared by Petra Consulting AI from bank and credit card statements that tie out to the cent. Every number was calculated by code.
{'Estimated bookkeeping time saved this run: ' + e(f'{hours:.1f}') + ' hours.' if hours is not None else ''}
Report {e(r['run_id'])}, from sorter run {e(str(r['sorter_run']))}.</footer>
</div></body></html>
"""


def main():
    args = sys.argv[1:]
    if len(args) not in (1, 2):
        print("Usage: ./petra report CLIENT [YYYY-MM]")
        sys.exit(2)
    try:
        r = run(args[0], args[1] if len(args) == 2 else None)
    except StopRun as e:
        if CURRENT_LOG:
            CURRENT_LOG.write("STOPPED", str(e))
        print(f"\nSTOPPED: {e}\nNo report was written.")
        sys.exit(1)
    print(f"\nMonthly report ready for {r['client']}, {month_name(r['month'])}  ({r['run_id']})")
    print(f"  {DRAFT_LINE}")
    print(f"  Money in:   {pretty(r['money_in']):>14}")
    print(f"  Money out:  {pretty(r['money_out']):>14}")
    print(f"  Net profit: {pretty(r['net_profit']):>14}")
    print(f"  Things to look into: {len(r['flags'])}    Questions for the client: {len(r['questions'])}")
    print(f"  Waiting for review: {r['items_waiting_for_review']}")
    print(f"  Sentences written by AI (all checked): {r['sentences_by_ai']} of {r['sentences_total']}")
    print(f"  AI cost: about ${r['ai_cost_usd']:.2f}")
    print(f"  Open the report: {r['html']}")


if __name__ == "__main__":
    main()
