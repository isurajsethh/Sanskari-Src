# Credit: Mr. Sanskari (@isurajsethh) | Base Core: VJ-Save-Restricted-Content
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
from config import API_ID, API_HASH, BOT_TOKEN, OWNER_ID
from TechVJ.db import db


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Mr. Sanskari Personal Bot is running")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def start_health_server():
    """Web hosts (Render, Koyeb) set PORT and expect an HTTP reply on it."""
    port = os.environ.get("PORT")
    if port:
        server = ThreadingHTTPServer(("0.0.0.0", int(port)), Health)
        threading.Thread(target=server.serve_forever, daemon=True).start()


class Bot(Client):

    def __init__(self):
        super().__init__(
            "mr_sanskari_bot",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            plugins=dict(root="TechVJ"),
            workers=50,
            max_concurrent_transmissions=8,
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
        ])
        try:
            await self.set_chat_menu_button(menu_button=types.MenuButtonCommands())
        except Exception as e:
            print(f"Menu button not set: {e}")
        print(f"Mr. Sanskari Personal Bot Started | Owner ID: {OWNER_ID}")


if __name__ == "__main__":
    start_health_server()
    Bot().run()
