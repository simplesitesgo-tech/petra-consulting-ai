# Report Writer: Instructions (SOP)

**Status:** Approved by the owner. Built in `report_writer.py`. Fake data only.
**Version:** 1.2 (1.1 questions marked "Ask the client" come first; 1.2 respects the firm's AI switch and monthly cap)

## Job

Turn one month of a client's sorted books into a plain English monthly report: money in, money out, profit, cash, things to look into, and questions for the client. The report is a **draft for a Petra accountant to review**. The Report Writer never sends anything to a client and never marks a report final.

## Inputs (what it reads)

All from the one client's folder, and nothing else:

| File | What it is |
|---|---|
| `results/transaction-sorter_*.csv` (latest run) | Every transaction with its category, confidence, and review status |
| `results/run-summary_*.json` (same run) | Tie-out result, run time, hours saved |
| `bank-files/checking_*.csv`, `bank-files/credit-card_*.csv` | Statements, for the cash figures and a second tie-out |
| `chart-of-accounts.csv` | Category types (income, cost of goods sold, expense, equity, transfer) |
| `review/decisions.csv` | Human decisions from the Review Desk |
| `client-info.json` | Business type, and whether the client is a fake test client |

It never reads the answer key or another client's files.

## Steps

### Step 1: Safety checks

1. Confirm the client is marked as a fake test client (until the owner says otherwise in writing).
2. Find the latest Transaction Sorter run. Its tie-out must have passed. If not, stop.
3. Check the client's playbook: if the Report Writer is not on this client's team, stop.
4. Pick the month: the one the owner asked for, or the latest month in the results.
5. Write "Report started" to the log.

### Step 2: Tie-out again (code only)

For the report month:

1. Checking: beginning balance + all checking transactions = ending balance.
2. Credit card: beginning amount owed - card activity = ending amount owed.
3. The categorized transactions for the month add up to exactly the statement activity.

**If anything fails: stop.** Do not write a report from numbers that do not tie out.

### Step 3: Calculate every number (code only)

This is a **cash basis** report: it shows money as it moved through the bank and the card. Card purchases count in the month they were charged. Card payments are transfers, so they are not counted twice.

| Section | How it is calculated |
|---|---|
| Money in | Total of income categories |
| Money out | Cost of goods sold and expense categories, by category |
| Net profit | Money in minus money out |
| Owner personal | Shown separately as owner draws. Not a business expense. |
| Transfers | Shown only as a check that they net to zero |
| Cash | Checking beginning and ending balance, card owed beginning and ending, change in cash |
| Compared with last month | Each category's change in dollars and percent, when a prior month exists |
| Key ratios | Restaurant: food cost and payroll as a percent of sales. Contractor: materials and payroll as a percent of revenue. Every business: profit margin. |

All money is in exact cents.

### Step 4: Find things to look into (code only)

| Check | Rule |
|---|---|
| Big change | A category moved more than 15% and more than $500 from last month |
| Still waiting for review | Transactions in this month still on the Needs Review list |
| Personal purchases | Owner Personal total and count for the month |
| Uncategorized | Anything still Uncategorized |
| Possible duplicates | Charges flagged as possible duplicates, and the dollars at risk |
| Large purchases | Anything flagged as a large purchase |
| Refunds | Money that came back from vendors |

### Step 5: Questions for the client (code only)

One question per item that only the client can answer, built from the Needs Review list. Items a reviewer marked "Ask the client" come first. Example: "What was the $1,240.00 charge on Sep 21 to POS 4471 JMK ENT LLC?"

### Step 6: AI writes the sentences, never the numbers

Claude writes:

- A short summary of the month (3 to 5 sentences)
- A one-sentence explanation for each "thing to look into"
- Friendlier wording for each client question

Claude receives only the business type, the month, and the facts from Steps 3 to 5 (category totals, changes, ratios, flagged items with their descriptions and amounts). It never receives the client's name, account numbers, or bank balances. The cash section is written by code only.

**Claude may not write any number.** Every number in its sentences must be a placeholder, like `{net_profit}` or `{food_cost_pct}`, and code fills in the real figure. Code checks Claude's text:

- Any digit written by Claude, any placeholder that does not exist, or any em dash: rejected.
- If rejected, ask once more. If still rejected, use a plain sentence written by code instead. The report is still produced, and the log says the AI text was not used.

This makes it impossible for the report to contain a number that code did not calculate.

### Step 7: Save the report

| Output | Where |
|---|---|
| Report you can open in a web browser (and print to PDF) | `results/monthly-report_YYYY-MM_DATE-TIME.html` |
| The numbers behind it | `results/monthly-report_YYYY-MM_DATE-TIME.json` |
| Audit log | `logs/activity-log.csv` |

Every report says at the top: **"Draft for review by a Petra accountant. Not sent to the client."** If items for that month are still waiting for review, it also says: "N items are still waiting for review. Numbers may change."

## Rules (never break these)

1. Code calculates every number. The AI only writes words around placeholders.
2. Never write a report if the month does not tie out.
3. Never invent a vendor, number, reason, or trend. If the data does not show it, the report does not say it.
4. Never send a report to a client. Never mark a report final. A human does both.
5. Never read the answer key or another client's files.
6. Never send the client's name, account numbers, or bank balances to the AI.
7. Fake data only until the owner says otherwise in writing.
8. Log every action with a timestamp.
9. Never use em dashes.

## When unsure

| Situation | What to do |
|---|---|
| No sorter results for that month | Stop. Say which month is missing and to run the sorter first. |
| Sorter tie-out failed, or the report tie-out fails | Stop. Do not write a report. |
| Items still waiting for review | Write the report, mark it clearly, and list those items as questions. |
| No prior month to compare | Leave out the comparison and say so. |
| AI is off, or the monthly AI cap is reached | Use code-written sentences, free. Log it. |
| AI unavailable or its text keeps failing checks | Use code-written sentences. Still produce the report. Log it. |
| A ratio cannot be calculated (for example, no sales that month) | Show "not available" and explain why. |

## Log format

Same as every agent: timestamp, agent, run ID, action, details.
