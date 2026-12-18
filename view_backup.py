import json
import mimetypes
import os
import sqlite3
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DB_PATH = Path(os.getenv("DATABASE_PATH", "telegram_backup.db"))
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "media"))
if not DB_PATH.is_absolute(): DB_PATH = BASE_DIR / DB_PATH
if not MEDIA_DIR.is_absolute(): MEDIA_DIR = BASE_DIR / MEDIA_DIR

HTML = r'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Telegram Backup</title><style>
*{box-sizing:border-box}body{margin:0;font-family:Arial,sans-serif;color:#17212b;background:#dfe7ef;height:100vh;overflow:hidden}.app{height:100vh;display:grid;grid-template-columns:330px 1fr}.side{background:#fff;border-right:1px solid #d8e0e8;overflow:auto}.brand{padding:21px;font-weight:bold;font-size:20px;color:#3390ec;border-bottom:1px solid #e7ebef}.search{margin:12px 14px;width:calc(100% - 28px);padding:11px;border:0;border-radius:9px;background:#f1f3f5;font-size:14px;outline:0}.chat{display:flex;gap:12px;padding:12px 16px;cursor:pointer;border-left:4px solid transparent}.chat:hover,.chat.sel{background:#e9f3ff;border-left-color:#3390ec}.avatar{width:44px;height:44px;border-radius:50%;background:#77b8ed;color:white;display:grid;place-items:center;font-weight:bold;flex:none}.info{min-width:0}.name{font-weight:bold;margin:2px 0 5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.preview{font-size:13px;color:#71808f;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.conversation{display:flex;flex-direction:column;min-width:0}.top{height:64px;background:white;padding:10px 24px;display:flex;align-items:center;gap:12px;border-bottom:1px solid #e7ebef}.title{font-weight:bold}.status{color:#71808f;font-size:12px;margin-top:4px}.messages{flex:1;overflow:auto;padding:22px 7%;display:flex;flex-direction:column;gap:6px}.bubble{max-width:72%;background:white;padding:8px 11px 6px;border-radius:10px;box-shadow:0 1px 1px #c8d0d6;white-space:pre-wrap;overflow-wrap:anywhere}.mine{background:#d9fdd3;align-self:flex-end}.sender{color:#168acd;font-weight:bold;font-size:12px;margin-bottom:4px}.meta{text-align:right;color:#87939d;font-size:11px;margin-top:5px}.deleted{text-decoration:line-through;opacity:.65}.file{display:block;color:#3390ec;margin-top:7px;text-decoration:none}.empty,.welcome{padding:30px;text-align:center;color:#71808f}.welcome{margin:auto}.welcome h2{color:#415364}@media(max-width:700px){.app{grid-template-columns:90px 1fr}.brand{font-size:0;text-align:center}.chat{padding:10px 18px}.info{display:none}.messages{padding:16px 3%}.bubble{max-width:88%}}
</style></head><body><main class="app"><aside class="side"><div class="brand">Telegram Backup</div><input id="search" class="search" placeholder="Search chats..."><div id="chats"></div></aside><section class="conversation"><header class="top"><div id="avatar" class="avatar">?</div><div><div id="title" class="title">Select a chat</div><div id="status" class="status">Your saved conversations</div></div></header><div id="messages" class="messages"><div class="welcome"><h2>Your Telegram backup</h2><p>Select a chat to view its conversation.</p></div></div></section></main><script>
let chats=[],selected=null;const $=x=>document.getElementById(x);function esc(x){return String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]))}function ini(x){return (x||'?').split(/\s+/).slice(0,2).map(y=>y[0]).join('').toUpperCase()}
async function getChats(){chats=await (await fetch('/api/chats')).json();drawChats()}function drawChats(){let q=$('search').value.toLowerCase();$('chats').innerHTML=chats.filter(c=>c.chat_title.toLowerCase().includes(q)).map(c=>`<div class="chat ${c.chat_id===selected?'sel':''}" onclick='openChat(${JSON.stringify(c.chat_id)},${JSON.stringify(c.chat_title).replace(/'/g,"&#39;")})'><div class="avatar">${esc(ini(c.chat_title))}</div><div class="info"><div class="name">${esc(c.chat_title)}</div><div class="preview">${esc(c.preview||'[media/no text]')}</div></div></div>`).join('')||'<div class="empty">No chats found.</div>'}
async function openChat(id,name){selected=id;drawChats();$('title').textContent=name;$('avatar').textContent=ini(name);let rows=await (await fetch('/api/messages?chat_id='+encodeURIComponent(id))).json();$('messages').innerHTML=rows.length?rows.map(m=>`<div class="bubble ${m.is_outgoing?'mine':''} ${m.is_deleted?'deleted':''}">${m.is_outgoing?'':'<div class="sender">'+esc(m.sender_name)+'</div>'}${esc(m.text)||'<i>[media/no text]</i>'}${m.media_path?`<a class="file" target="_blank" href="/media/${encodeURIComponent(m.media_path)}">📎 Open attachment</a>`:''}<div class="meta">${esc(m.date)}${m.is_deleted?' · deleted':''}</div></div>`).join(''):'<div class="empty">No messages saved for this chat.</div>';$('messages').scrollTop=$('messages').scrollHeight}$('search').oninput=drawChats;getChats();setInterval(getChats,10000);
</script></body></html>'''
HTML = HTML.replace('</head>', '<style>.conversation{min-height:0}.top{flex:none}.messages{min-height:0;overflow-y:scroll;overflow-x:hidden}.messages::-webkit-scrollbar{width:10px}.messages::-webkit-scrollbar-thumb{background:#aeb9c3;border-radius:8px}</style></head>')

def connection():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row; return c

class Handler(BaseHTTPRequestHandler):
    def reply(self, data, content_type="application/json", status=200):
        if isinstance(data, str): data = data.encode()
        self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        path = urlparse(self.path)
        if path.path == "/": return self.reply(HTML, "text/html; charset=utf-8")
        if path.path == "/api/chats":
            with connection() as c:
                rows = c.execute("SELECT chat_id,chat_title,MAX(row_id) latest,(SELECT text FROM messages x WHERE x.chat_id=m.chat_id ORDER BY row_id DESC LIMIT 1) preview FROM messages m GROUP BY chat_id,chat_title ORDER BY latest DESC").fetchall()
            return self.reply(json.dumps([dict(r) for r in rows]))
        if path.path == "/api/messages":
            chat_id = parse_qs(path.query).get("chat_id", [""])[0]
            with connection() as c: rows = c.execute("SELECT sender_name,text,is_outgoing,is_deleted,media_path,msg_date FROM messages WHERE chat_id=? ORDER BY row_id", (chat_id,)).fetchall()
            result=[]
            for r in rows:
                result.append({"sender_name":r["sender_name"],"text":r["text"],"is_outgoing":bool(r["is_outgoing"]),"is_deleted":bool(r["is_deleted"]),"media_path":r["media_path"],"date":r["msg_date"][:16].replace("T"," ") if r["msg_date"] else ""})
            return self.reply(json.dumps(result))
        if path.path.startswith("/media/"):
            target=(BASE_DIR/unquote(path.path[7:]).replace("/",os.sep)).resolve()
            if not target.is_file() or MEDIA_DIR.resolve() not in target.parents: return self.reply(b"Not found","text/plain",404)
            return self.reply(target.read_bytes(), mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.reply(b"Not found", "text/plain", 404)
    def log_message(self, *_): pass

if __name__ == "__main__":
    if not DB_PATH.exists(): raise SystemExit(f"Archive database not found: {DB_PATH}")
    port=int(os.getenv("VIEWER_PORT","8765")); server=ThreadingHTTPServer(("127.0.0.1",port),Handler); url=f"http://127.0.0.1:{port}"
    print(f"Telegram backup viewer: {url}\nPress Ctrl+C to stop.")
    try: webbrowser.open(url); server.serve_forever()
    except KeyboardInterrupt: print("\nViewer stopped.")
    finally: server.server_close()
