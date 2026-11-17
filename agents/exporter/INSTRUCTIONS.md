# Exporter: Instructions (SOP)

**Status:** Approved by the owner. Built in `exporter.py`. Fake data only.
**Version:** 1.0

## Job

Turn one month of a client's sorted and reviewed books into two files:

1. **An Excel workbook** for a Petra accountant to review (Dad's working copy).
2. **A QuickBooks Online import file** of journal entries, which a **person** imports into QuickBooks using QuickBooks' own import screen.

The Exporter **never** puts anything into QuickBooks, never opens QuickBooks or any website, and never marks the books final. It only reads and writes files. Getting the entries into QuickBooks is always a person's step.

The Exporter uses **no AI**. Every step is code, so it is free and every number is exact.

## Inputs (what it reads)

All from the one client's folder, and nothing else:

| File | What it is |
|---|---|
| `results/transaction-sorter_*.csv` and `results/run-summary_*.json` (latest run) | Every transaction with its category, and whether the run tied out |
| `review/needs-review.csv` | The Needs Review list with each person's decision |
| `bank-files/checking_*.csv`, `bank-files/credit-card_*.csv` | The statements, for the tie-out |
| `chart-of-accounts.csv` | Petra's categories and their types |
| `quickbooks-accounts.csv` | **New.** This client's matching list: each Petra category, plus the checking and card accounts, and the exact name of that account in the client's QuickBooks |
| `exports/quickbooks-imports.csv` | **New.** Which months a person has already marked as imported into QuickBooks |
| `client-info.json` | Whether the client is a fake test client |

It never reads the answer key or another client's files.

## Steps

### Step 1: Safety checks

1. Confirm the client is a fake test client (until the owner says otherwise in writing).
2. Find the latest Transaction Sorter run. Its tie-out must have passed. If not, stop.
3. Pick the month: the one the person asked for, or the latest month in the results.
4. Write "Export started" to the log.

### Step 2: Tie-out again (code only)

For the month, exactly as the Report Writer does:

1. Checking: beginning balance + all checking transactions = ending balance.
2. Credit card: beginning amount owed - card activity = ending amount owed.
3. The sorted transactions add up to exactly the statement activity for each account.

**If anything fails: stop and write no files.**

### Step 3: Final category for each transaction (code only)

1. Start with the Sorter's category.
2. If the transaction went to Needs Review and a person decided it (approved or changed), use **the person's category** and record their name.
3. If it is still waiting (no decision, or "asked client"), it is an **open item**.
4. If the Needs Review list belongs to a different Sorter run than the results, stop and say to run the Sorter again. Mixing runs could attach a decision to the wrong transaction.

### Step 4: Build the journal entries (code only)

One journal entry per transaction, so every QuickBooks line traces back to one bank or card line.

| Transaction | Debit | Credit |
|---|---|---|
| Money into checking (sales, deposits) | Checking | The category (for example Sales) |
| Money out of checking (bills, payroll) | The category | Checking |
| A card charge | The category | Credit card |
| A card refund | Credit card | The category |
| A card payment from checking (a matched transfer) | Credit card | Checking |

- A card payment shows up twice, once on the checking statement and once on the card statement. Code pairs the two (same amount, opposite sides) and writes **one** entry, so it is not counted twice. If a transfer has no partner, stop.
- **Journal numbers** come from the transaction ID (for example `PC-C2610-041` for checking, October 2026, line 41). The same month always gets the same numbers, so if anyone tries to import a month twice, QuickBooks' "duplicate journal number" warning catches it.
- Dates are written the way QuickBooks Online (US) expects: MM/DD/YYYY.
- The description is the bank's description, plus the reviewer's note when there is one.

### Step 5: Match each account to QuickBooks (code only)

1. Look up every category used this month, plus checking and the card, in `quickbooks-accounts.csv`.
2. **If any is missing, stop** and list exactly which ones need a QuickBooks account name. Never guess an account.
3. Refuse a match to Accounts Receivable or Accounts Payable. Those need a customer or vendor name on every line, which bank lines do not have.
4. Sub-accounts are written the way QuickBooks requires: `Parent account:Sub account`.

### Step 6: Check every entry (code only)

1. Every entry: debits equal credits, to the cent.
2. The whole file: total debits equal total credits.
3. For each of checking and the card, the file's net change equals the statement's activity for the month, to the cent.

**If any check fails: stop and write no import file.**

### Step 7: Write the files

**The Excel workbook** is always written, even when the books are not ready to import, so the accountant can see where things stand:

| Tab | What is on it |
|---|---|
| Transactions | Date, description, vendor, amount, category, QuickBooks account, note, needs review, reviewed by, where the category came from. Open items are highlighted. |
| Tie-out | Each account: beginning, money in, money out, ending, and the statement's ending. A red "DOES NOT TIE OUT" at the top if anything is off. |
| Category totals | Totals by category, added by code, to compare with QuickBooks' profit and loss report after importing. |
| Needs Review | Every open item and why. |
| QuickBooks entries | The same lines as the import file, for review before importing. |

**The QuickBooks import file** (CSV, the file type QuickBooks' import screen takes) is written **only if**:

- the month ties out,
- no items are still open, and
- every account has a QuickBooks match.

If any of these is not true, the workbook says why at the top, and no import file is written.

Columns: Journal No, Journal Date, Account Name, Debits, Credits, Description. Each file gets a **batch number** (client, month, and the time it was made).

### Step 8: Warn before a second import

If a person already marked this month as imported into QuickBooks, the Exporter still makes the files, but puts a warning at the top of the workbook and in its message: "October 2026 was already imported by Nick on 11/20/2026. Importing again would count it twice."

### Step 9: Log and finish

Write "Export finished" to the log with the file names, the number of entries, the totals, and any reason the import file was not made.

## The "Imported into QuickBooks" mark

After a person imports the file, they mark the month **"Imported into QuickBooks"** in the dashboard or Terminal, with their name and the batch number. **Only a person can make this mark.** No agent ever does. It is added to `exports/quickbooks-imports.csv` (never edited, only added to) and to the audit log.

## Rules (never do these)

- Never put anything into QuickBooks, open QuickBooks, or click in any website.
- Never write an import file for a month that does not tie out or still has open items.
- Never guess a QuickBooks account name.
- Never change a category, an amount, or a date. The Exporter copies; it does not decide.
- Never mark a month imported or final.
- Never read or write another client's files.
- Never use real client data until the owner says so in writing.

## When unsure

Stop, write no import file, and say in plain English what is missing and what to do next (for example: "Add a QuickBooks account name for 'Delivery App Sales' in quickbooks-accounts.csv").

## Outputs (what it writes)

| File | What it is |
|---|---|
| `exports/petra-books_YYYY-MM_TIMESTAMP.xlsx` | The Excel workbook |
| `exports/quickbooks-import_YYYY-MM_TIMESTAMP.csv` | The QuickBooks import file (only when ready) |
| `exports/quickbooks-imports.csv` | The "imported" marks made by people |
| `logs/activity-log.csv` | Every step, with a timestamp |

## How a person imports the file into QuickBooks Online

1. In QuickBooks, turn off account numbers first (QuickBooks' own advice): Settings, Account and settings, Advanced, Chart of accounts, turn off "Enable account numbers."
2. Keep "Warn if duplicate journal number is used" turned **on**, so a second import of the same month is caught.
3. Settings, Import data, Journal entries. Upload the `quickbooks-import_...csv` file.
4. Match the columns (Journal No, Journal Date, Account Name, Debits, Credits, Description), then import.
5. Compare QuickBooks' profit and loss for the month with the workbook's Category totals tab.
6. Mark the month "Imported into QuickBooks" in the dashboard.

**Before any real client:** confirm with Dad how bank feeds are handled (see PILOT-PREP.md). If a client's bank feed already downloads these transactions, importing journal entries too would count them twice.

## Versions

- 1.0: first version (QuickBooks Online journal entries, standard workbook layout until Dad shares his)
