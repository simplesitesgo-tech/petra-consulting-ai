# Client Playbook: Format and Safety Floor

**Status:** Approved by the owner. Fake data only.
**Version:** 1.0

Every client has a playbook: a written record of how that business runs its money and the special rules for its books. No two clients are the same, and the playbook is where those differences are written down so every agent follows them.

- The client's **Lead Agent** drafts the playbook during onboarding and suggests changes later.
- **A human (the owner or a Petra accountant) approves every change** before it takes effect. The Lead Agent can never change the playbook by itself.
- The working agents (Importer, Sorter, Report Writer) read the approved playbook on every run.

## Where it lives

| File | What it is |
|---|---|
| `clients/CLIENT/playbook.json` | The approved playbook. Agents read this. |
| `clients/CLIENT/playbook.md` | The same playbook in plain English, written by code, for people to read |
| `clients/CLIENT/playbook-changes.csv` | Every suggested change: what, why, who suggested it, who approved or rejected it, and when. Added to only, never edited. |

## What is in a playbook

| Section | What it holds | Example |
|---|---|---|
| Profile | What the business does, size, fiscal year end, accounting basis | "Counter-service taco shop, 8 employees, cash basis" |
| Money flow | Accounts (bank and type only, never account numbers), how customers pay, payroll, loans, how bills are paid, main suppliers | "Square for card sales, DoorDash and Uber Eats weekly, Gusto payroll twice a month" |
| Owner habits | Personal spending on business accounts, business spending on personal cards, how the owner is paid, family on payroll, cash handling | "Owner sometimes buys home groceries on the business card" |
| Vendor rules | Fixed categories for specific vendors | "COSTCO WHSE is always Food Costs" |
| Thresholds | Large purchase amount and new vendor amount for this business | Large purchase: $15,000 |
| Team | Which agents work on this client | Importer, Sorter, Report Writer (Sales Matcher when it exists) |
| Chart changes | Categories added or renamed for this client | Add "Catering Sales" (Income) |
| Reporting | What the client wants to know, the report deadline, who receives it, the tax preparer | "Report by the 10th, to the owner" |
| Open questions | Things still unknown | "Does the owner reimburse personal charges?" |

## The safety floor (no playbook can change these)

Code checks every suggested change against these rules. A change that breaks one is refused before a human is even asked.

1. Every statement must tie out to the cent. Nothing skips the tie-out.
2. Possible duplicates, refunds, personal purchases, payment apps, and unusual amounts always go to a person, even for vendors with a vendor rule.
3. **Thresholds** must stay between $1,000 and $50,000, and the new vendor amount can never be higher than the large purchase amount.
4. **Vendor rules** must name a specific business (not a short or general start like "SQ" or "POS"; a rule for "COSTCO" also covers "COSTCO WHSE"), and cannot be set for payment apps (Venmo, Zelle, PayPal, Cash App, Apple Cash). Their category must exist in the client's chart. A vendor rule to Owner Personal still goes to review every time.
5. **Chart changes** can add or rename categories, but can never remove or rename Owner Personal (Not Business), Credit Card Payment (Transfer), or Uncategorized. A rename applies from the next run forward; past results are not rewritten.
6. **Team changes** cannot remove the Sorter, and the Report Writer cannot run without the Sorter.
7. Humans make every final call. AI never does math. Fake data only until the owner says otherwise in writing.
8. The playbook never stores account numbers, passwords, or tax ID numbers.

## How a change happens

1. The Lead Agent (or a person) suggests a change, with a one-sentence reason.
2. Code checks it against the safety floor. If it breaks a rule, it is refused, and the reason is shown.
3. A human approves or rejects it, with their name.
4. If approved, code writes the new `playbook.json` and `playbook.md`, bumps the version number, and logs it.
5. The next agent run follows the new version. Results say which playbook version they used.
