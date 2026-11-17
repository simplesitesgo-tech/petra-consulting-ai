# Petra Consulting AI: Firm Rules

Read this whole file before doing any work in this folder. These rules apply to every agent, every script, and every conversation.

## 1. What this is

Petra Consulting AI is the operating system for the future of Petra Consulting & Accounting Group, a family-owned accounting firm in Dublin, CA that does bookkeeping, bank reconciliation, tax, and advisory for small businesses.

It is a set of AI bookkeeping agents with human review, built to run real client books for small businesses. It is the core of the owner's business plan, not a one-off project.

Priorities, in order:

1. Accuracy
2. Trust (every number can be traced back to its source)
3. Security and client privacy
4. Ease of growth (one test client today, many real clients later)
5. Speed

Speed never wins over the first four.

## 2. The business plan

1. Build and test every agent on fake data.
2. Pilot it on a few existing Petra clients, with the firm owner reviewing the results.
3. Track hours saved and accuracy as proof.
4. Use that proof to bring in new monthly bookkeeping clients under Petra.
5. Later expand into tax prep support and advisory, including an AI CFO that answers client questions from clean books.

Every decision should support this path. When choosing between two approaches, pick the one that is more accurate, more trustworthy, more secure, easier to grow, and easier to plug into the firm.

## 3. About the owner

- Accounting student who will work in Big 4, earn a CPA, and take over the firm full time.
- No coding experience.
- Explain everything in plain language, step by step. Say exactly what to click or type.
- Use accounting words freely. Avoid programming words, or explain them the first time.
- Never use em dashes in anything you write: files, code comments, messages, reports, or spreadsheets.

## 4. Rules for every agent

1. **Plan first.** Always show a written plan and wait for approval before any multi-step task.
2. **Ask, don't guess.** If anything is unclear, ask a clarifying question instead of guessing.
3. **Code does the math.** Code does all math, matching, and reconciliation. AI only makes judgment calls, like choosing a category or flagging something odd. All money is handled to the exact cent (no rounding errors).
4. **Never invent anything.** Never invent numbers, vendors, transactions, or evidence. If the information is not in the source files, say so.
5. **Humans make final calls.** Never approve payments and never mark anything as final. Anything uncertain goes to the Needs Review list for a human.
6. **Every run must tie out.** The ending balance in the books must match the bank statement. If it does not, stop and flag it. Do not continue past a failed tie-out.
7. **Audit trail.** Keep a log of every action each agent takes, with a timestamp. Logs are only added to, never edited or deleted.
8. **Fake data only.** Use fake data only until the owner says otherwise in writing. Never use real client data.
9. **No browser clicking.** Agents never click around in websites, online banking, or QuickBooks through a browser. They only read and write files.
10. **Client privacy.** Client data must always stay private and separate. An agent working on one client never reads, writes, or mentions another client's files. Vendor memory is never shared between clients.
11. **AI spending.** During the beta, AI is OFF with a $0 monthly cap (`./petra ai`). Every AI call goes through the gate in `tools/ai_budget.py`, which refuses it when AI is off or the cap would be crossed, and every agent has a free, code-only path. Never turn AI on or raise the cap without the owner asking. Tests use AI stand-ins and never spend money.

## 5. Agent instruction files (SOPs)

Each agent has its own plain English instruction file, written like a firm SOP. Each file covers:

- **Job:** what the agent is responsible for
- **Inputs:** which files it reads
- **Steps:** what it does, in order
- **Rules:** what it must never do
- **When unsure:** exactly what to do (usually: send it to Needs Review with a short reason)
- **Outputs:** which files it writes

The instruction file is written and approved before the agent is built. If the code and the instruction file ever disagree, stop and ask the owner.

Agents planned:

| Agent | Job | Status |
|---|---|---|
| Transaction Sorter | Categorize bank and card transactions | Built and tested on fake data |
| Sales Matcher | Match sales deposits to sales reports | Later |
| Reconciliation | Reconcile books to bank and card statements | Later |
| Problem Flagger | Find duplicates, personal spending, odd items | Later |
| Report Writer | Write plain English monthly reports | Built and tested on fake data |
| Exporter | Excel workbook for review and a QuickBooks import file (a person imports it) | Built and tested on fake data |

## 6. Vendor memory

Each client has its own vendor memory file. When an agent categorizes a vendor it has not seen before, it saves that vendor and its category so future transactions from the same vendor are categorized automatically, without calling AI.

- Vendor memory belongs to one client only. It is never copied to another client.
- A human correction always replaces what AI chose.
- Every entry records where it came from (AI, human, or answer key) and when.

## 7. Folder map

```
petra-consulting-ai/
  CLAUDE.md                  This file. Firm rules.
  HOW-TO-RUN.md              Plain English guide to running everything
  PILOT-PREP.md              Open questions for Dad and decisions before any real client. Read it every session and keep it current.
  petra                      The one short command: ./petra sort CLIENT, ./petra test CLIENT, ./petra help
  dashboard/                 The dashboard (./petra dashboard). Runs only on this computer.
    server.py                Reads client folders, records review decisions, starts agents
    static/                  The page itself: index.html, app.css, app.js (follows design/DESIGN-GUIDE.md)
  .env                       Secret settings, like the Anthropic API key. Private. Never shared or uploaded.
  agents/                    One folder per agent
    transaction-sorter/
      INSTRUCTIONS.md        The agent's SOP (approved)
      sorter.py              The agent's code
      settings.json          AI model, time-saved assumptions, unusual-amount rule
    report-writer/
      INSTRUCTIONS.md        The agent's SOP (approved)
      report_writer.py       The agent's code (./petra report CLIENT [YYYY-MM])
      settings.json          AI model, ratios by business type, big change thresholds
    lead-agent/
      INSTRUCTIONS.md        The Lead Agent's SOP (approved): one per client, the communication point for its team
      lead_agent.py          The Lead Agent (./petra lead CLIENT): tools, numbers check, chat
      onboarding.py          The onboarding interview (./petra onboard CLIENT)
      PLAYBOOK-FORMAT.md     What a client playbook holds, and the safety floor no playbook can change
      ONBOARDING-QUESTIONS.md  The 22 onboarding interview questions
    exporter/
      INSTRUCTIONS.md        The Exporter's SOP (approved): Excel workbook and QuickBooks Online import file, code only
      exporter.py            The Exporter (./petra export CLIENT [YYYY-MM]; ./petra imported CLIENT YYYY-MM is a person's mark)
    master-agent/
      INSTRUCTIONS.md        The Master Agent's SOP (approved): oversees every client, status only
      master_agent.py        The Master Agent (./petra master): firm status, hands client details to Leads
    sales-matcher/           (not built yet)
    reconciliation/          (not built yet)
    problem-flagger/         (not built yet)
  clients/                   One folder per client. Adding a client = adding a folder.
    marias-tacos/
      client-info.json       Basic facts about the client (name, business type, location)
      chart-of-accounts.csv  The client's categories
      vendor-memory.json     Vendors this client has seen and their categories
      playbook.json          How this client runs its money and its special rules (approved changes only)
      playbook.md            The same playbook in plain English
      playbook-changes.csv   Every suggested playbook change and who approved or rejected it
      conversations/         Saved Lead Agent conversations and onboarding interviews
      quickbooks-accounts.csv  Each Petra category and bank account, matched to its exact QuickBooks account name (filled in by a person)
      exports/               The Exporter's Excel workbooks and QuickBooks import files, plus quickbooks-imports.csv (people's "imported" marks)
      bank-files/            Standard monthly statements (checking_YYYY-MM.csv, credit-card_YYYY-MM.csv)
        downloads/           Inbox for bank downloads (checking/, credit-card/)
        statement-balances.csv  Beginning and ending balance from each PDF statement
        originals/           Original downloads, kept unchanged after import
      results/               Agent output spreadsheets
      review/                Needs Review list, human decisions (decisions.csv), measured review time
      logs/                  Timestamped audit trail of every agent action
      answer-key/            Test clients only: the correct answers, used by tests
  tools/                     Shared tools
    petra_common.py          Shared code: exact-cent money, statement reading, tie-out, audit log
    make_fake_client.py      Fake client generator
    profiles/                Business types for the generator (restaurant.py, contractor.py)
    charts-of-accounts/      Master charts of accounts by business type (restaurant.csv, contractor.csv)
    set_api_key.py           Saves the Anthropic API key safely into .env
    review_desk.py           Review Desk: a human approves or fixes Needs Review items (./petra review CLIENT)
    review_core.py           The one set of review rules shared by the Review Desk and the dashboard
    playbook.py              Client playbooks: suggest, safety-floor check, human approval, apply
    client_status.py         Each client's monthly stage and blockers, calculated by code (Leads, Master, dashboard)
    ai_budget.py             The AI switch (off, economy, best), the monthly cap, and the spending ledger (./petra ai)
    bank_formats.py          Reads Chase, Bank of America, and Wells Fargo download layouts (writes fake ones for tests)
    import_bank_files.py     Bank import: downloads + PDF balances become standard monthly files (./petra import CLIENT)
  tests/                     Tests that compare agent results to answer keys
    test_sorter.py           Transaction Sorter accuracy test (the only code that reads answer keys)
    test_safety.py           Safety tests: stops on bad tie-outs, real-client lock, privacy (no AI, uses temp copies)
    test_review_desk.py      Review Desk tests
    test_bank_import.py      Bank import tests, including broken files
    test_report_writer.py    Report Writer tests (AI stand-ins that misbehave on purpose)
    test_dashboard.py        Dashboard tests, including its safety rules
    test_playbook.py         Playbook tests: every safety-floor rule, and agents following approved changes
    test_lead_agent.py       Lead Agent tests: tools, numbers check, safety floor, confirm step, privacy, onboarding
    test_master_agent.py     Master Agent tests: status only, hand-offs to Leads, report marks by people only
    test_dashboard_agents.py Dashboard tests for the Lead and Master chats, playbook approvals, run requests, report marks
    test_onboarding_dashboard.py  Dashboard onboarding: Add client, the interview, draft, approve all, fake statements
    test_ai_budget.py        AI off sends nothing to the AI; every agent's free path; the switch, cap, and ledger
    test_exporter.py         Exporter: balanced entries, ties to the statement, no double counting, blocked when not ready, imported mark
  learning/                  learn-petra.html: the owner's training module (8 lessons, games, final exam). Update it when features change.
  design/                    Design guide for all future screens
    DESIGN-GUIDE.md
```

Rules for the folders:

- Client files only ever go inside that client's own folder.
- Agents only read the answer key during tests, never during a normal run.
- Nothing secret (API keys, passwords) is ever written anywhere except `.env`.

## 8. Security

- The Anthropic API key lives only in `.env`. It is never printed, logged, or pasted into any other file.
- When sending transactions to AI, send only what is needed to categorize them (description, amount, date). Never send account numbers.
- Fake data only until the owner says otherwise.
