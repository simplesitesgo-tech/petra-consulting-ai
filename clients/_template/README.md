# How to add a new client

1. Copy this whole `_template` folder.
2. Rename the copy to the client's name in lowercase with dashes, like `joes-plumbing`.
3. Open `client-info.json` and fill in the client's details.
4. Add a `chart-of-accounts.csv` (copy one from another client if it fits).
5. Put the client's bank and credit card statements (CSV) in `bank-files/`.

What each folder is for:

- `bank-files/`: bank and credit card statements (CSV). Agents only read these.
- `results/`: spreadsheets the agents create.
- `review/`: the Needs Review list for a human.
- `logs/`: the timestamped audit trail. Never edit or delete.
- `answer-key/`: test clients only. The correct answers used by tests. Leave empty for real clients.
- `vendor-memory.json`: vendors this client has seen and their categories. Starts empty (`{}`).
