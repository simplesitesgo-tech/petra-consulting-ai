"""
Petra Consulting AI: the AI switch and spending cap

Every agent asks this gate BEFORE it talks to the AI. If AI is off, or the call
could go over the monthly cap, the call is refused and the agent uses its free,
code-only path instead. Every AI call that does happen is written to a ledger
with its cost, so the cap counts real spending.

Modes:
  off       no AI at all (the default). Everything runs on code. Free.
  economy   Claude Haiku 5.5, about 40 times cheaper than "best"
  best      Claude Opus 5.5, the most capable (what the agents were built and tested with)

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra ai                          show the mode, the cap, and this month's spending
    ./petra ai off                      turn AI off
    ./petra ai economy --cap 1          AI on with Haiku, at most $1.00 this month
"""

import csv
import datetime as dt
import json
import os
import sys

import petra_common
from petra_common import AuditLog, StopRun

MODES = ("off", "economy", "best")
MODELS = {"economy": "claude-haiku-5-5", "best": "claude-opus-5-5"}
PRICES = {  # dollars per million tokens: (input, output)
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
}
ESTIMATE = {"economy": 0.01, "best": 0.25}  # a safe upper guess for one call, so a call never starts that could cross the cap
DEFAULT = {"mode": "off", "monthly_cap_usd": 0.0}
LEDGER_HEADER = ["at", "agent", "client", "model", "input_tokens", "output_tokens", "cost_usd"]


class AIOff(StopRun):
    """AI is off or the cap is reached. Agents catch this and use their free path."""


def _firm():
    d = petra_common.CLIENTS / "_firm"
    (d / "logs").mkdir(parents=True, exist_ok=True)
    return d


def _test_override():
    """Automated tests run with AI stand-ins (never the real AI). They may lift the switch, but only in a temporary folder."""
    real = (petra_common.PROJECT / "clients").resolve()
    return os.environ.get("PETRA_TEST_AI") == "1" and petra_common.CLIENTS.resolve() != real


def settings():
    path = _firm() / "ai-settings.json"
    s = dict(DEFAULT)
    if path.exists():
        s.update(json.loads(path.read_text()))
    if _test_override():
        s = {"mode": "best", "monthly_cap_usd": 1000.0, "test": True}
    return s


def set_settings(mode, cap, by):
    if not (by or "").strip():
        raise StopRun("Please enter your name first. It goes in the audit trail.")
    if mode not in MODES:
        raise StopRun("AI mode must be off, economy, or best.")
    try:
        cap = round(float(cap), 2)
    except (TypeError, ValueError):
        raise StopRun("The monthly cap must be a dollar amount.")
    if cap < 0 or cap > 100:
        raise StopRun("The monthly cap must be between $0 and $100.")
    if mode != "off" and cap <= 0:
        raise StopRun("Raise the monthly cap above $0 before turning AI on. With a $0 cap, AI stays off.")
    old = settings()
    (_firm() / "ai-settings.json").write_text(json.dumps({"mode": mode, "monthly_cap_usd": cap}, indent=2) + "\n")
    AuditLog(_firm(), "AI Settings", "ai-settings").write(
        "AI settings changed", f"mode {old['mode']} -> {mode}, monthly cap ${old['monthly_cap_usd']:.2f} -> ${cap:.2f}, by {by}")
    return status()


def spent_this_month():
    path = _firm() / "logs" / "ai-spend.csv"
    if not path.exists():
        return 0.0
    month = dt.date.today().strftime("%Y-%m")
    with open(path, newline="") as f:
        return round(sum(float(r["cost_usd"]) for r in csv.DictReader(f) if r["at"].startswith(month)), 4)


def status():
    s = settings()
    spent = spent_this_month()
    return {"mode": s["mode"], "monthly_cap_usd": s["monthly_cap_usd"], "spent_this_month_usd": spent,
            "left_this_month_usd": round(max(0.0, s["monthly_cap_usd"] - spent), 4),
            "model": MODELS.get(s["mode"]), "test": s.get("test", False)}


def check(agent):
    """Call BEFORE every AI request. Returns the model to use, or raises AIOff."""
    s = settings()
    if s["mode"] == "off":
        raise AIOff("AI is off, so this runs free on code only. To use AI, raise the monthly cap and turn AI on.")
    spent = spent_this_month()
    if spent + ESTIMATE[s["mode"]] > s["monthly_cap_usd"]:
        raise AIOff(f"This month's AI cap is reached (${spent:.2f} of ${s['monthly_cap_usd']:.2f}), so this runs free "
                    "on code only.")
    return MODELS[s["mode"]]


def request_options(model):
    """Extra request settings per model. Opus gets server-side refusal fallbacks; Haiku has none."""
    if model.startswith("claude-opus"):
        return {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    return {}


def record(agent, model, usage, client=""):
    """Write one AI call to the ledger. Returns its cost in dollars."""
    pin, pout = PRICES.get(model, PRICES["claude-opus-5-5"])
    tin = getattr(usage, "input_tokens", 0) or 0
    tout = getattr(usage, "output_tokens", 0) or 0
    cost = round((tin * pin + tout * pout) / 1_000_000, 6)
    path = _firm() / "logs" / "ai-spend.csv"
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(LEDGER_HEADER)
        w.writerow([dt.datetime.now().isoformat(timespec="seconds"), agent, client, model, tin, tout, f"{cost:.6f}"])
    return cost


def main():
    args = sys.argv[1:]
    try:
        if args:
            mode = args[0]
            cap = settings()["monthly_cap_usd"]
            if "--cap" in args:
                cap = args[args.index("--cap") + 1]
            name = input("Your name (for the audit trail): ").strip()
            set_settings(mode, cap, name)
        s = status()
        print(f"\nAI mode: {s['mode']}" + (f" ({s['model']})" if s["model"] else " (free, code only)"))
        print(f"Monthly cap: ${s['monthly_cap_usd']:.2f}   Spent this month: ${s['spent_this_month_usd']:.2f}")
    except StopRun as e:
        print(f"STOPPED: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
