import argparse
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DB_PATH = Path(os.getenv("DATABASE_PATH", "telegram_backup.db"))
if not DB_PATH.is_absolute():
    DB_PATH = BASE_DIR / DB_PATH

parser = argparse.ArgumentParser(description="Search your local Telegram archive.")
parser.add_argument("--search", help="Search message text")
parser.add_argument("--deleted", action="store_true", help="Show messages marked deleted")
parser.add_argument("--chat", help="Filter by chat title (partial match)")
parser.add_argument("--limit", type=int, default=30)
args = parser.parse_args()

if not DB_PATH.exists():
    raise SystemExit(f"Archive database not found: {DB_PATH}")

clauses, params = [], []
if args.search:
    clauses.append("text LIKE ?")
    params.append(f"%{args.search}%")
if args.deleted:
    clauses.append("is_deleted=1")
if args.chat:
    clauses.append("chat_title LIKE ?")
    params.append(f"%{args.chat}%")
where = " WHERE " + " AND ".join(clauses) if clauses else ""
with sqlite3.connect(DB_PATH) as conn:
    rows = conn.execute(f"""SELECT msg_date, chat_title, sender_name, event_type,
        is_deleted, text, media_path FROM messages{where}
        ORDER BY row_id DESC LIMIT ?""", (*params, max(1, min(args.limit, 500)))).fetchall()

for date, chat, sender, kind, deleted, text, media in rows:
    marker = " [DELETED]" if deleted else ""
    print(f"\n{date} | {chat} | {sender} | {kind}{marker}\n{text or '[no text]'}")
    if media:
        print(f"Media: {media}")
if not rows:
    print("No matching messages.")
