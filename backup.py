import argparse
import asyncio
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient, events


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

try:
    API_ID = int(os.environ["API_ID"])
    API_HASH = os.environ["API_HASH"].strip()
except (KeyError, ValueError) as exc:
    raise SystemExit("Set a numeric API_ID and API_HASH in .env (copy .env.example first).") from exc

if not API_HASH or API_HASH == "replace_with_your_api_hash":
    raise SystemExit("Replace API_HASH in .env with the value from my.telegram.org.")

MAX_MEDIA_BYTES = max(0, int(os.getenv("MAX_MEDIA_MB", "15"))) * 1024 * 1024
PHONE = os.getenv("PHONE", "").strip() or None
DB_PATH = Path(os.getenv("DATABASE_PATH", "telegram_backup.db"))
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media"))
TRACKED_CHAT_IDS = {
    int(value.strip())
    for value in os.getenv("TRACKED_CHAT_IDS", "").split(",")
    if value.strip()
}
if not DB_PATH.is_absolute():
    DB_PATH = BASE_DIR / DB_PATH
if not MEDIA_DIR.is_absolute():
    MEDIA_DIR = BASE_DIR / MEDIA_DIR
SESSION_PATH = BASE_DIR / "backup_session"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def display_name(entity):
    if entity is None:
        return "Unknown"
    title = getattr(entity, "title", None)
    if title:
        return title
    name = f"{getattr(entity, 'first_name', '') or ''} {getattr(entity, 'last_name', '') or ''}".strip()
    return name or getattr(entity, "username", None) or "Unknown"


def open_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS messages (
        row_id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER,
        chat_title TEXT,
        msg_id INTEGER NOT NULL,
        sender_id INTEGER,
        sender_name TEXT,
        is_outgoing INTEGER NOT NULL DEFAULT 0,
        event_type TEXT NOT NULL,
        text TEXT NOT NULL DEFAULT '',
        media_path TEXT,
        msg_date TEXT,
        recorded_at TEXT NOT NULL,
        is_deleted INTEGER NOT NULL DEFAULT 0,
        deleted_at TEXT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_chat_msg ON messages(chat_id, msg_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_deleted ON messages(is_deleted, row_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS deletions (
        row_id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER,
        msg_id INTEGER NOT NULL,
        deleted_at TEXT NOT NULL
    )""")
    conn.commit()
    return conn


async def main():
    parser = argparse.ArgumentParser(description="Archive messages from your own Telegram account.")
    parser.add_argument("--backfill", action="store_true", help="Import accessible chat history before listening live.")
    args = parser.parse_args()

    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    conn = open_db()
    client = TelegramClient(str(SESSION_PATH), API_ID, API_HASH)

    async def save_message(message, event_type, chat=None):
        if TRACKED_CHAT_IDS and getattr(message, "chat_id", None) not in TRACKED_CHAT_IDS:
            return

        chat_id = getattr(message, "chat_id", None)
        if chat is None:
            try:
                chat = await message.get_chat()
            except Exception:
                chat = None
        chat_title = display_name(chat) if chat else str(chat_id or "Unknown chat")
        try:
            sender = await message.get_sender()
        except Exception:
            sender = None
        sender_id = getattr(message, "sender_id", None)
        sender_name = display_name(sender) if sender else str(sender_id or "Unknown")
        media_path = None
        media = getattr(message, "media", None)
        file_size = getattr(getattr(message, "file", None), "size", None)
        if MAX_MEDIA_BYTES and media is not None and (file_size is None or file_size <= MAX_MEDIA_BYTES):
            safe_chat_id = str(chat_id or "private").replace("-", "m")
            suffix = getattr(getattr(message, "file", None), "ext", None) or ".bin"
            target = MEDIA_DIR / f"{safe_chat_id}_{message.id}_{event_type}{suffix}"
            try:
                media_path = await message.download_media(file=str(target))
            except Exception as exc:
                print(f"[warn] Could not download media for {chat_title}/{message.id}: {exc}", flush=True)
        recorded = utc_now()
        message_date = message.date.isoformat() if getattr(message, "date", None) else recorded
        conn.execute("""INSERT INTO messages
            (chat_id, chat_title, msg_id, sender_id, sender_name, is_outgoing,
             event_type, text, media_path, msg_date, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (chat_id, chat_title, message.id, sender_id, sender_name,
             int(bool(getattr(message, "out", False))), event_type,
             getattr(message, "raw_text", "") or "", media_path, message_date, recorded))
        conn.commit()
        preview = (getattr(message, "raw_text", "") or "[media/no text]").replace("\n", " ")[:90]
        print(f"[{event_type}] {chat_title} | {sender_name}: {preview}", flush=True)

    @client.on(events.NewMessage)
    async def on_new_message(event):
        await save_message(event.message, "new", await event.get_chat())

    @client.on(events.MessageEdited)
    async def on_message_edited(event):
        # Append an edit snapshot so the earlier text remains available.
        await save_message(event.message, "edit", await event.get_chat())

    @client.on(events.MessageDeleted)
    async def on_message_deleted(event):
        if TRACKED_CHAT_IDS and event.chat_id not in TRACKED_CHAT_IDS:
            return
        deleted_at = utc_now()
        for msg_id in event.deleted_ids:
            conn.execute("INSERT INTO deletions(chat_id, msg_id, deleted_at) VALUES (?, ?, ?)",
                         (event.chat_id, msg_id, deleted_at))
            if event.chat_id is not None:
                conn.execute("UPDATE messages SET is_deleted=1, deleted_at=? WHERE chat_id=? AND msg_id=?",
                             (deleted_at, event.chat_id, msg_id))
            else:
                # Telegram omits chat_id for some private/basic-group delete updates.
                conn.execute("UPDATE messages SET is_deleted=1, deleted_at=? WHERE chat_id IS NULL AND msg_id=?",
                             (deleted_at, msg_id))
        conn.commit()
        print(f"[deleted] chat={event.chat_id} ids={event.deleted_ids}", flush=True)

    try:
        await client.start(phone=PHONE)
        print(f"Connected. Database: {DB_PATH}", flush=True)
        if args.backfill:
            print("Importing accessible message history; this may take a while...", flush=True)
            async for dialog in client.iter_dialogs():
                if TRACKED_CHAT_IDS and dialog.id not in TRACKED_CHAT_IDS:
                    continue
                try:
                    async for message in client.iter_messages(dialog.entity, reverse=True):
                        await save_message(message, "history", dialog.entity)
                except Exception as exc:
                    print(f"[warn] History import skipped for {dialog.name}: {exc}", flush=True)
            print("History import complete. Listening for new messages and updates.", flush=True)
        else:
            print("Listening for new messages and updates. Use --backfill to import accessible history.", flush=True)
        await client.run_until_disconnected()
    finally:
        await client.disconnect()
        conn.close()


if __name__ == "__main__":
    asyncio.run(main())
