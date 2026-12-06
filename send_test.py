"""Sends one test message to your Telegram. Run: python3 send_test.py"""
import notify
import watcher

watcher.load_env()
ok = notify.send("✅ Job watcher test. If you see this, Telegram alerts work.")
print("Sent." if ok else "Not sent. Check TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env.")
