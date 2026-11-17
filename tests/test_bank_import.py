"""
Petra Consulting AI: bank import tests

Builds FAKE downloads in the Chase, Bank of America, and Wells Fargo layouts from
Maria's Tacos' fake statements, imports them, and proves the result is exactly
the same data. Then feeds the importer broken files to prove it stops safely.
Everything happens in a temporary folder. No AI is used. Nothing real is touched.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tests/test_bank_import.py
"""

import builtins
import csv
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import import_bank_files as imp  # noqa: E402
import petra_common  # noqa: E402
from bank_formats import write_download  # noqa: E402
from petra_common import StopRun, money, read_all_statements  # noqa: E402

SOURCE = "marias-tacos"
results = []


def check(name, ok, detail=""):
    ok = bool(ok)
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"\n        {detail}" if detail else ""))


def expect_stop(slug, words, **kw):
    try:
        imp.run(slug, **kw)
    except StopRun as e:
        return words.lower() in str(e).lower(), str(e)
    return False, "did not stop"


class Lab:
    """Temporary clients folder with a fresh copy of the source client each time."""

    def __init__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="petra-import-"))
        self.old = petra_common.CLIENTS
        petra_common.CLIENTS = self.dir
        self.truth = read_all_statements(ROOT / "clients" / SOURCE)
        self.n = 0

    def client(self, bank, card_periods=None, skip_balance_rows=0):
        """Makes a client whose bank-files hold only downloads + statement-balances.csv."""
        self.n += 1
        slug = f"import-test-{self.n}"
        f = self.dir / slug
        shutil.copytree(ROOT / "clients" / SOURCE, f, ignore=shutil.ignore_patterns("results", "review", "logs"))
        for sub in ("results", "review", "logs"):
            (f / sub).mkdir()
        for p in (f / "bank-files").glob("*.csv"):
            p.unlink()
        rows = []
        for acct, sub in (("checking", "checking"), ("card", "credit-card")):
            stmts = [s for s in self.truth if s["account"] == acct]
            txns = [dict(t) for s in stmts for t in s["txns"]]
            first = dt.date.fromisoformat(stmts[0]["period"] + "-01")
            last = max(t["date"] for t in txns).replace(day=31) if txns[-1]["date"].month in (1, 3, 5, 7, 8, 10, 12) else txns[-1]["date"]
            last = dt.date.fromisoformat(stmts[-1]["period"] + "-01").replace(day=28)
            while (last + dt.timedelta(days=1)).month == last.month:
                last += dt.timedelta(days=1)
            text = write_download(bank, acct, txns, stmts[0]["start"], stmts[-1]["end"], first, last, seed=3)
            d = f / "bank-files" / "downloads" / sub
            d.mkdir(parents=True)
            (d / f"{bank}_{sub}.csv").write_text(text)
            if acct == "card" and card_periods:
                bal = stmts[0]["start"]
                for a, b in card_periods:
                    act = sum(t["cents"] for t in txns if a <= t["date"] <= b)
                    rows.append([sub, a.isoformat(), b.isoformat(), money(bal), money(bal - act)])
                    bal -= act
            else:
                for s in stmts:
                    y, m = (int(x) for x in s["period"].split("-"))
                    end = dt.date(y, m, 28)
                    while (end + dt.timedelta(days=1)).month == m:
                        end += dt.timedelta(days=1)
                    rows.append([sub, f"{s['period']}-01", end.isoformat(), money(s["start"]), money(s["end"])])
        if skip_balance_rows:
            rows = rows[:-skip_balance_rows]
        with open(f / "bank-files" / "statement-balances.csv", "w", newline="") as h:
            w = csv.writer(h)
            w.writerow(["account", "statement_start", "statement_end", "beginning_balance", "ending_balance"])
            w.writerows(rows)
        return slug, f

    def close(self):
        petra_common.CLIENTS = self.old
        shutil.rmtree(self.dir, ignore_errors=True)


def same_data(truth, folder):
    got = read_all_statements(folder)
    if len(got) != len(truth):
        return False, f"{len(got)} statements instead of {len(truth)}"
    for a, b in zip(truth, got):
        if (a["account"], a["period"], a["start"], a["end"]) != (b["account"], b["period"], b["start"], b["end"]):
            return False, f"{a['account']} {a['period']} balances differ"
        ta = [(t["id"], t["date"], t["description"], t["cents"]) for t in a["txns"]]
        tb = [(t["id"], t["date"], t["description"], t["cents"]) for t in b["txns"]]
        if ta != tb:
            return False, f"{a['account']} {a['period']} transactions differ"
    return True, ""


def nothing_written(f):
    return not list((f / "bank-files").glob("c*_*.csv")) and list((f / "bank-files" / "downloads").rglob("*.csv"))


def main():
    print("\nPetra Consulting AI: bank import tests (fake files only, no AI, nothing real touched)\n")
    lab = Lab()
    real_print = builtins.print
    try:
        # Round trips: each bank's layout must import to exactly the same data, same IDs
        for bank, label in (("chase", "Chase"), ("bofa", "Bank of America"), ("wellsfargo", "Wells Fargo")):
            slug, f = lab.client(bank)
            imp.run(slug)
            ok, why = same_data(lab.truth, f)
            moved = list((f / "bank-files" / "originals").rglob("*.csv"))
            left = list((f / "bank-files" / "downloads").rglob("*.csv"))
            check(f"{label} checking + card import to exactly the same data (240 transactions, same IDs)",
                  ok and len(moved) == 2 and not left, why or "Originals kept unchanged in bank-files/originals/")

        # The answer key still lines up, so accuracy tests work on imported files
        slug, f = lab.client("chase")
        imp.run(slug)
        key = {r["transaction_id"]: r for r in csv.DictReader(l for l in open(f / "answer-key" / "answer-key.csv") if not l.startswith("#"))}
        got = {t["id"]: t for s in read_all_statements(f) for t in s["txns"]}
        check("Imported transaction IDs line up with the answer key",
              all(key[i]["description"] == t["description"] and key[i]["amount"] == money(t["cents"]) for i, t in got.items()))

        # Credit card cycles that do not follow calendar months (closing date on the 22nd)
        D = dt.date
        periods = [(D(2026, 8, 1), D(2026, 8, 22)), (D(2026, 8, 23), D(2026, 9, 22)), (D(2026, 9, 23), D(2026, 10, 31))]
        slug, f = lab.client("chase", card_periods=periods)
        imp.run(slug)
        cards = [s for s in read_all_statements(f) if s["account"] == "card"]
        check("Card statements that close on the 22nd (not month end) import and tie out",
              [(s["txns"][0]["date"] >= p[0] and s["txns"][-1]["date"] <= p[1]) for s, p in zip(cards, periods)] == [True] * 3)

        # ---------------- broken files: each must STOP and write nothing
        slug, f = lab.client("chase")
        (f / "bank-files" / "downloads" / "checking" / "chase_checking.csv").write_text("Foo,Bar,Baz\n1,2,3\n")
        ok, msg = expect_stop(slug, "could not recognize")
        check("Unknown bank layout stops the import", ok and nothing_written(f), msg[:100])

        slug, f = lab.client("chase")
        shutil.move(f / "bank-files" / "downloads" / "credit-card" / "chase_credit-card.csv",
                    f / "bank-files" / "downloads" / "checking" / "oops.csv")
        ok, msg = expect_stop(slug, "move it to the right folder")
        check("A credit card file in the checking folder stops the import", ok and nothing_written(f), msg[:100])

        slug, f = lab.client("chase")
        (f / "bank-files" / "statement-balances.csv").unlink()
        ok, msg = expect_stop(slug, "statement-balances.csv is missing")
        check("Missing PDF statement balances stops the import", ok and nothing_written(f), msg[:100])

        slug, f = lab.client("wellsfargo")
        p = f / "bank-files" / "downloads" / "checking" / "wellsfargo_checking.csv"
        lines = p.read_text().splitlines()
        p.write_text("\n".join(lines[:10] + lines[11:]) + "\n")  # one transaction missing from the download
        ok, msg = expect_stop(slug, "tie-out failed")
        check("A download missing one transaction fails the tie-out and stops", ok and nothing_written(f), msg[:140])

        slug, f = lab.client("bofa")
        p = f / "bank-files" / "downloads" / "credit-card" / "bofa_credit-card.csv"
        rows = list(csv.reader(p.read_text().splitlines()))
        for r in rows[1:]:
            r[4] = r[4][1:] if r[4].startswith("-") else "-" + r[4]
        with open(p, "w", newline="") as h:
            csv.writer(h).writerows(rows)
        ok, msg = expect_stop(slug, "signs look reversed")
        check("Reversed money in / money out signs are caught and explained", ok and nothing_written(f), msg[:140])

        slug, f = lab.client("chase", skip_balance_rows=1)
        ok, msg = expect_stop(slug, "not inside any statement period")
        check("Transactions outside every statement period stop the import", ok and nothing_written(f), msg[:120])

        slug, f = lab.client("chase")
        p = f / "bank-files" / "downloads" / "checking" / "chase_checking.csv"
        rows = p.read_text().splitlines()
        header, body = rows[0], rows[1:]
        (p.parent / "part1.csv").write_text("\n".join([header] + body[: len(body) // 2 + 5]) + "\n")
        (p.parent / "part2.csv").write_text("\n".join([header] + body[len(body) // 2:]) + "\n")
        p.unlink()
        ok, msg = expect_stop(slug, "overlap")
        check("Two downloads that overlap in dates stop the import (no double counting)", ok and nothing_written(f), msg[:120])

        slug, f = lab.client("bofa")
        bal = f / "bank-files" / "statement-balances.csv"
        bal.write_text(bal.read_text().replace(money(lab.truth[0]["end"]), money(lab.truth[0]["end"] + 100), 1))
        try:
            imp.run(slug)
            ok, msg = False, "did not stop"
        except StopRun as e:
            ok, msg = True, str(e)
        check("A typo in the PDF balances stops the import", ok and nothing_written(f), msg[:120])

        # Already imported: the same file again, and months that already exist
        slug, f = lab.client("chase")
        imp.run(slug)
        orig = next((f / "bank-files" / "originals").rglob("chase_checking.csv"))
        shutil.copy(orig, f / "bank-files" / "downloads" / "checking" / "again.csv")
        ok, msg = expect_stop(slug, "already imported")
        check("Importing the same file twice is refused", ok, msg[:100])
        (f / "bank-files" / "downloads" / "checking" / "again.csv").unlink()
        shutil.copy(orig, f / "bank-files" / "downloads" / "checking" / "again.csv")
        (f / "bank-files" / "import-history.csv").unlink()  # pretend history was lost: existing months still protect us
        ok, msg = expect_stop(slug, "already exists")
        check("Months that were already imported are not overwritten without --replace", ok, msg[:100])

        log = (f / "logs" / "activity-log.csv").read_text()
        check("Imports and stops are written to the audit log",
              "Import tie-out passed" in log and "STOPPED" in log and "Kept original" in log)

        # Real-client lock
        slug, f = lab.client("chase")
        info = f / "client-info.json"
        info.write_text(info.read_text().replace('"is_fake_test_client": true', '"is_fake_test_client": false'))
        ok, msg = expect_stop(slug, "fake test clients")
        check("Import refuses clients not marked as fake", ok and nothing_written(f), msg[:80])
    finally:
        builtins.print = real_print
        lab.close()

    print(f"\n{sum(results)} of {len(results)} bank import tests passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
