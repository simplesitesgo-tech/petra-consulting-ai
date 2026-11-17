"""
Petra Consulting AI: onboarding interview (Lead Agent)

The Lead Agent asks the questions in ONBOARDING-QUESTIONS.md one at a time. A
Petra accountant answers. Then the Lead drafts the client's playbook as a list of
suggested changes, and the accountant approves or rejects each one.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra onboard marias-tacos                         an existing (fake) client
    ./petra onboard "Sunrise Bakery" --type restaurant   a brand new fake client folder
"""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import ai_budget  # noqa: E402
import playbook  # noqa: E402
import petra_common  # noqa: E402
from petra_common import AuditLog, StopRun, load_chart, load_client_info, load_env, no_em_dashes  # noqa: E402

AGENT = "Lead Agent"
MODEL = "claude-opus-5-5"
SKIP_WORDS = ("skip", "don't know", "dont know", "not sure", "unknown", "n/a", "later")


def questions():
    """Reads the approved question list straight from ONBOARDING-QUESTIONS.md, so there is one source of truth."""
    out = []
    topic = ""
    for line in (HERE / "ONBOARDING-QUESTIONS.md").read_text().splitlines():
        if line.startswith("## ") and line[3:].strip() != "After the interview":
            topic = line[3:].strip()
        m = re.match(r"\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
        if m and topic:
            out.append({"n": int(m.group(1)), "topic": topic, "question": m.group(2), "fills": m.group(3)})
    return out


def sensitive_problem(text):
    for pattern, what in playbook.SENSITIVE:
        if pattern.search(text or ""):
            return what
    return None


def new_client_folder(name, business_type):
    """A brand new FAKE client folder from the template (no statements yet)."""
    from make_fake_client import CHARTS, TEMPLATE, slugify
    slug = slugify(name)
    folder = petra_common.CLIENTS / slug
    if folder.exists():
        return folder
    chart = CHARTS / f"{business_type}.csv"
    if not chart.exists():
        options = ", ".join(sorted(p.stem for p in CHARTS.glob("*.csv")))
        raise StopRun(f"No chart of accounts for '{business_type}'. Available: {options}")
    shutil.copytree(TEMPLATE, folder)
    (folder / "README.md").unlink(missing_ok=True)
    shutil.copyfile(chart, folder / "chart-of-accounts.csv")
    label = {"restaurant": "Restaurant", "contractor": "Contractor"}.get(business_type, business_type.title())
    (folder / "client-info.json").write_text(json.dumps({
        "client_name": name, "business_type": label, "location": "", "employees": 0,
        "is_fake_test_client": True, "notes": "Fake test client created by onboarding."}, indent=2) + "\n")
    return folder


# Which playbook section each question's answer fills when the draft is made by code (AI off).
CODE_FIELDS = {
    1: ("profile", "business_description"), 2: ("money_flow", "accounts"), 3: ("money_flow", "sales_channels"),
    4: ("money_flow", "cash_income"), 5: ("money_flow", "payroll"), 6: ("money_flow", "loans"),
    7: ("money_flow", "bill_payment"), 8: ("money_flow", "main_vendors"), 9: ("owner_habits", "personal_on_business"),
    10: ("owner_habits", "business_on_personal"), 11: ("owner_habits", "owner_pay"),
    12: ("owner_habits", "family_on_payroll"), 13: ("owner_habits", "shared_stores"),
    16: ("money_flow", "regular_payments"), 17: ("profile", "seasons"), 18: ("reporting", "wants"),
    19: ("reporting", "deadline"), 20: ("reporting", "tax_preparer"), 22: ("profile", "fiscal_year_end"),
}


def code_draft(answers):
    """The free draft (AI off): each answer goes straight into its playbook section, written by code."""
    out = []
    for a in answers:
        n, text = a["n"], a["answer"]
        if a.get("follow_up_answer") and a["follow_up_answer"] != "(skipped)":
            text = f"{text} {a['follow_up_answer']}"
        if text.startswith("(skipped"):
            out.append(({"type": "add_open_question", "text": f"Not known yet: {a['question']}"}, f"Question {n} was skipped."))
            continue
        if n in CODE_FIELDS:
            sec, field = CODE_FIELDS[n]
            out.append(({"type": "set_text", "section": sec, "field": field, "value": text}, f"Answer to question {n}."))
            if n == 22 and re.search(r"\b(cash|accrual)\b", text, re.I):
                basis = re.search(r"\b(cash|accrual)\b", text, re.I).group(1).lower()
                out.append(({"type": "set_text", "section": "profile", "field": "accounting_basis", "value": f"{basis.capitalize()} basis"},
                            f"Answer to question {n}."))
        elif n == 15:
            m = re.search(r"\$?\s*([\d,]+(?:\.\d+)?)\s*(k)?\b", text, re.I)
            amount = None
            if m:
                amount = float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
            if amount and 1000 <= amount <= 50000:
                out.append(({"type": "set_threshold", "field": "large_purchase_amount", "value": int(amount)},
                            f"Answer to question 15: {text}"))
            else:
                out.append(({"type": "add_open_question", "text": f"Set the large purchase amount from this answer: {text}"},
                            "Question 15 did not contain an amount between $1,000 and $50,000."))
        elif n == 14:
            out.append(({"type": "add_open_question", "text": f"Add vendor rules from this answer: {text}"},
                        "Vendor rules need a person to add them when AI is off."))
        elif n == 21:
            out.append(({"type": "add_open_question", "text": f"Category changes requested: {text}"},
                        "Category changes need a person to add them when AI is off."))
    return out


class Onboarding:
    def __init__(self, folder, person, ask, say, client=None, model=MODEL):
        info = load_client_info(folder)
        if info.get("is_fake_test_client") is not True:
            raise StopRun("Onboarding only runs on fake test clients until the owner says otherwise in writing.")
        if not (person or "").strip():
            raise StopRun("Please enter your name first. It goes in the audit trail.")
        self.folder, self.person, self.ask, self.say = folder, person.strip(), ask, say
        self.business_type = info.get("business_type", "Small business")
        self.model = model
        self._client = client
        self.run_id = "onboard-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.log = AuditLog(folder, AGENT, self.run_id)
        self.transcript = folder / "conversations" / f"{self.run_id}.jsonl"
        self.transcript.parent.mkdir(exist_ok=True)
        self.answers = []

    def client(self):
        if self._client is None:
            import anthropic
            load_env()
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise StopRun("No Anthropic API key found. Run: ./petra set-key")
            self._client = anthropic.Anthropic(timeout=120.0, max_retries=2)  # a stuck connection becomes a clean stop
        return self._client

    def _save(self, **row):
        with open(self.transcript, "a") as f:
            f.write(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), **row}) + "\n")

    def _answer(self, prompt):
        """Asks until the answer has no account numbers, tax IDs, or passwords (those never reach the AI)."""
        while True:
            a = no_em_dashes(self.ask(prompt).strip())
            problem = sensitive_problem(a)
            if not problem:
                return a
            self.say(f"  That looks like it contains {problem}. Playbooks never store those, so it was not saved "
                     "or sent anywhere. Please answer without it.")

    def _follow_up(self, q, answer):
        from pydantic import BaseModel

        class Check(BaseModel):
            clear: bool
            follow_up: str

        try:
            model = ai_budget.check(AGENT)  # the switch and the monthly cap
        except ai_budget.AIOff:
            return None  # free: no AI follow-up questions
        r = self.client().beta.messages.parse(
            model=model, max_tokens=2000, output_format=Check,
            output_config={"effort": "low"}, **ai_budget.request_options(model),
            system=("You help a bookkeeper onboard a small business client. Decide if the answer to the onboarding "
                    "question is clear and complete enough to write bookkeeping rules from. If not, write ONE short, "
                    "friendly follow-up question. If it is clear, set clear to true and follow_up to an empty string. "
                    "No em dashes."),
            messages=[{"role": "user", "content": f"Business type: {self.business_type}\nQuestion: {q['question']}\nAnswer: {answer}"}])
        ai_budget.record(AGENT, model, r.usage, self.folder.name)
        if r.stop_reason == "refusal" or r.parsed_output is None:
            return None
        out = r.parsed_output
        return None if out.clear or not out.follow_up.strip() else no_em_dashes(out.follow_up.strip())

    def _draft(self):
        try:
            model = ai_budget.check(AGENT)  # the switch and the monthly cap
        except ai_budget.AIOff:
            self.log.write("Playbook drafted by code", "AI is off, so answers go straight into their playbook sections")
            return code_draft(self.answers)
        from pydantic import BaseModel

        class Change(BaseModel):
            type: str
            reason: str
            section: Optional[str] = None
            field: Optional[str] = None
            value: Optional[str] = None
            vendor: Optional[str] = None
            category: Optional[str] = None
            note: Optional[str] = None
            agent: Optional[str] = None
            on: Optional[bool] = None
            category_type: Optional[str] = None
            description: Optional[str] = None
            rename_from: Optional[str] = None
            rename_to: Optional[str] = None
            text: Optional[str] = None

        class Draft(BaseModel):
            changes: List[Change]

        fields = {k: v for k, v in playbook.TEXT_SECTIONS.items()}
        system = (
            "You are the Lead Agent drafting a client's bookkeeping playbook from an onboarding interview. "
            "Turn the answers into a list of separate changes. Only use what the answers say; never invent facts. "
            "Change types: set_text (section and field from the allowed list, value = a short plain English summary); "
            "set_threshold (field large_purchase_amount or large_new_vendor_amount, value = whole dollars, between 1000 and 50000, "
            "new vendor amount never above the large purchase amount); add_vendor_rule (vendor = how it appears on statements, "
            "category = exactly one from the chart, note); set_team (agent importer, sorter, or report_writer; on true or false; "
            "never turn the sorter off); add_category (category, category_type Income, Cost of Goods Sold, Expense, or Equity, "
            "description); rename_category (rename_from, rename_to; never Owner Personal (Not Business), Credit Card Payment "
            "(Transfer), or Uncategorized); add_open_question (text) for every skipped or unclear answer. "
            "Never put account numbers, tax IDs, or passwords in any change. Never make a vendor rule for payment apps "
            "(Venmo, Zelle, PayPal, Cash App, Apple Cash). Give each change a one-sentence reason that cites the answer. No em dashes.")
        user = json.dumps({"business_type": self.business_type, "allowed_text_fields": fields,
                           "chart_of_accounts": list(load_chart(self.folder)), "answers": self.answers}, indent=1)
        c = self.client()
        c = c.with_options(timeout=300.0) if hasattr(c, "with_options") else c  # a long draft is never cut off and restarted
        r = c.beta.messages.parse(
            model=model, max_tokens=16000, output_format=Draft, output_config={"effort": "medium"},
            system=system, messages=[{"role": "user", "content": user}], **ai_budget.request_options(model))
        ai_budget.record(AGENT, model, r.usage, self.folder.name)
        if r.stop_reason == "refusal" or r.parsed_output is None:
            raise StopRun("The AI could not draft the playbook. The answers are saved; try again later.")
        out = []
        for c in r.parsed_output.changes:
            d = {k: v for k, v in c.model_dump().items() if v is not None and k != "reason"}
            if "rename_from" in d:
                d["from"] = d.pop("rename_from")
            if "rename_to" in d:
                d["to"] = d.pop("rename_to")
            out.append((d, c.reason))
        return out

    def run(self):
        qs = questions()
        self.log.write("Onboarding started", f"{len(qs)} questions, answered by {self.person}")
        self.say(f"\nOnboarding interview: {len(qs)} questions. Type 'skip' or 'don't know' for anything not known yet.\n")
        for q in qs:
            self.say(f"[{q['topic']}] Question {q['n']} of {len(qs)}")
            a = self._answer(f"{q['question']}\n> ")
            entry = {"n": q["n"], "topic": q["topic"], "question": q["question"], "answer": a}
            if a and not a.lower().startswith(SKIP_WORDS):
                follow = self._follow_up(q, a)
                if follow:
                    entry["follow_up"] = follow
                    entry["follow_up_answer"] = self._answer(f"  Lead: {follow}\n> ")
            else:
                entry["answer"] = "(skipped, not known yet)"
            self.answers.append(entry)
            self._save(**entry)
        self.log.write("Interview finished", f"{len(self.answers)} answers saved in {self.transcript.name}")

        self.say("\nDrafting the playbook from your answers...")
        draft = self._draft()
        suggested, refused = [], []
        for change, reason in draft:
            try:
                suggested.append(playbook.suggest(self.folder, change, reason, f"Lead Agent (onboarding with {self.person})", log=self.log))
            except StopRun as e:
                refused.append((change, str(e)))
        for change, why in refused:
            self.log.write("Draft change refused by the safety floor", f"{json.dumps(change)[:200]} | {why}")
        self.say(f"\nThe Lead drafted {len(suggested)} playbook changes." +
                 (f" Code refused {len(refused)} that broke the safety floor." if refused else ""))
        approved = 0
        for s in suggested:
            yes = self.ask(f"\n  {s['text']}\n  Approve? [Y/N, or L for later]: ").strip().upper()
            if yes in ("Y", "N"):
                res = playbook.decide(self.folder, s["change_id"], yes == "Y", self.person, agent=AGENT, log=self.log)
                approved += res["status"] == "approved"
        pb = playbook.load(self.folder)
        self.log.write("Onboarding finished", f"{approved} changes approved, playbook version {pb['version']}")
        self.say(f"\nDone. {approved} changes approved. The playbook is now version {pb['version']}. "
                 f"Read it in {self.folder.name}/playbook.md.")
        return {"suggested": suggested, "refused": refused, "approved": approved, "version": pb["version"]}


class OnboardingFlow(Onboarding):
    """
    The same interview, one step at a time, for the dashboard. Every answer is saved
    right away in conversations/onboarding-state.json, so it can be closed and resumed.
    """

    def __init__(self, folder, person, client=None, model=MODEL):
        super().__init__(folder, person, ask=None, say=None, client=client, model=model)
        self.state_path = folder / "conversations" / "onboarding-state.json"
        self.qs = questions()
        st = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        self.answers = st.get("answers", [])
        self.index = st.get("index", 0)
        self.pending = st.get("pending")
        self.drafted = st.get("drafted", False)
        self.refused = st.get("refused", [])
        if st.get("run_id"):  # keep one transcript and log run for the whole interview
            self.run_id = st["run_id"]
            self.log = AuditLog(folder, AGENT, self.run_id)
            self.transcript = folder / "conversations" / f"{self.run_id}.jsonl"
        elif not self.state_path.exists():
            self.log.write("Onboarding started", f"{len(self.qs)} questions, answered by {self.person} in the dashboard")
            self._store()

    def _store(self):
        self.state_path.write_text(json.dumps({"run_id": self.run_id, "answers": self.answers, "index": self.index,
                                               "pending": self.pending, "drafted": self.drafted, "refused": self.refused},
                                              indent=1))

    def state(self):
        cur = None
        if self.pending:
            cur = {"kind": "follow_up", "text": self.pending["text"], "n": self.pending["n"]}
        elif self.index < len(self.qs):
            q = self.qs[self.index]
            cur = {"kind": "question", "n": q["n"], "topic": q["topic"], "text": q["question"]}
        return {"total": len(self.qs), "answered": self.index, "current": cur, "done": cur is None,
                "drafted": self.drafted, "refused": self.refused,
                "recent": self.answers[-4:]}

    def answer(self, text, skip=False):
        if self.drafted:
            raise StopRun("The interview is finished and the playbook was drafted.")
        text = no_em_dashes((text or "").strip())
        if not skip:
            if not text:
                raise StopRun("Type an answer, or press Skip.")
            problem = sensitive_problem(text)
            if problem:  # never saved, never sent to the AI
                raise StopRun(f"That looks like it contains {problem}. Playbooks never store those, so it was not "
                              "saved or sent anywhere. Please answer without it.")
        if self.pending:
            self.answers[-1]["follow_up_answer"] = text if not skip else "(skipped)"
            self.pending = None
        elif self.index < len(self.qs):
            q = self.qs[self.index]
            entry = {"n": q["n"], "topic": q["topic"], "question": q["question"], "answer": text}
            self.index += 1
            if skip or text.lower().startswith(SKIP_WORDS):
                entry["answer"] = "(skipped, not known yet)"
            else:
                follow = self._follow_up(q, text)
                if follow:
                    entry["follow_up"] = follow
                    self.pending = {"n": q["n"], "text": follow}
            self.answers.append(entry)
            self._save(**entry)
        else:
            raise StopRun("Every question is answered. Draft the playbook next.")
        self._store()
        if not self.pending and self.index >= len(self.qs):
            self.log.write("Interview finished", f"{len(self.answers)} answers saved")
        return self.state()

    def draft(self):
        if self.pending or self.index < len(self.qs):
            raise StopRun("Finish the interview first.")
        if self.drafted:
            raise StopRun("The playbook was already drafted. Approve or reject the changes below.")
        draft = self._draft()
        suggested, refused = [], []
        for change, reason in draft:
            try:
                suggested.append(playbook.suggest(self.folder, change, reason, f"Lead Agent (onboarding with {self.person})", log=self.log))
            except StopRun as e:
                refused.append({"change": json.dumps(change)[:200], "why": str(e)})
                self.log.write("Draft change refused by the safety floor", f"{json.dumps(change)[:200]} | {e}")
        self.drafted, self.refused = True, refused
        self._store()
        self.log.write("Playbook drafted", f"{len(suggested)} changes suggested, {len(refused)} refused by the safety floor")
        return {"suggested": suggested, "refused": refused}


def main():
    ap = argparse.ArgumentParser(description="Onboard a (fake) client with the Lead Agent.")
    ap.add_argument("client", help="A client folder name, or a new client's name in quotes")
    ap.add_argument("--type", default=None, help="For a new client: restaurant or contractor")
    args = ap.parse_args()
    try:
        folder = petra_common.CLIENTS / args.client
        if not folder.exists():
            if not args.type:
                raise StopRun("That client does not exist yet. Add --type restaurant or --type contractor to create it.")
            folder = new_client_folder(args.client, args.type)
            print(f"Created a new FAKE client folder: clients/{folder.name}")
        person = input("Your name (for the audit trail): ").strip()
        Onboarding(folder, person, ask=input, say=print).run()
    except StopRun as e:
        print(f"\nSTOPPED: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped. Answers so far are saved in the client's conversations folder.")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tools"))
    main()
