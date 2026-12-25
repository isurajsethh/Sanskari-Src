# Credit: @VJ_Bots
import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:  # faster event loop; must be set before pyrogram is imported
    import uvloop
    asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
    asyncio.set_event_loop(asyncio.new_event_loop())
except ImportError:
    pass

from pyrogram import Client, types
import shutil
import time
from pathlib import Path
from config import API_ID, API_HASH, BOT_TOKEN
from TechVJ.db import db

import sys
from collections import deque

_LIVE_LOGS = deque(maxlen=250)


class _TeeStream:
    def __init__(self, orig):
        self._orig = orig
        self._buf = ""

    def write(self, data):
        try:
            self._orig.write(data)
        except Exception:
            pass
        if not data:
            return
        self._buf += str(data)
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.rstrip("\r")
            if line:
                _LIVE_LOGS.append(line)

    def flush(self):
        try:
            self._orig.flush()
        except Exception:
            pass

    def isatty(self):
        return False


def get_live_logs(limit=60):
    lines = list(_LIVE_LOGS)[-limit:]
    if not lines:
        return "Abhi tak koi live log record nahi hua hai."
    return "\n".join(lines)


if not isinstance(sys.stdout, _TeeStream):
    sys.stdout = _TeeStream(sys.stdout)
if not isinstance(sys.stderr, _TeeStream):
    sys.stderr = _TeeStream(sys.stderr)



class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass



def _cleanup_downloads_dir(max_age_sec=0):
    dl_dir = Path("downloads")
    now = time.time()
    if dl_dir.exists():
        for entry in dl_dir.iterdir():
            try:
                if max_age_sec <= 0 or (now - entry.stat().st_mtime) >= max_age_sec:
                    if entry.is_dir():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
            except Exception:
                pass
    # Clean stray *.temp / *.part files in working directory without touching *.session*
    cwd = Path(".")
    for pat in ("*.temp", "*.part", "*.tmp"):
        for entry in cwd.glob(pat):
            try:
                if entry.is_file() and ".session" not in entry.name:
                    if max_age_sec <= 0 or (now - entry.stat().st_mtime) >= max_age_sec:
                        entry.unlink(missing_ok=True)
            except Exception:
                pass


def start_temp_cleaner(interval_sec=300):
    _cleanup_downloads_dir(0)
    def _loop():
        while True:
            time.sleep(interval_sec)
            _cleanup_downloads_dir(max_age_sec=180)
    threading.Thread(target=_loop, daemon=True).start()


def start_health_server():
    """Web hosts (Render, Koyeb) set PORT and expect an HTTP reply on it."""
    port = os.environ.get("PORT")
    if port:
        server = ThreadingHTTPServer(("0.0.0.0", int(port)), Health)
        threading.Thread(target=server.serve_forever, daemon=True).start()


class Bot(Client):

    def __init__(self):
        super().__init__(
            "techvj login",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            plugins=dict(root="TechVJ"),
            workers=50,
            max_concurrent_transmissions=8,  # default is 1: one transfer at a time
            sleep_threshold=5
        )

    async def start(self, *args, **kwargs):
        await super().start(*args, **kwargs)
        await db.setup()
        await self.set_bot_commands([
            types.BotCommand("start", "Main menu aur Mr. Sanskari welcome"),
            types.BotCommand("help", "Guide aur link formats"),
            types.BotCommand("login", "Telegram session login"),
            types.BotCommand("logout", "Telegram session logout"),
            types.BotCommand("setchannel", "Destination channel/group/topic set"),
            types.BotCommand("batch", "Range ya batch transfer"),
            types.BotCommand("fullbatch", "Channel/topic 1 se end tak"),
            types.BotCommand("info", "Details aur session status"),
            types.BotCommand("cancel", "Active task ya flow cancel"),
            types.BotCommand("id", "Apni Telegram ID"),
            types.BotCommand("owner", "Owner Panel"),
            types.BotCommand("status", "Live transfer status"),
            types.BotCommand("history", "Transfer history"),
            types.BotCommand("queue", "Transfer queue"),
            types.BotCommand("backup", "Database JSON backup"),
            types.BotCommand("pause", "Active transfer pause"),
            types.BotCommand("resume", "Active transfer resume"),
            types.BotCommand("stop", "Active transfer stop"),
            types.BotCommand("addadmin", "Numeric ID se admin add"),
            types.BotCommand("removeadmin", "Serial number se admin remove"),
            types.BotCommand("log", "Live Render logs (tap to copy)"),
        ])
        try:  # show the command list behind the menu button
            await self.set_chat_menu_button(menu_button=types.MenuButtonCommands())
        except Exception as e:
            print(f"Menu button not set: {e}")
        print('Mr. Sanskari Bot Started | Updates: @Mr_Sanskari_Hub')

if __name__ == "__main__":
    start_health_server()
    start_temp_cleaner(300)
    Bot().run()
