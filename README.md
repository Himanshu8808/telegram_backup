# Telegram personal message archive

This script archives chats available to **your own Telegram account** into a local SQLite database. It records new messages, edit snapshots, and deletion updates while connected. It can also import history that Telegram still makes available to your account. Secret Chats are not available through Telegram's cloud API, and messages deleted before the script was running cannot be recovered.

## Install and sign in

1. Copy `.env.example` to `.env` and enter your `API_ID` and `API_HASH`. Keep `.env` and `backup_session.session` private; they grant access to your Telegram account. They are excluded from Git.
2. Install Python 3.10 or newer. In this folder:

   ```bash
   python -m venv .venv
   # Linux/macOS:
   source .venv/bin/activate
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

3. Import available history and start listening:

   ```bash
   python backup.py --backfill
   ```

   On first run, enter your phone number, Telegram login code, and 2-step verification password if asked. Keep this session file secure. Future runs reuse it.

To start without importing history, use `python backup.py`.

## View the archive

```bash
python view_backup.py --deleted
python view_backup.py --search "meeting"
python view_backup.py --chat "Family" --limit 100
```

The database is `telegram_backup.db`; media files are in `media/`. Back up both, plus the session file if you want to avoid signing in again. Protect backups because they contain private messages.

## Keep it running on a Linux VPS with systemd

Copy the project to the server, create `.env`, install dependencies in `.venv`, and perform the first interactive login in a terminal with `python backup.py --backfill`. Then create `/etc/systemd/system/tg-backup.service`, replacing `/opt/tg-backup` with the actual project directory:

```ini
[Unit]
Description=Personal Telegram message archive
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/tg-backup
ExecStart=/opt/tg-backup/.venv/bin/python /opt/tg-backup/backup.py
Restart=always
RestartSec=10
UMask=0077

[Install]
WantedBy=multi-user.target
```

Then run `sudo systemctl daemon-reload`, `sudo systemctl enable --now tg-backup`, and `sudo journalctl -u tg-backup -f` to check logs. Use a private server account and restrict access to the project directory. Avoid putting credentials or session files in public repositories or shared folders.
