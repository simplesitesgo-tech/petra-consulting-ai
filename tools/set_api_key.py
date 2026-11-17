"""
Safely save your Anthropic API key for Petra Consulting AI.

HOW TO RUN (from the petra-consulting-ai folder in Terminal):
    python3 tools/set_api_key.py

What it does:
  * Asks you to paste the key. What you paste stays hidden on screen.
  * Saves it to the private .env file in this project.
  * Locks the file so only your Mac user account can read it.
  * Checks the key works with Anthropic (free check, no AI is used).
The key is never printed and never written anywhere else.
"""

import getpass
import os
import stat
import sys
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"


def main():
    print("Paste your Anthropic API key and press Enter.")
    print("(Nothing will appear on screen while you paste. That is normal.)")
    key = getpass.getpass("API key: ").strip()
    if not key.startswith("sk-ant-") or len(key) < 30:
        sys.exit("That does not look like an Anthropic API key (it should start with sk-ant-). Nothing was saved.")

    lines = []
    if ENV.exists():
        lines = [l for l in ENV.read_text().splitlines() if not l.startswith("ANTHROPIC_API_KEY=")]
    lines.append(f"ANTHROPIC_API_KEY={key}")
    ENV.write_text("\n".join(lines) + "\n")
    os.chmod(ENV, stat.S_IRUSR | stat.S_IWUSR)  # only you can read or change it
    print("Saved to .env and locked so only your Mac account can read it.")

    try:
        import anthropic
        anthropic.Anthropic(api_key=key).models.retrieve("claude-opus-5-5")
        print("Checked with Anthropic: the key works.")
    except Exception as e:  # report the kind of problem, never the key
        print(f"Saved, but the check with Anthropic failed ({type(e).__name__}).")
        print("Make sure the key is active and your account has credits at console.anthropic.com.")


if __name__ == "__main__":
    main()
