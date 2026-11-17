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
| Sort a client's transactions | `./petra sort marias-tacos` |
| Approve or fix the Needs Review items | `./petra review marias-tacos` |
| Check the sorter's accuracy (fake clients only) | `./petra test marias-tacos` |
| Run the safety tests (free, no AI) | `./petra safety` |
| Make a new fake test client | `./petra new-client` |
| See all client folders | `./petra clients` |
| Save or replace your Anthropic API key | `./petra set-key` |
| See this list | `./petra help` |

Replace `marias-tacos` with any client folder name.

## 3. What the sorter tells you

| Line | Meaning |
|---|---|
| Tie-out: PASSED | Every statement balances to the cent. If this ever fails, the sorter stops before sorting anything. |
| from vendor memory | Vendors it already knew. No AI used, so fast and free. |
| by AI (new vendors) | Vendors it had not seen before. Claude suggested the category. |
| transfers (by code) | Credit card payments matched between checking and the card. Not income, not an expense. |
| Needs review | Items a human must look at. Open the review list (below). |
| Estimated hours saved | Time by hand minus time to clear the review list. It is an estimate, based on the numbers in `agents/transaction-sorter/settings.json`. |

## 4. Using the Review Desk

`./petra review marias-tacos` shows each Needs Review item, one at a time. Type a letter and press Enter:

| Letter | What it does |
|---|---|
| A | Approve the suggested category |
| E | Pick the right category from a numbered list |
| S | Skip it for now |
| Q | Save and quit (everything decided so far is already saved) |

After each decision it asks if this category should be used for this vendor from now on. Only say Y if the vendor is ALWAYS that category (say N for Amazon, Costco, and other stores that sell everything). Then run `./petra sort` again to apply your decisions.

## 5. What the test tells you

| Line | Meaning |
|---|---|
| Verdict: READY / NOT READY | READY only if all four checks pass. |
| Categories exactly right | Percent that match the answer key. Goal: 95% or more. |
| Wrong and NOT flagged | The dangerous kind: wrong and nobody would be told. Goal: 0. |
| Planted problems caught | Duplicates, personal purchases, the odd vendor, the refund. Goal: all of them. |
| Compared with the previous run | Shows how much faster and cheaper the run got as vendor memory grew. |

## 6. Where to find things

Everything for a client is in `clients/CLIENT-NAME/`:

| What | Where |
|---|---|
| Results spreadsheet (open in Excel or Numbers) | `results/transaction-sorter_DATE-TIME.xlsx` |
| Accuracy report | `results/accuracy-report_DATE-TIME.md` |
| Needs Review list | `review/needs-review.csv` |
| Every human decision | `review/decisions.csv` |
| Review time (measured) | `review/review-sessions.csv` |
| Audit trail of every action | `logs/activity-log.csv` |
| Vendors the sorter remembers | `vendor-memory.json` |

## 7. If you see STOPPED

The sorter stopped on purpose to protect the books. Nothing was marked final. Read the message on screen. Common ones:

| Message says | What to do |
|---|---|
| No Anthropic API key found | Run `./petra set-key` |
| The Anthropic API key was rejected | Make a new key at platform.claude.com, then run `./petra set-key` |
| out of credits | Add credit in Claude Console under Billing |
| Tie-out failed | A statement does not balance. Check the statement file. Do not change agent code to "fix" it. |
| not marked as a fake test client | The sorter only runs on fake data for now. This is on purpose. |

If you are unsure, copy the message (never your API key) and ask Claude.
