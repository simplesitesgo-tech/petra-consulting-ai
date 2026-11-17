# Pilot Prep: Questions for Dad and Decisions to Make

Everything that has to be answered before Petra Consulting AI touches a real client's books.
Check items off as they are answered, and write the answer underneath.
Claude reads this file at the start of every session, so nothing gets lost.

Last updated: 2026-11-16

---

## 1. Questions to ask Dad

### Clients for the pilot

- [ ] Which 2 or 3 clients would be good for a pilot? Ideal: simple books, one checking account and one credit card, a client who trusts the firm.
  - Answer:
- [ ] What kinds of businesses are they (restaurant, contractor, retail, other)? Petra has fake test profiles for restaurants and contractors so far.
  - Answer:
- [ ] Do any of them have more than one checking account or credit card? (Today the sorter handles one of each per client.)
  - Answer:

### Banks and files

- [ ] Which banks do the pilot clients use?
  - Answer:
- [ ] From one real account at each bank, download a transaction file and copy **only the first line** (the column headings, like `Details,Posting Date,Description,...`). That line has no client information. Give it to Claude to confirm the importer matches.
  - Chase checking heading:
  - Chase credit card heading:
  - Bank of America checking heading:
  - Bank of America credit card heading:
  - Wells Fargo: does the download have a heading row at all?
- [ ] Does the firm get the monthly PDF statements for these clients? Who would copy the beginning and ending balances into Petra?
  - Answer:

### How the firm works today

- [ ] QuickBooks Online or QuickBooks Desktop? Something else?
  - Answer:
- [ ] How should Petra's results get into QuickBooks? (Petra never clicks in QuickBooks. Options to explore: a file QuickBooks can import, or bank rules.)
  - Answer:
- [ ] Dad does the manual work in Excel and then imports it into QuickBooks. Can he share a BLANK copy of that Excel workbook (column headings only, no client data)? Petra's agents will fill in that exact layout.
  - Answer:
- [ ] Which QuickBooks import does he use for those Excel files: bank transactions, journal entries, or something else? Does he use QuickBooks' own import screen or an add-on (like SaasAnt or Transaction Pro)?
  - Answer:
- [ ] Are these clients' bank and card accounts connected to QuickBooks (bank feeds that download transactions automatically)? If yes, importing the same transactions as journal entries would count them TWICE. How does Dad handle that today: does he import from Excel instead of using the bank feed, exclude the downloaded ones, or use bank rules?
  - Answer:
- [ ] Which steps does he do in Excel by hand today (categorizing, reconciling, adjusting entries, payroll entries)? These are the hours Petra should save first.
  - Answer:
- [ ] Each client's real chart of accounts. Can Dad export it from QuickBooks? Petra's test charts are simplified.
  - Answer:
- [ ] Who reviews the work today, and how long does a typical month of bookkeeping take for one of these clients?
  - Answer:
- [ ] What are the firm's real monthly steps for a bookkeeping client, from getting statements to sending the report? The Master Agent tracks these stages, starting with: waiting on statements, imported, sorted, in review, waiting on client, report drafted, approved by accountant, sent to client.
  - Answer:
- [ ] What onboarding questions does the firm already ask new clients? The Lead Agent's interview should include them.
  - Answer:

### Proof (hours saved)

- [ ] Will Dad time himself doing one month of books by hand for a pilot client: categorizing, reconciling, and reviewing? This turns "estimated hours saved" into a real, measured number for winning new clients.
  - Time for categorizing:
  - Time for reconciling:
  - Time for review:
- [ ] What results would convince Dad the system is trustworthy? (For example: 95% or more correct, nothing dangerous missed, every statement ties out.)
  - Answer:

### Client trust, privacy, and professional rules

- [ ] How should clients be told about AI being used on their books? Add a paragraph to the engagement letter and get written consent?
  - Answer:
- [ ] Does the firm have a Written Information Security Plan (WISP)? Tax preparers are generally required to have one under the FTC Safeguards Rule. AI use should be added to it.
  - Answer:
- [ ] Check the AICPA guidance on sharing confidential client information with outside service providers (an AI provider counts as one). What does it require: client notice, consent, a confidentiality agreement?
  - Answer:
- [ ] Does the firm's professional liability or cyber insurance say anything about AI tools?
  - Answer:

---

## 2. Decisions to make together

- [ ] **Where real client files will live.** Must be on firm-controlled computers, backed up, and never uploaded to GitHub. Before the pilot, Claude will add a rule so the `clients` folder for real clients can never be uploaded.
  - Decision:
- [ ] **Who can see real client data**, and on which computers.
  - Decision:
- [ ] **Anthropic API terms for business use.** Review how Anthropic handles data sent through the API (retention, training, security) and decide if it meets the firm's standard. Petra sends only transaction dates, descriptions, and amounts, never client names, account numbers, or balances.
  - Decision:
- [ ] **GitHub account.** The code backup lives in the `simplesitesgo-tech` GitHub account. Move it to a firm-owned account later?
  - Decision:
- [ ] **Receipts.** Amazon and similar stores can't be categorized from a bank statement alone. Ask clients for receipts, or ask them about those purchases each month?
  - Decision:
- [ ] **Voice before real clients.** The dashboard microphone uses Chrome's built-in speech recognition, which sends the audio to Google to turn it into text. Fine for fake data. Before any real client, switch to on-device speech (a Whisper model on the Mac) so spoken client details never leave the computer.
  - Decision:
- [ ] **Client names and the AI.** Should the Master Agent use real client names when talking to the AI, or short codes like "Client A"?
  - Decision:
- [ ] **The final OK.** The written go-ahead to lift the "fake data only" lock, for named pilot clients only.
  - Decision and date:

---

## 3. Already done (for reference)

- Transaction Sorter built and tested on 3 fake clients (restaurant, contractor, Chase-download restaurant). All READY: 97.5% to 99.6% correct, 0 dangerous misses, every planted problem reached a human.
- Review Desk: a person approves or fixes flagged items, and measured review time is recorded.
- Bank import for Chase, Bank of America, and Wells Fargo, tied out to the PDF statement balances.
- 39 automatic safety tests, all passing.
- Code backed up to a private GitHub repository (code and fake data only).
