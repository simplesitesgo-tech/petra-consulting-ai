"""
Petra Consulting AI: Lead Agent tests

A scripted AI stand-in plays the Lead Agent (including misbehaving on purpose:
inventing numbers, suggesting unsafe rules) on a throwaway copy of Maria's Tacos.
Proves the tools, the numbers check, the safety floor, the confirm step, privacy,
and the onboarding interview. Free, no real AI, nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_lead_agent.py
"""

import csv
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# These tests use AI stand-ins (never the real AI). The AI gate honors this only inside a temporary test folder.
os.environ["PETRA_TEST_AI"] = "1"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents" / "lead-agent"))

import client_status  # noqa: E402
import lead_agent  # noqa: E402
import onboarding  # noqa: E402
import petra_common  # noqa: E402
import playbook  # noqa: E402
import review_core  # noqa: E402
from petra_common import StopRun, pretty, to_cents  # noqa: E402

CLIENT = "marias-tacos"
results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def text(t):
    return types.SimpleNamespace(type="text", text=t)


def tool(name, args, n=[0]):
    n[0] += 1
    return types.SimpleNamespace(type="tool_use", id=f"tu_{n[0]}", name=name, input=args)


class Scripted:
    """Plays the AI from a script. Each step is a list of blocks, or a function of the last tool results."""

    def __init__(self, steps):
        self.steps = list(steps)
        self.sent = []
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self._create, parse=self._parse))

    def _create(self, **kw):
        self.sent.append(json.dumps({"system": kw.get("system"), "messages": kw.get("messages")}, default=str))
        step = self.steps.pop(0)
        if callable(step):
            last = kw["messages"][-1]["content"]
            step = step(last)
        uses = any(b.type == "tool_use" for b in step)
        return types.SimpleNamespace(content=step, stop_reason="tool_use" if uses else "end_turn",
                                     usage=types.SimpleNamespace(input_tokens=0, output_tokens=0))

    def _parse(self, **kw):
        self.sent.append(json.dumps({"system": kw.get("system"), "messages": kw.get("messages")}, default=str))
        out = self.steps.pop(0)
        return types.SimpleNamespace(stop_reason="end_turn", parsed_output=out,
                                     usage=types.SimpleNamespace(input_tokens=0, output_tokens=0))


def tool_json(content, i=0):
    return json.loads(content[i]["content"])


def main():
    tmp = Path(tempfile.mkdtemp(prefix="petra-lead-"))
    shutil.copytree(ROOT / "clients" / CLIENT, tmp / CLIENT)
    f = tmp / CLIENT
    old = petra_common.CLIENTS
    petra_common.CLIENTS = tmp
    print("\nPetra Consulting AI: Lead Agent tests (scripted AI stand-in, nothing real touched)\n")
    try:
        # ---- refusals
        info = f / "client-info.json"
        good = info.read_text()
        info.write_text(good.replace('"is_fake_test_client": true', '"is_fake_test_client": false'))
        try:
            lead_agent.LeadSession(CLIENT, "Nick", client=Scripted([]))
            ok = False
        except StopRun:
            ok = True
        info.write_text(good)
        check("The Lead Agent refuses clients not marked as fake", ok)
        try:
            lead_agent.LeadSession(CLIENT, "", client=Scripted([]))
            ok = False
        except StopRun:
            ok = True
        check("A conversation needs the person's name", ok)

        # ---- a status question, answered from a tool
        st = client_status.status(f)
        ai = Scripted([[tool("get_status", {})],
                       lambda c: [text(f"This client is at the {tool_json(c)['stage']} stage with "
                                       f"{tool_json(c)['items_waiting_for_accountant']} items waiting for an accountant.")]])
        s = lead_agent.LeadSession(CLIENT, "Nick", client=ai)
        r = s.ask("Where are we with this client?")
        check("Status answers come from code tools, with no numbers warning",
              r["warning"] is None and st["stage"] in r["answer"], r["answer"])
        sent = " ".join(ai.sent)
        check("The AI never sees the client's name, folder name, or account numbers",
              "Maria" not in sent and "marias-tacos" not in sent and "xxxx" not in sent)

        # ---- the numbers check
        rows = list(csv.DictReader(open(sorted((f / "results").glob("transaction-sorter_*.csv"))[-1])))
        costco = [x for x in rows if "costco" in x["description"].lower()]
        true_total = pretty(sum(to_cents(x["amount"]) for x in costco))
        ai = Scripted([[text("Costco spending was $99,999.99 this quarter.")],
                       [tool("search_transactions", {"vendor_contains": "COSTCO"})],
                       lambda c: [text(f"Costco spending was {tool_json(c)['total_of_all_matches']} across "
                                       f"{tool_json(c)['count_of_all_matches']} purchases.")]])
        s = lead_agent.LeadSession(CLIENT, "Nick", client=ai)
        r = s.ask("How much did we spend at Costco?")
        check("A made-up number is caught, and the Lead rewrites using a tool", r["warning"] is None
              and "99,999.99" not in r["answer"] and true_total in r["answer"], r["answer"])
        check("Totals come from code, not the AI", true_total.strip("()") in r["answer"],
              f"code total {true_total} over {len(costco)} purchases")
        ai = Scripted([[text("Food costs were $12,345.67.")], [text("Food costs were $12,345.67, I am sure.")]])
        s = lead_agent.LeadSession(CLIENT, "Nick", client=ai)
        r = s.ask("What were food costs?")
        check("If the Lead still uses an unverified number, the answer carries a warning",
              r["warning"] == lead_agent.UNVERIFIED_WARNING)
        log = (f / "logs" / "activity-log.csv").read_text()
        check("Numbers check failures are written to the audit log", "Numbers check failed" in log)

        # ---- playbook suggestions: safety floor, then waiting for a person
        ai = Scripted([[tool("suggest_playbook_change", {"change": {"type": "add_vendor_rule", "vendor": "VENMO DES:PAYMENT", "category": "Supplies"}, "reason": "test"})],
                       lambda c: [tool("suggest_playbook_change", {"change": {"type": "add_vendor_rule", "vendor": "COSTCO WHSE", "category": "Food Costs", "note": "Owner said so"}, "reason": "The owner told us Costco is food for the restaurant."})] if "refused" in tool_json(c) else [text("unexpected")],
                       [text("I suggested a vendor rule. It is waiting for you to approve it.")]])
        s = lead_agent.LeadSession(CLIENT, "Nick", client=ai)
        r = s.ask("Costco is always food for this client.")
        waiting = playbook.changes(f, "waiting")
        check("Unsafe suggestions are refused by code; safe ones wait for a person",
              len(r["suggested"]) == 1 and len(waiting) == 1 and "COSTCO" in waiting[0]["text"] and playbook.load(f)["version"] == 0,
              waiting[0]["text"] if waiting else "")

        # ---- questions for the client
        _, rv = review_core.read_csv(f / "review" / "needs-review.csv")
        target = next(x for x in rv if review_core.is_open(x) and x.get("human_decision", "") == "")
        ai = Scripted([[tool("ask_client", {"transaction_id": target["transaction_id"], "question": "What was this for?"})],
                       [text("Done. I added that question for the client.")]])
        lead_agent.LeadSession(CLIENT, "Nick", client=ai).ask("Ask the client about that charge.")
        _, rv = review_core.read_csv(f / "review" / "needs-review.csv")
        row = next(x for x in rv if x["transaction_id"] == target["transaction_id"])
        check("The Lead can add a question for the client", row["human_decision"] == "asked client"
              and row["reviewed_by"] == "Lead Agent for Nick")

        # ---- running agents needs the person's yes
        ai = Scripted([[tool("run_agent", {"agent": "sort"})], [text("Okay, I did not run it.")]])
        s = lead_agent.LeadSession(CLIENT, "Nick", confirm=lambda q: False, client=ai)
        before = len(list((f / "results").glob("run-summary_*.json")))
        s.ask("Run the sorter.")
        check("When the person says no, the agent does not run",
              len(list((f / "results").glob("run-summary_*.json"))) == before and "Agent run declined" in (f / "logs" / "activity-log.csv").read_text())
        ai = Scripted([[tool("run_agent", {"agent": "import"})],
                       lambda c: [text("The Importer stopped: " + tool_json(c)["output"].split("STOPPED:")[-1].strip()[:80])]])
        asked = []
        s = lead_agent.LeadSession(CLIENT, "Nick", confirm=lambda q: asked.append(q) or True, client=ai)
        r = s.ask("Import the new bank files.")
        check("When the person says yes, the real agent runs with all its own rules",
              asked and "No downloads found" in r["answer"], r["answer"][:100])

        convo = list((f / "conversations").glob("lead-*.jsonl"))
        check("Conversations are saved in the client's folder", convo and any("Costco" in p.read_text() for p in convo))

        # ---- onboarding interview
        nf = onboarding.new_client_folder("Sunrise Bakery", "restaurant")
        check("Onboarding can create a new fake client folder", nf.exists() and json.loads((nf / "client-info.json").read_text())["is_fake_test_client"] is True)
        qs = onboarding.questions()
        answers = []
        for q in qs:
            if q["n"] == 2:
                answers += ["Chase checking 123456789012", "Chase business checking and a Chase card"]
            elif q["n"] == 6:
                answers.append("skip")
            elif q["n"] == 1:
                answers += ["We sell bread", "Bread and pastries to walk-in customers and two cafes"]
            else:
                answers.append(f"Answer {q['n']}")
        answers += ["Y", "Y", "Y", "Y"]
        said = []

        def change(reason, **kw):
            return types.SimpleNamespace(reason=reason, model_dump=lambda kw=kw: {**{k: None for k in ("section", "field", "value", "vendor", "category", "note", "agent", "on", "category_type", "description", "rename_from", "rename_to", "text")}, **kw, "type": kw["type"], "reason": reason})

        follow = [types.SimpleNamespace(clear=False, follow_up="Who are the customers?")] + \
                 [types.SimpleNamespace(clear=True, follow_up="") for _ in range(len(qs))]
        draft = types.SimpleNamespace(changes=[
            change("From question 1", type="set_text", section="profile", field="business_description", value="Bakery selling to walk-ins and two cafes"),
            change("From question 15", type="set_threshold", field="large_purchase_amount", value="3000"),
            change("Bad idea", type="add_vendor_rule", vendor="ZELLE PAYMENT", category="Supplies"),
            change("From question 6", type="add_open_question", text="Does the bakery have any loans?"),
            change("From question 14", type="add_vendor_rule", vendor="RESTAURANT DEPOT", category="Food Costs", note="Flour and butter"),
        ])
        ai = Scripted(follow[:21] + [draft])
        ob = onboarding.Onboarding(nf, "Nick", ask=lambda p: answers.pop(0), say=said.append, client=ai)
        res = ob.run()
        sent = " ".join(ai.sent)
        pb = playbook.load(nf)
        check("Account numbers typed in an answer are refused and never sent to the AI",
              "123456789012" not in sent and any("account number" in x for x in said))
        check("The Lead asks a follow-up when an answer is unclear", "Who are the customers?" in sent or any("Who are the customers?" in a for a in [json.dumps(ob.answers)]))
        check("The drafted playbook goes through the safety floor (unsafe rule refused)", len(res["refused"]) == 1 and "ZELLE" in json.dumps(res["refused"]))
        check("Approved onboarding changes become the playbook", res["approved"] == 4 and pb["version"] == 4
              and pb["thresholds"]["large_purchase_amount"] == 3000 and "RESTAURANT DEPOT" in pb["vendor_rules"]
              and "Does the bakery have any loans?" in pb["open_questions"], f"playbook version {pb['version']}")
        check("The interview is saved and logged", list((nf / "conversations").glob("onboard-*.jsonl"))
              and "Onboarding finished" in (nf / "logs" / "activity-log.csv").read_text())
    finally:
        petra_common.CLIENTS = old
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} Lead Agent tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
