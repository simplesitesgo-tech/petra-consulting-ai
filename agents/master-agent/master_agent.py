"""
Petra Consulting AI: Master Agent (one for the whole firm)

Follows agents/master-agent/INSTRUCTIONS.md (the SOP). If this code and the SOP
ever disagree, stop and ask the owner.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra master
Ask about the whole firm. Type "quit" to leave.

The Master sees STATUS ONLY (stages, counts, blockers), calculated by code. For a
question about one client's details it hands the question to that client's Lead
Agent, and the Lead's answer goes straight to the person. The Master never sees it.
"""

import datetime as dt
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "lead-agent"))

import ai_budget  # noqa: E402
import client_status  # noqa: E402
import lead_agent  # noqa: E402
import petra_common  # noqa: E402
from lead_agent import UNVERIFIED_WARNING, unverified_numbers  # noqa: E402
from petra_common import AuditLog, StopRun, load_client_info, load_env, no_em_dashes  # noqa: E402

AGENT = "Master Agent"
MODEL = "claude-opus-5-5"

TOOLS = [
    {"name": "get_firm_status", "description": "Every client's monthly stage, blockers, and counts, calculated by code. Status only, no transactions.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_client_status", "description": "One client's stage, blockers, and counts (status only). Use the client's name or folder name.",
     "input_schema": {"type": "object", "properties": {"client": {"type": "string"}}, "required": ["client"]}},
    {"name": "hand_to_lead", "description": (
        "Hand a question about ONE client's details (transactions, vendors, amounts, playbook, review items, running that client's agents) "
        "to that client's Lead Agent. The Lead answers the person directly; you will NOT see the answer. Pass the person's question in their own words."),
     "input_schema": {"type": "object", "properties": {"client": {"type": "string"}, "question": {"type": "string"}},
                      "required": ["client", "question"]}},
]

SYSTEM = """You are the Master Agent of Petra Consulting AI, overseeing the bookkeeping work for every client of
Petra Consulting & Accounting Group, a small accounting firm. Each client has its own Lead Agent and team.

Rules you must always follow:
1. You see STATUS ONLY: stages, counts, blockers, dates. Never transactions, vendors, or amounts of individual
   transactions. Use get_firm_status or get_client_status for every answer. Never guess.
2. For any question about one client's details (a transaction, a vendor, an amount, its playbook, its review items,
   or running its agents), use hand_to_lead. The Lead answers the person directly and you will not see it.
   After handing off, say briefly that the client's Lead is answering. Do not answer the details yourself.
3. Never do math. Every count or number you mention must come exactly from a tool result.
4. You cannot run agents, change playbooks, decide review items, or mark reports approved or sent.
   Reports are marked approved or sent only by a person (./petra mark CLIENT MONTH approved).
5. When asked for a briefing, list clients in priority order: problems first (failed tie-outs), then items waiting
   for an accountant, then reports waiting for approval, then waiting on clients, then the rest. Point out any client
   with no activity for a long time.
6. Short, plain English for a busy accountant. No em dashes, no markdown tables.
Today: {today}
"""


def firm_dir():
    d = petra_common.CLIENTS / "_firm"
    d.mkdir(exist_ok=True)
    return d


def client_folders():
    return [p for p in sorted(petra_common.CLIENTS.iterdir())
            if p.is_dir() and not p.name.startswith("_") and (p / "client-info.json").exists()]


def firm_status():
    """Status only, by code. No transactions, vendors, or individual amounts."""
    out = []
    for f in client_folders():
        s = client_status.status(f)
        keep = ("name", "client_folder", "business_type", "fake", "stage_number", "stage", "latest_month", "blockers",
                "items_waiting_for_accountant", "items_waiting_on_client", "downloads_waiting", "last_sorter_run",
                "tie_out_passed", "transactions_sorted", "hours_saved_estimate", "report_months", "report_marks",
                "last_activity", "days_since_last_activity")
        out.append({k: s.get(k) for k in keep})
    return out


def find_client(name):
    name = (name or "").strip().lower()
    for f in client_folders():
        n = load_client_info(f).get("client_name", "").lower()
        if name in (f.name, n) or (name and (name in n or name in f.name)):
            return f
    return None


class MasterSession:
    def __init__(self, person, on_lead_answer=None, confirm=None, client=None, lead_client=None, model=MODEL, defer_runs=False):
        if not (person or "").strip():
            raise StopRun("Please enter your name first. It goes in the audit trail.")
        self.person = person.strip()
        self.on_lead_answer = on_lead_answer or (lambda client_name, result: None)
        self.confirm = confirm or (lambda q: False)
        self._client, self._lead_client, self.model = client, lead_client, model
        self.messages, self.corpus = [], ""
        self.run_id = "master-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.log = AuditLog(firm_dir(), AGENT, self.run_id)
        (firm_dir() / "conversations").mkdir(exist_ok=True)
        self.transcript = firm_dir() / "conversations" / f"{self.run_id}.jsonl"
        self.leads = {}
        self.defer_runs = defer_runs
        self.handoffs = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self.log.write("Conversation started", f"with {self.person}")

    # ---------- tools
    def tool_get_firm_status(self, _):
        return {"clients": firm_status(), "stage_order": client_status.STAGES}

    def tool_get_client_status(self, a):
        f = find_client(a.get("client"))
        if not f:
            return {"error": "No client by that name.", "clients": [load_client_info(x).get("client_name") for x in client_folders()]}
        return next(c for c in firm_status() if c["client_folder"] == f.name)

    def tool_hand_to_lead(self, a):
        f = find_client(a.get("client"))
        if not f:
            return {"error": "No client by that name.", "clients": [load_client_info(x).get("client_name") for x in client_folders()]}
        name = load_client_info(f).get("client_name", f.name)
        if f.name not in self.leads:
            self.leads[f.name] = lead_agent.LeadSession(f.name, self.person, confirm=self.confirm, client=self._lead_client,
                                                        defer_runs=self.defer_runs)
        result = self.leads[f.name].ask(a.get("question") or "")
        self.handoffs.append({"client": name, "client_folder": f.name, **result})
        self.on_lead_answer(name, result)  # straight to the person; the Master never sees the answer
        self.log.write("Handed a question to a Lead Agent", f"{name} Lead answered the person directly")
        return {"handed_to": f"{name} Lead Agent", "note": "The Lead answered the person directly. You do not see the answer."}

    def run_tool(self, name, args):
        fn = getattr(self, "tool_" + name, None)
        if fn is None:
            return {"error": f"No tool called {name}. The Master can only read status and hand questions to Lead Agents."}
        try:
            out = fn(args or {})
        except StopRun as e:
            out = {"error": str(e)}
        self.log.write("Tool used", f"{name} {json.dumps(args or {})[:160]}")
        return out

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
                system=SYSTEM.format(today=dt.date.today().isoformat()), output_config={"effort": "medium"},
                **ai_budget.request_options(model))
        except anthropic.APIConnectionError:
            raise StopRun("Could not reach Anthropic. Check the internet connection and try again.")
        except anthropic.APIStatusError as e:
            raise StopRun(f"Anthropic returned an error (status {e.status_code}). Try again later.")
        self.usage["input_tokens"] += r.usage.input_tokens
        self.usage["output_tokens"] += r.usage.output_tokens
        ai_budget.record(AGENT, model, r.usage)
        return r

    def _turn(self):
        for _ in range(10):
            r = self._call()
            self.messages.append({"role": "assistant", "content": r.content})
            if r.stop_reason == "refusal":
                return "I can't help with that request."
            if r.stop_reason == "pause_turn":
                continue
            uses = [b for b in r.content if getattr(b, "type", "") == "tool_use"]
            if not uses:
                return "\n".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
            results = []
            for u in uses:
                text = json.dumps(self.run_tool(u.name, u.input), default=str)
                self.corpus += "\n" + text
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": text})
            self.messages.append({"role": "user", "content": results})
        return "I could not finish that. Please ask again more simply."

    def ask(self, text):
        text = (text or "").strip()
        if not text:
            raise StopRun("Type a question.")
        self.corpus += "\n" + text
        self.handoffs = []
        self.messages.append({"role": "user", "content": text})
        self._save("person", text)
        try:
            answer = self._turn()
        except ai_budget.AIOff as e:  # free path: the briefing written by code
            self.messages.pop()
            answer = ("Here is today's agenda, most urgent first:\n" + "\n".join(
                f"- {line.strip()}" for line in code_briefing().splitlines())
                + "\n\n(AI is off, so this was written by code, free.)")
            self._save("master", answer)
            self.log.write("Answered without AI", "AI is off or the monthly cap is reached")
            return {"answer": answer, "warning": None, "handoffs": [], "ai_off": True}
        warning = None
        bad = unverified_numbers(answer, self.corpus)
        if bad:
            self.log.write("Numbers check failed", f"unverified: {', '.join(bad[:8])}. Asked the Master to rewrite.")
            self.messages.append({"role": "user", "content": "[Petra numbers check] These numbers did not come from any tool result: "
                                  + ", ".join(bad[:8]) + ". Rewrite using only numbers the tools returned. Do not mention this check."})
            answer = self._turn()
            if unverified_numbers(answer, self.corpus):
                warning = UNVERIFIED_WARNING
        answer = no_em_dashes(answer)
        self._save("master", answer, warning)
        self.log.write("Answered", f"{len(answer)} characters" + (f", handed to {len(self.handoffs)} Lead(s)" if self.handoffs else ""))
        return {"answer": answer, "warning": warning, "handoffs": list(self.handoffs)}

    def _save(self, who, text, warning=None):
        with open(self.transcript, "a") as f:
            f.write(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), "who": who, "person": self.person,
                                "text": text, "warning": warning}) + "\n")


def code_briefing():
    """A firm summary written entirely by code (no AI), shown when the Master opens."""
    order = {1: 5, 2: 1, 3: 3, 4: 0, 5: 4, 6: 2, 7: 6, 8: 7}
    rows = sorted(firm_status(), key=lambda c: (0 if c["tie_out_passed"] is False else 1, order[c["stage_number"]],
                                                -c["items_waiting_for_accountant"]))
    lines = []
    for c in rows:
        b = "; ".join(c["blockers"]) or "nothing blocking"
        lines.append(f"  {c['name']}: {c['stage'].lower()}. {b[0].upper() + b[1:]}.")
    return "\n".join(lines)


def main():
    try:
        person = input("Your name (for the audit trail): ").strip()

        def lead_answer(client_name, r):
            print(f"\n{client_name} Lead: {r['answer'].replace('**', '')}\n")
            if r["warning"]:
                print(f"  WARNING: {r['warning']}\n")
            for sug in r["suggested"]:
                print(f"  Suggested playbook change (waiting for approval): {sug['text']}")

        def confirm(q):
            return input(f"\n  {q} [Y/N]: ").strip().upper() == "Y"

        s = MasterSession(person, on_lead_answer=lead_answer, confirm=confirm)
        print("\nPetra Consulting AI, Master Agent. Where every client stands (calculated by code):\n")
        print(code_briefing())
        print('\nAsk about the whole firm, or about one client (the Master hands those to that client\'s Lead). Type "quit" to leave.\n')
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
            print(f"\nMaster: {r['answer'].replace('**', '')}\n")
            if r["warning"]:
                print(f"  WARNING: {r['warning']}\n")
        s.log.write("Conversation ended", f"AI tokens used: {s.usage['input_tokens']} in, {s.usage['output_tokens']} out")
    except StopRun as e:
        print(f"\nSTOPPED: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nBye.")


if __name__ == "__main__":
    main()
