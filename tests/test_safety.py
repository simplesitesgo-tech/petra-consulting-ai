"""
Petra Consulting AI: safety tests for the Transaction Sorter

Proves the sorter STOPS when it should and keeps client data private.
Every test works on a throwaway copy of a fake client in a temporary folder,
never on the real client folders. No AI is called, so these tests are free.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_safety.py
"""

import hashlib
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
sys.path.insert(0, str(ROOT / "agents" / "transaction-sorter"))

import petra_common  # noqa: E402
import sorter  # noqa: E402
from petra_common import StopRun  # noqa: E402

SOURCE_CLIENT = "bayside-plumbing-drain"
OTHER_CLIENT = "marias-tacos"


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def folder_fingerprint(folder):
    return {str(p.relative_to(folder)): fingerprint(p) for p in sorted(folder.rglob("*")) if p.is_file()}


class Sandbox:
    """A temporary copy of the client folders. Deleted afterwards."""

    def __enter__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="petra-safety-"))
        for name in (SOURCE_CLIENT, OTHER_CLIENT):
            shutil.copytree(ROOT / "clients" / name, self.dir / name)
            for sub in ("results", "review", "logs"):
                shutil.rmtree(self.dir / name / sub, ignore_errors=True)
                (self.dir / name / sub).mkdir()
            (self.dir / name / "vendor-memory.json").write_text("{}\n")
            shutil.rmtree(self.dir / name / "answer-key", ignore_errors=True)  # sorter must never need it
        self.old = petra_common.CLIENTS
        petra_common.CLIENTS = self.dir
        return self.dir

    def __exit__(self, *exc):
        petra_common.CLIENTS = self.old
        shutil.rmtree(self.dir, ignore_errors=True)


class FakeAnthropic:
    """Stands in for the real AI. Records exactly what would have been sent."""
    sent = []

    def __init__(self, *a, **k):
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        FakeAnthropic.sent.append(kwargs)
        text = kwargs["messages"][0]["content"]
        refs = [line.split(":")[0] for line in text.splitlines() if line.startswith("v") and ":" in line]
        decisions = [types.SimpleNamespace(model_dump=lambda r=r: {
            "vendor_ref": r, "category": "Materials and Parts", "confidence": "high",
            "personal": False, "reason": "Test answer."}, vendor_ref=r) for r in refs]
        return types.SimpleNamespace(
            stop_reason="end_turn",
            parsed_output=types.SimpleNamespace(decisions=decisions),
            usage=types.SimpleNamespace(input_tokens=0, output_tokens=0),
        )


def expect_stop(slug, must_mention):
    try:
        sorter.run(slug)
    except StopRun as e:
        assert must_mention.lower() in str(e).lower(), f"Stopped, but the message did not mention '{must_mention}': {e}"
        return str(e)
    raise AssertionError("The sorter did NOT stop.")


def assert_nothing_saved(folder, memory_before):
    assert not list((folder / "results").glob("*")), "Results were saved even though the run stopped."
    assert fingerprint(folder / "vendor-memory.json") == memory_before, "Vendor memory changed even though the run stopped."


# ----------------------------------------------------------------- the tests

def test_off_by_one_cent():
    """A statement that is off by $0.01 must stop the run before anything is sorted."""
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        stmt = sorted((f / "bank-files").glob("checking_*.csv"))[2]
        import csv
        import io
        lines = stmt.read_text().splitlines()
        for i in range(len(lines) - 1, -1, -1):
            if "ENDING BALANCE" in lines[i]:
                row = next(csv.reader([lines[i]]))
                row[3] = petra_common.money(petra_common.to_cents(row[3]) + 1)  # add one cent
                out = io.StringIO()
                csv.writer(out).writerow(row)
                lines[i] = out.getvalue().strip()
                break
        stmt.write_text("\n".join(lines) + "\n")
        memory = fingerprint(f / "vendor-memory.json")
        msg = expect_stop(SOURCE_CLIENT, "tie-out failed")
        assert_nothing_saved(f, memory)
        log = (f / "logs" / "activity-log.csv").read_text()
        assert "TIE-OUT FAILED" in log, "The failed tie-out was not written to the audit log."
        review = (f / "review" / "needs-review.csv").read_text()
        assert "Tie-out failed" in review, "The failed tie-out was not put on the Needs Review list."
        return f"Stopped with: {msg[:90]}..."


def test_months_do_not_connect():
    """A missing month (so one month's end does not equal the next month's start) must stop the run."""
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        sorted((f / "bank-files").glob("credit-card_*.csv"))[3].unlink()
        memory = fingerprint(f / "vendor-memory.json")
        expect_stop(SOURCE_CLIENT, "tie-out failed")
        assert_nothing_saved(f, memory)
        return "Stopped: months do not connect"


def test_real_client_lock():
    """A client NOT marked as fake must be refused."""
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        info = json.loads((f / "client-info.json").read_text())
        info["is_fake_test_client"] = False
        (f / "client-info.json").write_text(json.dumps(info))
        expect_stop(SOURCE_CLIENT, "not marked as a fake test client")
        assert_nothing_saved(f, fingerprint(f / "vendor-memory.json"))
        return "Refused to run on a client not marked as fake"


def test_broken_file():
    """A statement with a broken header, or an unreadable date, must stop the run."""
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        stmt = sorted((f / "bank-files").glob("checking_*.csv"))[0]
        good = stmt.read_text()
        stmt.write_text(good.replace("Date,Description,Amount,Balance", "When,What,HowMuch,Balance"))
        expect_stop(SOURCE_CLIENT, "header")
        stmt.write_text(good.replace("05/14/2026", "May 14th", 1))
        expect_stop(SOURCE_CLIENT, "date")
        for p in (f / "bank-files").glob("*.csv"):
            p.unlink()
        expect_stop(SOURCE_CLIENT, "No statement files")
        return "Stopped on a broken header, an unreadable date, and missing files"


def test_bad_folder_name():
    """Folder names like ../other must be refused, so an agent cannot wander outside clients/."""
    with Sandbox():
        expect_stop("../marias-tacos", "not a valid client folder name")
        expect_stop("no-such-client", "No client folder")
        return "Refused ../ tricks and unknown clients"


def test_ai_unavailable():
    """If the AI cannot be reached, stop, and save no partial results or vendor memory."""
    import anthropic
    import httpx2

    class DownAnthropic(FakeAnthropic):
        def _parse(self, **kwargs):
            raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com"))

    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        memory = fingerprint(f / "vendor-memory.json")
        real, anthropic.Anthropic = anthropic.Anthropic, DownAnthropic
        try:
            import os
            os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
            expect_stop(SOURCE_CLIENT, "could not reach anthropic")
        finally:
            anthropic.Anthropic = real
        assert_nothing_saved(f, memory)
        return "Stopped cleanly when the AI was unreachable"


def test_privacy():
    """What is sent to AI must not include the client name, account numbers, or balances.
    Running one client must not touch another client's files."""
    import anthropic
    import os
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        other_before = folder_fingerprint(d / OTHER_CLIENT)
        FakeAnthropic.sent = []
        real, anthropic.Anthropic = anthropic.Anthropic, FakeAnthropic
        os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
        try:
            sorter.run(SOURCE_CLIENT)
        finally:
            anthropic.Anthropic = real
        assert FakeAnthropic.sent, "Nothing was sent to the AI stand-in, so privacy could not be checked."
        sent_text = json.dumps([{k: v for k, v in s.items() if k in ("system", "messages")} for s in FakeAnthropic.sent])
        info = json.loads((f / "client-info.json").read_text())
        name = info["client_name"]
        assert name.lower() not in sent_text.lower(), "The client's name was sent to the AI."
        assert "Bayside" not in sent_text, "Part of the client's name was sent to the AI."
        for mask in ("xxxx2281", "xxxx5506", "2281", "5506"):
            assert mask not in sent_text, f"An account number ({mask}) was sent to the AI."
        stmts = petra_common.read_all_statements(f)
        balances = {petra_common.pretty(s["end"]) for s in stmts} | {petra_common.pretty(s["start"]) for s in stmts}
        leaked = [b for b in balances if b in sent_text]
        assert not leaked, f"Statement balances were sent to the AI: {leaked}"
        assert folder_fingerprint(d / OTHER_CLIENT) == other_before, "Another client's files were changed."
        memory = json.loads((f / "vendor-memory.json").read_text())
        assert memory, "Vendor memory was not saved for this client."
        return (f"{len(FakeAnthropic.sent)} AI request(s) checked: no client name, no account numbers, "
                f"no balances. The other client's files were untouched.")


def test_large_payment_flagged():
    """SOP v1.1: a $14,800 one-time payment must reach a human even when its category is clear.
    Payroll, rent, and card payments must NOT be flagged as large, and a repeat vendor must not be
    flagged as a 'first payment to a new vendor'."""
    import anthropic
    import csv
    import os
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        real, anthropic.Anthropic = anthropic.Anthropic, FakeAnthropic
        os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
        try:
            summary = sorter.run(SOURCE_CLIENT)
        finally:
            anthropic.Anthropic = real
        stamp = summary["run_id"].replace("run-", "")
        rows = list(csv.DictReader(open(f / "results" / f"transaction-sorter_{stamp}.csv")))
        truck = [r for r in rows if "BAY AREA FORD" in r["description"]]
        assert truck and truck[0]["needs_review"] == "yes" and "Large purchase" in truck[0]["reason"], \
            "The $14,800 truck payment was NOT sent to review as a large purchase."
        for r in rows:
            if r["category"] in ("Payroll", "Payroll Taxes", "Rent", "Credit Card Payment (Transfer)"):
                assert "Large purchase" not in r["reason"], f"{r['category']} was wrongly flagged as a large purchase."
            if "TRENCHLESS" in r["description"]:
                assert "First payment to a new vendor" not in r["reason"], "A repeat vendor was flagged as new."
        return "The $14,800 truck payment was flagged; payroll, rent, card payments, and repeat vendors were not"


def test_payment_app_always_reviewed():
    """SOP v1.2: a Venmo payment must reach a human EVERY time, even when vendor memory
    already says 'Subcontractors' with medium confidence (the exact case that slipped through)."""
    import anthropic
    import csv
    import os
    with Sandbox() as d:
        f = d / SOURCE_CLIENT
        (f / "vendor-memory.json").write_text(json.dumps({
            "VENMO PAYMENT INDN:CARLOS MENDOZA": {
                "category": "Subcontractors", "confidence": "medium", "source": "ai", "status": "active",
                "always_review": False, "reason": "test", "example": "VENMO DES:PAYMENT INDN:CARLOS MENDOZA",
                "first_seen": "2026-01-01", "last_seen": "2026-01-01", "times_seen": 1}}))
        real, anthropic.Anthropic = anthropic.Anthropic, FakeAnthropic
        os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-only")
        try:
            summary = sorter.run(SOURCE_CLIENT)
        finally:
            anthropic.Anthropic = real
        stamp = summary["run_id"].replace("run-", "")
        rows = list(csv.DictReader(open(f / "results" / f"transaction-sorter_{stamp}.csv")))
        venmo = [r for r in rows if "VENMO" in r["description"]]
        assert venmo, "The test client has no Venmo payment to check."
        for r in venmo:
            assert r["needs_review"] == "yes" and "payment app" in r["reason"], "A Venmo payment skipped review."
            assert r["confidence"] == "medium", f"Memory upgraded medium confidence to {r['confidence']}."
        memory = json.loads((f / "vendor-memory.json").read_text())
        assert memory["VENMO PAYMENT INDN:CARLOS MENDOZA"]["always_review"] is True, \
            "The Venmo vendor was not switched to 'always review' in vendor memory."
        return "Venmo reached a human even with a trusted memory entry; confidence stayed medium; vendor set to always review"


TESTS = [
    ("Statement off by one cent stops the run", test_off_by_one_cent),
    ("Months that do not connect stop the run", test_months_do_not_connect),
    ("Real-client lock refuses non-fake clients", test_real_client_lock),
    ("Broken or missing files stop the run", test_broken_file),
    ("Bad folder names are refused", test_bad_folder_name),
    ("AI unavailable: clean stop, nothing saved", test_ai_unavailable),
    ("Privacy: nothing sensitive sent, clients kept separate", test_privacy),
    ("Large one-time payments always reach a human", test_large_payment_flagged),
    ("Payment apps always reach a human", test_payment_app_always_reviewed),
]


def main():
    print("\nPetra Consulting AI: safety tests (no AI used, nothing real touched)\n")
    failures = 0
    for title, fn in TESTS:
        try:
            detail = fn()
            print(f"  PASS  {title}\n        {detail}")
        except AssertionError as e:
            failures += 1
            print(f"  FAIL  {title}\n        {e}")
        except Exception as e:  # an unexpected crash is also a failure
            failures += 1
            print(f"  FAIL  {title}\n        Unexpected error: {type(e).__name__}: {e}")
    print(f"\n{len(TESTS) - failures} of {len(TESTS)} safety tests passed.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
