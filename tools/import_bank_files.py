"""
Petra Consulting AI: import bank downloads

Turns the CSV files a bank lets you download (Chase, Bank of America, Wells
Fargo) into Petra's standard monthly statement files, then ties them out to the
balances printed on the monthly PDF statements.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    ./petra import CLIENT

BEFORE RUNNING, put files here (inside the client's folder):
    bank-files/downloads/checking/        checking account downloads (any file name)
    bank-files/downloads/credit-card/     credit card downloads (any file name)
    bank-files/statement-balances.csv     one line per monthly PDF statement:
        account,statement_start,statement_end,beginning_balance,ending_balance
        checking,2026-08-01,2026-08-31,24815.42,33402.43
        credit-card,2026-07-23,2026-08-22,3412.55,9964.31
    For credit cards, the balance is the amount OWED (the "New Balance" on the statement).

It STOPS, writes nothing, and explains why if:
  * a file's bank cannot be recognized, or it is in the wrong folder
  * the same file was already imported, or two downloads overlap in dates
  * a transaction falls outside every statement period
  * statements do not connect (gaps, or a balance that does not carry over)
  * a statement does not tie out to the cent
  * standard files for those months already exist (add --replace to redo them)

The original downloads are kept, unchanged, in bank-files/originals/.
"""

import csv
import datetime as dt
import hashlib
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_formats import BANK_NAMES, FORMAT_ACCOUNT, parse  # noqa: E402
from petra_common import (  # noqa: E402
    AuditLog, StopRun, client_folder, load_client_info, money, pretty, read_date, to_cents,
)

AGENT = "Bank Import"
FOLDERS = {"checking": "checking", "card": "credit-card"}
HISTORY_HEADER = ["imported_at", "account", "file", "sha256", "bank_format", "first_date", "last_date", "transactions"]


def read_balances(path):
    if not path.exists():
        raise StopRun("bank-files/statement-balances.csv is missing. Copy the beginning and ending balance "
                      "from each monthly PDF statement into it (see ./petra import help in HOW-TO-RUN.md).")
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(line for line in f if line.strip() and not line.startswith("#"))]
    need = {"account", "statement_start", "statement_end", "beginning_balance", "ending_balance"}
    if not rows or not need <= set(rows[0]):
        raise StopRun(f"statement-balances.csv needs these columns: {', '.join(sorted(need))}")
    out = {"checking": [], "card": []}
    for n, r in enumerate(rows, 2):
        acct = r["account"].strip().lower()
        acct = "card" if acct in ("credit-card", "card", "credit card") else acct
        if acct not in out:
            raise StopRun(f"statement-balances.csv line {n}: account must be 'checking' or 'credit-card'.")
        s = {"start_date": read_date(r["statement_start"], "statement-balances.csv", n),
             "end_date": read_date(r["statement_end"], "statement-balances.csv", n),
             "start": to_cents(r["beginning_balance"]), "end": to_cents(r["ending_balance"])}
        if s["end_date"] < s["start_date"]:
            raise StopRun(f"statement-balances.csv line {n}: the statement ends before it starts.")
        s["period"] = s["end_date"].strftime("%Y-%m")
        out[acct].append(s)
    for acct, stmts in out.items():
        stmts.sort(key=lambda s: s["start_date"])
        periods = [s["period"] for s in stmts]
        if len(periods) != len(set(periods)):
            raise StopRun(f"statement-balances.csv: two {acct} statements end in the same month. Petra files "
                          "statements by the month they end, so each month can only have one.")
        for a, b in zip(stmts, stmts[1:]):
            if b["start_date"] != a["end_date"] + dt.timedelta(days=1):
                raise StopRun(f"{acct} statements do not connect: one ends {a['end_date']} and the next starts "
                              f"{b['start_date']}. Check statement-balances.csv for a missing or mistyped statement.")
            if b["start"] != a["end"]:
                raise StopRun(f"{acct} statement starting {b['start_date']} begins at {pretty(b['start'])}, but the "
                              f"previous statement ended at {pretty(a['end'])}. Check statement-balances.csv.")
    return out


def run(slug, replace=False):
    folder = client_folder(slug)
    info = load_client_info(folder)
    if info.get("is_fake_test_client") is not True:
        raise StopRun("Bank import only runs on fake test clients until the owner says otherwise in writing.")
    import playbook
    if not playbook.team_on(folder, "importer"):
        raise StopRun("The Importer is not on this client's team (see the client's playbook).")
    bank_dir = folder / "bank-files"
    run_id = "import-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log = AuditLog(folder, AGENT, run_id)
    log.write("Import started", f"client folder {slug}")
    try:
        return _run(folder, bank_dir, replace, log)
    except StopRun as e:
        log.write("STOPPED", str(e))
        raise


def _run(folder, bank_dir, replace, log):
    history_path = bank_dir / "import-history.csv"
    seen = {}
    if history_path.exists():
        with open(history_path, newline="") as f:
            seen = {r["sha256"]: r for r in csv.DictReader(f)}

    # 1. Read every download and check it is the right bank, folder, and not a repeat
    files = {"checking": [], "card": []}
    for acct, sub in FOLDERS.items():
        d = bank_dir / "downloads" / sub
        for path in sorted(d.glob("*")) if d.exists() else []:
            if path.name.startswith(".") or path.is_dir():
                continue
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                raise StopRun(f"{sub}/{path.name} was already imported on {seen[digest]['imported_at'][:10]} "
                              f"(as {seen[digest]['file']}). Remove it so nothing is counted twice.")
            try:
                parsed = parse(raw.decode("utf-8-sig"))
            except StopRun as e:
                raise StopRun(f"{sub}/{path.name}: {e}")
            where = FORMAT_ACCOUNT[parsed["format"]]
            if where not in ("either", acct):
                raise StopRun(f"{sub}/{path.name} is a {BANK_NAMES[parsed['format']]} file, but it is in the "
                              f"{sub} folder. Move it to the right folder.")
            if not parsed["txns"]:
                raise StopRun(f"{sub}/{path.name} has no transactions.")
            parsed.update(path=path, sha256=digest, first=parsed["txns"][0]["date"], last=parsed["txns"][-1]["date"])
            files[acct].append(parsed)
            log.write("Read download", f"{sub}/{path.name}: {BANK_NAMES[parsed['format']]}, "
                                       f"{len(parsed['txns'])} transactions, {parsed['first']} to {parsed['last']}")
    if not files["checking"] and not files["card"]:
        raise StopRun("No downloads found. Put them in bank-files/downloads/checking/ and bank-files/downloads/credit-card/.")

    # 2. Downloads for the same account must not overlap (that would count transactions twice)
    for acct, parsed_files in files.items():
        parsed_files.sort(key=lambda p: p["first"])
        for a, b in zip(parsed_files, parsed_files[1:]):
            if b["first"] <= a["last"]:
                raise StopRun(f"{a['path'].name} ({a['first']} to {a['last']}) and {b['path'].name} "
                              f"({b['first']} to {b['last']}) overlap in dates, so some transactions could be "
                              "counted twice. Download non-overlapping date ranges.")

    # 3. Put every transaction in its statement and tie each statement out to the PDF balances
    balances = read_balances(bank_dir / "statement-balances.csv")
    outputs = []
    for acct, parsed_files in files.items():
        if not parsed_files:
            continue
        txns = [t for p in parsed_files for t in p["txns"]]
        stmts = [s for s in balances[acct]
                 if s["end_date"] >= min(p["first"] for p in parsed_files)
                 and s["start_date"] <= max(p["last"] for p in parsed_files)]
        if not stmts:
            raise StopRun(f"No {acct} statement in statement-balances.csv covers the downloaded dates "
                          f"({txns[0]['date']} to {txns[-1]['date']}).")
        outside = [t for t in txns if not any(s["start_date"] <= t["date"] <= s["end_date"] for s in stmts)]
        if outside:
            raise StopRun(f"{len(outside)} {acct} transaction(s) are not inside any statement period (first one: "
                          f"{outside[0]['date']} {outside[0]['description']}). Add that statement's balances to "
                          "statement-balances.csv, or download only the statement dates.")
        for s in stmts:
            s_txns = [t for t in txns if s["start_date"] <= t["date"] <= s["end_date"]]
            activity = sum(t["cents"] for t in s_txns)
            expected = s["start"] - activity if acct == "card" else s["start"] + activity
            label = f"{acct} statement {s['start_date']} to {s['end_date']}"
            if expected != s["end"]:
                hint = ""
                flipped = s["start"] + activity if acct == "card" else s["start"] - activity
                if flipped == s["end"]:
                    hint = " The money in and money out signs look reversed in this download."
                elif min(p["first"] for p in parsed_files) > s["start_date"] or max(p["last"] for p in parsed_files) < s["end_date"]:
                    hint = f" The downloads do not cover the whole statement ({s['start_date']} to {s['end_date']})."
                raise StopRun(f"TIE-OUT FAILED for {label}: beginning {pretty(s['start'])} and the downloaded "
                              f"transactions give {pretty(expected)}, but the PDF statement says {pretty(s['end'])} "
                              f"(off by {pretty(s['end'] - expected)}).{hint} Nothing was imported.")
            # The bank's own running balance, when the file has one, must agree too
            with_bal = [t for t in s_txns if t["bank_balance"] is not None]
            if with_bal and with_bal[-1]["bank_balance"] != s["end"]:
                raise StopRun(f"{label}: the bank's running balance on the last day is {pretty(with_bal[-1]['bank_balance'])} "
                              f"but the PDF statement says {pretty(s['end'])}. Nothing was imported.")
            log.write("Import tie-out passed", f"{label}: {pretty(s['start'])} and {len(s_txns)} transactions "
                                               f"= {pretty(s['end'])}")
            outputs.append((acct, s, s_txns))
        for p in parsed_files:
            summ = p["summary"]
            for key, (when, amount) in summ.items():
                match = [s for s in stmts if (s["start_date"] if key == "beginning" else s["end_date"]) == when]
                if match and (match[0]["start"] if key == "beginning" else match[0]["end"]) != amount:
                    raise StopRun(f"{p['path'].name}: the bank file's {key} balance ({pretty(amount)} on {when}) does "
                                  "not match statement-balances.csv. Check for a typo. Nothing was imported.")

    # 4. Do not silently overwrite months that were already imported
    targets = []
    for acct, s, s_txns in outputs:
        name = f"{'checking' if acct == 'checking' else 'credit-card'}_{s['period']}.csv"
        if (bank_dir / name).exists() and not replace:
            raise StopRun(f"bank-files/{name} already exists. To import that month again on purpose, "
                          "run: ./petra import CLIENT --replace")
        targets.append((bank_dir / name, acct, s, s_txns))

    # 5. Everything checked. Now write the standard monthly files.
    formats = {acct: ", ".join(sorted({BANK_NAMES[p["format"]] for p in pf})) for acct, pf in files.items() if pf}
    for path, acct, s, s_txns in targets:
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", newline="") as f:
            f.write(f"# Imported by Petra Consulting AI from {formats[acct]} download(s). "
                    f"Balances from the PDF statement {s['start_date']} to {s['end_date']}.\n")
            f.write("# Amount: negative = money out (or a card charge), positive = money in (or a card payment or refund).\n")
            w = csv.writer(f)
            w.writerow(["Date", "Description", "Amount", "Balance Owed" if acct == "card" else "Balance"])
            w.writerow([s["start_date"].isoformat(), "BEGINNING BALANCE", "", money(s["start"])])
            bal = s["start"]
            for t in s_txns:
                bal = bal - t["cents"] if acct == "card" else bal + t["cents"]
                w.writerow([t["date"].isoformat(), t["description"], money(t["cents"]), money(bal)])
            w.writerow([s["end_date"].isoformat(), "ENDING BALANCE", "", money(s["end"])])
        tmp.replace(path)
        log.write("Wrote statement file", f"bank-files/{path.name}: {len(s_txns)} transactions")

    # 6. Keep the originals, unchanged, and remember them so they are never imported twice
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    new_history = not history_path.exists()
    with open(history_path, "a", newline="") as h:
        hw = csv.writer(h)
        if new_history:
            hw.writerow(HISTORY_HEADER)
        for acct, parsed_files in files.items():
            for p in parsed_files:
                dest = bank_dir / "originals" / stamp / FOLDERS[acct] / p["path"].name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p["path"]), dest)
                hw.writerow([dt.datetime.now().isoformat(timespec="seconds"), acct, p["path"].name, p["sha256"],
                             p["format"], p["first"], p["last"], len(p["txns"])])
                log.write("Kept original", f"bank-files/originals/{stamp}/{FOLDERS[acct]}/{p['path'].name}")
    log.write("Import finished", f"{len(targets)} statement files written")
    return {"files": [str(t[0].name) for t in targets], "formats": formats,
            "statements": [(a, s["start_date"], s["end_date"], len(tx)) for a, s, tx in outputs]}


def main():
    args = [a for a in sys.argv[1:] if a != "--replace"]
    if len(args) != 1:
        print("Usage: ./petra import CLIENT [--replace]")
        sys.exit(2)
    try:
        result = run(args[0], replace="--replace" in sys.argv)
    except StopRun as e:
        print(f"\nSTOPPED: {e}")
        print("Nothing was imported. The downloads were left where they are.")
        sys.exit(1)
    print("\nImport finished. Every statement ties out to the PDF balances, to the cent.")
    for acct, start, end, n in result["statements"]:
        print(f"  {acct:<9} {start} to {end}: {n} transactions")
    print("Banks: " + "; ".join(f"{a}: {b}" for a, b in result["formats"].items()))
    print(f"Next: ./petra sort {args[0]}")


if __name__ == "__main__":
    main()
