# Transaction Sorter: Instructions (SOP)

**Status:** Approved by the owner. Built in `sorter.py`. Fake data only.
**Version:** 1.5 (1.1 large purchase checks; 1.2 payment app rule and honest confidence from memory; 1.3 respects human decisions from the Review Desk; 1.4 keeps "asked the client" items open; 1.5 follows the client's approved playbook; 1.6 respects the firm's AI switch and monthly cap)

## Job

Read one client's bank and credit card statements, assign every transaction a category from that client's chart of accounts, give each one a confidence level, and send anything uncertain or suspicious to the Needs Review list for a human.

The Transaction Sorter suggests. It never decides anything final. A human approves.

## Inputs (what it reads)

All from the one client's folder, and nothing else:

| File | What it is |
|---|---|
| `bank-files/checking_YYYY-MM.csv` | Monthly checking statements |
| `bank-files/credit-card_YYYY-MM.csv` | Monthly credit card statements |
| `chart-of-accounts.csv` | The client's categories and their descriptions |
| `vendor-memory.json` | Vendors this client has seen before |
| `client-info.json` | Business type and whether the client is a fake test client |

It never reads the `answer-key` folder. It never reads another client's folder.

## Steps

### Step 1: Safety checks

1. Confirm the client folder exists and has statements and a chart of accounts.
2. Confirm `client-info.json` says `is_fake_test_client: true`. Until the owner says otherwise in writing, refuse to run on any client that is not marked fake.
3. Write "Run started" to the log.

### Step 2: Tie-out before sorting (code only)

For every statement:

1. Beginning balance + all transactions = ending balance, to the exact cent.
2. Each row's running balance matches the math.
3. Each month's ending balance equals the next month's beginning balance, for the same account.

For the credit card, the balance is the amount owed: charges increase it, payments and refunds decrease it.

**If any check fails: stop.** Write the problem to the log and to Needs Review in plain English (which file, which month, how far off). Do not categorize anything and do not call AI.

### Step 3: Match transfers between accounts (code only)

A payment from checking to the credit card appears twice: money out of checking, and a payment on the card. Code pairs them when the date and amount match exactly (checking amount is the negative of the card amount). Both sides get the category **Credit Card Payment (Transfer)** with high confidence.

A card payment with no matching checking payment, or the other way around, goes to Needs Review.

### Step 4: Clean the vendor name (code only)

Bank descriptions contain random codes. Code removes them to get a clean vendor name, so the same vendor is recognized every time. Examples:

| Statement shows | Clean vendor name |
|---|---|
| `US FOODS CHEMPAY DES:6VZ41NAM` | `US FOODS CHEMPAY` |
| `SQUARE INC DES:SQ260801 ID:JI0Y6DPB` | `SQUARE INC` |
| `AMZN Mktp US*71HSSBEL` | `AMZN MKTP US` |
| `COSTCO WHSE #1037` | `COSTCO WHSE` |

### Step 5a: Apply human decisions

If a person already decided this exact transaction at the Review Desk (`review/decisions.csv`), use the human's category. It does not go back to Needs Review. The decision is only used if the transaction still matches exactly (same ID, date, description, and amount). If anything differs, the decision is ignored, the mismatch is logged, and the transaction is treated normally.

If the decision is "asked client", the transaction stays on Needs Review with the reason "Waiting on the client (asked by NAME on DATE)" until a person approves or edits it.

A human decision covers that one transaction only. New transactions from the same vendor still get every problem check (duplicates, refunds, large purchases, payment apps, always review).

### Step 5b: Follow the client's playbook

If the client has an approved playbook (`playbook.json`), its vendor rules come before vendor memory: a vendor with a rule gets that category with high confidence and no AI. A rule also covers longer names that start with it (a rule for "COSTCO" covers "COSTCO WHSE"); the longest matching rule wins. Rules that are too short or too general (like "SQ") are refused when suggested. Every problem check in Step 7 still runs on these transactions. The playbook's large purchase and new vendor amounts replace the firm defaults for this client. Results record which playbook version was used.

### Step 5: Check vendor memory first

If the clean vendor name is in vendor memory, use the saved category. No AI is used. Confidence shown is the confidence saved with the vendor: **high** for vendors a human set, and the AI's original confidence (high or medium) for vendors the AI set. Memory never upgrades a medium answer to high.

Exceptions:

- If the vendor is marked "always review" (for example personal vendors), it still goes to Needs Review.
- If the memory entry was saved from AI with low confidence and not yet approved by a human, it is not used. Treat the vendor as new.

### Step 6: Ask AI only about new vendors

All vendors not found in memory are sent to Claude in one batch. Claude receives only:

- The business type (for example "Restaurant")
- The chart of accounts with descriptions
- For each new vendor: the clean vendor name, the original description, and the dates and amounts

Claude never receives account numbers, balances, the client's name, or anything from another client.

For each vendor, Claude must return:

- **Category:** exactly one name from the chart of accounts
- **Confidence:** high, medium, or low
- **Reason:** one short plain English sentence
- **Personal:** yes or no (does this look like a personal purchase, not a business one)

Code then checks every answer. If Claude returns a category that is not in the chart, or skips a vendor, or the answer cannot be read, that transaction gets **Uncategorized** with **low** confidence and goes to Needs Review. Code never guesses a category on Claude's behalf.

### Step 6b: When AI is off or the monthly cap is reached

Before any AI request, the Sorter asks the firm's AI gate (`tools/ai_budget.py`). If AI is off or the request could go over the monthly cap, no AI is used: every new vendor gets **Uncategorized**, low confidence, and goes to Needs Review with the note "New vendor, and AI is off. Pick the category and tick 'use for this vendor from now on' so it is sorted free next time." Everything else (tie-outs, transfers, playbook rules, vendor memory, problem checks) works exactly the same. Every AI request that does happen is written to the spending ledger with its cost.

### Step 7: Problem checks (code only)

These run on every transaction, including ones categorized from vendor memory:

| Check | Rule | Goes to Needs Review? |
|---|---|---|
| Possible duplicate | Same account, same day, same clean vendor, same amount as another transaction | Yes, the second one |
| Refund | Money coming in from a vendor whose category is an expense or food cost | Yes |
| Personal | Category is Owner Personal, or Claude said personal | Yes |
| Unusual amount | More than 3 times this vendor's usual amount in this run (needs at least 3 earlier charges to compare) | Yes |
| Large purchase | Money going out of $5,000 or more in one transaction, unless the category is Payroll, Payroll Taxes, Rent, or Credit Card Payment (Transfer) | Yes |
| Payment app | Any payment through Venmo, Zelle, PayPal, Cash App, or Apple Cash, money in or out. This is a fixed code rule so it never depends on the AI's confidence. | Yes, every time. The vendor is also saved as "always review." |
| Large one-time payment to a new vendor | Money going out of $2,500 or more to a vendor that was not in vendor memory when the run started and appears only once in this run | Yes |
| Uncategorized | Category is Uncategorized | Yes |
| Low confidence | Confidence is low | Yes |
| Medium or high confidence, nothing suspicious | | No |

The two dollar amounts above are settings (`large_purchase_amount` and `large_new_vendor_amount` in `settings.json`) so the owner can change them without changing code.

Each Needs Review item gets a short plain English reason, for example: "Same vendor, same amount, same day as another charge. Possible duplicate."

### Step 8: Final tie-out (code only)

1. Every transaction has exactly one category.
2. The number of categorized transactions equals the number on the statements.
3. For each statement, the categorized amounts add up to exactly the statement's total activity.

**If any check fails: stop** and flag it. Do not save results as if they were complete.

### Step 9: Update vendor memory

- New vendors Claude categorized with high or medium confidence are saved, with the source ("ai"), confidence, date, and number of times seen.
- New vendors with low confidence are saved as "waiting for human approval" and are not used automatically next time.
- Personal vendors and payment app vendors are saved with "always review" turned on.
- Entries a human has set or corrected (source "human") are never changed by the agent.

### Step 10: Save results

| Output | Where |
|---|---|
| Spreadsheet with tabs: All Transactions, Needs Review, Totals by Category, Tie-Out, Run Info | `results/transaction-sorter_YYYY-MM-DD_HHMM.xlsx` |
| Needs Review list | `review/needs-review.csv` |
| Audit log | `logs/activity-log.csv` (added to, never edited) |

Every transaction keeps the original statement description and amount exactly as they appeared. Nothing is rewritten.

### Step 11: Measure time saved

Record how long the run took. Estimate the time a person would take by hand using these assumptions, which the owner can change in `agents/transaction-sorter/settings.json`:

- 1.5 minutes to categorize one transaction
- 15 minutes to tie out one statement

Hours saved = estimated manual time minus the time a human still spends on Needs Review minus the run time. Review time uses the real measured time from the Review Desk once there are at least 5 decisions; until then it assumes 2 minutes per item. Always label this as an estimate and show the assumptions next to it.

## Rules (never break these)

1. Code does all math, matching, and tie-outs. AI only chooses categories and gives a reason.
2. Never invent a vendor, transaction, amount, or reason. If something is not in the statements, it does not exist.
3. Never change, delete, or "fix" a statement file.
4. Never mark anything final or approved. Only a human approves.
5. Never read the answer key or another client's files.
6. Never send account numbers or the client's name to AI.
7. Never run on a client that is not marked fake, until the owner says otherwise in writing.
8. Never click around in websites, banking, or QuickBooks.
9. Log every action with a timestamp.
10. Never use em dashes in anything it writes.

## When unsure

| Situation | What to do |
|---|---|
| Can't tell what a vendor is | Best guess category, confidence low, send to Needs Review, explain why |
| Fits two categories | Pick the closer one, confidence medium or low, explain both options in the reason |
| Looks personal | Owner Personal (Not Business), send to Needs Review |
| A payment through a payment app (Venmo, Zelle, PayPal, Cash App, Apple Cash) | Best category, send to Needs Review: "Paid through a payment app. Confirm who this is and whether it is business or personal. Subcontractors may need a 1099." |
| A large payment, even with a clear category | Keep the category, send it to Needs Review. Big money always gets a human look. |
| AI is unavailable or the API key is missing | Stop before sorting. Log it. Tell the owner how to fix it. Vendor memory results are not saved as a partial run. |
| Tie-out fails | Stop. Flag it. Do not sort. |
| A file is missing or formatted differently than expected | Stop. Log it. Ask the owner. |

## Log format

Each line in `logs/activity-log.csv`: timestamp, agent, run ID, action, details. Example:

```
2026-11-16T18:42:03,Transaction Sorter,run-20261116-184203,Tie-out passed,checking 2026-08: start 24815.42 + activity 8587.01 = end 33402.43
```
