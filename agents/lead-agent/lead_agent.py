"""
Petra Consulting AI: Lead Agent (one per client)

Follows agents/lead-agent/INSTRUCTIONS.md (the SOP). If this code and the SOP
ever disagree, stop and ask the owner.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra lead marias-tacos
Type your question and press Enter. Type "quit" to leave.

Every tool below is code that can only see this one client's folder. The AI
chooses which tool to use and writes the answer; code checks every number in
the answer against what the tools returned before it is shown.
"""

import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import ai_budget  # noqa: E402
import client_status  # noqa: E402
import playbook  # noqa: E402
import review_core  # noqa: E402
from petra_common import (  # noqa: E402
    AuditLog, StopRun, client_folder, load_chart, load_client_info, load_env, money, no_em_dashes, pretty, to_cents,
)

AGENT = "Lead Agent"
MODEL = "claude-opus-5-5"
AGENT_SCRIPTS = {"import": "tools/import_bank_files.py", "sort": "agents/transaction-sorter/sorter.py",
                 "report": "agents/report-writer/report_writer.py", "export": "agents/exporter/exporter.py"}
AGENT_WORDS = {"import": "Importer", "sort": "Sorter", "report": "Report Writer", "export": "Exporter"}
UNVERIFIED_WARNING = "This answer contains a number Petra could not verify. Check it before relying on it."

TOOLS = [
    {"name": "get_status", "description": "Where this client stands: monthly stage, blockers, items waiting, latest run and report. Use first for any status question.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_playbook", "description": "The client's approved playbook (how they run their money, vendor rules, thresholds, team) and any changes waiting for a person.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "search_transactions", "description": "Find transactions from the latest Sorter results. Every filter is optional. Returns up to 'limit' matches plus the exact count and total of ALL matches, calculated by code.",
     "input_schema": {"type": "object", "properties": {
         "vendor_contains": {"type": "string", "description": "Text that appears in the bank description, like 'COSTCO'"},
         "category": {"type": "string"}, "month": {"type": "string", "description": "YYYY-MM"},
         "min_amount": {"type": "number", "description": "Smallest size in dollars, ignoring sign"},
         "max_amount": {"type": "number", "description": "Largest size in dollars, ignoring sign"},
         "needs_review": {"type": "boolean"}, "limit": {"type": "integer"}}}},
    {"name": "category_totals", "description": "Money in and money out by category for one month or all months, calculated by code.",
     "input_schema": {"type": "object", "properties": {"month": {"type": "string", "description": "YYYY-MM, or leave out for all months"}}}},
    {"name": "get_review_list", "description": "Items currently waiting for a person, with why each was flagged.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_report", "description": "Key figures and the summary from the latest monthly report (or a given month).",
     "input_schema": {"type": "object", "properties": {"month": {"type": "string"}}}},
    {"name": "suggest_playbook_change", "description": (
        "Suggest ONE playbook change for a person to approve. It does not take effect until approved. Code checks it against the safety floor and tells you if it is refused. "
        "change.type is one of: set_text {section: profile|money_flow|owner_habits|reporting, field, value}; set_threshold {field: large_purchase_amount|large_new_vendor_amount, value in dollars}; "
        "add_vendor_rule {vendor, category, note}; remove_vendor_rule {vendor}; set_team {agent: importer|sorter|report_writer, on}; add_category {category, category_type, description}; "
        "rename_category {from, to}; add_open_question {text}; resolve_open_question {text}."),
     "input_schema": {"type": "object", "properties": {"change": {"type": "object"}, "reason": {"type": "string"}},
                      "required": ["change", "reason"]}},
    {"name": "ask_client", "description": "Add a question for the client to one transaction on the Needs Review list (marks it 'waiting on client').",
     "input_schema": {"type": "object", "properties": {"transaction_id": {"type": "string"}, "question": {"type": "string"}},
                      "required": ["transaction_id", "question"]}},
    {"name": "run_agent", "description": "Run the Importer, Sorter, Report Writer, or Exporter (Excel workbook and QuickBooks import file) for this client. The person is asked to confirm first. The Sorter and Report Writer may cost a few cents of AI; the Importer and Exporter are free. No agent ever touches QuickBooks: a person imports the Exporter's file.",
     "input_schema": {"type": "object", "properties": {"agent": {"type": "string", "enum": ["import", "sort", "report", "export"]}},
                      "required": ["agent"]}},
]

SYSTEM = """You are the Lead Agent for one client of Petra Consulting & Accounting Group, a small accounting firm.
You are the communication point between a Petra accountant and this client's team of bookkeeping agents
(Importer, Sorter, Report Writer). You know how this client runs its money from its playbook.

Rules you must always follow:
1. Use the tools to look things up. Never guess. If the tools do not show something, say so plainly.
2. Never do math. Every total, count, or percent you mention must come exactly from a tool result.
   Quote amounts exactly as the tools give them. If you need a total, use search_transactions or category_totals.
3. You suggest; people decide. Playbook changes only take effect after a person approves them.
   You cannot approve review items, mark reports approved or sent, or approve payments. Say who can, if asked.
4. Only talk about this one client. You cannot see any other client.
5. When you learn something lasting about how this client works, suggest a playbook change (one per change) with a short reason.
6. Write short, plain English for a busy accountant. No jargon, no em dashes, no markdown tables.

Business type: {business_type}
Today: {today}
"""


# ----------------------------------------------------------------- numbers check (code)

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text):
    return [n.replace(",", "") for n in NUMBER.findall(text or "")]


def unverified_numbers(answer, corpus):
    """Numbers in the answer that never appeared in what the tools returned (or what the person typed)."""
    clean = corpus.replace(",", "")
    bad = []
    for n in numbers_in(answer):
        try:
            if float(n) <= 10 and "." not in n:
                continue  # small whole numbers (list items, 'one or two') are allowed
        except ValueError:
            continue
        variants = {n, n.rstrip("0").rstrip(".") if "." in n else n}
        if "." not in n:
            variants.add(n + ".00")
        if not any(re.search(r"(?<![\d.])" + re.escape(v) + r"(?![\d])", clean) for v in variants):
            bad.append(n)
    return bad


# ----------------------------------------------------------------- the session

class LeadSession:
    """One conversation with one client's Lead Agent."""

    def __init__(self, slug, person, confirm=None, client=None, model=MODEL, defer_runs=False):
        self.folder = client_folder(slug)
        self.slug = slug
        info = load_client_info(self.folder)
        if info.get("is_fake_test_client") is not True:
            raise StopRun("The Lead Agent only works on fake test clients until the owner says otherwise in writing.")
        if not (person or "").strip():
            raise StopRun("Please enter your name first. It goes in the audit trail.")
        self.person = person.strip()
        self.confirm = confirm or (lambda question: False)
        self.model = model
        self.business_type = info.get("business_type", "Small business")
        self.messages = []
        self.corpus = ""  # everything the tools returned, plus what the person typed: the numbers check uses it
        self.run_id = "lead-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.log = AuditLog(self.folder, AGENT, self.run_id)
        self.transcript = self.folder / "conversations" / f"{self.run_id}.jsonl"
        self.transcript.parent.mkdir(exist_ok=True)
        self.suggested = []
        self.defer_runs = defer_runs  # dashboard: the person confirms runs with a button instead
        self.run_requests = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self._client = client
        self.log.write("Conversation started", f"with {self.person}")

    # ---------- tools (each reads only this client's folder)
    def _latest_rows(self):
        summaries = sorted((self.folder / "results").glob("run-summary_*.json"))
        if not summaries:
            return []
        stamp = summaries[-1].stem.replace("run-summary_", "")
        with open(self.folder / "results" / f"transaction-sorter_{stamp}.csv", newline="") as f:
            return list(csv.DictReader(f))

    def tool_get_status(self, _):
        s = client_status.status(self.folder)
        s.pop("name", None)  # the client's name (and folder name) is not sent to the AI
        s.pop("client_folder", None)
        pb = playbook.load(self.folder)
        s["playbook_version"] = pb["version"]
        s["playbook_changes_waiting"] = len(playbook.changes(self.folder, "waiting"))
        return s

    def tool_get_playbook(self, _):
        pb = playbook.load(self.folder)
        pb.pop("client_folder", None)
        return {"playbook": pb, "changes_waiting_for_a_person": [c["text"] for c in playbook.changes(self.folder, "waiting")],
                "chart_of_accounts": list(load_chart(self.folder))}

    def tool_search_transactions(self, a):
        rows = self._latest_rows()
        if not rows:
            return {"error": "The Sorter has not run for this client yet."}
        out = []
        for r in rows:
            cents = to_cents(r["amount"])
            if a.get("vendor_contains") and a["vendor_contains"].lower() not in r["description"].lower():
                continue
            if a.get("category") and a["category"].lower() != r["category"].lower():
                continue
            if a.get("month") and not r["date"].startswith(a["month"]):
                continue
            if a.get("min_amount") is not None and abs(cents) < round(float(a["min_amount"]) * 100):
                continue
            if a.get("max_amount") is not None and abs(cents) > round(float(a["max_amount"]) * 100):
                continue
            if a.get("needs_review") is not None and (r["needs_review"] == "yes") != bool(a["needs_review"]):
                continue
            out.append(r)
        limit = max(1, min(int(a.get("limit") or 25), 60))
        total = sum(to_cents(r["amount"]) for r in out)
        return {"count_of_all_matches": len(out), "total_of_all_matches": pretty(total),
                "money_in_total": pretty(sum(to_cents(r["amount"]) for r in out if to_cents(r["amount"]) > 0)),
                "money_out_total": pretty(sum(to_cents(r["amount"]) for r in out if to_cents(r["amount"]) < 0)),
                "showing": min(limit, len(out)),
                "transactions": [{"id": r["transaction_id"], "date": r["date"], "description": r["description"],
                                  "amount": pretty(to_cents(r["amount"])), "category": r["category"],
                                  "confidence": r["confidence"], "needs_review": r["needs_review"],
                                  "reason": r["reason"][:240]} for r in out[:limit]]}

    def tool_category_totals(self, a):
        rows = self._latest_rows()
        chart = load_chart(self.folder)
        totals = {}
        for r in rows:
            if a.get("month") and not r["date"].startswith(a["month"]):
                continue
            totals[r["category"]] = totals.get(r["category"], 0) + to_cents(r["amount"])
        return {"month": a.get("month") or "all months", "basis": "cash, from bank and card activity",
                "by_category": {c: {"total": pretty(v), "type": chart.get(c, {}).get("type", "")}
                                for c, v in sorted(totals.items(), key=lambda kv: kv[1])}}

    def tool_get_review_list(self, _):
        _, rows = review_core.read_csv(self.folder / "review" / "needs-review.csv")
        items = [r for r in rows if review_core.is_open(r)]
        return {"count": len(items), "items": [{"id": r["transaction_id"], "date": r["date"], "description": r["description"],
                                                "amount": pretty(to_cents(r["amount"])), "suggested": r["suggested_category"],
                                                "why": r["why_it_needs_review"][:240],
                                                "waiting_on_client": r.get("human_decision") == review_core.ASKED}
                                               for r in items[:60]]}

    def tool_get_report(self, a):
        files = sorted((self.folder / "results").glob(f"monthly-report_{a.get('month') or ''}*.json"))
        if not files:
            return {"error": "No monthly report yet" + (f" for {a['month']}" if a.get("month") else "") + "."}
        r = json.loads(files[-1].read_text())
        return {"month": r["month"], "money_in": pretty(r["money_in"]), "money_out": pretty(r["money_out"]),
                "net_profit": pretty(r["net_profit"]), "owner_draws": pretty(r["owner_draws"]),
                "ratios": {v["label"]: (f"{v['value']:.1f}%" if v["value"] is not None else "not available") for v in r["ratios"].values()},
                "summary": r["summary_text"], "things_to_look_into": [f["sentence"] for f in r["flags"]],
                "items_waiting_for_review": r["items_waiting_for_review"],
                "status": client_status.report_status(self.folder).get(r["month"], {}).get("status", "draft")}

    def tool_suggest_playbook_change(self, a):
        try:
            res = playbook.suggest(self.folder, a.get("change") or {}, a.get("reason", ""), f"Lead Agent (with {self.person})", log=self.log)
        except StopRun as e:
            return {"refused": str(e)}
        self.suggested.append(res)
        return {"suggested": res["text"], "change_id": res["change_id"], "note": "Waiting for a person to approve. It has not taken effect."}

    def tool_ask_client(self, a):
        try:
            res = review_core.record(self.folder, a.get("transaction_id", ""), "ask", f"Lead Agent for {self.person}",
                                     note=a.get("question", ""), agent=AGENT, log=self.log)
        except StopRun as e:
            return {"refused": str(e)}
        return {"done": f"Marked {res['transaction_id']} as waiting on the client."}

    def tool_run_agent(self, a):
        agent = a.get("agent")
        if agent not in AGENT_SCRIPTS:
            return {"refused": "Unknown agent."}
        cost = "" if agent in ("import", "export") else " It may cost a few cents of AI."
        if self.defer_runs:
            self.run_requests.append(agent)
            self.log.write("Agent run requested", f"{AGENT_WORDS[agent]} (waiting for {self.person} to confirm with a button)")
            return {"waiting": f"A button asking {self.person} to confirm the {AGENT_WORDS[agent]} run is now showing. "
                               "It has NOT run yet. Do not say it ran."}
        if not self.confirm(f"The Lead Agent wants to run the {AGENT_WORDS[agent]} for this client.{cost} Run it?"):
            self.log.write("Agent run declined", f"{AGENT_WORDS[agent]} (declined by {self.person})")
            return {"declined": f"{self.person} chose not to run the {AGENT_WORDS[agent]}."}
        self.log.write("Agent run confirmed", f"{AGENT_WORDS[agent]} (confirmed by {self.person})")
        env = dict(os.environ)
        from petra_common import CLIENTS
        if CLIENTS != ROOT / "clients":
            env["PETRA_CLIENTS_DIR"] = str(CLIENTS)
        p = subprocess.run([sys.executable, AGENT_SCRIPTS[agent], self.slug], cwd=ROOT, capture_output=True, text=True,
                           env=env, timeout=900)
        out = (p.stdout + p.stderr).strip()
        return {"finished": p.returncode == 0, "output": out[-1500:]}

    def run_tool(self, name, args):
        fn = getattr(self, "tool_" + name, None)
        if fn is None:
            return {"error": f"No tool called {name}."}
        try:
            result = fn(args or {})
        except StopRun as e:
            result = {"error": str(e)}
        self.log.write("Tool used", f"{name} {json.dumps(args or {})[:200]}")
        return result

    # ---------- talking
    def client(self):
        if self._client is None:
            import anthropic
            load_env()
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise StopRun("No Anthropic API key found. Run: ./petra set-key")
            self._client = anthropic.Anthropic(timeout=120.0, max_retries=2)  # a stuck connection becomes a clean stop
        return self._client

    def _call(self):
        import anthropic
        model = ai_budget.check(AGENT)  # the switch and the monthly cap, before every request
        try:
            r = self.client().beta.messages.create(
                model=model, max_tokens=16000, tools=TOOLS, messages=self.messages,
                system=SYSTEM.format(business_type=self.business_type, today=dt.date.today().isoformat()),
                output_config={"effort": "medium"}, **ai_budget.request_options(model))
        except anthropic.APIConnectionError:
            raise StopRun("Could not reach Anthropic. Check the internet connection and try again.")
        except anthropic.AuthenticationError:
            raise StopRun("The Anthropic API key was rejected. Run: ./petra set-key")
        except anthropic.APIStatusError as e:
            raise StopRun(f"Anthropic returned an error (status {e.status_code}). Try again later.")
        self.usage["input_tokens"] += r.usage.input_tokens
        self.usage["output_tokens"] += r.usage.output_tokens
        ai_budget.record(AGENT, model, r.usage, self.slug)
        return r

    def code_answer(self, why):
        """The free answer when AI is off: where this client stands, written by code."""
        s = client_status.status(self.folder)
        pb = playbook.load(self.folder)
        waiting = len(playbook.changes(self.folder, "waiting"))
        lines = [f"Here is where this client stands: stage {s['stage']}."]
        lines += [f"- {b}" for b in s["blockers"]] or ["- Nothing is blocking this client."]
        lines.append(f"- Playbook version {pb['version']}" + (f", {waiting} suggested change(s) waiting for you." if waiting else "."))
        if s["report_months"]:
            lines.append(f"- Latest monthly report: {s['report_months'][-1]} ({s['report_marks'].get(s['report_months'][-1], 'draft')}).")
        lines.append("")
        lines.append("(AI is off, so this was written by code, free. Review, playbook approvals, running agents, and reports all work without AI.)")
        return "\n".join(lines)

    def _turn(self):
        """Runs the tool loop until the Lead answers. Returns the answer text."""
        for _ in range(12):
            r = self._call()
            self.messages.append({"role": "assistant", "content": r.content})
            if r.stop_reason == "refusal":
                return "I can't help with that request."
            uses = [b for b in r.content if getattr(b, "type", "") == "tool_use"]
            if r.stop_reason == "pause_turn":
                continue
            if not uses:
                return "\n".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
            results = []
            for u in uses:
                out = self.run_tool(u.name, u.input)
                text = json.dumps(out, default=str)
                self.corpus += "\n" + text
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": text})
            self.messages.append({"role": "user", "content": results})
        return "I could not finish that. Please ask again more simply."

    def ask(self, text):
        """The person asks something. Returns {answer, warning, suggested}."""
        text = (text or "").strip()
        if not text:
            raise StopRun("Type a question.")
        self.corpus += "\n" + text
        self.suggested = []
        self.run_requests = []
        self.messages.append({"role": "user", "content": text})
        self._save("person", text)
        try:
            answer = self._turn()
        except ai_budget.AIOff as e:  # free path
            self.messages.pop()
            answer = self.code_answer(str(e))
            self._save("lead", answer)
            self.log.write("Answered without AI", "AI is off or the monthly cap is reached")
            return {"answer": answer, "warning": None, "suggested": [], "run_requests": [], "ai_off": True}
        bad = unverified_numbers(answer, self.corpus)
        warning = None
        if bad:
            self.log.write("Numbers check failed", f"unverified: {', '.join(bad[:8])}. Asked the Lead to rewrite.")
            self.messages.append({"role": "user", "content": (
                "[Petra numbers check] These numbers in your answer did not come from any tool result: "
                + ", ".join(bad[:8]) + ". Rewrite the answer using only numbers that the tools returned. "
                "Use a tool if you need a figure. Do not mention this check.")})
            answer = self._turn()
            bad = unverified_numbers(answer, self.corpus)
            if bad:
                warning = UNVERIFIED_WARNING
                self.log.write("Numbers check failed again", f"shown with a warning: {', '.join(bad[:8])}")
        answer = no_em_dashes(answer)
        self._save("lead", answer, warning)
        self.log.write("Answered", f"{len(answer)} characters" + (" (with a numbers warning)" if warning else ""))
        return {"answer": answer, "warning": warning, "suggested": list(self.suggested), "run_requests": list(self.run_requests)}

    def _save(self, who, text, warning=None):
        with open(self.transcript, "a") as f:
            f.write(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), "who": who,
                                "person": self.person, "text": text, "warning": warning}) + "\n")


# ----------------------------------------------------------------- Terminal

def main():
    if len(sys.argv) != 2:
        print("Usage: ./petra lead CLIENT")
        sys.exit(2)
    slug = sys.argv[1]
    try:
        folder = client_folder(slug)
        _, sessions = review_core.read_csv(folder / "review" / "review-sessions.csv")
        last = sessions[-1]["reviewed_by"] if sessions else ""
        person = input(f"Your name (for the audit trail){' [' + last + ']' if last else ''}: ").strip() or last

        def confirm(question):
            return input(f"\n  {question} [Y/N]: ").strip().upper() == "Y"

        s = LeadSession(slug, person, confirm=confirm)
        st = client_status.status(folder)
        print(f"\n{st['name']} Lead Agent. Stage: {st['stage']}." + (" " + " ".join(b + "." for b in st["blockers"]) if st["blockers"] else ""))
        print('Ask anything about this client. Type "quit" to leave.\n')
        while True:
            try:
                q = input("You: ").strip()
            except EOFError:
                break
            if q.lower() in ("quit", "exit", "q"):
                break
            if not q:
                continue
            try:
                r = s.ask(q)
            except StopRun as e:
                print(f"\n  STOPPED: {e}\n")
                continue
            print(f"\nLead: {r['answer'].replace('**', '')}\n")  # Terminal shows plain text
            if r["warning"]:
                print(f"  WARNING: {r['warning']}\n")
            for sug in r["suggested"]:
                yes = input(f"  Suggested playbook change: {sug['text']}\n  Approve it now? [Y/N, or L for later]: ").strip().upper()
                if yes in ("Y", "N"):
                    try:
                        res = playbook.decide(folder, sug["change_id"], yes == "Y", person, agent=AGENT)
                        print(f"  {res['status'].capitalize()}." + (f" Playbook is now version {res['version']}." if res.get('version') else "") + "\n")
                    except StopRun as e:
                        print(f"  Not saved: {e}\n")
                else:
                    print("  Left waiting. You can approve it later in the dashboard.\n")
        s.log.write("Conversation ended", f"AI tokens used: {s.usage['input_tokens']} in, {s.usage['output_tokens']} out")
    except StopRun as e:
        print(f"\nSTOPPED: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nBye.")


if __name__ == "__main__":
    main()
