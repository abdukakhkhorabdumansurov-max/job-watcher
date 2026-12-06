"""Prints your Telegram chat ID.

1. Put TELEGRAM_BOT_TOKEN=... in the .env file in this folder.
2. Send any message to your bot in Telegram.
3. Run: python3 get_chat_id.py
"""
import json
import os
import urllib.request

import watcher

watcher.load_env()
token = os.environ.get("TELEGRAM_BOT_TOKEN")
if not token:
    raise SystemExit("No TELEGRAM_BOT_TOKEN in .env yet.")
with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=20) as r:
    d = json.load(r)
chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "") for u in d.get("result", []) if "message" in u}
if not chats:
    raise SystemExit("No messages found. Send any message to your bot in Telegram, then run this again.")
for cid, name in chats.items():
    print(f"Chat ID for {name}: {cid}")
print("Put it in .env as TELEGRAM_CHAT_ID=<number> and in GitHub Secrets.")
