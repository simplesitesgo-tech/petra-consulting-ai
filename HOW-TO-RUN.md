# How to Run Petra Consulting AI

Plain English steps. No coding needed.

## 1. Open Terminal and go to the project

1. Press **Cmd + Space**, type `Terminal`, press **Enter**.
2. Copy this line, paste it into Terminal (**Cmd + V**), press **Enter**:

```
cd ~/Desktop/petra-consulting-ai
```

You only need to do this once each time you open Terminal.

## 2. The commands

| What you want | Type this |
|---|---|
| Open the dashboard (only this computer can see it) | `./petra dashboard` |
| Import bank downloads (Chase, Bank of America, Wells Fargo) | `./petra import marias-tacos` |
| Sort a client's transactions | `./petra sort marias-tacos` |
| See or change the AI switch and monthly cap (AI is off and free by default) | `./petra ai` |
| Talk to the Master Agent about the whole firm | `./petra master` |
| Talk to the Master or a Lead by voice | In the dashboard: click the microphone (or press **M**), then speak. Escape stops a spoken answer. |
| Mark a monthly report approved, then sent (people only) | `./petra mark marias-tacos 2026-10 approved` |
| Talk to a client's Lead Agent | `./petra lead marias-tacos` |
| Add and onboard a new client | In the dashboard: **+ Add client** in the sidebar |
| Onboarding interview (existing client) | `./petra onboard marias-tacos` |
| Onboarding interview (new fake client) | `./petra onboard "Sunrise Bakery" --type restaurant` |
| Approve or fix the Needs Review items | `./petra review marias-tacos` |
| Write the monthly report (latest month) | `./petra report marias-tacos` |
| Write the report for a specific month | `./petra report marias-tacos 2026-09` |
| Make the Excel workbook and QuickBooks import file (latest month) | `./petra export marias-tacos` (or a month: `./petra export marias-tacos 2026-09`) |
| Mark a month imported into QuickBooks (a person, after importing it) | `./petra imported marias-tacos 2026-10` |
| Check the sorter's accuracy (fake clients only) | `./petra test marias-tacos` |
| Run every test: safety, Review Desk, bank import, Report Writer, dashboard (free, no AI) | `./petra safety` |
| Make a new fake test client | `./petra new-client` |
| See all client folders | `./petra clients` |
| Save or replace your Anthropic API key | `./petra set-key` |
| See this list | `./petra help` |

Replace `marias-tacos` with any client folder name.

## 3. Importing bank downloads

Banks let you download transactions as a CSV file. Petra reads Chase, Bank of America, and Wells Fargo layouts.

1. Download the transactions for the statement dates from the bank's website.
2. Put checking downloads in `clients/CLIENT/bank-files/downloads/checking/` and credit card downloads in `clients/CLIENT/bank-files/downloads/credit-card/`.
3. Open `clients/CLIENT/bank-files/statement-balances.csv` and add one line per monthly PDF statement:

```
account,statement_start,statement_end,beginning_balance,ending_balance
checking,2026-08-01,2026-08-31,24815.42,33402.43
credit-card,2026-07-23,2026-08-22,3412.55,9964.31
```

For a credit card, the balance is the amount owed (the "New Balance" on the statement).

4. Run `./petra import CLIENT`. It ties every statement out to the PDF balances to the cent. If anything is off it stops, explains why, and imports nothing. The original downloads are kept unchanged in `bank-files/originals/`.
5. Then run `./petra sort CLIENT`.

## 4. What the sorter tells you

| Line | Meaning |
|---|---|
| Tie-out: PASSED | Every statement balances to the cent. If this ever fails, the sorter stops before sorting anything. |
| from vendor memory | Vendors it already knew. No AI used, so fast and free. |
| by AI (new vendors) | Vendors it had not seen before. Claude suggested the category. |
| transfers (by code) | Credit card payments matched between checking and the card. Not income, not an expense. |
| Needs review | Items a human must look at. Open the review list (below). |
| Estimated hours saved | Time by hand minus time to clear the review list. It is an estimate, based on the numbers in `agents/transaction-sorter/settings.json`. |

## 5. Using the Review Desk

`./petra review marias-tacos` shows each Needs Review item, one at a time. Type a letter and press Enter:

| Letter | What it does |
|---|---|
| A | Approve the suggested category |
| E | Pick the right category from a numbered list |
| S | Skip it for now |
| Q | Save and quit (everything decided so far is already saved) |

After each decision it asks if this category should be used for this vendor from now on. Only say Y if the vendor is ALWAYS that category (say N for Amazon, Costco, and other stores that sell everything). Then run `./petra sort` again to apply your decisions.

## 6. What the test tells you

| Line | Meaning |
|---|---|
| Verdict: READY / NOT READY | READY only if all four checks pass. |
| Categories exactly right | Percent that match the answer key. Goal: 95% or more. |
| Wrong and NOT flagged | The dangerous kind: wrong and nobody would be told. Goal: 0. |
| Planted problems caught | Duplicates, personal purchases, the odd vendor, the refund. Goal: all of them. |
| Compared with the previous run | Shows how much faster and cheaper the run got as vendor memory grew. |

## 7. Where to find things

Everything for a client is in `clients/CLIENT-NAME/`:

| What | Where |
|---|---|
| Results spreadsheet (open in Excel or Numbers) | `results/transaction-sorter_DATE-TIME.xlsx` |
| Excel workbook for review | `exports/petra-books_MONTH_DATE-TIME.xlsx` |
| QuickBooks import file | `exports/quickbooks-import_MONTH_DATE-TIME.csv` |
| QuickBooks account matching list (fill in once per client) | `quickbooks-accounts.csv` |
| Monthly report (double-click to open in a web browser; print to PDF from there) | `results/monthly-report_MONTH_DATE-TIME.html` |
| Accuracy report | `results/accuracy-report_DATE-TIME.md` |
| Needs Review list | `review/needs-review.csv` |
| Every human decision | `review/decisions.csv` |
| Review time (measured) | `review/review-sessions.csv` |
| Audit trail of every action | `logs/activity-log.csv` |
| Vendors the sorter remembers | `vendor-memory.json` |

## 7b. Getting the books into QuickBooks (a person does this)

1. In the dashboard, open the client and press **Make files** on the Exporter (or type `./petra export marias-tacos`).
2. Download the **Excel workbook** and look it over. The top line says READY TO IMPORT or why not (usually items still waiting for review).
3. The first time for a client, fill in `quickbooks-accounts.csv`: next to each Petra category, type that account's exact name in the client's QuickBooks. Sub-accounts are written `Parent:Sub`.
4. In QuickBooks Online: turn off account numbers (Settings, Account and settings, Advanced, Chart of accounts). Leave "Warn if duplicate journal number is used" ON.
5. Settings, Import data, **Journal entries**. Upload the **QuickBooks file**, match the columns (Journal No, Journal Date, Account Name, Debits, Credits, Description), and import.
6. Compare QuickBooks' profit and loss for the month with the workbook's **Category totals** tab.
7. Back in the dashboard, press **Mark imported into QuickBooks**. Petra then warns anyone who tries to import that month again.

Careful: if the client's bank feed already downloads these transactions into QuickBooks, importing them again counts them twice. Ask Dad how he handles that first (it is in PILOT-PREP.md).

## 8. If you see STOPPED

The sorter stopped on purpose to protect the books. Nothing was marked final. Read the message on screen. Common ones:

| Message says | What to do |
|---|---|
| No Anthropic API key found | Run `./petra set-key` |
| The Anthropic API key was rejected | Make a new key at platform.claude.com, then run `./petra set-key` |
| out of credits | Add credit in Claude Console under Billing |
| Tie-out failed | A statement does not balance. Check the statement file. Do not change agent code to "fix" it. |
| not marked as a fake test client | The sorter only runs on fake data for now. This is on purpose. |

If you are unsure, copy the message (never your API key) and ask Claude.
